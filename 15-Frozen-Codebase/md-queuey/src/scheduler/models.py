"""Immutable scheduling snapshots and execution statuses, separate from API records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, IntEnum
from typing import Any
from uuid import uuid4

from ..mdp import GenerationLimits
from ..unpacker import ClaimedSimulation, SimulationRecord, SimulationRow
from ..unpacker.validation import ValidationError, aware_utc, canonical_id, object_fields, parse_timestamp, utc_now


class Priority(IntEnum):
    LOW = 1
    NORMAL = 2
    HIGH = 3


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True)
class SimulationJob:
    simulation: SimulationRecord
    submitted_at: datetime
    priority: Priority = Priority.NORMAL
    execution_id: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.simulation, SimulationRecord):
            raise ValidationError("simulation must be a validated SimulationRecord")
        if not self.simulation.is_complete:
            raise ValidationError("draft configurations cannot be scheduled")
        if type(self.priority) is not int and not isinstance(self.priority, Priority):
            raise ValidationError("priority must be an integer: low=1, normal=2, high=3")
        try:
            object.__setattr__(self, "priority", Priority(self.priority))
        except ValueError as exc:
            raise ValidationError("priority must be 1, 2, or 3") from exc
        object.__setattr__(self, "submitted_at", aware_utc(self.submitted_at, "submitted_at"))
        if self.execution_id is not None:
            object.__setattr__(self, "execution_id", canonical_id(self.execution_id))

    @property
    def id(self) -> str:
        return self.simulation.id


@dataclass(frozen=True, kw_only=True)
class ClaimedJob(SimulationJob):
    """Use the submitted version and server run ID, even after a later edit."""

    claim: ClaimedSimulation
    limits: GenerationLimits
    simulation: SimulationRecord = field(init=False)
    execution_id: str = field(init=False)
    submitted_at: datetime = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "simulation", self.claim.to_simulation_record())
        object.__setattr__(self, "execution_id", self.claim.run_id)
        object.__setattr__(self, "submitted_at", self.claim.requested_at)
        super().__post_init__()


@dataclass(frozen=True, kw_only=True)
class SubmittedJob(SimulationJob):
    """Keep raw nullable fields and the operator's admission limit across restarts."""

    row: SimulationRow
    limits: GenerationLimits
    simulation: SimulationRecord = field(init=False)
    execution_id: str = field(default_factory=lambda: str(uuid4()))
    submitted_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        # This is explicit local submission. A server-side queued run must be
        # claimed separately to obtain the pinned version and its run ID.
        if self.row.is_complete is not True or self.row.status not in (None, "ready", "unknown"):
            raise ValidationError("local submission requires a complete public export, ready API row or legacy unknown row")
        object.__setattr__(self, "simulation", self.row.to_simulation_record())
        super().__post_init__()

    def to_dict(self) -> dict[str, Any]:
        return {
            "simulation": self.row.to_dict(), "execution_id": self.execution_id,
            "submitted_at": self.submitted_at.isoformat(), "max_total_steps": self.limits.max_total_steps,
        }

    @classmethod
    def from_dict(cls, value: Any) -> SubmittedJob:
        data = object_fields(value, {"simulation", "execution_id", "submitted_at", "max_total_steps"}, set(), "job")
        return cls(row=SimulationRow.from_dict(data["simulation"]),
                   limits=GenerationLimits(max_total_steps=data["max_total_steps"]),
                   submitted_at=parse_timestamp(data["submitted_at"], "submitted_at"),
                   execution_id=canonical_id(data["execution_id"]))
