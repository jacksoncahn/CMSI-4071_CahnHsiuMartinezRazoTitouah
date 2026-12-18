"""Read migration 007 run history and results independently of saved settings."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .validation import ValidationError, _number, canonical_id, object_fields, parse_timestamp, positive_version, unpack_rows


_RUN_STATUSES = ("queued", "running", "finished", "failed", "cancelled")
_RUN_TIMES = ("claimed_at", "heartbeat_at", "finished_at", "stop_requested_at", "acknowledged_at")
_METRICS = (
    "simulated_time_ps", "final_potential_energy_kj_mol", "average_temperature_k",
    "average_pressure_bar", "average_density_kg_m3",
)


def _text(data: dict[str, Any], key: str, limit: int, pattern: str | None = None) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit or (pattern and not re.fullmatch(pattern, value)):
        raise ValidationError(f"invalid {key}")
    return value


@dataclass(frozen=True)
class SimulationRunRow:
    id: str
    simulation_id: str
    simulation_version: int
    status: str
    requested_at: datetime
    attempts: int
    claimed_at: datetime | None
    heartbeat_at: datetime | None
    current_step: str | None
    finished_at: datetime | None
    error_message: str | None
    stop_requested_at: datetime | None
    acknowledged_at: datetime | None
    claimed_by: str | None
    _public: bool

    @classmethod
    def from_dict(cls, value: Any) -> SimulationRunRow:
        data = object_fields(value, {
            "id", "simulation_id", "simulation_version", "status", "requested_at", "attempts",
        }, {*_RUN_TIMES, "current_step", "error_message", "claimed_by"}, "simulation_runs row")
        status = data["status"]
        if status not in _RUN_STATUSES:
            raise ValidationError("invalid simulation_runs status")
        if type(data["attempts"]) is not int or data["attempts"] < 0:
            raise ValidationError("attempts must be a nonnegative integer")
        times = {key: parse_timestamp(data[key], key) if data.get(key) is not None else None for key in _RUN_TIMES}
        claimed = times["claimed_at"] is not None
        if (status == "queued" and claimed) or (status in ("running", "finished", "failed") and not claimed):
            raise ValidationError("claimed_at disagrees with run status")
        if (times["finished_at"] is not None) != (status in ("finished", "failed", "cancelled")):
            raise ValidationError("finished_at disagrees with run status")
        if times["stop_requested_at"] is not None and not claimed:
            raise ValidationError("stop_requested_at requires a claimed run")
        if times["acknowledged_at"] is not None and status not in ("finished", "failed"):
            raise ValidationError("acknowledged_at requires a finished or failed run")
        # The API view deliberately omits the worker name.
        public = "claimed_by" in data
        worker = _text(data, "claimed_by", 64, r"[A-Za-z0-9_.-]+")
        if public and (worker is not None) != claimed:
            raise ValidationError("claimed_by and claimed_at must be set together")
        return cls(
            id=canonical_id(data["id"], "id"), simulation_id=canonical_id(data["simulation_id"], "simulation_id"),
            simulation_version=positive_version(data["simulation_version"], "simulation_version"),
            status=status, attempts=data["attempts"],
            requested_at=parse_timestamp(data["requested_at"], "requested_at"), **times,
            current_step=_text(data, "current_step", 50, r"[a-z0-9_-]+"),
            error_message=_text(data, "error_message", 2000), claimed_by=worker, _public=public,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "simulation_id": self.simulation_id, "simulation_version": self.simulation_version,
            "status": self.status, "requested_at": self.requested_at.isoformat(), "attempts": self.attempts,
            "current_step": self.current_step, "error_message": self.error_message,
            **{key: getattr(self, key).isoformat() if getattr(self, key) else None for key in _RUN_TIMES},
            **({"claimed_by": self.claimed_by} if self._public else {}),
        }


@dataclass(frozen=True)
class SimulationResultRow:
    run_id: str
    simulation_id: str
    simulation_version: int
    exit_code: int
    started_at: datetime
    finished_at: datetime
    runtime_seconds: float
    recorded_at: datetime
    failed_step: str | None
    gromacs_version: str | None
    simulated_time_ps: float | None
    final_potential_energy_kj_mol: float | None
    average_temperature_k: float | None
    average_pressure_bar: float | None
    average_density_kg_m3: float | None
    log_tail: str | None
    _summary_json: str

    @classmethod
    def from_dict(cls, value: Any) -> SimulationResultRow:
        data = object_fields(value, {
            "run_id", "simulation_id", "simulation_version", "exit_code", "started_at", "finished_at",
            "runtime_seconds", "recorded_at", "summary",
        }, {*_METRICS, "failed_step", "gromacs_version", "log_tail"}, "simulation_results row")
        _number(data["exit_code"], "exit_code", integer=True)
        _number(data["runtime_seconds"], "runtime_seconds")
        started = parse_timestamp(data["started_at"], "started_at")
        finished = parse_timestamp(data["finished_at"], "finished_at")
        if finished < started or data["runtime_seconds"] != (finished - started).total_seconds():
            raise ValidationError("runtime_seconds must match the nonnegative elapsed time")
        if data["exit_code"] == 0 and data.get("failed_step") is not None:
            raise ValidationError("failed_step must be null on success")
        for key in _METRICS:
            if data.get(key) is None:
                continue
            _number(data[key], key)
            if key in ("average_temperature_k", "average_density_kg_m3") and data[key] <= 0:
                raise ValidationError(f"{key} must be positive")
            if key == "simulated_time_ps" and data[key] < 0:
                raise ValidationError("simulated_time_ps cannot be negative")
        if not isinstance(data["summary"], dict):
            raise ValidationError("summary must be a JSON object")
        try:
            summary = json.dumps(data["summary"], sort_keys=True, allow_nan=False)
        except (ValueError, TypeError) as exc:
            raise ValidationError("summary must contain valid JSON") from exc
        return cls(
            run_id=canonical_id(data["run_id"], "run_id"), simulation_id=canonical_id(data["simulation_id"], "simulation_id"),
            simulation_version=positive_version(data["simulation_version"], "simulation_version"),
            exit_code=data["exit_code"],
            started_at=started, finished_at=finished, runtime_seconds=data["runtime_seconds"],
            recorded_at=parse_timestamp(data["recorded_at"], "recorded_at"),
            failed_step=_text(data, "failed_step", 50, r"[a-z0-9_-]+"),
            gromacs_version=_text(data, "gromacs_version", 50, r"[A-Za-z0-9 ._+()-]+"),
            log_tail=_text(data, "log_tail", 20000), _summary_json=summary,
            **{key: data.get(key) for key in _METRICS},
        )

    @property
    def summary(self) -> dict[str, Any]:
        return json.loads(self._summary_json)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id, "simulation_id": self.simulation_id, "simulation_version": self.simulation_version,
            "exit_code": self.exit_code, "started_at": self.started_at.isoformat(), "finished_at": self.finished_at.isoformat(),
            "runtime_seconds": self.runtime_seconds, "recorded_at": self.recorded_at.isoformat(),
            "failed_step": self.failed_step, "gromacs_version": self.gromacs_version,
            "summary": self.summary, "log_tail": self.log_tail, **{key: getattr(self, key) for key in _METRICS},
        }


def unpack_simulation_runs(value: Any) -> list[SimulationRunRow]:
    return unpack_rows(value, "simulation_runs", SimulationRunRow.from_dict)


def unpack_simulation_results(value: Any) -> list[SimulationResultRow]:
    return unpack_rows(value, "simulation_results", SimulationResultRow.from_dict)
