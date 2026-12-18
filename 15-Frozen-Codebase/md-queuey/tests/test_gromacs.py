"""Exercise the shared GROMACS executor independently of demonstration recipes."""
import contextlib
import io
import signal
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import Mock, call, patch

from src.runner.gromacs import GromacsFailure, _stop_process, resolve_executable, run_command as execute
from src.json_io import read_json


@dataclass(frozen=True)
class DemoConfig:
    executable: str
    output_directory: Path
    threads: int = 2
    timeout_seconds: float = 120


def run_command(config, name, arguments, report, **kwargs):
    execute(config, name, arguments, report, report_path=config.output_directory / "demo-result.json", **kwargs)


class GromacsExecutorTests(unittest.TestCase):
    def test_gmx_uses_path_before_ubuntu_install_and_respects_explicit_paths(self):
        with patch("src.runner.gromacs.shutil.which", return_value="/opt/bin/gmx") as which:
            self.assertEqual(resolve_executable("gmx"), "/opt/bin/gmx")
            which.assert_called_once_with("gmx")
        with patch("src.runner.gromacs.shutil.which", side_effect=[None, "/usr/local/gromacs/bin/gmx"]) as which:
            self.assertEqual(resolve_executable("gmx"), "/usr/local/gromacs/bin/gmx")
            self.assertEqual(which.call_args_list, [call("gmx"), call("/usr/local/gromacs/bin/gmx")])
        with patch("src.runner.gromacs.shutil.which", return_value=None) as which:
            with self.assertRaises(GromacsFailure):
                resolve_executable("/opt/missing/gmx")
            which.assert_called_once_with("/opt/missing/gmx")

    def test_subprocess_uses_literal_arguments_and_captures_output_in_a_path_with_spaces(self):
        with tempfile.TemporaryDirectory() as temporary, contextlib.redirect_stdout(io.StringIO()):
            path = Path(temporary) / "directory with spaces"
            path.mkdir()
            report = {"commands": []}
            literal = "spaces; $(not-a-command) & characters"
            run_command(DemoConfig(sys.executable, path), "literal", ["-c", "import sys; print(sys.argv[1]); print(sys.stdin.read())", literal], report, input_text="selected by name\n")
            log = (path / "literal.log").read_text(encoding="utf-8")
            self.assertIn(literal, log)
            self.assertIn("selected by name", log)
            self.assertEqual(report["commands"][0]["exit_code"], 0)

    def test_failing_subprocess_preserves_exit_code_and_output(self):
        with tempfile.TemporaryDirectory() as temporary, contextlib.redirect_stdout(io.StringIO()):
            path = Path(temporary)
            report = {"commands": []}
            with self.assertRaisesRegex(GromacsFailure, "exited with code 7") as caught:
                run_command(DemoConfig(sys.executable, path), "failed", ["-c", "print('diagnostic'); raise SystemExit(7)"], report)
            self.assertEqual(caught.exception.exit_code, 7)
            self.assertEqual(read_json(path / "demo-result.json")["commands"][0]["exit_code"], 7)
            self.assertIn("diagnostic", (path / "failed.log").read_text(encoding="utf-8"))

    def test_timeout_stops_and_reaps_a_real_subprocess(self):
        with tempfile.TemporaryDirectory() as temporary, contextlib.redirect_stdout(io.StringIO()):
            path = Path(temporary)
            report = {"commands": []}
            with self.assertRaisesRegex(GromacsFailure, "exceeded"):
                run_command(DemoConfig(sys.executable, path, timeout_seconds=1), "timeout", ["-c", "import time; time.sleep(30)"], report)
            command = read_json(path / "demo-result.json")["commands"][0]
            self.assertTrue(command["timed_out"])
            self.assertIsNotNone(command["exit_code"])
            self.assertNotEqual(command["exit_code"], 0)

    def test_interrupt_stops_the_active_process(self):
        with tempfile.TemporaryDirectory() as temporary, contextlib.redirect_stdout(io.StringIO()), patch("src.runner.gromacs.subprocess.Popen") as spawn, patch("src.runner.gromacs._stop_process") as stop:
            process = spawn.return_value
            process.communicate.side_effect = KeyboardInterrupt
            process.returncode = -2
            with self.assertRaises(KeyboardInterrupt):
                run_command(DemoConfig("gmx", Path(temporary)), "interrupted", ["mdrun"], {"commands": []})
            self.assertTrue(spawn.call_args.kwargs["start_new_session"])
            stop.assert_called_once_with(process)

    def test_kill_is_used_if_termination_times_out(self):
        process = Mock(pid=12345)
        process.wait.side_effect = [subprocess.TimeoutExpired("gmx", 3), 0]
        with patch("src.runner.gromacs.os.killpg") as signal_group:
            _stop_process(process)
        self.assertEqual(signal_group.call_args_list, [
            call(process.pid, signal.SIGTERM), call(process.pid, signal.SIGKILL),
        ])
        self.assertEqual(process.wait.call_args_list, [call(timeout=3), call()])

