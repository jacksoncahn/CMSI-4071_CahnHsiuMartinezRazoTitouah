import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.demo_exclusive.config import Config, DEFAULT_FIXTURE
from src.json_io import read_json, write_json
from src.demo_exclusive.main import FIXTURE_FORMAT, load_mock_jobs, main
from src.unpacker.validation import ValidationError
from tests.helpers import entry

PROJECT = Path(__file__).resolve().parents[1]


class CommandLineTests(unittest.TestCase):
    def test_worker_drains_queue_without_listening_for_updates(self):
        with tempfile.TemporaryDirectory() as temporary, patch("src.demo_exclusive.main.configure_logging"), \
                patch("socket.socket.listen", side_effect=AssertionError("unexpected update listener")) as listen:
            result = main(["--jobs", str(DEFAULT_FIXTURE), "--output-dir", temporary, "--mock-duration", "0"])
            self.assertEqual(result, 1)  # The bundled fixture includes one deliberate failure.
            self.assertEqual(len(read_json(Path(temporary) / "summary.json")["executed_this_run"]), 5)
            listen.assert_not_called()

    def run_cli(self, *args):
        env = {key: value for key, value in os.environ.items() if not key.startswith("MD_QUEUEY_")}
        return subprocess.run(
            [sys.executable, "-m", "src.demo_exclusive.main", "--mock-duration", "0", *map(str, args)],
            cwd=PROJECT, env=env, capture_output=True, text=True, timeout=15,
        )

    def test_demo_command_reports_expected_failure_and_second_run_executes_nothing(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "run"
            first = self.run_cli("--output-dir", output)
            self.assertEqual(first.returncode, 1, first.stderr)
            events = [json.loads(line) for line in first.stderr.splitlines()]
            self.assertEqual(events[-1]["event"], "demo_finished")
            self.assertEqual(events[-1]["counts"]["complete"], 4)
            self.assertEqual(events[-1]["counts"]["failed"], 1)
            self.assertEqual(events[-1]["executed_this_run"], 5)
            summary = read_json(output / "summary.json")
            self.assertEqual([row["name"] for row in summary["jobs"]], [
                "High first", "High second", "Normal first", "Normal deliberate failure", "Low priority",
            ])
            second = self.run_cli("--output-dir", output)
            self.assertEqual(second.returncode, 1, second.stderr)
            self.assertEqual(read_json(output / "summary.json")["executed_this_run"], [])

    def test_success_only_fixture_returns_zero(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fixture = directory / "jobs.json"
            write_json(fixture, {"format": FIXTURE_FORMAT, "jobs": [entry(), entry()]})
            result = self.run_cli("--jobs", fixture, "--output-dir", directory / "out")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(read_json(directory / "out" / "summary.json")["execution_order"]), 1)

    def test_invalid_input_is_reported_before_any_state_is_written(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fixture = directory / "invalid.json"
            invalid = entry(2)
            invalid["simulation"]["simulation_params"]["proteinId"] = "unsafe;command"
            write_json(fixture, {"format": FIXTURE_FORMAT, "jobs": [entry(), invalid]})
            result = self.run_cli("--jobs", fixture, "--output-dir", directory / "out")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("jobs[1]", result.stderr)
            self.assertFalse((directory / "out").exists())

    def test_loader_rejects_conflicts_unknown_format_and_bad_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "jobs.json"
            documents = [
                {"format": "unknown", "jobs": []},
                {"format": FIXTURE_FORMAT, "jobs": {}},
                {"format": FIXTURE_FORMAT, "jobs": [entry(), entry(priority=3)]},
            ]
            for document in documents:
                with self.subTest(document=document):
                    write_json(fixture, document)
                    with self.assertRaises(ValidationError):
                        load_mock_jobs(fixture)
            for text in ('{"format": "a", "format": "b", "jobs": []}', '{"format": NaN, "jobs": []}', 'not json'):
                fixture.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_mock_jobs(fixture)

    def test_configuration_environment_and_command_line_override(self):
        env = {"MD_QUEUEY_JOBS": "custom.json", "MD_QUEUEY_OUTPUT_DIR": "runs/custom", "MD_QUEUEY_MOCK_DURATION_SECONDS": "1.25", "MD_QUEUEY_LOG_LEVEL": "WARNING"}
        config = Config.from_args([], env)
        self.assertEqual(config.jobs_path, Path("custom.json"))
        self.assertEqual(config.output_directory, Path("runs/custom"))
        self.assertEqual(config.mock_duration_seconds, 1.25)
        self.assertEqual(config.log_level, "WARNING")
        override = Config.from_args(["--mock-duration", "0", "--output-dir", "another"], env)
        self.assertEqual(override.mock_duration_seconds, 0)
        self.assertEqual(override.output_directory, Path("another"))

    def test_invalid_duration_cannot_enter_execution(self):
        for duration in ("-1", "nan", "inf"):
            with self.subTest(duration=duration), self.assertRaises(ValidationError):
                Config.from_args(["--mock-duration", duration], {})

    def test_atomic_json_replacement_failure_keeps_original_and_cleans_temp_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            destination = directory / "state.json"
            write_json(destination, {"value": "original"})
            with patch("src.json_io.os.replace", side_effect=OSError("replace failed")):
                with self.assertRaises(OSError):
                    write_json(destination, {"value": "replacement"})
            self.assertEqual(read_json(destination), {"value": "original"})
            self.assertEqual(list(directory.iterdir()), [destination])
