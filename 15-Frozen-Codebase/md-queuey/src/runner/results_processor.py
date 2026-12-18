"""Create execution directories and validate per-job result artifacts."""

from __future__ import annotations

from pathlib import Path

from .simulation_runner import RunResult
from ..json_io import write_json
from ..scheduler.models import SimulationJob
from ..unpacker.validation import ValidationError


def create_working_directory(output_directory: Path, job: SimulationJob, *, attempt: str | None = None) -> Path:
    directory = output_directory / "runs" / job.id
    if job.execution_id is not None:
        directory /= job.execution_id
    if attempt is not None:
        # A recovered database run keeps its ID across attempts.
        directory /= attempt
    # A collision is an error, never permission to overwrite an earlier run.
    directory.mkdir(parents=True, exist_ok=False)
    return directory


def save_result(job: SimulationJob, directory: Path, result: RunResult) -> None:
    if result.simulation_id != job.id:
        raise ValidationError("runner returned a result for a different simulation")
    if any(not (directory / artifact).is_file() for artifact in result.artifacts):
        raise ValidationError("runner result references missing artifacts")
    if result.execution_id != job.execution_id:
        raise ValidationError("runner returned a result for a different execution")
    write_json(directory / "result.json", result.to_dict())
