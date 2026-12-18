"""Run a queued submission using a locally configured GROMACS installation."""

from __future__ import annotations

import math
import re
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Sequence

from .gromacs import GromacsFailure, IncompleteOutput, RunControl, RunStopped, resolve_executable, run_command
from .pipeline import minimize, prepare_system, require_files, run_dynamics, warning_options, write_mdp_files
from .simulation_runner import RunResult
from .structures import prepare_input
from ..json_io import write_json
from ..mdp import MdpBundle, generate_mdp
from ..mdp.profiles import TARGET_GROMACS
from ..scheduler.models import ClaimedJob, SimulationJob, SubmittedJob
from ..unpacker.validation import ValidationError, utc_now


@dataclass(frozen=True)
class RunnerConfig:
    gmx: str = "gmx"
    gmx_mpi: str = "gmx_mpi"
    mpirun: str = "mpirun"
    threads: int = 2
    mpi_ranks: int = 2
    timeout_seconds: float = 86400

    def __post_init__(self) -> None:
        for name in ("threads", "mpi_ranks"):
            count = getattr(self, name)
            if type(count) is not int or count < 1:
                raise ValidationError(f"{name} must be a positive integer")
        if (type(self.timeout_seconds) not in (int, float) or not math.isfinite(self.timeout_seconds)
                or not 1 <= self.timeout_seconds <= 172800):
            raise ValidationError("timeout must be between 1 and 172800 seconds per command")


@dataclass(frozen=True)
class Command:
    executable: str
    output_directory: Path
    threads: int
    timeout_seconds: float
    control: RunControl | None = None


def build_bundle(job: SubmittedJob | ClaimedJob) -> MdpBundle:
    settings = job.simulation.parameters
    warning_options(settings)
    if settings["ionConcentration"] is not None and settings["ionConcentration"] < 0:
        raise ValidationError("ion_concentration cannot be negative")
    return generate_mdp(settings, limits=job.limits)


class GromacsSimulationRunner:
    mode = "gromacs"

    def __init__(self, config: RunnerConfig = RunnerConfig(), *, control: RunControl | None = None) -> None:
        self.config = config
        self.control = control

    def check_installation(self, directory: Path) -> None:
        """Check the thread-MPI build and output permissions before reserving work."""
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            self._probe(False, Path(temp), {"commands": []})

    def _probe(self, mpi: bool, directory: Path, report: dict[str, Any]) -> tuple[Command, list[str], bool]:
        options = self.config
        executable = resolve_executable(options.gmx_mpi if mpi else options.gmx)
        command = Command(executable, directory, options.threads, options.timeout_seconds, self.control)
        prefix = []
        if mpi:
            prefix = [resolve_executable(options.mpirun), "-host", "localhost", "-np", str(options.mpi_ranks)]
        name = "version-mpi" if mpi else "version"
        probe = replace(command, executable=prefix[0]) if mpi else command
        arguments = [*prefix[1:], executable, "--version"] if mpi else ["--version"]
        run_command(probe, name, arguments, report, report_path=directory / "commands.json")
        require_files(directory, [name + ".log"])
        version = (directory / (name + ".log")).read_text(encoding="utf-8", errors="replace")
        fields = {}
        for line in version.splitlines():
            key, separator, value = line.partition(":")
            if separator:
                fields[key.strip()] = value.strip()
        if fields.get("GROMACS version") != TARGET_GROMACS:
            raise GromacsFailure(f"{executable} requires GROMACS {TARGET_GROMACS}")
        library = fields.get("MPI library", "").lower()
        if mpi and library in ("", "thread_mpi", "none", "disabled"):
            raise GromacsFailure("External MPI support unavailable")
        if not mpi and library != "thread_mpi":
            raise GromacsFailure("Local gmx requires a thread-MPI build")
        gpu_support = fields.get("GPU support", "").lower() not in ("", "disabled", "none")
        return command, prefix, gpu_support

    def _select_backend(self, directory: Path, report: dict[str, Any], *,
                        allow_external_mpi: bool) -> tuple[Command, list[str], list[str]]:
        hardware = report["hardware"]
        requested = hardware["requested"]
        reasons = hardware["fallback_reasons"]
        options = self.config
        mpi = requested["gromacs_version"] == "gmx_mpi"
        if mpi and not allow_external_mpi:
            # External MPI launchers can open listening sockets.
            reasons.append("Database worker uses local thread-MPI only")
            mpi = False
        try:
            command, prefix, gpu_support = self._probe(mpi, directory, report)
        except GromacsFailure as exc:
            if not mpi:
                raise
            reasons.append(str(exc))
            mpi = False
            command, prefix, gpu_support = self._probe(False, directory, report)

        gpu = requested["use_gpu"] and not reasons
        if gpu and not gpu_support:
            reasons.append("GROMACS was built without GPU support")
            gpu = False
        hardware["selected"] = {"gromacs_version": "gmx_mpi" if mpi else "gmx", "executable": command.executable,
                                "mpi_ranks": options.mpi_ranks if mpi else 1, "threads_per_rank": options.threads,
                                "gpu_requested_at_runtime": gpu}
        flags = [] if mpi else ["-ntmpi", "1"]
        # Let GROMACS choose a compatible device at runtime. A GPU build can
        # also run on hosts without an available device.
        flags += ["-ntomp", str(options.threads), "-nb", "auto" if gpu else "cpu",
                  "-pme", "cpu", "-bonded", "cpu", "-update", "cpu", "-pin", "off"]
        return command, prefix, flags

    def run(self, job: SimulationJob, working_directory: Path) -> RunResult:
        if not isinstance(job, (SubmittedJob, ClaimedJob)):
            raise ValidationError("GROMACS requires a submitted row or a reserved run")
        started = utc_now()
        settings = job.simulation.parameters
        directory = working_directory
        report_path = directory / "commands.json"
        hardware = {
            "requested": {"gromacs_version": settings["gromacsVersion"], "use_gpu": settings["useGpu"]},
            "fallback_reasons": [], "stages": {},
        }
        report = {
            "simulation_id": job.id, "execution_id": job.execution_id, "started_at": started.isoformat(),
            "hardware": hardware, "commands": [], "trajectories": {}, "verification": {},
            "status": "running", "error": None,
        }
        if isinstance(job, ClaimedJob):
            write_json(directory / "claim.json", job.claim.to_dict())
        else:
            write_json(directory / "simulation-row.json", job.row.to_dict())
        write_json(report_path, report)
        exit_code = 0
        incomplete = False
        try:
            if self.control:
                self.control.checkpoint("preparing")
            bundle = build_bundle(job)
            write_json(directory / "mdp-bundle.json", bundle.to_dict())
            write_mdp_files(directory, bundle)
            config, prefix, flags = self._select_backend(
                directory, report, allow_external_mpi=isinstance(job, SubmittedJob) and self.control is None,
            )
            if self.control:
                self.control.checkpoint("input")
            pdb_name = prepare_input(directory, settings, report)

            def command(name: str, arguments: Sequence[str], input_text: str | None = None) -> None:
                dynamics = arguments[0] == "mdrun"
                invocation = config
                if dynamics and prefix:
                    invocation = replace(config, executable=prefix[0])
                    arguments = [*prefix[1:], config.executable, *arguments]
                run_command(invocation, name, arguments, report, report_path=report_path, input_text=input_text)
                if dynamics:
                    self._record_device(directory, name, hardware)

            prepare_system(command, settings, bundle, pdb_name)
            minimize(command, directory, flags)
            run_dynamics(command, directory, settings, bundle, flags, report)
            if self.control:
                self.control.checkpoint()
            report["status"] = "complete"
        except RunStopped as exc:
            exit_code = 130
            report.update(status="interrupted", error=str(exc))
        except KeyboardInterrupt:
            report.update(status="interrupted", error="Worker interrupted")
            raise
        except (GromacsFailure, ValueError) as exc:
            exit_code = exc.exit_code if isinstance(exc, GromacsFailure) else 1
            incomplete = isinstance(exc, IncompleteOutput)
            report.update(status="failed", error=str(exc))
        finally:
            finished = utc_now()
            report["finished_at"] = finished.isoformat()
            write_json(report_path, report)
        return RunResult(job.id, self.mode, exit_code, started, finished, incomplete=incomplete,
                         artifacts=tuple(sorted(path.name for path in directory.iterdir() if path.is_file())),
                         error=report["error"], execution_id=job.execution_id, hardware=hardware)

    @staticmethod
    def _record_device(directory: Path, name: str, hardware: dict[str, Any]) -> None:
        stage = "em" if name == "minimize" else name
        device = "cpu"
        if hardware["selected"]["gpu_requested_at_runtime"]:
            log = directory / (stage + ".log")
            if not log.is_file():
                raise GromacsFailure(f"Missing stage log: {log.name}")
            content = log.read_text(encoding="utf-8", errors="replace")
            if re.search(r"PP:\d+|PP tasks will do .* on the GPU|[1-9]\d* GPUs? selected for this run", content):
                device = "gpu"
            else:
                hardware["fallback_reasons"].append(f"{stage}: GROMACS selected CPU at runtime")
        hardware["stages"][stage] = device
