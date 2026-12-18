"""Execution interface shared by the mock and GROMACS runners."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from ..scheduler.models import SimulationJob
from ..unpacker.validation import ValidationError, aware_utc, canonical_id, object_fields, parse_timestamp


@dataclass(frozen=True)
class RunResult:
    simulation_id: str
    mode: str
    exit_code: int
    started_at: datetime
    finished_at: datetime
    artifacts: tuple[str, ...] = ()
    error: str | None = None
    execution_id: str | None = None
    hardware: dict[str, Any] | None = None
    incomplete: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "simulation_id", canonical_id(self.simulation_id))
        if self.execution_id is not None:
            object.__setattr__(self, "execution_id", canonical_id(self.execution_id))
        if self.hardware is not None and not isinstance(self.hardware, dict):
            raise ValidationError("result.hardware must be an object")
        if self.mode not in ("mock", "gromacs") or type(self.exit_code) is not int:
            raise ValidationError("result requires a known mode and integer exit_code")
        object.__setattr__(self, "started_at", aware_utc(self.started_at, "started_at"))
        object.__setattr__(self, "finished_at", aware_utc(self.finished_at, "finished_at"))
        if self.error is not None and not isinstance(self.error, str):
            raise ValidationError("result error must be a string or null")
        if self.exit_code == 0 and self.error is not None:
            raise ValidationError("successful result cannot contain an error")
        if type(self.incomplete) is not bool or (self.incomplete and self.exit_code == 0):
            raise ValidationError("incomplete output requires a failed result")
        if self.exit_code != 0 and not self.error:
            raise ValidationError("failed result must contain an error")
        if not isinstance(self.artifacts, tuple) or any(
            not isinstance(name, str) or not name or name in (".", "..") or "/" in name or "\\" in name or ":" in name
            for name in self.artifacts
        ):
            raise ValidationError("artifacts must be a tuple of filenames within the working directory")

    def to_dict(self) -> dict[str, Any]:
        return {
            "simulation_id": self.simulation_id, "mode": self.mode, "exit_code": self.exit_code,
            "started_at": self.started_at.isoformat(), "finished_at": self.finished_at.isoformat(),
            "artifacts": list(self.artifacts), "error": self.error,
            **({"execution_id": self.execution_id} if self.execution_id else {}),
            **({"hardware": self.hardware} if self.hardware is not None else {}),
            **({"incomplete": True} if self.incomplete else {}),
        }

    @classmethod
    def from_dict(cls, value: Any) -> RunResult:
        data = object_fields(value, {
            "simulation_id", "mode", "exit_code", "started_at", "finished_at", "artifacts", "error",
        }, {"execution_id", "hardware", "incomplete"}, "result")
        if not isinstance(data["artifacts"], list):
            raise ValidationError("result.artifacts must be a list")
        return cls(
            simulation_id=data["simulation_id"], mode=data["mode"], exit_code=data["exit_code"],
            started_at=parse_timestamp(data["started_at"], "started_at"),
            finished_at=parse_timestamp(data["finished_at"], "finished_at"),
            artifacts=tuple(data["artifacts"]), error=data["error"],
            execution_id=data.get("execution_id"), hardware=data.get("hardware"),
            incomplete=data.get("incomplete", False),
        )


class SimulationRunner(Protocol):
    mode: str

    def run(self, job: SimulationJob, working_directory: Path) -> RunResult:
        """Execute one snapshot inside a newly created working directory."""
        ...
