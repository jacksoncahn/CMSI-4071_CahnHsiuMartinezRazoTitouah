"""Translate validated settings and a generated MDP bundle into GROMACS stages."""

from __future__ import annotations

import math
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Sequence

from .gromacs import GromacsFailure, IncompleteOutput
from ..mdp import MdpBundle
from ..unpacker.validation import ValidationError


def warning_options(settings: dict[str, Any]) -> dict[str, list[str]]:
    options = {}
    for stage, enabled, maximum in (
        ("ions", "enableMaxIonsWarning", "maxIonWarnings"),
        ("em", "enableMaxMinimizationWarning", "maxMinimizationWarnings"),
        ("nvt", "enableMaxEquilibrationWarning", "maxEquilibrationWarnings"),
        ("md", "enableRunSimulationWarning", "maxRunSimulationWarnings"),
    ):
        count = settings[maximum]
        if settings[enabled] and (count is None or count < 0):
            raise ValidationError(f"{maximum} must be a nonnegative integer when {enabled} is true")
        options[stage] = ["-maxwarn", str(count)] if settings[enabled] else []
    options["npt"] = options["nvt"]
    return options


def write_mdp_files(directory: Path, bundle: MdpBundle) -> None:
    for name, content in bundle.files.items():
        with (directory / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)


def require_files(directory: Path, names: Sequence[str]) -> None:
    missing = [name for name in names if not (directory / name).is_file() or not (directory / name).stat().st_size]
    if missing:
        raise IncompleteOutput("Missing or empty outputs: " + ", ".join(missing))


def validate_stage(directory: Path, stage: str) -> None:
    log = (directory / (stage + ".log")).read_text(encoding="utf-8", errors="replace")
    if any(marker in log.lower() for marker in ("lincs warning", "can not be settled", "constraint warning")):
        raise GromacsFailure(f"Constraint failure during {stage}; inspect {stage}.log")
    if stage == "em" and "converged to Fmax" not in log:
        raise GromacsFailure("Energy minimization did not converge; inspect em.log")


def validate_trajectory(path: Path, steps: int, timestep_ps: float, interval: int) -> dict:
    require_files(path.parent, [path.name])
    content = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"Last frame\s+(\d+)\s+time\s+([\d.eE+-]+)", content)
    # Compressed frames are periodic. The last integration step may fall
    # between frames. gmx check prints times rounded to three decimals.
    last_frame = steps // interval
    if (match is None or int(match[1]) != last_frame
            or not math.isclose(float(match[2]), last_frame * interval * timestep_ps, abs_tol=0.00051)):
        raise IncompleteOutput("Incomplete trajectory; inspect " + path.name)
    return {"frames": int(match[1]) + 1, "final_time_ps": float(match[2])}


def read_series(path: Path, columns: int, final_time_ps: float | None = None) -> dict:
    require_files(path.parent, [path.name])
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith(("#", "@")):
            continue
        try:
            row = [float(value) for value in line.split()]
        except ValueError:
            raise GromacsFailure("Invalid measurement in " + path.name) from None
        if (len(row) != columns or not all(math.isfinite(value) for value in row)
                or (rows and row[0] <= rows[-1][0])):
            raise GromacsFailure("Invalid or nonfinite measurement in " + path.name)
        rows.append(row)
    if len(rows) < 2 or (final_time_ps is not None and not math.isclose(rows[-1][0], final_time_ps, abs_tol=1e-5)):
        raise IncompleteOutput("Missing or incomplete measurements in " + path.name)
    return {"samples": len(rows), "final_time_ps": rows[-1][0], "final_values": rows[-1][1:]}


def prepare_system(command: Callable, settings: dict[str, Any], bundle: MdpBundle, pdb_name: str) -> None:
    water = bundle.metadata["selection"]["waterModel"]
    solvent = {"tip4p": "tip4p.gro", "tip4pew": "tip4p.gro",
               "tip5p": "tip5p.gro", "tip5pe": "tip5p.gro"}.get(water, "spc216.gro")
    force_field = settings["forceField"]
    if force_field == "ambergs":
        force_field = "amberGS"
    command("protein", ["pdb2gmx", "-f", pdb_name, "-o", "protein.gro", "-p", "topol.top",
                        "-i", "posre.itp", "-ff", force_field, "-water", water, "-ignh"])
    command("box", ["editconf", "-f", "protein.gro", "-o", "newbox.gro", "-c",
                    "-d", str(settings["boxDistance"]), "-bt", settings["boxType"]])
    command("solvate", ["solvate", "-cp", "newbox.gro", "-cs", solvent, "-p", "topol.top", "-o", "solv.gro"])
    warnings = warning_options(settings)
    coordinates = "solv.gro"
    concentration = settings["ionConcentration"]
    if settings["neutralizeSystem"] or concentration:
        command("prepare-ions", ["grompp", "-f", "ions.mdp", "-c", coordinates,
                                 "-p", "topol.top", "-o", "ions.tpr", *warnings["ions"]])
        coordinates = "solv_ions.gro"
        ions = ["genion", "-s", "ions.tpr", "-o", coordinates, "-p", "topol.top",
                "-pname", settings["positiveIon"], "-nname", settings["negativeIon"], "-seed", "1729"]
        if settings["neutralizeSystem"]:
            ions.append("-neutral")
        if concentration is not None:
            ions += ["-conc", str(concentration)]
        command("ions", ions, settings["solventGroup"] + "\n")
    command("prepare-em", ["grompp", "-f", "minim.mdp", "-c", coordinates,
                           "-p", "topol.top", "-o", "em.tpr", *warnings["em"]])


def minimize(command: Callable, directory: Path, mdrun_args: Sequence[str]) -> None:
    command("minimize", ["mdrun", "-deffnm", "em", *mdrun_args])
    require_files(directory, ["em.tpr", "em.gro", "em.edr", "em.log"])
    validate_stage(directory, "em")


def run_dynamics(command: Callable, directory: Path, settings: dict[str, Any], bundle: MdpBundle,
                 mdrun_args: Sequence[str], report: dict[str, Any]) -> None:
    warnings = warning_options(settings)
    resolved = bundle.resolved_settings
    requested = bundle.metadata["requested_steps"]
    steps = {stage: requested[stage] for stage in ("nvt", "npt", "md") if stage in requested}
    timestep = Decimal(str(resolved["timeStepFs"])) / 1000
    dt = float(timestep)
    interval = int(Decimal(str(resolved["frameIntervalPs"])) / timestep)
    previous = "em"
    for stage, count in steps.items():
        arguments = ["grompp", "-f", stage + ".mdp", "-c", previous + ".gro", "-p", "topol.top", "-o", stage + ".tpr"]
        if previous != "em":
            arguments += ["-t", previous + ".cpt"]
        if stage != "md" and resolved["restrainProtein"]:
            arguments += ["-r", previous + ".gro"]
        command("prepare-" + stage, arguments + warnings[stage])
        command(stage, ["mdrun", "-deffnm", stage, *mdrun_args])
        require_files(directory, [stage + "." + ext for ext in ("tpr", "gro", "edr", "xtc", "cpt", "log")])
        validate_stage(directory, stage)
        command("check-" + stage, ["check", "-f", stage + ".xtc"])
        report["trajectories"][stage] = validate_trajectory(directory / ("check-" + stage + ".log"), count, dt, interval)
        previous = stage
    for flag, stage, term, unit in (("temperature", "nvt", "Temperature", "K"),
                                    ("pressure", "npt", "Pressure", "bar"),
                                    ("system_volume", "npt", "Volume", "nm^3"),
                                    ("density", "npt", "Density", "kg/m^3")):
        if not settings["verificationParams"][flag] or stage not in steps:
            report["verification"][flag] = {"status": "skipped", "reason": "not selected" if not settings["verificationParams"][flag] else "stage omitted"}
            continue
        filename = flag + ".xvg"
        command("verify-" + flag, ["energy", "-f", stage + ".edr", "-o", filename, "-xvg", "none"], term + "\n0\n")
        report["verification"][flag] = {"status": "extracted", "stage": stage, "unit": unit,
                                        **read_series(directory / filename, 2, steps[stage] * dt)}
