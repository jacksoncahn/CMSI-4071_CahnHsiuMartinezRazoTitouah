import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.mdp.__main__ import main
from tests.test_mdp import SETTINGS


class MdpCliTests(unittest.TestCase):
    def inputs(self, root, settings=None, options=None):
        source = root / "settings.json"
        source.write_text(json.dumps(SETTINGS if settings is None else settings), encoding="utf-8")
        argv = ["--settings", str(source), "--output-dir", str(root / "generated")]
        if options is not None:
            extra = root / "options.json"
            extra.write_text(json.dumps(options), encoding="utf-8")
            argv += ["--mdp-options", str(extra)]
        return argv

    def test_module_cli_writes_only_active_mdp_files_and_reports_defaults(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            argv = self.inputs(root, {**SETTINGS, "equilibrationOptions": "npt"}, {"temperatureK": 305})
            result = subprocess.run([sys.executable, "-m", "src.mdp", *argv], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "generated")
            self.assertEqual(set(report["files"]), {"ions.mdp", "minim.mdp", "npt.mdp", "md.mdp"})
            self.assertEqual(report["resolved_settings"]["temperatureK"], 305)
            self.assertNotIn("temperatureK", report["defaulted_fields"])
            self.assertEqual({p.name for p in (root / "generated").iterdir()}, set(report["files"]))
            for path in (root / "generated").iterdir():
                self.assertNotIn(b"\r", path.read_bytes())

    def test_bad_requests_write_nothing(self):
        for options in ({"temperatureK": None}, {"raw": "mdp text"}, {"frameIntervalPs": 0.5}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                argv = self.inputs(root, options=options)
                with contextlib.redirect_stderr(io.StringIO()) as error, contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(argv), 2)
                self.assertFalse((root / "generated").exists())
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(json.loads(error.getvalue())["status"], "failed")

    def test_existing_destinations_are_untouched(self):
        for populated in (False, True):
            with self.subTest(populated=populated), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                argv = self.inputs(root)
                output = root / "generated"
                output.mkdir()
                if populated:
                    (output / "md.mdp").write_text("keep me")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(argv), 2)
                self.assertEqual(len(list(output.iterdir())), int(populated))
                if populated:
                    self.assertEqual((output / "md.mdp").read_text(), "keep me")

    def test_write_failure_rolls_back_only_new_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            argv = self.inputs(root)
            original_open = Path.open

            def fail(path, *args, **kwargs):
                if path.name == "nvt.mdp":
                    raise OSError("simulated disk error")
                return original_open(path, *args, **kwargs)

            with patch.object(Path, "open", fail), contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(argv), 2)
            self.assertIn("simulated disk error", error.getvalue())
            self.assertFalse((root / "generated").exists())
            self.assertTrue((root / "settings.json").is_file())

    def test_strict_json_rejects_duplicate_keys_and_nonfinite_numbers(self):
        for content in ('{"temperatureK": 300, "temperatureK": 400}', '{"temperatureK": NaN}', 'null'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                argv = self.inputs(root, options={})
                (root / "options.json").write_text(content)
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(argv), 2)
                self.assertFalse((root / "generated").exists())

    def test_simulation_row_cli_uses_saved_mdp_values_and_allows_merged_overrides(self):
        source = Path(__file__).parent / "fixtures" / "simulation_mdp.json"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            # This override is valid with the saved 1 fs timestep. Validating it
            # against the old standalone 2 fs defaults would incorrectly fail.
            options = root / "options.json"
            options.write_text(json.dumps({"constraints": "none"}))
            result = subprocess.run([sys.executable, "-m", "src.mdp", "--simulation-row", str(source),
                                     "--mdp-options", str(options), "--output-dir", str(root / "generated")],
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["resolved_settings"]["temperatureK"], 310)
            self.assertEqual(report["resolved_settings"]["nvtDurationPs"], 20)
            self.assertEqual(report["resolved_settings"]["constraints"], "none")
            self.assertEqual(report["resolved_settings"]["logIntervalPs"], 2)
            self.assertEqual(report["option_sources"]["temperatureK"], "settings.temperatureK")
            self.assertTrue((root / "generated" / "md.mdp").is_file())

    def test_simulation_row_cli_rejects_arrays_and_bad_saved_values_before_writing(self):
        from src.json_io import read_json
        row = read_json(Path(__file__).parent / "fixtures" / "simulation_mdp.json")
        missing_owner = dict(row)
        del missing_owner["owner_user_id"]
        for data in ([row], dict(row, temperature_k=0), dict(row, verification_density="true"),
                     missing_owner, dict(row, simulation_id=row["id"]), dict(row, version_number=1)):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / "simulation.json"
                source.write_text(json.dumps(data))
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(["--simulation-row", str(source), "--output-dir", str(root / "generated")]), 2)
                self.assertFalse((root / "generated").exists())
