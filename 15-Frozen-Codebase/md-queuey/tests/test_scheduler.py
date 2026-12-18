import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.demo_exclusive.config import DEFAULT_FIXTURE
from src.json_io import read_json
from src.demo_exclusive.main import load_mock_jobs
from src.scheduler.models import JobStatus
from src.unpacker.validation import ValidationError
from src.demo_exclusive.summary import save_summary
from src.scheduler.scheduler import Scheduler
from src.demo_exclusive.mock_runner import MockSimulationRunner
from src.demo_exclusive.state_store import LocalJobStore
from tests.helpers import job

PROJECT = Path(__file__).resolve().parents[1]


class CountingRunner(MockSimulationRunner):
    def __init__(self):
        super().__init__(0)
        self.calls = []

    def run(self, item, working_directory):
        self.calls.append(item.id)
        return super().run(item, working_directory)


class SchedulerTests(unittest.TestCase):
    def test_demo_order_transitions_results_and_continuation_after_failure(self):
        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)) as store:
            for item in load_mock_jobs(DEFAULT_FIXTURE):
                store.add(item)
            runner = CountingRunner()
            scheduler = Scheduler(store, runner)
            scheduler.run_until_empty()
            expected = [job(n).id for n in (3, 4, 2, 5, 1)]
            self.assertEqual(runner.calls, expected)
            summary = save_summary(store.directory, store.all_states(), scheduler.executed_ids)
            self.assertEqual(summary["execution_order"], expected)
            self.assertEqual(summary["counts"]["complete"], 4)
            self.assertEqual(summary["counts"]["failed"], 1)
            for state in store.all_states():
                self.assertEqual([event.status for event in state.history[:2]], [JobStatus.QUEUED, JobStatus.RUNNING])
                self.assertEqual(state.history[-1].status, state.status)
                result = read_json(store.directory / "runs" / state.job.id / "result.json")
                self.assertEqual(result["simulation_id"], state.job.id)
                self.assertEqual(state.job.simulation.source_status, "unknown")
                self.assertTrue(state.job.simulation.is_complete)

    def test_restart_skips_finished_and_failed_ids_and_preserves_results(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            jobs = [job(1), job(2, failure=True)]
            with LocalJobStore(directory) as store:
                for item in jobs:
                    store.add(item)
                Scheduler(store, MockSimulationRunner(0)).run_until_empty()
                original = (directory / "state.json").read_bytes()
                artifacts = {path: path.read_bytes() for path in (directory / "runs").rglob("*") if path.is_file()}
            with LocalJobStore(directory) as store:
                for item in jobs:
                    self.assertFalse(store.add(item))
                runner = CountingRunner()
                Scheduler(store, runner).run_until_empty()
                self.assertEqual(runner.calls, [])
            self.assertEqual((directory / "state.json").read_bytes(), original)
            self.assertTrue(all(path.read_bytes() == value for path, value in artifacts.items()))

    def test_keyboard_interrupt_marks_current_job_and_restart_resumes_only_pending_jobs(self):
        class InterruptingRunner(MockSimulationRunner):
            def run(self, item, working_directory):
                (working_directory / "partial.txt").write_text("partial output", encoding="utf-8")
                raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with LocalJobStore(directory) as store:
                store.add(job(1, priority=3))
                store.add(job(2))
                with self.assertRaises(KeyboardInterrupt):
                    Scheduler(store, InterruptingRunner(0)).run_until_empty()
                self.assertEqual(store.get(job(1).id).status, JobStatus.INTERRUPTED)
                self.assertEqual(store.get(job(2).id).status, JobStatus.QUEUED)
            with LocalJobStore(directory) as store:
                runner = CountingRunner()
                Scheduler(store, runner).run_until_empty()
                self.assertEqual(runner.calls, [job(2).id])
                self.assertEqual(store.get(job(1).id).status, JobStatus.INTERRUPTED)
            self.assertEqual((directory / "runs" / job(1).id / "partial.txt").read_text(), "partial output")

    def test_process_death_releases_lock_and_running_job_is_not_replayed(self):
        script = """
import os, sys
from pathlib import Path
from src.scheduler.models import JobStatus
from src.demo_exclusive.state_store import LocalJobStore
from tests.helpers import job
with LocalJobStore(Path(sys.argv[1])) as store:
    store.add(job(1, priority=3))
    store.add(job(2))
    store.transition(job(1).id, JobStatus.RUNNING)
    os._exit(73)
"""
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            child = subprocess.run([sys.executable, "-c", script, str(directory)], cwd=PROJECT, capture_output=True, text=True, timeout=15)
            self.assertEqual(child.returncode, 73, child.stderr)
            with LocalJobStore(directory) as store:
                runner = CountingRunner()
                Scheduler(store, runner).run_until_empty()
                self.assertEqual(runner.calls, [job(2).id])
                self.assertEqual(store.get(job(1).id).status, JobStatus.INTERRUPTED)

    def test_runner_exception_fails_one_job_and_worker_continues(self):
        class BrokenRunner(MockSimulationRunner):
            def run(self, item, working_directory):
                if item.id == job(1).id:
                    raise RuntimeError("simulated execution error")
                return super().run(item, working_directory)

        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)) as store:
            store.add(job(1))
            store.add(job(2))
            with self.assertLogs("src.scheduler.scheduler", level="ERROR"):
                Scheduler(store, BrokenRunner(0)).run_until_empty()
            self.assertEqual(store.get(job(1).id).status, JobStatus.FAILED)
            self.assertIn("simulated execution error", store.get(job(1).id).error)
            self.assertEqual(store.get(job(2).id).status, JobStatus.COMPLETE)

    def test_persistence_failure_stops_before_execution_and_does_not_mutate_memory(self):
        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)) as store:
            store.add(job())
            original = (store.directory / "state.json").read_bytes()
            runner = CountingRunner()
            with patch("src.demo_exclusive.state_store.write_json", side_effect=OSError("disk unavailable")):
                with self.assertRaises(OSError):
                    Scheduler(store, runner).run_until_empty()
            self.assertEqual(runner.calls, [])
            self.assertEqual(store.get(job().id).status, JobStatus.QUEUED)
            self.assertEqual((store.directory / "state.json").read_bytes(), original)

    def test_failure_to_save_result_leaves_running_for_reconciliation(self):
        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)) as store:
            store.add(job())
            with patch("src.scheduler.scheduler.save_result", side_effect=OSError("disk unavailable")):
                with self.assertRaises(OSError):
                    Scheduler(store, MockSimulationRunner(0)).run_until_empty()
            self.assertEqual(store.get(job().id).status, JobStatus.RUNNING)
            self.assertEqual(store.recover_interrupted(), [job().id])
            self.assertEqual(store.get(job().id).status, JobStatus.INTERRUPTED)

    def test_existing_working_directory_is_never_reused(self):
        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)) as store:
            store.add(job())
            work = store.directory / "runs" / job().id
            work.mkdir(parents=True)
            (work / "result.json").write_text("original", encoding="utf-8")
            runner = CountingRunner()
            with self.assertRaises(FileExistsError):
                Scheduler(store, runner).run_until_empty()
            self.assertEqual(runner.calls, [])
            self.assertEqual((work / "result.json").read_text(), "original")

    def test_state_transition_rules_and_conflicting_duplicate_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)) as store:
            store.add(job())
            self.assertFalse(store.add(job()))
            with self.assertRaises(ValidationError):
                store.add(job(priority=3))
            with self.assertRaises(ValidationError):
                store.transition(job().id, JobStatus.COMPLETE)
            store.transition(job().id, JobStatus.RUNNING)
            with self.assertRaises(ValidationError):
                store.transition(job().id, JobStatus.RUNNING)
            with self.assertRaises(ValidationError):
                store.transition(job().id, JobStatus.FAILED)
            store.transition(job().id, JobStatus.INTERRUPTED, error="test interruption")
            with self.assertRaises(ValidationError):
                store.transition(job().id, JobStatus.QUEUED)

    def test_cross_process_lock_refuses_another_worker(self):
        script = """
import sys
from pathlib import Path
from src.demo_exclusive.state_store import LocalJobStore, RunDirectoryBusyError
try:
    with LocalJobStore(Path(sys.argv[1])):
        sys.exit(99)
except RunDirectoryBusyError:
    sys.exit(23)
"""
        with tempfile.TemporaryDirectory() as temporary, LocalJobStore(Path(temporary)):
            child = subprocess.run([sys.executable, "-c", script, temporary], cwd=PROJECT, capture_output=True, text=True, timeout=15)
            self.assertEqual(child.returncode, 23, child.stderr)

    def test_corrupt_state_is_preserved_and_lock_released(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "state.json").write_text('{"format": "broken"}', encoding="utf-8")
            for _ in range(2):
                with self.assertRaises(ValidationError):
                    with LocalJobStore(directory):
                        pass
            self.assertEqual((directory / "state.json").read_text(), '{"format": "broken"}')

    def test_state_with_artifacts_missing_is_not_silently_recreated(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "runs").mkdir()
            with self.assertRaisesRegex(ValidationError, "state.json is missing"):
                with LocalJobStore(directory):
                    pass

    def test_store_requires_context_manager(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = LocalJobStore(Path(temporary))
            with self.assertRaises(RuntimeError):
                store.add(job())
