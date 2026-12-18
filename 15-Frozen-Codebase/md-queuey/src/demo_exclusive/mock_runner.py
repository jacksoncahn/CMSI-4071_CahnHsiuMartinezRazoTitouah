"""Synthetic execution used by the offline demonstration and tests."""

from __future__ import annotations

import math
import time
from pathlib import Path

from .models import MockSimulationJob
from ..json_io import write_json
from ..runner.simulation_runner import RunResult
from ..scheduler.models import SimulationJob
from ..unpacker.validation import ValidationError, utc_now


class MockSimulationRunner:
    """Writes labelled synthetic artifacts; never starts a shell or subprocess."""

    mode = "mock"

    def __init__(self, duration_seconds: float = 0.05) -> None:
        if type(duration_seconds) not in (int, float) or not math.isfinite(duration_seconds) or duration_seconds < 0:
            raise ValidationError("mock duration must be a finite, nonnegative number")
        self.duration_seconds = duration_seconds

    def run(self, job: SimulationJob, working_directory: Path) -> RunResult:
        started_at = utc_now()
        log_path = working_directory / "runner.log"
        # Exclusive creation protects existing artifacts when used directly.
        with log_path.open("x", encoding="utf-8") as stream:
            stream.write(f"MOCK execution of {job.id}; no molecular dynamics calculation is performed.\n")
            stream.flush()
            time.sleep(self.duration_seconds)
            if isinstance(job, MockSimulationJob) and job.mock_failure:
                message = "Deliberate mock failure requested by the fixture"
                stream.write(message + "\n")
                return RunResult(job.id, self.mode, 1, started_at, utc_now(), ("runner.log",), message)
            write_json(working_directory / "mock-output.json", {
                "mode": self.mode, "simulation_id": job.id,
                "configuration_version": job.simulation.current_version,
                "protein_id": job.simulation.parameters["proteinId"],
                "simulated_duration_seconds": self.duration_seconds,
                "note": "Synthetic test output. No GROMACS computation or physical measurements.",
            })
            stream.write("Mock execution completed.\n")
        return RunResult(job.id, self.mode, 0, started_at, utc_now(), ("runner.log", "mock-output.json"))
