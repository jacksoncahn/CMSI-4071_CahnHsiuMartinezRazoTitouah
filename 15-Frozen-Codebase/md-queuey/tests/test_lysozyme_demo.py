import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from src.demo_exclusive import lysozyme_inputs
from src.demo_exclusive.gromacs_lysozyme_demo import (
    DEMO_LIMITS, FIXTURE, LysozymeConfig, load_simulation, main, read_series, run_demo,
    validate_trajectory,
)
from src.json_io import read_json
from src.mdp import generate_mdp
from src.runner.gromacs import GromacsFailure
from src.unpacker import SimulationRow


class LysozymeDemoTests(unittest.TestCase):
    def test_bundled_row_and_profiles_use_saved_settings_and_record_smoke_overrides(self):
        raw = read_json(FIXTURE)
        self.assertEqual(len(raw), 63)
        for profile, expected in (("smoke", {"minim": 50000, "nvt": 1000, "npt": 1000, "md": 1000}),
                                  ("saved", {"minim": 50000, "nvt": 50000, "npt": 250000, "md": 5000000})):
            row, bundle = load_simulation(LysozymeConfig("gmx", Path("inputs"), Path("out"), profile=profile))
            self.assertEqual(row, SimulationRow.from_dict(raw))
            self.assertEqual(bundle.metadata["requested_steps"], expected)
            self.assertEqual(bundle.resolved_settings["logIntervalPs"], bundle.resolved_settings["energyIntervalPs"])
            if profile == "saved":
                self.assertEqual(bundle.to_dict(), generate_mdp(row.parameters, limits=DEMO_LIMITS).to_dict())
            else:
                self.assertEqual(bundle.metadata["option_sources"]["nvtDurationPs"], "mdp_options.nvtDurationPs")
            self.assertEqual(read_json(FIXTURE), raw)

    def config_with_row(self, root, **changes):
        row = dict(read_json(FIXTURE), **changes)
        source = root / "row.json"
        source.write_text(json.dumps(row))
        return LysozymeConfig("gmx", root / "inputs", root / "output", simulation_row=source)

    def fake_command(self, config, name, arguments, report, *, report_path, input_text=None):
        path = config.output_directory
        report["commands"].append({"name": name, "argv": list(arguments), "input": input_text, "exit_code": 0})
        log = path / (name + ".log")
        log.write_text("completed")
        if name == "version":
            log.write_text("GROMACS version: 2025.3\nMPI library: thread_mpi\n")
        elif arguments[0] == "grompp":
            (path / arguments[arguments.index("-o") + 1]).write_text("compiled input")
        elif arguments[0] == "mdrun":
            stage = arguments[arguments.index("-deffnm") + 1]
            for ext in ("gro", "edr", "cpt", "xtc", "log"):
                (path / (stage + "." + ext)).write_text("synthetic artifact")
            if stage == "em":
                (path / "em.log").write_text("Steepest Descents converged to Fmax < 1000")
        elif arguments[0] == "check":
            log.write_text("Last frame 2 time 2.000")
        elif arguments[0] in ("energy", "rms"):
            (path / arguments[arguments.index("-o") + 1]).write_text("0 1\n1 2\n2 3\n")
        elif arguments[0] == "trjconv":
            (path / arguments[arguments.index("-o") + 1]).write_text("centered trajectory")

    def run_fake(self, config, command=None):
        with patch("src.demo_exclusive.gromacs_lysozyme_demo.validate_input", return_value=b"ATOM protein\nHETATM HOH\n"), \
                patch("src.demo_exclusive.gromacs_lysozyme_demo.run_command", side_effect=command or self.fake_command):
            return run_demo(config)

    def test_pipeline_maps_the_row_into_commands_and_preserves_generation_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = self.config_with_row(Path(temporary), force_field="amber99sb-ildn", water_model="tip3p",
                                          box_type="dodecahedron", box_distance=1.5, ion_concentration=0.15,
                                          temperature_k=310, time_step_fs=1)
            report = self.run_fake(config)
            self.assertEqual(report["status"], "complete", report["error"])
            commands = {entry["name"]: entry for entry in report["commands"]}
            self.assertEqual(len(commands), 25)
            self.assertIn("amber99sb-ildn", commands["protein"]["argv"])
            self.assertIn("tip3p", commands["protein"]["argv"])
            self.assertIn("dodecahedron", commands["box"]["argv"])
            self.assertIn("1.5", commands["box"]["argv"])
            self.assertEqual(commands["ions"]["argv"][-2:], ["-conc", "0.15"])
            self.assertEqual(commands["ions"]["input"], "SOL\n")
            self.assertEqual([entry["name"] for entry in report["commands"] if entry["argv"][0] == "mdrun"], ["minimize", "nvt", "npt", "md"])
            self.assertNotIn("-t", commands["prepare-nvt"]["argv"])
            for stage, previous in (("nvt", "em"), ("npt", "nvt"), ("md", "npt")):
                args = commands["prepare-" + stage]["argv"]
                self.assertEqual(args[args.index("-c") + 1], previous + ".gro")
                if stage != "nvt":
                    self.assertEqual(args[args.index("-t") + 1], previous + ".cpt")
                if stage != "md":
                    self.assertEqual(args[args.index("-r") + 1], previous + ".gro")
            self.assertNotIn("-r", commands["prepare-md"]["argv"])
            self.assertTrue(all("-maxwarn" not in entry["argv"] for entry in report["commands"]))
            self.assertEqual(commands["verify-temperature"]["argv"][2], "nvt.edr")
            self.assertEqual(commands["verify-density"]["argv"][2], "npt.edr")
            self.assertEqual(commands["rmsd"]["input"], "Backbone\nBackbone\n")
            self.assertIn("em.tpr", commands["rmsd_crystal"]["argv"])
            self.assertEqual(read_json(config.output_directory / "simulation-row.json"), SimulationRow.from_dict(read_json(config.simulation_row)).to_dict())
            bundle = read_json(config.output_directory / "mdp-bundle.json")
            self.assertEqual(bundle["resolved_settings"]["temperatureK"], 310)
            for name, text in bundle["files"].items():
                self.assertEqual((config.output_directory / name).read_bytes(), text.encode())
            self.assertNotIn("HOH", (config.output_directory / "1AKI_clean.pdb").read_text())
            self.assertEqual(report["trajectories"]["md"]["frames"], 3)
            self.assertEqual(report["verification"]["density"]["status"], "extracted")

    def test_stage_selection_and_restraints_match_generated_mdps(self):
        for selection, expected in (("none", ["md"]), ("nvt", ["nvt", "md"]), ("npt", ["npt", "md"])):
            with self.subTest(selection=selection), tempfile.TemporaryDirectory() as temporary:
                config = self.config_with_row(Path(temporary), equilibration_options=selection, restrain_protein=False)
                report = self.run_fake(config)
                self.assertEqual(report["status"], "complete", report["error"])
                dynamics = [entry for entry in report["commands"] if entry["name"] in expected]
                self.assertEqual([entry["name"] for entry in dynamics], expected)
                preprocess = [entry for entry in report["commands"] if entry["name"] in ["prepare-" + stage for stage in expected]]
                self.assertNotIn("-t", preprocess[0]["argv"])
                self.assertTrue(all("-r" not in entry["argv"] for entry in preprocess))
                self.assertEqual(set(report["trajectories"]), set(expected))
                if "npt" not in expected:
                    self.assertEqual(report["verification"]["density"], {"status": "skipped", "reason": "stage omitted"})

    def test_unselected_verification_is_skipped(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = self.config_with_row(Path(temporary), verification_density=False)
            report = self.run_fake(config)
            self.assertEqual(report["verification"]["density"], {"status": "skipped", "reason": "not selected"})
            self.assertNotIn("verify-density", [entry["name"] for entry in report["commands"]])

    def test_bad_records_fail_before_creating_outputs(self):
        cases = ({"protein_id": "3HTB"}, {"is_complete": False}, {"use_gpu": True}, {"clean_protein": False},
                 {"gromacs_version": "gmx_mpi"}, {"neutralize_system": False}, {"ion_concentration": -1},
                 {"water_model": "tip4p"}, {"enable_max_ions_warning": True}, {"temperature_k": 0},
                 {"owner_user_id": None}, {"production_length_ns": 100})
        for changes in cases:
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as temporary:
                config = self.config_with_row(Path(temporary), **changes)
                # Saved mode must also enforce the fixed total-step budget.
                config = LysozymeConfig(config.executable, config.input_directory, config.output_directory, config.simulation_row, "saved")
                with self.assertRaises(ValueError):
                    self.run_fake(config)
                self.assertFalse(config.output_directory.exists())

    def test_existing_directory_and_bad_input_are_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = self.config_with_row(root)
            config.output_directory.mkdir()
            keep = config.output_directory / "keep.txt"
            keep.write_text("keep")
            with self.assertRaises(FileExistsError):
                self.run_fake(config)
            self.assertEqual(keep.read_text(), "keep")
            with patch("src.demo_exclusive.gromacs_lysozyme_demo.run_command") as execute:
                with self.assertRaisesRegex(ValueError, "1AKI"):
                    run_demo(config)
                execute.assert_not_called()

    def test_failure_and_interruption_stop_pipeline_and_preserve_report(self):
        for error, status, code in ((GromacsFailure("command failed"), "failed", 1), (KeyboardInterrupt(), "interrupted", 130)):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temporary:
                config = self.config_with_row(Path(temporary))
                def failure(*args, **kwargs):
                    raise error
                report = self.run_fake(config, failure)
                self.assertEqual((report["status"], report["exit_code"]), (status, code))
                self.assertEqual(read_json(config.output_directory / "demo-result.json")["status"], status)
                self.assertTrue((config.output_directory / "simulation-row.json").is_file())

    def test_bad_version_minimization_constraints_and_missing_artifacts_fail(self):
        for bad in ("version", "minimize", "nvt", "md"):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as temporary:
                config = self.config_with_row(Path(temporary))
                def command(cfg, name, arguments, report, **kwargs):
                    self.fake_command(cfg, name, arguments, report, **kwargs)
                    if name == bad:
                        if bad == "md":
                            (cfg.output_directory / "md.xtc").unlink()
                        else:
                            filename = {"version": "version.log", "minimize": "em.log", "nvt": "nvt.log"}[bad]
                            content = {"version": "GROMACS version: 2025.30\nMPI library: MPI\n", "minimize": "did not converge", "nvt": "LINCS WARNING"}[bad]
                            (cfg.output_directory / filename).write_text(content)
                report = self.run_fake(config, command)
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["commands"][-1]["name"], bad)

    def test_measurements_and_trajectories_must_be_finite_and_complete(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "output"
            for content in ("0 1\n2 nan", "0 1\n1 2", "0 1\n0 2\n2 3", "0 1 2\n2 1 2", "invalid"):
                path.write_text(content)
                with self.subTest(content=content), self.assertRaises(GromacsFailure):
                    read_series(path, 2, 2)
            for content in ("Last frame 1 time 2", "Last frame 2 time 1", "missing"):
                path.write_text(content)
                with self.subTest(content=content), self.assertRaises(GromacsFailure):
                    validate_trajectory(path, 1000, .002, 500)

    def test_resource_limits_and_cli_help(self):
        for changes in ({"profile": "other"}, {"threads": True}, {"threads": 0}, {"threads": 9},
                        {"timeout_seconds": float("nan")}, {"timeout_seconds": True}, {"timeout_seconds": 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                LysozymeConfig("gmx", Path("input"), Path("output"), **changes)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as result:
            main(["--help"])
        self.assertEqual(result.exception.code, 0)


class LysozymeInputTests(unittest.TestCase):
    def test_fetch_pins_bytes_and_refuses_changed_inputs_or_existing_directories(self):
        data = b"test 1AKI structure"
        response = io.BytesIO(data)
        with tempfile.TemporaryDirectory() as temporary, patch.object(lysozyme_inputs, "PDB_SHA256", hashlib.sha256(data).hexdigest()), \
                patch.object(lysozyme_inputs, "urlopen", return_value=response) as download, \
                patch("socket.socket.listen", side_effect=AssertionError("unexpected update listener")) as listen:
            directory = Path(temporary) / "inputs"
            self.assertEqual(lysozyme_inputs.fetch_inputs(directory)["status"], "complete")
            download.assert_called_once()
            request = download.call_args.args[0]
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.full_url, "https://files.rcsb.org/download/1AKI.pdb")
            self.assertTrue(response.closed)
            listen.assert_not_called()
            self.assertEqual(lysozyme_inputs.validate_input(directory / "1AKI.pdb"), data)
            with self.assertRaises(FileExistsError):
                lysozyme_inputs.fetch_inputs(directory)
            (directory / "1AKI.pdb").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                lysozyme_inputs.validate_input(directory / "1AKI.pdb")

    def test_http_failure_closes_response_before_returning(self):
        response = io.BytesIO(b"unavailable")
        error = HTTPError(lysozyme_inputs.PDB_URL, 503, "Unavailable", {}, response)
        with tempfile.TemporaryDirectory() as temporary, patch.object(lysozyme_inputs, "urlopen", side_effect=error):
            directory = Path(temporary) / "inputs"
            with self.assertRaises(HTTPError):
                lysozyme_inputs.fetch_inputs(directory)
            self.assertTrue(response.closed)
            self.assertEqual(read_json(directory / "inputs-manifest.json")["status"], "failed")

    def test_bad_downloads_and_interruptions_leave_failure_receipts(self):
        for data, error, status in ((b"wrong", ValueError, "failed"), (KeyboardInterrupt(), KeyboardInterrupt, "interrupted")):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary) / "inputs"
                kwargs = {"side_effect": data} if isinstance(data, BaseException) else {"return_value": io.BytesIO(data)}
                with patch.object(lysozyme_inputs, "urlopen", **kwargs), self.assertRaises(error):
                    lysozyme_inputs.fetch_inputs(directory)
                self.assertFalse((directory / "1AKI.pdb").exists())
                self.assertEqual(read_json(directory / "inputs-manifest.json")["status"], status)
