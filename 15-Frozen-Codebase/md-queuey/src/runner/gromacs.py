"""Bounded GROMACS command execution with logs, timeouts, and process cleanup."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Any, Protocol, Sequence

from ..json_io import write_json
from ..unpacker.validation import utc_now


class GromacsFailure(RuntimeError):
    """A GROMACS command or its output did not meet execution requirements."""

    def __init__(self, message: str, exit_code: int = 1):
        super().__init__(message)
        self.exit_code = exit_code


class IncompleteOutput(GromacsFailure):
    """A command exited but required outputs were incomplete."""


class RunStopped(RuntimeError):
    """Cancellation must never trigger a hardware fallback."""


@dataclass
class RunControl:
    step: str = "starting"
    stop: Event = field(default_factory=Event)

    def checkpoint(self, step: str | None = None) -> None:
        if self.stop.is_set():
            raise RunStopped("Execution stopped")
        if step is not None:
            self.step = step


def resolve_executable(name: str) -> str:
    """Honor explicit paths and PATH before the usual Ubuntu source install."""
    path = shutil.which(name)
    if path is None and name in ("gmx", "gmx_mpi"):
        path = shutil.which(f"/usr/local/gromacs/bin/{name}")
    if path is None:
        raise GromacsFailure(f"Executable not found: {name}")
    # Preserve link names used by MPI launchers to select their behavior.
    return str(Path(path).absolute())


def command_environment(threads: int) -> dict[str, str]:
    # Keep the local runtime environment without propagating database credentials.
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("PG", "MD_QUEUEY_", "NEON_", "VITE_NEON_"))
           and key.upper() not in ("DAEMON_CONNECTION_STRING", "DATABASE_URL")}
    env["OMP_NUM_THREADS"] = str(threads)
    return env


class CommandConfig(Protocol):
    @property
    def executable(self) -> str:
        ...

    @property
    def output_directory(self) -> Path:
        ...

    @property
    def threads(self) -> int:
        ...

    @property
    def timeout_seconds(self) -> float:
        ...


def _stop_process(process: subprocess.Popen) -> None:
    """Stop and reap this command's process group on timeout or Ctrl+C."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def run_command(config: CommandConfig, name: str, arguments: Sequence[str], report: dict[str, Any], *, report_path: Path, input_text: str | None = None) -> None:
    control: RunControl | None = getattr(config, "control", None)
    if control:
        control.checkpoint(name)
    directory = config.output_directory
    entry: dict[str, Any] = {
        "name": name, "argv": [config.executable, *arguments],
        "log": name + (".command.log" if name in ("nvt", "npt", "md") else ".log"),
        "started_at": utc_now().isoformat(), "exit_code": None,
    }
    report["commands"].append(entry)
    write_json(report_path, report)
    if control is None:
        print(f"Running {name} ...", flush=True)
    started = time.monotonic()
    try:
        with (directory / entry["log"]).open("xb") as log:
            try:
                process = subprocess.Popen(
                    entry["argv"], cwd=directory, stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, shell=False,
                    env=command_environment(config.threads),
                    start_new_session=True,
                )
            except OSError as exc:
                raise GromacsFailure(f"Could not launch {name}: {exc}") from exc
            try:
                data = None if input_text is None else input_text.encode("utf-8")
                deadline = started + config.timeout_seconds
                while True:
                    if control:
                        control.checkpoint()
                    remaining = max(0, deadline - time.monotonic())
                    try:
                        process.communicate(data, timeout=min(0.25, remaining) if control else remaining)
                        break
                    except subprocess.TimeoutExpired:
                        if not control or time.monotonic() >= deadline:
                            raise
                        # communicate resumes the previous write after a timeout.
                        data = None
            except subprocess.TimeoutExpired:
                entry["timed_out"] = True
                _stop_process(process)
                raise GromacsFailure(f"{name} exceeded {config.timeout_seconds:g} seconds; see {entry['log']}", 124) from None
            except BaseException:
                _stop_process(process)
                raise
            finally:
                entry["exit_code"] = process.returncode
        if process.returncode != 0:
            raise GromacsFailure(f"{name} exited with code {process.returncode}; see {entry['log']}", process.returncode)
    finally:
        entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
        write_json(report_path, report)
