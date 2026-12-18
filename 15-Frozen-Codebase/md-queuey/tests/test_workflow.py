"""Exercise the public JSON entry point, queue ownership, and restart semantics."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from src import workflow
from src.demo_exclusive.gromacs_lysozyme_demo import FIXTURE
from src.json_io import read_json, write_json
from src.mdp import GenerationLimits
from src.runner.simulation_runner import RunResult
from src.scheduler.local_store import LocalQueue
from src.unpacker.validation import utc_now


class CountingRunner:
    mode = "gromacs"

    def __init__(self):
        self.calls = []

    def run(self, job, working_directory):
        self.calls.append(job)
        write_json(working_directory / "row.json", job.row.to_dict())
        return RunResult(job.id, self.mode, 0, utc_now(), utc_now(), ("row.json",))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.directory = Path(root.name) / "queue"
        self.path = Path(root.name) / "jobs.json"
        self.row = dict(read_json(FIXTURE), production_length_ns=0.1)
        self.other = dict(self.row, id=str(uuid4()), protein_id="1UBQ", sim_name="Other")
        self.runner = CountingRunner()

    def invoke(self, rows=None, *options):
        args = ["--output-dir", str(self.directory), *options]
        if rows is None:
            args.append("--resume")
        else:
            write_json(self.path, rows)
            args.extend(["--jobs", str(self.path)])
        with patch.object(workflow, "GromacsSimulationRunner", return_value=self.runner), \
                patch.object(workflow, "configure_logging"), patch.object(workflow, "logger"), \
                contextlib.redirect_stdout(io.StringIO()), patch("socket.socket.listen", side_effect=AssertionError):
            return workflow.main(args)

    def summary(self):
        return read_json(self.directory / "summary.json")

    def test_mixed_file_rejects_by_index_and_replaces_only_the_waiting_row(self):
        latest = dict(self.row, current_version=1, temperature_k=311)
        rows = [dict(self.row, current_version=8), dict(self.row, status="paused"), self.other,
                latest, dict(self.row, temperature_k=-1), dict(self.row, is_complete=False), None,
                dict(self.row, enable_max_ions_warning=True, max_ion_warnings=None)]
        self.assertEqual(self.invoke(rows), 1)
        self.assertEqual([job.row.to_dict()["temperature_k"] for job in self.runner.calls], [311, 298])
        self.assertEqual([job.id for job in self.runner.calls], [self.row["id"], self.other["id"]])
        self.assertEqual([item["index"] for item in self.summary()["rejected"]], [1, 4, 5, 6, 7])
        self.assertEqual(self.summary()["counts"]["complete"], 2)
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(len(self.runner.calls), 2)

    def test_new_explicit_submission_reruns_identical_completed_id(self):
        self.assertEqual(self.invoke(self.row), 0)
        first = self.directory / self.summary()["jobs"][0]["result_path"]
        original = first.read_bytes()
        self.assertEqual(self.invoke(self.row), 0)
        self.assertEqual(first.read_bytes(), original)
        jobs = self.summary()["jobs"]
        self.assertEqual(len(jobs), 2)
        self.assertNotEqual(jobs[0]["execution_id"], jobs[1]["execution_id"])
        for job in jobs:
            result = RunResult.from_dict(read_json(self.directory / job["result_path"]))
            self.assertEqual(result.execution_id, job["execution_id"])

    def test_second_process_submits_while_running_and_owner_drains_latest_followup(self):
        first_run = self.runner.run

        def concurrent(job, directory):
            if not self.runner.calls:
                for temperature in (293, 307):
                    write_json(self.path, dict(self.row, temperature_k=temperature))
                    process = subprocess.run(
                        [sys.executable, "-B", "-m", "src.workflow", "--jobs", str(self.path),
                         "--output-dir", str(self.directory)],
                        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(process.returncode, 0, process.stderr)
                    self.assertEqual(json.loads(process.stdout)["status"], "worker_active")
                    self.assertEqual([state["status"] for state in self.summary()["jobs"]], ["running", "queued"])
            return first_run(job, directory)

        self.runner.run = concurrent
        self.assertEqual(self.invoke(self.row), 0)
        self.assertEqual([job.simulation.parameters["temperatureK"] for job in self.runner.calls], [298, 307])
        self.assertEqual(self.summary()["counts"]["complete"], 2)

    def test_resume_marks_abandoned_running_interrupted_then_drains_pending(self):
        write_json(self.path, [self.row, self.other])
        jobs, rejected = workflow.load_submissions(self.path, GenerationLimits())
        with LocalQueue(self.directory) as store:
            self.assertTrue(store.submit(jobs, rejected))
            self.assertEqual(store.claim_next().id, self.row["id"])
        self.assertEqual(self.invoke(), 1)
        self.assertEqual([job.id for job in self.runner.calls], [self.other["id"]])
        self.assertEqual(self.summary()["counts"]["interrupted"], 1)
        self.assertEqual(self.invoke(self.row), 0)
        self.assertEqual(self.summary()["counts"]["complete"], 2)

    def test_keyboard_interrupt_preserves_pending_and_resume_does_not_replay(self):
        with patch.object(self.runner, "run", side_effect=KeyboardInterrupt):
            self.assertEqual(self.invoke([self.row, self.other]), 130)
        self.assertEqual(self.summary()["counts"]["queued"], 1)
        self.assertEqual(self.summary()["counts"]["interrupted"], 1)
        self.assertEqual(self.invoke(), 0)
        self.assertEqual([job.id for job in self.runner.calls], [self.other["id"]])

    def test_result_io_failure_stops_worker_and_recovery_keeps_next_job(self):
        with patch("src.scheduler.scheduler.save_result", side_effect=OSError("disk full")):
            self.assertEqual(self.invoke([self.row, self.other]), 2)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.summary()["counts"]["interrupted"], 1)
        self.assertEqual(self.summary()["counts"]["complete"], 1)

    def test_simulation_failure_allows_next_job_and_a_new_attempt(self):
        successful = self.runner.run

        def broken_first(job, directory):
            if job.id == self.row["id"]:
                (directory / "partial.log").write_text("failed command")
                raise RuntimeError("preparation failed")
            return successful(job, directory)

        with patch.object(self.runner, "run", side_effect=broken_first), patch("src.scheduler.scheduler.logger"):
            self.assertEqual(self.invoke([self.row, self.other]), 1)
        first, second = self.summary()["jobs"]
        self.assertEqual([first["status"], second["status"]], ["failed", "complete"])
        result = read_json(self.directory / first["result_path"])
        self.assertIn("partial.log", result["artifacts"])
        self.assertIn("preparation failed", result["error"])
        self.assertEqual(self.invoke(self.row), 0)
        self.assertEqual(self.summary()["counts"]["complete"], 2)

    def test_operator_limit_and_invalid_file(self):
        saved = read_json(FIXTURE)
        self.assertEqual(self.invoke(saved), 1)
        self.assertFalse(self.runner.calls)
        self.assertEqual(self.invoke(saved, "--max-total-steps", "5350000"), 0)
        self.assertEqual(self.runner.calls[0].limits.max_total_steps, 5350000)
        self.assertEqual(self.invoke([], "--threads", "0"), 2)
        self.assertEqual(self.invoke([]), 2)
        self.assertEqual(self.invoke(dict(self.row, max_total_steps=10000000)), 1)
        self.assertEqual(len(self.runner.calls), 1)

    def test_corrupt_state_is_preserved(self):
        self.directory.mkdir()
        state = self.directory / "state.json"
        state.write_text('{"format":"broken"}')
        self.assertEqual(self.invoke(self.row), 2)
        self.assertEqual(state.read_text(), '{"format":"broken"}')
        self.assertFalse(self.runner.calls)

    @unittest.skipUnless(os.environ.get("MD_QUEUEY_TEST_WORKFLOW") == "1", "opt-in RCSB and GROMACS end-to-end test")
    def test_real_short_run(self):
        row = dict(self.row, nvt_length_ps=2, npt_length_ps=2, production_length_ns=0.002,
                   frame_interval_ps=1, energy_interval_ps=1)
        write_json(self.path, row)
        args = ["--jobs", str(self.path), "--output-dir", str(self.directory),
                "--gmx", os.environ.get("MD_QUEUEY_MDP_GMX", "gmx"), "--timeout", "300"]
        self.assertEqual(workflow.main(args), 0)
        job = self.summary()["jobs"][0]
        directory = (self.directory / job["result_path"]).parent
        report = read_json(directory / "commands.json")
        self.assertEqual(job["transitions"], ["queued", "running", "complete"])
        self.assertEqual(report["trajectories"]["md"]["frames"], 3)
        self.assertTrue(all(entry["status"] == "extracted" for entry in report["verification"].values()))
