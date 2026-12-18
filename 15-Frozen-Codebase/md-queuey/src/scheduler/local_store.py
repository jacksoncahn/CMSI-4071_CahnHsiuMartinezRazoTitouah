"""Durable single-worker queue with submission access during execution."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, BinaryIO

from .locking import RunDirectoryBusyError, acquire_lock
from .models import JobStatus, SubmittedJob
from .state_store import JobState, StatusEvent, next_queued
from ..json_io import read_json, write_json
from ..runner.simulation_runner import RunResult
from ..unpacker.validation import ValidationError, object_fields, utc_now


STATE_FORMAT = "md-queuey.gromacs-state.v1"


@dataclass(frozen=True)
class LocalState(JobState):
    job: SubmittedJob

    def to_dict(self) -> dict[str, Any]:
        return self.serialize(self.job.to_dict())


class LocalQueue:
    """Hold .worker.lock across the drain, but .queue.lock only during updates.

    Submission and idle-worker handoff both happen under .queue.lock. A submitter
    either leaves work for a live owner or becomes the owner before returning.
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory.resolve()
        self._path = self.directory / "state.json"
        self._worker: BinaryIO | None = None
        self._states: dict[str, LocalState] = {}
        self._rejected: list[dict[str, Any]] = []

    def __enter__(self) -> LocalQueue:
        self.directory.mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *args: object) -> None:
        self._release_worker()

    def _release_worker(self) -> None:
        if self._worker is not None:
            self._worker.close()
            self._worker = None

    def _lock(self) -> BinaryIO:
        return acquire_lock(self.directory / ".queue.lock", wait=True)

    def _load(self) -> None:
        if not self._path.exists():
            if (self.directory / "runs").exists() or (self.directory / "summary.json").exists():
                raise ValidationError("state.json is missing from an existing run directory")
            self._states = {}
            self._rejected = []
            return
        document = object_fields(read_json(self._path), {"format", "jobs", "rejected"}, set(), "queue state")
        if document["format"] != STATE_FORMAT or not isinstance(document["jobs"], list):
            raise ValidationError("unrecognized workflow state format")
        if not isinstance(document["rejected"], list):
            raise ValidationError("invalid queue rejection history")
        states = [LocalState.deserialize(item, SubmittedJob.from_dict) for item in document["jobs"]]
        by_execution = {state.job.execution_id: state for state in states}
        pending = [state.job.id for state in states if state.status == JobStatus.QUEUED]
        if len(by_execution) != len(states) or len(set(pending)) != len(pending):
            raise ValidationError("duplicate execution or waiting simulation in queue state")
        if sum(state.status == JobStatus.RUNNING for state in states) > 1:
            raise ValidationError("multiple running executions in single-worker queue")
        self._states = by_execution
        self._rejected = document["rejected"]

    def _commit(self) -> None:
        write_json(self._path, {
            "format": STATE_FORMAT, "jobs": [state.to_dict() for state in self._states.values()],
            "rejected": self._rejected,
        })
        self._summary()

    def _summary(self) -> None:
        counts = Counter(state.status.value for state in self._states.values())
        jobs = []
        for state in self._states.values():
            job = state.job
            jobs.append({
                "simulation_id": job.id, "execution_id": job.execution_id, "name": job.simulation.sim_name,
                "status": state.status.value, "error": state.error,
                "transitions": [event.status.value for event in state.history],
                "hardware": state.result.hardware if state.result else None,
                "result_path": f"runs/{job.id}/{job.execution_id}/result.json" if state.result else None,
            })
        write_json(self.directory / "summary.json", {
            "mode": "gromacs", "counts": {status.value: counts[status.value] for status in JobStatus},
            "execution_order": [item["execution_id"] for item in jobs if item["status"] != "queued"],
            "jobs": jobs, "rejected": self._rejected,
        })

    def submit(self, jobs: list[SubmittedJob], rejected: list[dict[str, Any]]) -> bool:
        """Commit an entire batch. Return whether this process should drain it."""
        with self._lock():
            self._load()
            pending = {s.job.id: s for s in self._states.values() if s.status == JobStatus.QUEUED}
            for job in jobs:
                old = pending.get(job.id)
                if old is None:
                    # FIFO starts at admission under the lock, independent of how
                    # long validation took in competing submitter processes.
                    job = replace(job, submitted_at=utc_now())
                    state = LocalState(job, JobStatus.QUEUED, (StatusEvent(JobStatus.QUEUED, job.submitted_at),))
                else:
                    # Reuse the unstarted slot, including its position in FIFO order.
                    job = replace(job, submitted_at=old.job.submitted_at, execution_id=old.job.execution_id)
                    state = replace(old, job=job)
                pending[job.id] = state
                self._states[job.execution_id] = state
            self._rejected.extend(rejected)
            self._commit()
            try:
                self._worker = acquire_lock(self.directory / ".worker.lock")
            except RunDirectoryBusyError:
                return False
            return True

    def all_states(self) -> tuple[LocalState, ...]:
        with self._lock():
            self._load()
            return tuple(self._states.values())

    def _reload_as_worker(self) -> None:
        if self._worker is None:
            raise RuntimeError("worker ownership required")
        self._load()

    def recover_interrupted(self) -> list[str]:
        with self._lock():
            self._reload_as_worker()
            interrupted = []
            for key, state in self._states.items():
                if state.status == JobStatus.RUNNING:
                    self._states[key] = state.transition(JobStatus.INTERRUPTED, error="Previous worker stopped during execution")
                    interrupted.append(state.job.id)
            if interrupted:
                self._commit()
            return interrupted

    def claim_next(self) -> SubmittedJob | None:
        with self._lock():
            self._reload_as_worker()
            job = next_queued(self._states.values())
            if job is None:
                self._release_worker()
                return None
            state = self._states[job.execution_id]
            self._states[job.execution_id] = state.transition(JobStatus.RUNNING)
            self._commit()
            return state.job

    def transition(self, simulation_id: str, status: JobStatus, *, result: RunResult | None = None,
                   error: str | None = None) -> LocalState:
        with self._lock():
            self._reload_as_worker()
            for key, state in self._states.items():
                if state.job.id == simulation_id and state.status == JobStatus.RUNNING:
                    updated = state.transition(status, result=result, error=error)
                    self._states[key] = updated
                    self._commit()
                    return updated
            raise ValidationError(f"no running execution for simulation {simulation_id}")
