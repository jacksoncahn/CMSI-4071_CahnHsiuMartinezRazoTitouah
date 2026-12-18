"""Offline checks for structure acquisition and per-submission execution choices."""

import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.demo_exclusive.gromacs_lysozyme_demo import FIXTURE
from src.json_io import read_json
from src.mdp import GenerationLimits
from src.runner import structures
from src.runner.gromacs import GromacsFailure
from src.runner.gromacs_runner import GromacsSimulationRunner, RunnerConfig
from src.scheduler.models import ClaimedJob, SubmittedJob
from src.unpacker import SimulationRow, unpack_claim
from tests.test_migration_007 import claim_payload


PDB = (b"ATOM      1  N   MET A   1      27.340  24.430   2.614  1.00  9.67           N\n"
       b"HETATM    2  O   HOH A 101      22.901  27.998   2.739  1.00 19.23           O\nEND\n")


class StructureTests(unittest.TestCase):
    def test_fixed_origin_and_cleanup_on_success_error_and_interrupt(self):
        for status, length, failure in [(200, len(PDB), None), (404, 0, GromacsFailure),
                                        (200, len(PDB) + 1, GromacsFailure),
                                        (200, structures.MAX_PDB_BYTES + 1, GromacsFailure),
                                        (200, len(PDB), KeyboardInterrupt)]:
            with self.subTest(status=status, length=length, failure=failure), \
                    patch.object(structures, "HTTPSConnection") as connect, \
                    patch("socket.socket.listen", side_effect=AssertionError):
                connection = connect.return_value
                response = io.BytesIO(PDB)
                response.status = status
                response.length = length
                connection.getresponse.return_value = response
                if failure is KeyboardInterrupt:
                    response.read = unittest.mock.Mock(side_effect=KeyboardInterrupt)
                if failure:
                    with self.assertRaises(failure):
                        structures.download_pdb("1ubq")
                else:
                    self.assertEqual(structures.download_pdb("1ubq"), PDB)
                connect.assert_called_once_with("files.rcsb.org", timeout=60)
                self.assertEqual(connection.request.call_args.args, ("GET", "/download/1UBQ.pdb"))
                self.assertTrue(response.closed)
                connection.close.assert_called_once()

    def test_network_errors_and_invalid_ids(self):
        with patch.object(structures, "HTTPSConnection") as connect:
            with self.assertRaises(GromacsFailure):
                structures.download_pdb("../1UBQ")
            connect.assert_not_called()
            connect.return_value.request.side_effect = TimeoutError()
            with self.assertRaisesRegex(GromacsFailure, "download failed"):
                structures.download_pdb("1UBQ")
            connect.return_value.close.assert_called_once()

    def test_rejects_missing_nonfinite_and_mismatched_coordinates(self):
        for data in (b"<html/>", b"ATOM  bad\n", PDB.replace(b"27.340", b"   nan"),
                     b"HEADER".ljust(62) + b"1AKI\n" + PDB):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as temporary, \
                    patch.object(structures, "download_pdb", return_value=data):
                with self.assertRaises(GromacsFailure):
                    structures.prepare_input(Path(temporary), {"proteinId": "1UBQ", "cleanProtein": True}, {})


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(read_json(FIXTURE), protein_id="1UBQ", nvt_length_ps=2, npt_length_ps=2,
                        production_length_ns=0.002, frame_interval_ps=1, energy_interval_ps=1)
        self.gpu_build = True
        self.gpu_device = True
        self.fail_at = None
        self.missing = set()

    def fake_command(self, config, name, arguments, report, *, report_path, input_text=None):
        directory = config.output_directory
        report["commands"].append({"name": name, "argv": [config.executable, *arguments], "input": input_text})
        if name == self.fail_at:
            raise GromacsFailure("test failure during " + name)
        if name in self.missing:
            return
        log = directory / (name + ".log")
        if "--version" in arguments:
            library = "MPI" if name == "version-mpi" else "thread_mpi"
            gpu = "CUDA" if self.gpu_build else "disabled"
            log.write_text(f"GROMACS version: 2025.3\nMPI library: {library}\nGPU support: {gpu}\n")
        elif "mdrun" in arguments:
            stage = arguments[arguments.index("-deffnm") + 1]
            for ext in ("gro", "edr", "cpt", "xtc"):
                (directory / f"{stage}.{ext}").write_bytes(b"stage")
            text = "converged to Fmax" if stage == "em" else "Finished mdrun"
            if self.gpu_device and "auto" in arguments:
                text += "\n1 GPU selected for this run.\n"
            (directory / f"{stage}.log").write_text(text)
        elif arguments[0] == "check":
            log.write_text("Last frame 2 time 2.000")
        elif arguments[0] == "energy":
            (directory / arguments[arguments.index("-o") + 1]).write_text("0 1\n1 2\n2 3\n")
        elif "-o" in arguments:
            (directory / arguments[arguments.index("-o") + 1]).write_bytes(b"output")

    def execute(self, **changes):
        job = SubmittedJob(row=SimulationRow.from_dict(dict(self.row, **changes)), limits=GenerationLimits())
        return self.execute_job(job)

    def execute_job(self, job):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        with patch.object(structures, "download_pdb", return_value=PDB), \
                patch("src.runner.gromacs.shutil.which", side_effect=lambda name: None if Path(name).name in self.missing else name), \
                patch("src.runner.gromacs_runner.run_command", side_effect=self.fake_command):
            result = GromacsSimulationRunner(RunnerConfig(mpi_ranks=3)).run(job, self.directory)
        self.report = read_json(self.directory / "commands.json")
        self.commands = {cmd["name"]: cmd["argv"] for cmd in self.report["commands"]}
        return result

    def test_database_claim_uses_thread_mpi_even_without_run_control(self):
        payload = claim_payload()
        payload["settings"] = {key: self.row[key] for key in payload["settings"]}
        payload["settings"]["gromacs_version"] = "gmx_mpi"
        job = ClaimedJob(claim=unpack_claim(payload), limits=GenerationLimits())

        result = self.execute_job(job)

        self.assertEqual(result.exit_code, 0, result.error)
        self.assertEqual(result.hardware["selected"]["gromacs_version"], "gmx")
        self.assertNotIn("version-mpi", self.commands)
        self.assertTrue(all(Path(argv[0]).name == "gmx" for argv in self.commands.values()))
        self.assertIn("-ntmpi", self.commands["md"])

    def test_hardware_and_single_host_launcher(self):
        for mpi in (False, True):
            for gpu in (False, True):
                with self.subTest(mpi=mpi, gpu=gpu):
                    result = self.execute(use_gpu=gpu, gromacs_version="gmx_mpi" if mpi else "gmx")
                    self.assertEqual(result.exit_code, 0, result.error)
                    self.assertEqual(result.hardware["stages"]["md"], "gpu" if gpu else "cpu")
                    md = self.commands["md"]
                    self.assertEqual(md[md.index("-nb") + 1], "auto" if gpu else "cpu")
                    self.assertEqual("-ntmpi" in md, not mpi)
                    if mpi:
                        self.assertEqual(md[1:5], ["-host", "localhost", "-np", "3"])
                        self.assertEqual(Path(md[5]).name, "gmx_mpi")
                        self.assertNotIn("-np", self.commands["protein"])

    def test_cpu_fallback_for_absent_mpi_build_gpu_build_or_device(self):
        self.missing = {"mpirun"}
        result = self.execute(gromacs_version="gmx_mpi", use_gpu=True)
        self.assertEqual(result.hardware["selected"]["gromacs_version"], "gmx")
        self.assertIn("mpirun", result.hardware["fallback_reasons"][0])
        self.missing.clear()
        for build in (False, True):
            self.gpu_build = build
            self.gpu_device = False
            result = self.execute(use_gpu=True)
            self.assertEqual(result.hardware["stages"]["md"], "cpu")
            self.assertTrue(result.hardware["fallback_reasons"])

    def test_failure_after_launch_does_not_replay_on_cpu(self):
        self.fail_at = "nvt"
        result = self.execute(use_gpu=True)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(self.report["status"], "failed")
        self.assertEqual(self.report["commands"][-1]["name"], "nvt")
        self.assertNotIn("md", self.commands)
        self.assertIn("commands.json", result.artifacts)

    def test_missing_measurement_fails_the_job_and_marks_the_command_report(self):
        self.missing.add("verify-temperature")
        result = self.execute()
        self.assertTrue(result.incomplete)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(self.report["status"], "failed")
        self.assertIn("temperature.xvg", result.error)
        self.assertNotIn("verify-pressure", self.commands)

    def test_mpi_probe_failure_falls_back_before_preparation(self):
        self.fail_at = "version-mpi"
        result = self.execute(gromacs_version="gmx_mpi")
        self.assertEqual(result.exit_code, 0, result.error)
        self.assertEqual(result.hardware["selected"]["gromacs_version"], "gmx")
        self.assertIn("version-mpi", result.hardware["fallback_reasons"][0])
        self.assertNotIn("-np", self.commands["md"])

    def test_generic_structures_stage_flags_and_solvent_choices(self):
        for water, solvent in (("spce", "spc216.gro"), ("tip4pew", "tip4p.gro"), ("tip5pe", "tip5p.gro")):
            with self.subTest(water=water):
                result = self.execute(water_model=water, enable_max_ions_warning=True, max_ion_warnings=1,
                                      enable_max_minimization_warning=True, max_minimization_warnings=2,
                                      enable_max_equilibration_warning=True, max_equilibration_warnings=3,
                                      enable_run_simulation_warning=True, max_run_simulation_warnings=4,
                                      neutralize_system=False, ion_concentration=0.1)
                self.assertEqual(result.exit_code, 0, result.error)
                self.assertEqual(self.report["input"]["sha256"], hashlib.sha256(PDB).hexdigest())
                self.assertEqual((self.directory / "input.pdb").read_bytes(), PDB)
                self.assertNotIn(b"HOH", (self.directory / "clean.pdb").read_bytes())
                self.assertIn(solvent, self.commands["solvate"])
                self.assertNotIn("-neutral", self.commands["ions"])
                self.assertIn("-conc", self.commands["ions"])
                for stage, count in (("ions", 1), ("em", 2), ("nvt", 3), ("npt", 3), ("md", 4)):
                    self.assertEqual(self.commands["prepare-" + stage][-2:], ["-maxwarn", str(count)])
                self.assertEqual(self.report["verification"]["density"]["status"], "extracted")

    def test_excludes_unselected_stages_and_keeps_raw_nullable_settings(self):
        result = self.execute(clean_protein=False, neutralize_system=False, ion_concentration=None,
                              force_field="ambergs", equilibration_options="none", verification_density=None)
        self.assertEqual(result.exit_code, 0, result.error)
        self.assertIn("input.pdb", self.commands["protein"])
        self.assertIn("amberGS", self.commands["protein"])
        self.assertNotIn("ions", self.commands)
        self.assertIn("solv.gro", self.commands["prepare-em"])
        self.assertNotIn("-t", self.commands["prepare-md"])
        self.assertEqual(set(self.report["trajectories"]), {"md"})
        self.assertIsNone(read_json(self.directory / "simulation-row.json")["verification_density"])
        self.assertEqual(self.report["verification"]["temperature"]["reason"], "stage omitted")
