"""Execution state transitions and the storage contract used by the scheduler."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Protocol

from .models import JobStatus, SimulationJob
from .queue_manager import PriorityJobQueue
from ..runner.simulation_runner import RunResult
from ..unpacker.validation import ValidationError, object_fields, parse_timestamp, utc_now


_TRANSITIONS = {
    JobStatus.QUEUED: {JobStatus.RUNNING},
    JobStatus.RUNNING: {JobStatus.COMPLETE, JobStatus.FAILED, JobStatus.INTERRUPTED},
}


@dataclass(frozen=True)
class StatusEvent:
    status: JobStatus
    at: datetime

    def to_dict(self) -> dict[str, str]:
        return {"status": self.status.value, "at": self.at.isoformat()}


@dataclass(frozen=True)
class JobState:
    job: SimulationJob
    status: JobStatus
    history: tuple[StatusEvent, ...]
    result: RunResult | None = None
    error: str | None = None

    def serialize(self, job: dict[str, Any]) -> dict[str, Any]:
        return {
            "job": job, "status": self.status.value,
            "history": [event.to_dict() for event in self.history],
            "result": self.result.to_dict() if self.result is not None else None, "error": self.error,
        }

    @classmethod
    def deserialize(cls, value: Any, load_job: Callable[[Any], SimulationJob]) -> JobState:
        data = object_fields(value, {"job", "status", "history", "result", "error"}, set(), "job state")
        if not isinstance(data["history"], list):
            raise ValidationError("state history must be a list")
        history = []
        for item in data["history"]:
            event = object_fields(item, {"status", "at"}, set(), "history event")
            history.append(StatusEvent(JobStatus(event["status"]), parse_timestamp(event["at"], "history.at")))
        result = None if data["result"] is None else RunResult.from_dict(data["result"])
        state = cls(load_job(data["job"]), JobStatus(data["status"]), tuple(history), result, data["error"])
        state.validate()
        return state

    def transition(self, status: JobStatus, *, result: RunResult | None = None, error: str | None = None) -> JobState:
        if status not in _TRANSITIONS.get(self.status, set()):
            raise ValidationError(f"illegal transition: {self.status.value} -> {status.value}")
        updated = replace(self, status=status, history=self.history + (StatusEvent(status, utc_now()),), result=result, error=error)
        updated.validate()
        return updated

    def validate(self) -> None:
        statuses = [event.status for event in self.history]
        if not statuses or statuses[0] != JobStatus.QUEUED or statuses[-1] != self.status:
            raise ValidationError("state history must start queued and end at the current status")
        if any(after not in _TRANSITIONS.get(before, set()) for before, after in zip(statuses, statuses[1:])):
            raise ValidationError("state history contains an illegal transition")
        if self.error is not None and not isinstance(self.error, str):
            raise ValidationError("state error must be a string or null")
        if self.status in (JobStatus.COMPLETE, JobStatus.FAILED):
            if self.result is None or self.result.simulation_id != self.job.id:
                raise ValidationError("terminal state must include a result for this simulation")
            if self.result.execution_id != self.job.execution_id:
                raise ValidationError("result belongs to a different execution")
            if (self.result.exit_code == 0) != (self.status == JobStatus.COMPLETE):
                raise ValidationError("state and result exit code disagree")
            if self.error != self.result.error:
                raise ValidationError("state and result error disagree")
        elif self.result is not None:
            raise ValidationError("unfinished or interrupted job cannot contain a terminal result")
        if self.status == JobStatus.INTERRUPTED and not self.error:
            raise ValidationError("interrupted state must include an explanation")
        if self.status in (JobStatus.QUEUED, JobStatus.RUNNING) and self.error is not None:
            raise ValidationError("queued/running state cannot contain an error")


def next_queued(states: Iterable[JobState]) -> SimulationJob | None:
    # Each claim uses the latest waiting snapshots, so a new attempt can reuse
    # a simulation ID that a previous heap has already seen.
    queue = PriorityJobQueue()
    for state in states:
        if state.status == JobStatus.QUEUED:
            queue.add(state.job)
    return queue.pop()


class JobStore(Protocol):
    """Storage must persist transitions and protect a run before scheduling starts."""

    @property
    def directory(self) -> Path:
        ...

    def all_states(self) -> tuple[JobState, ...]:
        ...

    def claim_next(self) -> SimulationJob | None:
        """Select and persist the next running snapshot atomically."""
        ...

    def transition(self, simulation_id: str, status: JobStatus, *, result: RunResult | None = None, error: str | None = None) -> JobState:
        ...

    def recover_interrupted(self) -> list[str]:
        ...
