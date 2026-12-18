"""Run the lysozyme-in-water workflow from a simulations row and generated MDPs."""

from __future__ import annotations

import argparse
import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence

from .lysozyme_inputs import PDB_SHA256, fetch_inputs, validate_input
from ..json_io import read_json, write_json
from ..mdp import GenerationLimits, MdpBundle, generate_mdp
from ..mdp.profiles import TARGET_GROMACS
from ..runner.gromacs import GromacsFailure, resolve_executable, run_command
from ..runner.pipeline import (
    minimize, prepare_system, read_series, require_files, run_dynamics, validate_trajectory, write_mdp_files,
)
from ..unpacker import SimulationRow
from ..unpacker.validation import utc_now


FIXTURE = Path(__file__).parent / "fixtures" / "lysozyme.json"
TUTORIAL = "http://www.mdtutorials.com/gmx/lysozyme/index.html"
# Trusted local demo policy accommodates 50k EM + 50k NVT + 250k NPT + 5M MD.
# It does not change the generator's default daemon policy or accept job limits.
DEMO_LIMITS = GenerationLimits(max_total_steps=5_350_000)
SMOKE_OPTIONS = {"nvtDurationPs": 2, "nptDurationPs": 2, "productionDurationNs": 0.002,
                 "frameIntervalPs": 1, "energyIntervalPs": 1}


@dataclass(frozen=True)
class LysozymeConfig:
    executable: str
    input_directory: Path
    output_directory: Path
    simulation_row: Path = FIXTURE
    profile: str = "smoke"
    threads: int = 2
    timeout_seconds: float = 900

    def __post_init__(self) -> None:
        if self.profile not in ("smoke", "saved"):
            raise ValueError("profile must be smoke or saved")
        if type(self.threads) is not int or not 1 <= self.threads <= 8:
            raise ValueError("threads must be an integer between 1 and 8")
        if (type(self.timeout_seconds) not in (int, float) or not math.isfinite(self.timeout_seconds)
                or not 1 <= self.timeout_seconds <= 172800):
            raise ValueError("timeout must be between 1 and 172800 seconds per command")


def load_simulation(config: LysozymeConfig) -> tuple[SimulationRow, MdpBundle]:
    row = SimulationRow.from_dict(read_json(config.simulation_row))
    record = row.to_simulation_record()
    settings = record.parameters
    if not record.is_complete:
        raise ValueError("The lysozyme demo requires a complete simulation configuration")
    if settings["proteinId"].upper() != "1AKI" or not settings["cleanProtein"]:
        raise ValueError("This demo requires protein_id 1AKI and clean_protein true")
    if settings["useGpu"] or settings["gromacsVersion"] != "gmx":
        raise ValueError("This demo requires use_gpu false and gromacs_version gmx (CPU thread-MPI)")
    if settings["waterModel"] not in ("spc", "spce", "tip3p", "TIPS3P"):
        raise ValueError("This demo supports three-site water models only")
    if not settings["neutralizeSystem"]:
        raise ValueError("The charged lysozyme system requires neutralize_system true")
    concentration = settings["ionConcentration"]
    if concentration is not None and concentration < 0:
        raise ValueError("ion_concentration cannot be negative")
    if any(settings[name] for name in ("enableMaxIonsWarning", "enableMaxMinimizationWarning",
                                       "enableMaxEquilibrationWarning", "enableRunSimulationWarning")):
        raise ValueError("This demo requires warning overrides to be disabled")
    bundle = generate_mdp(settings, SMOKE_OPTIONS if config.profile == "smoke" else None, limits=DEMO_LIMITS)
    resolved = bundle.resolved_settings
    dt = Decimal(str(resolved["timeStepFs"])) / 1000
    for name in ("frameIntervalPs", "energyIntervalPs"):
        interval = int(Decimal(str(resolved[name])) / dt)
        if any(steps % interval for stage, steps in bundle.metadata["requested_steps"].items() if stage != "minim"):
            raise ValueError("Demo dynamics durations must be multiples of frame and energy intervals")
    return row, bundle


def run_demo(config: LysozymeConfig) -> dict[str, Any]:
    row, bundle = load_simulation(config)
    pdb = validate_input(config.input_directory / "1AKI.pdb")
    settings = row.parameters
    resolved = bundle.resolved_settings
    requested = bundle.metadata["requested_steps"]
    steps = {stage: requested[stage] for stage in ("nvt", "npt", "md") if stage in requested}
    dt = float(Decimal(str(resolved["timeStepFs"])) / 1000)
    directory = config.output_directory
    directory.mkdir(parents=True, exist_ok=False)
    report_path = directory / "demo-result.json"
    report: dict[str, Any] = {
        "format": "md-queuey.gromacs-lysozyme-demo.v1", "mode": "gromacs", "status": "running",
        "profile": config.profile, "tutorial": TUTORIAL, "system": "Hen egg-white lysozyme (1AKI) in water",
        "simulation_id": row.id, "current_version": row.current_version, "input_sha256": PDB_SHA256,
        "output_directory": str(directory.resolve()), "started_at": utc_now().isoformat(),
        "threads": config.threads, "mdp": bundle.metadata, "commands": [], "trajectories": {},
        "verification": {}, "analysis": {}, "error": None,
        "note": "The default smoke run checks the pipeline; it does not establish equilibration or scientific validity.",
    }
    write_json(report_path, report)

    def command(name: str, arguments: Sequence[str], input_text: str | None = None) -> None:
        run_command(config, name, arguments, report, report_path=report_path, input_text=input_text)

    try:
        write_json(directory / "simulation-row.json", row.to_dict())
        write_json(directory / "mdp-bundle.json", bundle.to_dict())
        (directory / "1AKI.pdb").write_bytes(pdb)
        # The verified 1AKI structure contains protein and crystal waters only.
        cleaned = [line for line in pdb.decode("ascii").splitlines() if "HOH" not in line]
        with (directory / "1AKI_clean.pdb").open("x", encoding="utf-8", newline="\n") as stream:
            stream.write("\n".join(cleaned) + "\n")
        write_mdp_files(directory, bundle)
        command("version", ["--version"])
        version = (directory / "version.log").read_text(encoding="utf-8", errors="replace")
        if (re.search(r"^GROMACS version:\s*" + re.escape(TARGET_GROMACS) + r"\s*$", version, re.MULTILINE) is None
                or re.search(r"^MPI library:\s*thread_mpi\s*$", version, re.MULTILINE) is None):
            raise GromacsFailure(f"This demo requires GROMACS {TARGET_GROMACS} with thread-MPI")
        report["gromacs_version"] = TARGET_GROMACS
        cpu = ["-ntmpi", "1", "-ntomp", str(config.threads), "-nb", "cpu", "-pme", "cpu",
               "-bonded", "cpu", "-update", "cpu", "-pin", "off"]
        prepare_system(command, settings, bundle, "1AKI_clean.pdb")
        minimize(command, directory, cpu)
        command("potential", ["energy", "-f", "em.edr", "-o", "potential.xvg", "-xvg", "none"], "Potential\n0\n")
        potential = read_series(directory / "potential.xvg", 2)
        # The EM energy-series index is a minimization step, not elapsed MD time.
        potential["final_step"] = potential.pop("final_time_ps")
        report["analysis"]["potential"] = {"unit": "kJ/mol", **potential}
        run_dynamics(command, directory, settings, bundle, cpu, report)
        command("center", ["trjconv", "-s", "md.tpr", "-f", "md.xtc", "-o", "md_center.xtc", "-pbc", "mol", "-center"], "Protein\nSystem\n")
        require_files(directory, ["md_center.xtc"])
        for name, reference in (("rmsd", "md.tpr"), ("rmsd_crystal", "em.tpr")):
            command(name, ["rms", "-s", reference, "-f", "md_center.xtc", "-o", name + ".xvg", "-tu", "ps", "-xvg", "none"], "Backbone\nBackbone\n")
            report["analysis"][name] = {"unit": "nm", **read_series(directory / (name + ".xvg"), 2, steps["md"] * dt)}
        report.update(status="complete", exit_code=0)
    except KeyboardInterrupt:
        report.update(status="interrupted", exit_code=130, error="Interrupted; partial artifacts preserved. Rerun in a new directory.")
    except (OSError, ValueError, RuntimeError) as exc:
        report.update(status="failed", exit_code=1, error=str(exc))
    finally:
        report["finished_at"] = utc_now().isoformat()
        report["artifacts"] = sorted(path.name for path in directory.iterdir() if path.is_file() and path.name != report_path.name)
        write_json(report_path, report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lysozyme in water: simulations row -> generated MDPs -> GROMACS -> analysis.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("fetch", help="download and verify the tutorial's 1AKI structure")
    fetch.add_argument("--output-dir", type=Path, default=Path(".runs/lysozyme-inputs"))
    run = commands.add_parser("run", help="run offline on Ubuntu with CPU GROMACS 2025.3")
    run.add_argument("--inputs", type=Path, default=Path(".runs/lysozyme-inputs"))
    run.add_argument("--simulation-row", type=Path, default=FIXTURE)
    run.add_argument("--profile", choices=("smoke", "saved"), default="smoke", help="smoke: 2 ps per stage; saved: use row durations (bundled row: 100 ps NVT, 500 ps NPT, 10 ns MD)")
    run.add_argument("--gmx", default="gmx")
    run.add_argument("--output-dir", type=Path)
    run.add_argument("--threads", type=int, default=2)
    run.add_argument("--timeout", type=float, help="seconds per command; default 900 smoke / 86400 saved")
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            receipt = fetch_inputs(args.output_dir.resolve())
            print(json.dumps(receipt))
            return 0
        executable = resolve_executable(args.gmx)
        output = args.output_dir or Path(".runs") / ("gromacs-lysozyme-" + utc_now().strftime("%Y%m%dT%H%M%S%fZ"))
        timeout = args.timeout if args.timeout is not None else (900 if args.profile == "smoke" else 86400)
        report = run_demo(LysozymeConfig(executable, args.inputs.resolve(), output.resolve(),
                                        args.simulation_row.resolve(), args.profile, args.threads, timeout))
        print(json.dumps({key: report[key] for key in ("status", "exit_code", "output_directory", "error")}))
        return report["exit_code"]
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"status": "setup_failed", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
