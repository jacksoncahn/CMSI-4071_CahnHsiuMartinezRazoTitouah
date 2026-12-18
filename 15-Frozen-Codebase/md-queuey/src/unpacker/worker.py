"""Decode the JSON values returned by migration 007's worker functions."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .models import SimulationRecord
from .simulations import _parameters, _settings_json
from .validation import ValidationError, canonical_id, object_fields, parse_timestamp, positive_version, unpack_rows


_PENDING = {"run_id", "simulation_id", "simulation_version", "requested_at"}
_CLAIM = _PENDING | {
    "claimed_at", "sim_name", "simulation_created_at", "version_created_at", "is_complete", "settings",
}


def _run_reference(data: dict[str, Any]) -> dict[str, Any]:
    owner = data.get("owner_user_id")
    if owner is not None and (not isinstance(owner, str) or not owner.strip()):
        raise ValidationError("owner_user_id must be nonempty text when provided")
    return {
        "owner_user_id": owner,
        "run_id": canonical_id(data["run_id"], "run_id"),
        "simulation_id": canonical_id(data["simulation_id"], "simulation_id"),
        "simulation_version": positive_version(data["simulation_version"], "simulation_version"),
        "requested_at": parse_timestamp(data["requested_at"], "requested_at"),
    }


def _claim_fields(value: Any) -> dict[str, Any]:
    data = object_fields(value, _CLAIM, {"owner_user_id"}, "claimed simulation")
    if data["is_complete"] is not True:
        raise ValidationError("a claimed version must have is_complete true")
    return data


@dataclass(frozen=True)
class PendingSimulation:
    """Queue preview. This contains no settings or authority to run a job."""

    run_id: str
    simulation_id: str
    simulation_version: int
    requested_at: datetime
    owner_user_id: str | None = None

    @classmethod
    def from_dict(cls, value: Any) -> PendingSimulation:
        data = object_fields(value, _PENDING, {"owner_user_id"}, "pending simulation")
        return cls(**_run_reference(data))

    @classmethod
    def from_claim(cls, value: Any) -> PendingSimulation:
        """Check the actual reservation's identity before decoding runner settings."""
        return cls(**_run_reference(_claim_fields(value)))

    def to_dict(self) -> dict[str, Any]:
        return {
            **({"owner_user_id": self.owner_user_id} if self.owner_user_id is not None else {}),
            "run_id": self.run_id, "simulation_id": self.simulation_id,
            "simulation_version": self.simulation_version, "requested_at": self.requested_at.isoformat(),
        }


def unpack_pending_simulations(value: Any) -> list[PendingSimulation]:
    """Preserve the FIFO order returned by daemon_get_pending_simulations."""
    return unpack_rows(value, "pending_simulations", PendingSimulation.from_dict)


@dataclass(frozen=True)
class ClaimedSimulation:
    """One immutable version returned by daemon_claim_simulation."""

    run_id: str
    simulation_id: str
    simulation_version: int
    requested_at: datetime
    claimed_at: datetime
    sim_name: str
    simulation_created_at: datetime
    version_created_at: datetime
    is_complete: bool
    settings_json: str
    owner_user_id: str | None = None

    @classmethod
    def from_dict(cls, value: Any) -> ClaimedSimulation:
        data = _claim_fields(value)
        claim = cls(
            **_run_reference(data), sim_name=data["sim_name"], is_complete=data["is_complete"],
            claimed_at=parse_timestamp(data["claimed_at"], "claimed_at"),
            simulation_created_at=parse_timestamp(data["simulation_created_at"], "simulation_created_at"),
            version_created_at=parse_timestamp(data["version_created_at"], "version_created_at"),
            settings_json=_settings_json(data["settings"], claimed=True),
        )
        # Validate complete settings before exposing them to a worker. The
        # live simulation may already have changed since this version was queued.
        claim.to_simulation_record()
        return claim

    @property
    def settings(self) -> dict[str, Any]:
        return json.loads(self.settings_json)

    @property
    def parameters(self) -> dict[str, Any]:
        return _parameters(self.settings_json)

    def to_simulation_record(self) -> SimulationRecord:
        """Use the version timestamp and number for the pinned snapshot."""
        return SimulationRecord(
            id=self.simulation_id, sim_name=self.sim_name, created_at=self.simulation_created_at,
            updated_at=self.version_created_at, current_version=self.simulation_version,
            latest_run_id=self.run_id, source_status="running", is_complete=self.is_complete,
            settings_json=json.dumps(self.parameters),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            **({"owner_user_id": self.owner_user_id} if self.owner_user_id is not None else {}),
            "run_id": self.run_id, "simulation_id": self.simulation_id,
            "simulation_version": self.simulation_version, "requested_at": self.requested_at.isoformat(),
            "claimed_at": self.claimed_at.isoformat(), "sim_name": self.sim_name,
            "simulation_created_at": self.simulation_created_at.isoformat(),
            "version_created_at": self.version_created_at.isoformat(),
            "is_complete": self.is_complete, "settings": self.settings,
        }


def unpack_claim(value: Any) -> ClaimedSimulation | None:
    """SQL NULL means the claim found no pending run."""
    return None if value is None else ClaimedSimulation.from_dict(value)


def unpack_status_update(value: Any) -> dict[str, Any]:
    """Decode a heartbeat, failure, release or cancellation response."""
    data = object_fields(value, {"run_id", "status", "stop_requested"}, set(), "daemon_update_status")
    if data["status"] not in ("running", "failed", "queued", "cancelled"):
        raise ValidationError("unexpected daemon_update_status status")
    if type(data["stop_requested"]) is not bool:
        raise ValidationError("stop_requested must be a boolean")
    # This flag reflects the request *before* the update and can still be true
    # when the server turns a release into a cancellation.
    return {**data, "run_id": canonical_id(data["run_id"], "run_id")}


def unpack_result_receipt(value: Any) -> dict[str, Any]:
    data = object_fields(value, {"run_id", "status", "already_recorded"}, set(), "daemon_add_sim_results")
    if data["status"] not in ("finished", "failed"):
        raise ValidationError("unexpected daemon_add_sim_results status")
    if type(data["already_recorded"]) is not bool:
        raise ValidationError("already_recorded must be a boolean")
    return {**data, "run_id": canonical_id(data["run_id"], "run_id")}


def unpack_recovery(value: Any) -> dict[str, list[str]]:
    data = object_fields(value, {"requeued", "failed", "cancelled"}, set(), "daemon_recover_stale_runs")
    return {key: unpack_rows(ids, key, lambda value: canonical_id(value, "run_id")) for key, ids in data.items()}
