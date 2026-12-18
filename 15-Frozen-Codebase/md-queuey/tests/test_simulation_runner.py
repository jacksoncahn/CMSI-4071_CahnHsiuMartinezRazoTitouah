import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.json_io import read_json
from src.unpacker.validation import ValidationError
from src.runner.results_processor import save_result
from src.demo_exclusive.mock_runner import MockSimulationRunner
from src.runner.simulation_runner import RunResult
from tests.helpers import job


class MockRunnerTests(unittest.TestCase):
    def test_success_writes_labelled_artifacts_without_shell_or_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with patch("subprocess.Popen", side_effect=AssertionError("no subprocess allowed")), patch("os.system", side_effect=AssertionError("no shell allowed")), patch("socket.socket", side_effect=AssertionError("no network allowed")):
                result = MockSimulationRunner(0).run(job(), directory)
            self.assertEqual(result.exit_code, 0)
            self.assertIsNone(result.error)
            self.assertEqual(read_json(directory / "mock-output.json")["mode"], "mock")
            self.assertIn("no molecular dynamics", (directory / "runner.log").read_text())
            save_result(job(), directory, result)
            self.assertEqual(RunResult.from_dict(read_json(directory / "result.json")), result)

    def test_deliberate_failure_preserves_log_and_failure_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            item = job(failure=True)
            result = MockSimulationRunner(0).run(item, directory)
            save_result(item, directory, result)
            self.assertEqual(result.exit_code, 1)
            self.assertIn("Deliberate mock failure", result.error)
            self.assertTrue((directory / "runner.log").exists())
            self.assertFalse((directory / "mock-output.json").exists())

    def test_duration_is_configurable_and_validated(self):
        with tempfile.TemporaryDirectory() as temporary, patch("src.demo_exclusive.mock_runner.time.sleep") as sleep:
            MockSimulationRunner(0.25).run(job(), Path(temporary))
            sleep.assert_called_once_with(0.25)
        for duration in (-1, float("nan"), float("inf"), True, "0"):
            with self.subTest(duration=duration), self.assertRaises(ValidationError):
                MockSimulationRunner(duration)

    def test_existing_logs_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "runner.log").write_text("original", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                MockSimulationRunner(0).run(job(), directory)
            self.assertEqual((directory / "runner.log").read_text(), "original")

    def test_processor_rejects_mismatched_identity_and_missing_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            result = MockSimulationRunner(0).run(job(), directory)
            with self.assertRaises(ValidationError):
                save_result(job(2), directory, result)
            (directory / "mock-output.json").unlink()
            with self.assertRaises(ValidationError):
                save_result(job(), directory, result)
            self.assertFalse((directory / "result.json").exists())
