"""Fixture-only controls and serialization for the local mock state format."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..scheduler.models import Priority, SimulationJob
from ..scheduler.state_store import JobState
from ..unpacker.models import SimulationRecord
from ..unpacker.validation import ValidationError, object_fields, parse_timestamp


@dataclass(frozen=True)
class MockSimulationJob(SimulationJob):
    mock_failure: bool = False

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.simulation.source_status != "unknown":
            raise ValidationError("mock fixtures must use a source status of unknown")
        if type(self.mock_failure) is not bool:
            raise ValidationError("mock_failure must be a boolean")

    @classmethod
    def from_mock_entry(cls, value: Any) -> MockSimulationJob:
        data = object_fields(value, {"simulation", "submitted_at"}, {"priority", "mock_failure"}, "mock job")
        return cls(
            simulation=SimulationRecord.from_dict(data["simulation"]),
            submitted_at=parse_timestamp(data["submitted_at"], "submitted_at"),
            priority=data.get("priority", Priority.NORMAL), mock_failure=data.get("mock_failure", False),
        )

    def to_mock_entry(self) -> dict[str, Any]:
        return {
            "simulation": self.simulation.to_dict(), "submitted_at": self.submitted_at.isoformat(),
            "priority": int(self.priority), "mock_failure": self.mock_failure,
        }


@dataclass(frozen=True)
class MockJobState(JobState):
    job: MockSimulationJob

    def to_dict(self) -> dict[str, Any]:
        return self.serialize(self.job.to_mock_entry())

    @classmethod
    def from_dict(cls, value: Any) -> MockJobState:
        return cls.deserialize(value, MockSimulationJob.from_mock_entry)
