"""Persist the one outstanding report before delivery, together with local history."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..json_io import read_json, write_json
from ..mdp.profiles import TARGET_GROMACS
from ..runner.simulation_runner import RunResult
from ..unpacker.validation import ValidationError, canonical_id, object_fields, utc_now
from .database import OwnershipLost, WorkerDatabase


def result_payload(result: RunResult, step: str, directory: Path) -> dict[str, Any]:
    payload = {
        "exit_code": result.exit_code,
        "started_at": result.started_at.isoformat(),
        "finished_at": result.finished_at.isoformat(),
        "summary": {"incomplete": result.incomplete, "artifact_count": len(result.artifacts)},
    }
    if "commands.json" in result.artifacts:
        commands = read_json(directory / "commands.json")
        # Send the small validated measurements, never the full command log,
        # environment, executable paths or raw configuration.
        for key in ("trajectories", "verification"):
            payload["summary"][key] = commands[key]
        if commands["hardware"].get("selected"):
            payload["gromacs_version"] = TARGET_GROMACS
    if result.exit_code:
        reason = "Incomplete output. " if result.incomplete else ""
        payload.update(failed_step=step, error_message=(reason + (result.error or "Execution failed"))[:2000])
    return payload


class Journal:
    """The daemon writes one atomic document under its process and thread locks."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / "service-state.json"
        self.cancelled: set[str] = set()
        self.pending: dict[str, Any] | None = None
        self.history: list[dict[str, Any]] = []
        if self.path.exists():
            data = object_fields(read_json(self.path), {"cancelled", "pending", "history"}, set(), "service state")
            if not isinstance(data["cancelled"], list) or not isinstance(data["history"], list):
                raise ValidationError("Invalid service state")
            self.cancelled = {canonical_id(key, "run_id") for key in data["cancelled"]}
            self.history = data["history"]
            if data["pending"] is not None:
                self.pending = object_fields(data["pending"], {
                    "worker", "run_id", "simulation_id", "step", "status", "error", "results"
                }, set(), "pending report")
                canonical_id(self.pending["run_id"], "run_id")
                if self.pending["status"] not in ("results", "failed", "cancelled", "queued"):
                    raise ValidationError("Invalid pending status")

    def save(self) -> None:
        write_json(self.path, {
            "cancelled": sorted(self.cancelled), "pending": self.pending, "history": self.history,
        })

    def record(self, report: dict[str, Any], status: str) -> None:
        if status not in ("queued", "ownership_lost"):
            self.cancelled.discard(report["run_id"])
        self.history.append({
            **report, "status": status, "at": utc_now().isoformat(),
        })
        self.pending = None
        self.save()


def deliver(db: WorkerDatabase, report: dict[str, Any]) -> str:
    # Reuse the original worker name on restart. A different name cannot replay
    # an idempotent receipt even if the original transaction committed.
    run_id, worker = report["run_id"], report["worker"]
    try:
        if report["status"] == "results":
            return db.results(run_id, worker, report["results"])["status"]
        return db.update(run_id, worker, report["status"], report["step"], report["error"])["status"]
    except OwnershipLost:
        # A lost reply for a status-only update is also possible. Never turn
        # that uncertainty into an unconditional result upload or a new run.
        return "ownership_lost"
