"""Exercise the actual controller, heartbeat thread and local journal offline."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event, Timer
from unittest.mock import Mock, patch
from uuid import uuid4

from src.json_io import read_json
from src.runner.gromacs import RunControl, RunStopped, run_command
from src.runner.gromacs_runner import Command, GromacsSimulationRunner, RunnerConfig
from src.runner.simulation_runner import RunResult
from src.scheduler.locking import RunDirectoryBusyError
from src.service.config import Config
from src.service.console import main
from src.service.daemon import Daemon
from src.service.database import DatabaseError, OwnershipLost, RejectedRun, UnconfirmedClaim
from src.service.reports import Journal
from src.unpacker import PendingSimulation, unpack_claim
from src.unpacker.validation import utc_now
from tests.test_migration_007 import OTHER_ID, RUN_ID, claim_payload
from tests.test_worker_database import pending


class FakeDatabase:
    def __init__(self, *runs):
        self.runs = list(runs)
        self.claims = []
        self.updates = []
        self.reports = []
        self.checked = False
        self.stop = False
        self.lost = False
        self.offline = False

    def check(self):
        self.checked = True

    def pending(self, allowed):
        return [PendingSimulation.from_dict(pending(row)) for row in self.runs]

    def claim(self, worker, allowed):
        if not self.runs:
            return None
        claim = unpack_claim(self.runs.pop(0))
        self.claims.append(claim.run_id)
        if not allowed.allows(claim):
            rejected = RejectedRun(claim.run_id, claim.simulation_id)
            self.update(claim.run_id, worker, "failed", rejected.step, rejected.error)
            return rejected
        return claim

    def update(self, run_id, worker, status, step=None, error=None):
        self.updates.append((run_id, worker, status, step, error))
        if self.lost:
            raise OwnershipLost()
        return {"status": status, "stop_requested": self.stop}

    def results(self, run_id, worker, results):
        self.reports.append((run_id, worker, results))
        if self.offline:
            raise DatabaseError("Lost receipt")
        return {"status": "failed" if results["exit_code"] else "finished"}


class ControlledRunner:
    def __init__(self):
        self.started = Event()
        self.release = Event()
        self.calls = []
        self.failure = 0
        self.incomplete = False

    def __call__(self, settings, *, control):
        return Mock(run=lambda job, directory: self.run(control, job, directory))

    def run(self, control, job, directory):
        self.calls.append(job)
        control.checkpoint("working")
        self.started.set()
        start = utc_now()
        for _ in range(500):
            if control.stop.is_set() or self.release.wait(.01):
                break
        code = 130 if control.stop.is_set() else self.failure
        return RunResult(job.id, "gromacs", code, start, utc_now(), error="problem" if code else None,
                         execution_id=job.execution_id, incomplete=self.incomplete)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = Config(directory=self.root, allowlist_dir=self.root, poll_seconds=1, heartbeat_seconds=1)
        self.first = claim_payload()
        self.second = dict(self.first, run_id=OTHER_ID, simulation_id=str(uuid4()))
        self.db = FakeDatabase(self.first)
        self.runner = ControlledRunner()
        (self.root / "allowed_uids.txt").write_text("placeholderUID\n")
        self.allow(self.first)

    def allow(self, *runs):
        (self.root / "allowed_simulations.txt").write_text("\n".join(r["simulation_id"] for r in runs))

    def worker(self):
        return Daemon(self.config, self.db, runner_factory=self.runner)

    def wait_until(self, condition, seconds=4):
        deadline = time.monotonic() + seconds
        while not condition():
            if time.monotonic() >= deadline:
                self.fail("Timed out waiting for worker state")
            time.sleep(.01)

    def test_console_offline_by_default_and_no_listening(self):
        out = io.StringIO()
        with patch("src.service.database.WorkerDatabase._connection", side_effect=AssertionError), \
                patch("socket.socket.listen", side_effect=AssertionError), \
                patch("builtins.input", side_effect=["3", "9", "6", "0"]), contextlib.redirect_stdout(out):
            self.assertEqual(main(["--output-dir", str(self.root), "--allowlist-dir", str(self.root)]), 0)
        self.assertIn("Polling OFF", out.getvalue())
        self.assertIn("placeholderUID", out.getvalue())

    def test_lock_and_read_only_preview(self):
        with self.worker() as daemon:
            with self.assertRaises(RunDirectoryBusyError), self.worker():
                pass
            self.assertTrue(daemon.preview()[0][1])
            self.assertFalse(self.db.checked)
            self.assertFalse(self.db.claims)
            self.assertFalse(self.db.updates)

    @patch("socket.socket.listen", side_effect=AssertionError("unexpected update listener"))
    def test_serial_execution_and_heartbeat_while_paused(self, listen):
        self.db.runs.append(self.second)
        self.allow(self.first, self.second)
        with self.worker() as daemon:
            daemon.toggle()
            self.assertTrue(self.runner.started.wait(2))
            daemon.toggle()
            self.wait_until(lambda: any(item[3] == "working" for item in self.db.updates))
            self.assertEqual(self.db.claims, [RUN_ID])
            self.runner.release.set()
            self.wait_until(lambda: len(daemon.journal.history) == 1)
            self.assertEqual(len(self.runner.calls), 1)
            daemon.toggle()
            self.wait_until(lambda: len(daemon.journal.history) == 2)
            self.assertEqual(self.db.claims, [RUN_ID, OTHER_ID])
            self.assertEqual([job.execution_id for job in self.runner.calls], self.db.claims)
            self.assertEqual(self.runner.calls[0].simulation.current_version, self.first["simulation_version"])
            self.assertEqual(len(list(self.root.rglob("result.json"))), 2)
        listen.assert_not_called()

    def test_excluded_heads_fail_before_next_approved_run_without_poll_delay(self):
        self.config = replace(self.config, poll_seconds=600)
        third = dict(self.second, run_id=str(uuid4()), simulation_id=str(uuid4()))
        self.db.runs = [self.second, third, self.first]
        with self.worker() as daemon:
            self.assertEqual([ok for _, ok in daemon.preview()], [False, False, True])
            self.assertFalse(self.db.claims)
            self.assertFalse(self.db.updates)
            daemon.toggle()
            self.assertTrue(self.runner.started.wait(2))
            self.assertEqual(self.db.claims, [OTHER_ID, third["run_id"], RUN_ID])
            self.assertEqual([job.execution_id for job in self.runner.calls], [RUN_ID])
            for update, excluded in zip(self.db.updates[:2], [self.second, third]):
                self.assertEqual(update[:4], (excluded["run_id"], daemon.worker, "failed", "allowlist"))
                self.assertIn("allowlist", update[4])
            self.assertEqual([r["status"] for r in Journal(self.root).history], ["failed", "failed"])
            self.assertTrue(all(r["results"] is None for r in daemon.journal.history))
            self.assertEqual(daemon.active.claim.run_id, RUN_ID)
            self.assertIsNone(daemon.journal.pending)
            self.assertFalse(self.db.reports)
            self.runner.release.set()
            self.wait_until(lambda: len(daemon.journal.history) == 3)
            self.assertEqual([row[0] for row in self.db.reports], [RUN_ID])
            self.assertEqual(len(list(self.root.rglob("result.json"))), 1)

    def test_allowlist_reloaded_before_next_admission(self):
        self.db.runs.append(self.second)
        with self.worker() as daemon:
            daemon.toggle()
            self.assertTrue(self.runner.started.wait(2))
            self.allow(self.second)
            self.runner.release.set()
            self.wait_until(lambda: len(daemon.journal.history) == 2)
            self.assertEqual([job.execution_id for job in self.runner.calls], [RUN_ID, OTHER_ID])

    def test_waiting_cancellation_survives_restart(self):
        with self.worker() as daemon:
            daemon.preview()
            daemon.cancel_waiting(RUN_ID)
        with self.worker() as daemon:
            daemon.toggle()
            self.wait_until(lambda: len(daemon.journal.history) == 1)
        self.assertEqual(self.db.updates[0][2], "failed")
        self.assertIn("operator", self.db.updates[0][4])
        self.assertFalse(self.runner.calls)
        self.assertFalse(Journal(self.root).cancelled)

    def test_local_stop_marks_failure(self):
        with self.worker() as daemon:
            daemon.toggle()
            self.assertTrue(self.runner.started.wait(2))
            daemon.stop_active(RUN_ID)
            self.wait_until(lambda: bool(daemon.journal.history))
        self.assertEqual(self.db.updates[-1][2], "failed")
        self.assertFalse(self.db.reports)

    def test_unconfirmed_reservation_released_without_execution(self):
        with patch.object(self.db, "claim", side_effect=UnconfirmedClaim(unpack_claim(self.first))), \
                self.worker() as daemon:
            daemon.toggle()
            self.wait_until(lambda: bool(daemon.journal.history))
        self.assertEqual(self.db.updates[0][:3], (RUN_ID, daemon.worker, "queued"))
        self.assertFalse(self.runner.calls)

    def test_pause_while_reserving_releases_job(self):
        requested, respond = Event(), Event()
        original = self.db.claim

        def delayed(worker, allowed):
            requested.set()
            respond.wait(2)
            return original(worker, allowed)

        with patch.object(self.db, "claim", side_effect=delayed), self.worker() as daemon:
            daemon.toggle()
            self.assertTrue(requested.wait(2))
            daemon.toggle()
            respond.set()
            self.wait_until(lambda: bool(daemon.journal.history))
        self.assertEqual(self.db.updates[0][2], "queued")
        self.assertFalse(self.runner.calls)

    def test_frontend_stop_during_execution(self):
        with self.worker() as daemon:
            daemon.toggle()
            self.assertTrue(self.runner.started.wait(2))
            self.db.stop = True
            self.wait_until(lambda: bool(daemon.journal.history))
        self.assertEqual(self.db.updates[-1][2], "cancelled")
        self.assertFalse(self.db.reports)

    def test_loss_of_ownership_stops_without_reporting(self):
        with self.worker() as daemon:
            daemon.toggle()
            self.assertTrue(self.runner.started.wait(2))
            self.db.lost = True
            self.wait_until(lambda: bool(daemon.journal.history))
        self.assertEqual(daemon.journal.history[0]["status"], "ownership_lost")
        self.assertFalse(self.db.reports)
        self.assertTrue(all(update[2] == "running" for update in self.db.updates))

    def test_incomplete_results_keep_nonzero_code_and_step(self):
        self.runner.failure = 7
        self.runner.incomplete = True
        self.runner.release.set()
        with self.worker() as daemon:
            daemon.toggle()
            self.wait_until(lambda: bool(daemon.journal.history))
        result = self.db.reports[0][2]
        self.assertEqual((result["exit_code"], result["failed_step"]), (7, "working"))
        self.assertIn("Incomplete", result["error_message"])

    def test_lost_receipt_replayed_only_after_enabling_with_original_worker(self):
        self.db.offline = True
        self.runner.release.set()
        with self.worker() as daemon:
            daemon.toggle()
            self.wait_until(lambda: bool(self.db.reports))
        self.assertTrue(Journal(self.root).pending)
        self.db.offline = False
        with self.worker() as restarted:
            self.assertFalse(restarted.polling)
            self.assertNotEqual(daemon.worker, restarted.worker)
            self.assertTrue(restarted.journal.pending)
            restarted.toggle()
            self.wait_until(lambda: bool(restarted.journal.history))
        self.assertEqual(self.db.reports, [self.db.reports[0]] * 2)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIsNone(Journal(self.root).pending)

    def test_real_subprocess_is_stopped_and_credential_is_not_inherited(self):
        control = RunControl()
        command = Command(sys.executable, self.root, 1, 10, control)
        report = {"commands": []}
        timer = Timer(.6, control.stop.set)
        timer.start()
        self.addCleanup(timer.cancel)
        with patch.dict(os.environ, DAEMON_CONNECTION_STRING="secret", PGPASSWORD="secret"), \
                self.assertRaises(RunStopped):
            run_command(command, "wait", ["-c", "import time, os; print(os.getenv('DAEMON_CONNECTION_STRING'), "
                         "os.getenv('PGPASSWORD'), flush=True); time.sleep(8)"], report,
                        report_path=self.root / "commands.json")
        self.assertEqual((self.root / "wait.log").read_text().strip(), "None None")
        self.assertNotEqual(report["commands"][0]["exit_code"], 0)

    @unittest.skipUnless(os.getenv("MD_QUEUEY_TEST_WORKFLOW") == "1", "opt-in GROMACS and RCSB")
    def test_real_runner_with_simulated_database(self):
        from src.demo_exclusive.gromacs_lysozyme_demo import FIXTURE

        source = read_json(FIXTURE)
        for key in self.first["settings"]:
            self.first["settings"][key] = source[key]
        self.first["settings"].update(nvt_length_ps=2, npt_length_ps=2, production_length_ns=0.002,
                                      frame_interval_ps=1, energy_interval_ps=1)
        config = replace(self.config, runner=RunnerConfig(gmx=os.getenv("MD_QUEUEY_MDP_GMX", "gmx")))
        with Daemon(config, self.db, runner_factory=GromacsSimulationRunner) as daemon:
            daemon.toggle()
            self.wait_until(lambda: bool(daemon.journal.history), 300)
        self.assertEqual(self.db.reports[0][2]["exit_code"], 0, daemon.journal.history)
        self.assertIn("md", self.db.reports[0][2]["summary"]["trajectories"])
        self.assertNotIn("argv", str(self.db.reports))
        self.assertGreater(len(self.db.updates), 1)
        self.assertEqual(read_json(next(self.root.rglob("claim.json")))["run_id"], RUN_ID)
