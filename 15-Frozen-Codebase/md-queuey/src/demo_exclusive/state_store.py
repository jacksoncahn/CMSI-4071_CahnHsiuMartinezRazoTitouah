"""Local mock persistence and an OS lock for the offline demonstration."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import BinaryIO

from .models import MockJobState, MockSimulationJob
from ..json_io import read_json, write_json
from ..runner.simulation_runner import RunResult
from ..scheduler.locking import RunDirectoryBusyError, acquire_lock
from ..scheduler.models import JobStatus
from ..scheduler.state_store import StatusEvent, next_queued
from ..unpacker.validation import ValidationError, object_fields, utc_now

logger = logging.getLogger(__name__)
STATE_FORMAT = "md-queuey.mock-state.v1"


class LocalJobStore:
    """Atomic JSON snapshots guarded for the entire lifetime of one demo run.

    Always use as a context manager. The OS releases the lock even if the
    process dies; the persistent lock file itself is deliberately not deleted.
    This store is for a local disk and a single mock worker, not network shares.
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory.resolve()
        self._path = self.directory / "state.json"
        self._lock: BinaryIO | None = None
        self._states: dict[str, MockJobState] = {}

    def __enter__(self) -> LocalJobStore:
        if self._lock is not None:
            raise RuntimeError("store is already open")
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = acquire_lock(self.directory / ".worker.lock")
        try:
            self._load()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *args: object) -> None:
        if self._lock is not None:
            self._lock.close()
            self._lock = None

    def _require_open(self) -> None:
        if self._lock is None:
            raise RuntimeError("use LocalJobStore as a context manager")

    def _load(self) -> None:
        if not self._path.exists():
            if (self.directory / "runs").exists():
                raise ValidationError("state.json is missing but run artifacts exist; restore state or use a new output directory")
            self._states = {}
            return
        document = object_fields(read_json(self._path), {"format", "jobs"}, set(), "state file")
        if document["format"] != STATE_FORMAT or not isinstance(document["jobs"], list):
            raise ValidationError("unrecognized mock state format; existing data was preserved")
        states = [MockJobState.from_dict(item) for item in document["jobs"]]
        self._states = {state.job.id: state for state in states}
        if len(self._states) != len(states):
            raise ValidationError("state file repeats a simulation ID")

    def _commit(self, state: MockJobState) -> None:
        self._require_open()
        states = {**self._states, state.job.id: state}
        write_json(self._path, {"format": STATE_FORMAT, "jobs": [s.to_dict() for s in states.values()]})
        self._states = states

    def add(self, job: MockSimulationJob) -> bool:
        self._require_open()
        existing = self._states.get(job.id)
        if existing is not None:
            if existing.job != job:
                raise ValidationError(f"simulation {job.id} already has a different saved snapshot; use a new output directory")
            return False
        self._commit(MockJobState(job, JobStatus.QUEUED, (StatusEvent(JobStatus.QUEUED, utc_now()),)))
        logger.info("job_enqueued", extra={"simulation_id": job.id, "status": "queued", "priority": int(job.priority)})
        return True

    def get(self, simulation_id: str) -> MockJobState:
        self._require_open()
        return self._states[simulation_id]

    def all_states(self) -> tuple[MockJobState, ...]:
        self._require_open()
        return tuple(self._states.values())

    def transition(self, simulation_id: str, status: JobStatus, *, result: RunResult | None = None, error: str | None = None) -> MockJobState:
        old = self.get(simulation_id)
        updated = old.transition(status, result=result, error=error)
        self._commit(updated)
        logger.info("status_changed", extra={
            "simulation_id": simulation_id, "previous_status": old.status.value,
            "status": status.value, "priority": int(old.job.priority),
        })
        return updated

    def claim_next(self) -> MockSimulationJob | None:
        job = next_queued(self.all_states())
        if job is None:
            return None
        return self.transition(job.id, JobStatus.RUNNING).job

    def recover_interrupted(self) -> list[str]:
        interrupted = []
        for state in self.all_states():
            if state.status == JobStatus.RUNNING:
                self.transition(state.job.id, JobStatus.INTERRUPTED, error="Previous worker stopped during execution; manual review required, no automatic retry")
                interrupted.append(state.job.id)
        return interrupted
