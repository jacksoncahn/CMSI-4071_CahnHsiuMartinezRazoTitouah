"""In-memory priority ordering; persistence and execution live elsewhere."""

from __future__ import annotations

import heapq
import itertools
from datetime import datetime

from .models import SimulationJob


class PriorityJobQueue:
    """Highest priority first, then submission time, then insertion order.

    IDs remain in the seen set after removal so a poll cannot reintroduce a
    running or finished job. A new queue is rebuilt from persisted queued jobs
    on restart. Dynamic reprioritization and retries require a future contract.
    """

    def __init__(self) -> None:
        self._heap: list[tuple[int, datetime, int, SimulationJob]] = []
        self._queued_ids: set[str] = set()
        self._seen_ids: set[str] = set()
        self._sequence = itertools.count()

    def add(self, job: SimulationJob) -> bool:
        if job.id in self._seen_ids:
            return False
        heapq.heappush(self._heap, (-int(job.priority), job.submitted_at, next(self._sequence), job))
        self._queued_ids.add(job.id)
        self._seen_ids.add(job.id)
        return True

    def peek(self) -> SimulationJob | None:
        return self._heap[0][3] if self._heap else None

    def pop(self) -> SimulationJob | None:
        if not self._heap:
            return None
        job = heapq.heappop(self._heap)[3]
        self._queued_ids.remove(job.id)
        return job

    def __contains__(self, simulation_id: str) -> bool:
        return simulation_id in self._queued_ids

    def __len__(self) -> int:
        return len(self._heap)
