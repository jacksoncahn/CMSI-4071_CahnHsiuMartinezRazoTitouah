"""Opt-in, offline preprocessing checks; never launch mdrun.

MD_QUEUEY_TEST_GROMACS=1 enables these tests. Reuse the tutorial's downloaded
1AKI.pdb (MD_QUEUEY_MDP_PDB can select its location). Test logs, topologies,
generated MDPs and TPRs remain in a fresh .runs/mdp-preprocessing-* directory.
"""

import hashlib
import os
import unittest
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from src.mdp import generate_mdp
from src.json_io import read_json
from src.runner.gromacs import resolve_executable, run_command
from src.unpacker import SimulationRow
from src.demo_exclusive.lysozyme_inputs import PDB_SHA256


@dataclass(frozen=True)
class CheckConfig:
    executable: str
    output_directory: Path
    threads: int = 1
    timeout_seconds: float = 120


@unittest.skipUnless(os.environ.get("MD_QUEUEY_TEST_GROMACS") == "1", "opt-in GROMACS preprocessing checks")
class MdpGromacsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = resolve_executable(os.environ.get("MD_QUEUEY_MDP_GMX", "gmx"))
        source = Path(os.environ.get("MD_QUEUEY_MDP_PDB", ".runs/lysozyme-inputs/1AKI.pdb"))
        expected = PDB_SHA256
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise RuntimeError("The pinned tutorial 1AKI.pdb is missing or changed; see docs/mdp-generation.md")
        cls.protein = "\n".join(line for line in source.read_text().splitlines() if line.startswith(("ATOM  ", "TER   "))) + "\nEND\n"
        cls.executable = executable
        cls.root = Path(".runs") / ("mdp-preprocessing-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        cls.root.mkdir(parents=True, exist_ok=False)
        cls.config = CheckConfig(executable, cls.root)
        cls.report = {"commands": []}
        run_command(cls.config, "version", ["--version"], cls.report, report_path=cls.root / "commands.json")
        if "GROMACS version:    2025.3" not in (cls.root / "version.log").read_text():
            # Match spacing across distributions without accepting another release.
            import re
            if not re.search(r"^GROMACS version:\s*2025\.3\s*$", (cls.root / "version.log").read_text(), re.MULTILINE):
                raise RuntimeError("These compatibility checks target GROMACS 2025.3")

    def test_preprocess_all_paths_and_advanced_options_for_each_family(self):
        for force_field in ("amber99sb-ildn", "charmm27", "oplsaa"):
            with self.subTest(force_field=force_field):
                directory = self.root / force_field
                directory.mkdir()
                config = CheckConfig(self.executable, directory)
                report = {"commands": []}

                def command(name, arguments, input_text=None):
                    run_command(config, name, arguments, report, report_path=directory / "commands.json", input_text=input_text)

                (directory / "protein.pdb").write_text(self.protein)
                settings = {"forceField": force_field, "waterModel": "tip3p", "equilibrationOptions": "both"}
                (directory / "ions.mdp").write_text(generate_mdp(settings).files["ions.mdp"])
                command("protein", ["pdb2gmx", "-f", "protein.pdb", "-o", "protein.gro", "-p", "topol.top",
                                    "-i", "posre.itp", "-ff", force_field, "-water", "tip3p", "-ignh"])
                command("box", ["editconf", "-f", "protein.gro", "-o", "box.gro", "-bt", "dodecahedron", "-d", "1.2"])
                command("solvate", ["solvate", "-cp", "box.gro", "-cs", "spc216.gro", "-p", "topol.top", "-o", "solv.gro"])
                command("ions-input", ["grompp", "-f", "ions.mdp", "-c", "solv.gro", "-p", "topol.top", "-o", "ions.tpr"])
                command("ions", ["genion", "-s", "ions.tpr", "-o", "solv_ions.gro", "-p", "topol.top",
                                  "-pname", "NA", "-nname", "CL", "-neutral", "-seed", "1729"], "SOL\n")
                cases = [(choice, choice, {}) for choice in ("both", "nvt", "npt", "none")]
                cases += [("advanced", "both", {"minimizationAlgorithm": "cg", "thermostat": "Nose-Hoover",
                                                "barostat": "Parrinello-Rahman", "restrainProtein": False,
                                                "constraints": "all-bonds", "timeStepFs": 1})]
                cases += [("saved", "both", None)]
                for name, choice, overrides in cases:
                    if name == "saved":
                        row = read_json(Path(__file__).parent / "fixtures" / "simulation_mdp.json")
                        row["force_field"] = force_field
                        bundle = generate_mdp(SimulationRow.from_dict(row).parameters)
                    else:
                        bundle = generate_mdp({**settings, "equilibrationOptions": choice}, overrides)
                    case = directory / name
                    case.mkdir()
                    for filename, text in bundle.files.items():
                        (case / filename).write_text(text)
                        stem = Path(filename).stem
                        prefix = name + "/" + stem
                        # Supplied reference coordinates satisfy POSRES. These
                        # compile checks do not claim checkpoint or MD execution.
                        command(name + "-" + stem, ["grompp", "-f", name + "/" + filename,
                                "-c", "solv_ions.gro", "-r", "solv_ions.gro", "-p", "topol.top",
                                "-o", prefix + ".tpr", "-po", prefix + "-processed.mdp"])
                        self.assertGreater((case / (stem + ".tpr")).stat().st_size, 0)
                self.assertTrue(all(entry["exit_code"] == 0 for entry in report["commands"]))
