"""Summarize the offline mock queue and its local output paths."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from ..json_io import write_json
from ..scheduler.models import JobStatus
from ..scheduler.state_store import JobState


def save_summary(output_directory: Path, states: Sequence[JobState], executed_ids: Sequence[str]) -> dict[str, Any]:
    counts = Counter(state.status.value for state in states)
    attempted = sorted(
        (state for state in states if len(state.history) > 1),
        key=lambda state: state.history[1].at,
    )
    summary = {
        "mode": "mock",
        "execution_order": [state.job.id for state in attempted],
        "executed_this_run": list(executed_ids),
        "counts": {status.value: counts[status.value] for status in JobStatus},
        "jobs": [{
            "simulation_id": state.job.id, "name": state.job.simulation.sim_name,
            "priority": int(state.job.priority), "status": state.status.value,
            "transitions": [event.status.value for event in state.history],
            "error": state.error,
            "result_path": f"runs/{state.job.id}/result.json" if state.result is not None else None,
        } for state in (*attempted, *(state for state in states if len(state.history) == 1))],
    }
    write_json(output_directory / "summary.json", summary)
    return summary
