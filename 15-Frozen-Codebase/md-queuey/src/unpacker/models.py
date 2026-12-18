"""Unpack the mapped frontend JSON contract into validated simulation records."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .validation import ValidationError, _number, aware_utc, canonical_id, object_fields, parse_timestamp, positive_version
from .mdp_fields import MDP_SETTINGS, validate_mdp_value


SIMULATION_STATUSES = ("incomplete", "ready", "queued", "running", "finished", "failed")
LEGACY_STATUSES = ("paused", "running", "complete", "unknown")


def validate_view_status(status: str | None, complete: bool, latest_run_id: str | None,
                         stop_requested: bool | None) -> None:
    """Check the facts guaranteed by api.simulations, even after a subsequent edit."""
    if status not in SIMULATION_STATUSES:
        raise ValidationError("status must be a migration 007 simulation status")
    if status in ("queued", "running", "finished", "failed") and latest_run_id is None:
        raise ValidationError(f"latest_run_id is required for status {status}")
    if stop_requested is not None and type(stop_requested) is not bool:
        raise ValidationError("stop_requested must be a boolean")
    if stop_requested and status != "running":
        raise ValidationError("stop_requested can only be true for a running simulation")
    # Active runs can refer to a previous, complete version even if the current
    # simulation has since been edited into a draft.
    if status in ("ready", "incomplete") and complete != (status == "ready"):
        raise ValidationError("status disagrees with is_complete")


WATER_MODELS = frozenset({"SPC216", "tip3p", "TIPS3P", "tip4p", "tip4pew", "tip5p", "tip5pe", "spc", "spce", "None"})
_AMBER_WATER = frozenset({"None", "spc", "spce", "tip3p", "tip4p", "tip4pew", "tip5p"})
FORCE_FIELD_WATER = {
    "amber03": WATER_MODELS,
    **{name: _AMBER_WATER for name in ("amber94", "amber96", "amber99", "amber99sb", "amber99sb-ildn", "ambergs")},
    "charmm27": frozenset({"None", "tip3p", "tip4p", "TIPS3P", "tip5p", "spc", "spce"}),
    **{name: frozenset({"None", "spc", "spce"}) for name in ("gromos43a1", "gromos43a2", "gromos45a3", "gromos53a5", "gromos53a6", "gromos54a7")},
    "oplsaa": frozenset({"None", "tip4p", "tip4pew", "tip3p", "tip5p", "tip5pe", "spc", "spce"}),
}
ENUM_FIELDS = {
    "gromacsVersion": {"gmx", "gmx_mpi"},
    "forceField": set(FORCE_FIELD_WATER),
    "waterModel": WATER_MODELS,
    "boxType": {"cubic", "triclinic", "octahedron", "dodecahedron"},
    "positiveIon": {"NA"},
    "negativeIon": {"CL"},
    "solventGroup": {"SOL"},
    "equilibrationOptions": {"none", "nvt", "npt", "both"},
}
BOOL_FIELDS = {
    "cleanProtein", "neutralizeSystem", "useGpu", "enableMaxIonsWarning",
    "enableMaxMinimizationWarning", "enableMaxEquilibrationWarning", "enableRunSimulationWarning",
}
WARNING_FIELDS = {
    "maxIonWarnings", "maxMinimizationWarnings", "maxEquilibrationWarnings", "maxRunSimulationWarnings",
}
REQUIRED_SETTINGS = set(ENUM_FIELDS) | BOOL_FIELDS | WARNING_FIELDS | {
    "proteinId", "boxDistance", "ionConcentration", "verificationParams",
}
_METADATA_TEXT_LIMITS = {
    "entryId": 200, "title": 1000, "experimental_method": 200,
    "pdbx_database_id_DOI": 200, "citation_title": 1000,
    "initial_release_date": 50, "revision_date": 50,
}


def _validate_metadata(value: Any) -> None:
    required = set(_METADATA_TEXT_LIMITS) | {"deposited_atom_count", "molecular_weight", "pdbx_keywords"}
    data = object_fields(value, required, set(), "proteinMetadata")
    for key, limit in _METADATA_TEXT_LIMITS.items():
        item = data[key]
        if item is None and key != "entryId":
            continue
        if not isinstance(item, str) or len(item) > limit:
            raise ValidationError(f"proteinMetadata.{key} must be a string of at most {limit} characters")
    for key in ("deposited_atom_count", "molecular_weight"):
        if data[key] is not None:
            _number(data[key], f"proteinMetadata.{key}", integer=key == "deposited_atom_count")
    keywords = data["pdbx_keywords"]
    if not isinstance(keywords, list) or len(keywords) > 100 or any(not isinstance(k, str) for k in keywords):
        raise ValidationError("proteinMetadata.pdbx_keywords must be a list of at most 100 strings")
    if len(",".join(keywords)) > 10000:
        raise ValidationError("proteinMetadata.pdbx_keywords is too long")


def validate_settings(value: Any, *, complete: bool) -> None:
    required = REQUIRED_SETTINGS if complete else set()
    optional = {"proteinMetadata", *MDP_SETTINGS} if complete else REQUIRED_SETTINGS | {"proteinMetadata", *MDP_SETTINGS}
    data = object_fields(value, required, optional, "simulation_params")
    for key, item in data.items():
        # New columns are nullable and optional in historical snapshots. Keep
        # their types intact; generation validates effective MDP choices/ranges.
        if key in MDP_SETTINGS:
            validate_mdp_value(item, MDP_SETTINGS[key], "simulation_params." + key)
            continue
        if item is None:
            if not complete or key in WARNING_FIELDS | {"ionConcentration", "proteinMetadata"}:
                continue
            raise ValidationError(f"simulation_params.{key} cannot be null for a complete configuration")
        if key in ENUM_FIELDS:
            if not isinstance(item, str) or item not in ENUM_FIELDS[key]:
                raise ValidationError(f"simulation_params.{key} is not a supported choice")
        elif key in BOOL_FIELDS:
            if type(item) is not bool:
                raise ValidationError(f"simulation_params.{key} must be a boolean")
        elif key in WARNING_FIELDS:
            _number(item, key, integer=True)
        elif key in {"boxDistance", "ionConcentration"}:
            _number(item, key)
            if key == "boxDistance" and item <= 0:
                raise ValidationError("boxDistance must be positive")
        elif key == "proteinId":
            if not isinstance(item, str) or re.fullmatch(r"[1-9][A-Za-z0-9]{3}", item) is None:
                raise ValidationError("proteinId must be a four-character PDB ID, e.g. 1ABC")
        elif key == "verificationParams":
            verification = object_fields(item, {"temperature", "pressure", "system_volume"}, {"density"}, key)
            if any(type(v) is not bool for v in verification.values()):
                raise ValidationError("verificationParams values must be booleans")
        elif key == "proteinMetadata":
            _validate_metadata(item)
    force_field, water = data.get("forceField"), data.get("waterModel")
    if force_field and water and water not in FORCE_FIELD_WATER[force_field]:
        raise ValidationError(f"waterModel {water} is not supported with {force_field}")


@dataclass(frozen=True)
class SimulationRecord:
    id: str
    sim_name: str
    created_at: datetime
    updated_at: datetime
    source_status: str | None
    current_version: int
    is_complete: bool
    settings_json: str
    # The public table exposes ownership. The API view exposes run state instead.
    owner_user_id: str | None = None
    latest_run_id: str | None = None
    stop_requested: bool | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", canonical_id(self.id))
        if self.owner_user_id is not None and not isinstance(self.owner_user_id, str):
            raise ValidationError("ownerUserId must be a string")
        if not isinstance(self.sim_name, str) or re.fullmatch(r"[A-Za-z0-9 _.-]{1,100}", self.sim_name) is None:
            raise ValidationError("simName must contain 1-100 letters, numbers, spaces, periods, underscores or hyphens")
        object.__setattr__(self, "created_at", aware_utc(self.created_at, "created_at"))
        object.__setattr__(self, "updated_at", aware_utc(self.updated_at, "updated_at"))
        if self.latest_run_id is not None:
            object.__setattr__(self, "latest_run_id", canonical_id(self.latest_run_id, "latestRunId"))
        positive_version(self.current_version, "currentVersion")
        if type(self.is_complete) is not bool:
            raise ValidationError("isComplete must be a boolean")
        if self.owner_user_id is not None:
            if self.latest_run_id is not None or self.stop_requested is not None:
                raise ValidationError("ownerUserId cannot be combined with API run metadata")
            if self.source_status is not None and self.source_status not in LEGACY_STATUSES:
                raise ValidationError("only legacy public exports include status")
        elif self._has_view_status:
            validate_view_status(self.source_status, self.is_complete, self.latest_run_id, self.stop_requested)
        try:
            settings = json.loads(self.settings_json)
        except (TypeError, ValueError) as exc:
            raise ValidationError("simulation_params must be valid JSON") from exc
        validate_settings(settings, complete=self.is_complete)
        object.__setattr__(self, "settings_json", json.dumps(settings, sort_keys=True, allow_nan=False))

    @property
    def _has_view_status(self) -> bool:
        # Pre-007 mapped records could also say 'running', without a run ID.
        return (self.source_status not in LEGACY_STATUSES
                or self.latest_run_id is not None or self.stop_requested is not None)

    @property
    def parameters(self) -> dict[str, Any]:
        # Return a copy: queued snapshots must not change under the scheduler.
        return json.loads(self.settings_json)

    @classmethod
    def from_dict(cls, value: Any) -> SimulationRecord:
        data = object_fields(value, {
            "id", "simName", "created_at", "updated_at", "currentVersion", "isComplete", "simulation_params",
        }, {"status", "ownerUserId", "latestRunId", "stopRequested"}, "simulation")
        if "ownerUserId" in data and not isinstance(data["ownerUserId"], str):
            raise ValidationError("ownerUserId must be a string")
        if "status" in data and not isinstance(data["status"], str):
            raise ValidationError("status must be a string")
        if "stopRequested" in data and type(data["stopRequested"]) is not bool:
            raise ValidationError("stopRequested must be a boolean")
        if "latestRunId" in data:
            if "ownerUserId" in data:
                raise ValidationError("ownerUserId cannot be combined with latestRunId")
            if data["latestRunId"] is None and data.get("status") not in ("ready", "incomplete"):
                raise ValidationError("latestRunId can only be null for ready or incomplete simulations")
        return cls(
            id=data["id"], sim_name=data["simName"],
            created_at=parse_timestamp(data["created_at"], "created_at"),
            updated_at=parse_timestamp(data["updated_at"], "updated_at"),
            source_status=data.get("status"), current_version=data["currentVersion"],
            is_complete=data["isComplete"], settings_json=json.dumps(data["simulation_params"]),
            owner_user_id=data.get("ownerUserId"),
            latest_run_id=data.get("latestRunId"), stop_requested=data.get("stopRequested"),
        )

    def to_dict(self) -> dict[str, Any]:
        data = {
            "id": self.id, "simName": self.sim_name, "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "currentVersion": self.current_version, "isComplete": self.is_complete,
            "simulation_params": self.parameters,
        }
        if self.source_status is not None:
            data["status"] = self.source_status
        if self.owner_user_id is not None:
            data["ownerUserId"] = self.owner_user_id
        elif self._has_view_status:
            data["latestRunId"] = self.latest_run_id
            if self.stop_requested is not None:
                data["stopRequested"] = self.stop_requested
        return data
