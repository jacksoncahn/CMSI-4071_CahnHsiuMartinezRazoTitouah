"""Unpack public.simulations exports and api.simulations view rows."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .models import SimulationRecord, validate_view_status
from .mdp_fields import MDP_FIELDS, MDP_SETTING_COLUMNS, validate_mdp_value
from .validation import (
    ValidationError, _number, aware_utc, canonical_id, object_fields, parse_timestamp, positive_version, unpack_rows,
)


_SETTING_COLUMNS = {
    "gromacs_version": "gromacsVersion",
    "protein_id": "proteinId",
    "clean_protein": "cleanProtein",
    "force_field": "forceField",
    "water_model": "waterModel",
    "box_type": "boxType",
    "box_distance": "boxDistance",
    "positive_ion": "positiveIon",
    "negative_ion": "negativeIon",
    "solvent_group": "solventGroup",
    "ion_concentration": "ionConcentration",
    "neutralize_system": "neutralizeSystem",
    "use_gpu": "useGpu",
    "equilibration_options": "equilibrationOptions",
    "enable_max_ions_warning": "enableMaxIonsWarning",
    "max_ion_warnings": "maxIonWarnings",
    "enable_max_minimization_warning": "enableMaxMinimizationWarning",
    "max_minimization_warnings": "maxMinimizationWarnings",
    "enable_max_equilibration_warning": "enableMaxEquilibrationWarning",
    "max_equilibration_warnings": "maxEquilibrationWarnings",
    "enable_run_simulation_warning": "enableRunSimulationWarning",
    "max_run_simulation_warnings": "maxRunSimulationWarnings",
    **MDP_SETTING_COLUMNS,
}
_METADATA_COLUMNS = {
    "protein_metadata_entry_id": "entryId",
    "protein_metadata_title": "title",
    "protein_metadata_deposited_atom_count": "deposited_atom_count",
    "protein_metadata_experimental_method": "experimental_method",
    "protein_metadata_molecular_weight": "molecular_weight",
    "protein_metadata_pdbx_database_id_doi": "pdbx_database_id_DOI",
    "protein_metadata_citation_title": "citation_title",
    "protein_metadata_pdbx_keywords": "pdbx_keywords",
    "protein_metadata_initial_release_date": "initial_release_date",
    "protein_metadata_revision_date": "revision_date",
}
_VERIFICATION_COLUMNS = {
    "verification_temperature": "temperature",
    "verification_pressure": "pressure",
    "verification_system_volume": "system_volume",
    "verification_density": "density",
}
_PARAMETER_COLUMNS = set(_SETTING_COLUMNS) | set(_METADATA_COLUMNS) | set(_VERIFICATION_COLUMNS)
# Migration 006 generates is_complete from these fields on both tables.
_COMPLETE_COLUMNS = _PARAMETER_COLUMNS - set(_METADATA_COLUMNS) - {
    "verification_density", "cutoff_nm", "ion_concentration", "max_ion_warnings",
    "max_minimization_warnings", "max_equilibration_warnings", "max_run_simulation_warnings",
}
_COMMON_COLUMNS = {"id", "sim_name", "current_version", "created_at", "updated_at"}
_VIEW_COLUMNS = {"status", "latest_run_id", "stop_requested"}
_INTEGER_COLUMNS = {
    "protein_metadata_deposited_atom_count", "max_ion_warnings", "max_minimization_warnings",
    "max_equilibration_warnings", "max_run_simulation_warnings",
}
_NUMBER_COLUMNS = {"protein_metadata_molecular_weight", "box_distance", "ion_concentration"}
_BOOLEAN_COLUMNS = {
    "clean_protein", "neutralize_system", "use_gpu", "enable_max_ions_warning",
    "enable_max_minimization_warning", "enable_max_equilibration_warning", "enable_run_simulation_warning",
    "is_complete", *_VERIFICATION_COLUMNS,
}
_ARRAY_COLUMNS = {"protein_metadata_pdbx_keywords"}


def _validate_nullable_column(column: str, value: Any) -> None:
    if value is None:
        return
    if column in MDP_FIELDS:
        validate_mdp_value(value, MDP_FIELDS[column], column)
    elif column in _BOOLEAN_COLUMNS:
        if type(value) is not bool:
            raise ValidationError(f"{column} must be a boolean or null")
    elif column in _INTEGER_COLUMNS | _NUMBER_COLUMNS:
        _number(value, column, integer=column in _INTEGER_COLUMNS)
    elif column in _ARRAY_COLUMNS:
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise ValidationError(f"{column} must be a list of strings or null")
    elif not isinstance(value, str):
        raise ValidationError(f"{column} must be a string or null")


def _settings_json(settings: Any, *, claimed: bool = False) -> str:
    """Validate raw columns before JSON encoding can coerce any Python values."""
    data = object_fields(settings, set(), _PARAMETER_COLUMNS, "simulation settings")
    normalized = {column: data.get(column) for column in _PARAMETER_COLUMNS}
    for column, value in normalized.items():
        _validate_nullable_column(column, value)
    if claimed:
        # Check before mapping null verification flags to false.
        missing = sorted(key for key in _COMPLETE_COLUMNS if normalized[key] is None)
        if missing:
            raise ValidationError("claimed settings missing required values: " + ", ".join(missing))
    return json.dumps(normalized, sort_keys=True, allow_nan=False)


def _parameters(settings_json: str) -> dict[str, Any]:
    """Apply rowToSettings to a fresh copy of flat or pinned settings."""
    row = json.loads(settings_json)
    settings = {target: row[column] for column, target in _SETTING_COLUMNS.items()}
    settings["proteinMetadata"] = None
    if row["protein_metadata_entry_id"] is not None:
        metadata = {target: row[column] for column, target in _METADATA_COLUMNS.items()}
        if metadata["pdbx_keywords"] is None:
            metadata["pdbx_keywords"] = []
        settings["proteinMetadata"] = metadata
    verification = {target: row[column] for column, target in _VERIFICATION_COLUMNS.items()}
    settings["verificationParams"] = (
        {key: False if value is None else value for key, value in verification.items()}
        if any(value is not None for value in verification.values()) else None
    )
    return settings


@dataclass(frozen=True)
class SimulationRow:
    """An immutable simulations row, distinct from a job submission.

    Database column types and nullability are validated here. Execution settings
    are validated by SimulationRecord when explicitly converting a snapshot.
    """

    id: str
    owner_user_id: str | None
    status: str | None
    current_version: int
    sim_name: str
    created_at: datetime
    updated_at: datetime
    is_complete: bool | None
    settings_json: str
    latest_run_id: str | None = None
    stop_requested: bool | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", canonical_id(self.id))
        if not isinstance(self.sim_name, str):
            raise ValidationError("sim_name must be a string")
        if self.owner_user_id is None:
            if self.latest_run_id is not None:
                object.__setattr__(self, "latest_run_id", canonical_id(self.latest_run_id, "latest_run_id"))
            if type(self.is_complete) is not bool:
                raise ValidationError("is_complete must be a boolean for api.simulations")
            validate_view_status(self.status, self.is_complete, self.latest_run_id, self.stop_requested)
        else:
            if not isinstance(self.owner_user_id, str):
                raise ValidationError("owner_user_id must be a string")
            if self.status is not None and not isinstance(self.status, str):
                raise ValidationError("status must be a string")
            if self.latest_run_id is not None or self.stop_requested is not None:
                raise ValidationError("public.simulations does not contain run metadata")
        positive_version(self.current_version, "current_version")
        for field in ("created_at", "updated_at"):
            object.__setattr__(self, field, aware_utc(getattr(self, field), field))
        _validate_nullable_column("is_complete", self.is_complete)
        try:
            settings = json.loads(self.settings_json)
        except (TypeError, ValueError) as exc:
            raise ValidationError("simulation settings must be valid JSON") from exc
        object.__setattr__(self, "settings_json", _settings_json(settings))

    @classmethod
    def from_dict(cls, value: Any) -> SimulationRow:
        """Read a flat row; omitted nullable columns are treated as null."""
        data = object_fields(value, _COMMON_COLUMNS,
                             _PARAMETER_COLUMNS | _VIEW_COLUMNS | {"is_complete", "owner_user_id"}, "simulations row")
        if "owner_user_id" in data:
            if not isinstance(data["owner_user_id"], str):
                raise ValidationError("owner_user_id must be a string")
            if "latest_run_id" in data or "stop_requested" in data:
                raise ValidationError("owner_user_id is not exposed alongside API run metadata")
            # Older local exports and persisted queue snapshots still have status.
            if "status" in data and not isinstance(data["status"], str):
                raise ValidationError("status must be a string")
        else:
            if "latest_run_id" not in data and "stop_requested" not in data:
                raise ValidationError("expected owner_user_id or api.simulations run metadata")
            if "stop_requested" in data and type(data["stop_requested"]) is not bool:
                raise ValidationError("stop_requested must be a boolean")
        return cls(
            id=data["id"], owner_user_id=data.get("owner_user_id"), status=data.get("status"),
            current_version=data["current_version"],
            sim_name=data["sim_name"], created_at=parse_timestamp(data["created_at"], "created_at"),
            updated_at=parse_timestamp(data["updated_at"], "updated_at"),
            is_complete=data.get("is_complete"),
            settings_json=_settings_json({column: data.get(column) for column in _PARAMETER_COLUMNS}),
            latest_run_id=data.get("latest_run_id"), stop_requested=data.get("stop_requested"),
        )

    @property
    def parameters(self) -> dict[str, Any]:
        """Return camelCase settings, including nullable saved MDP choices.

        The original nullable database values remain available through to_dict.
        """
        return _parameters(self.settings_json)

    def to_dict(self) -> dict[str, Any]:
        """Preserve the source shape, including absent versus false stop flags."""
        data = {
            "id": self.id,
            "current_version": self.current_version, "updated_at": self.updated_at.isoformat(),
            "sim_name": self.sim_name, "created_at": self.created_at.isoformat(),
            **json.loads(self.settings_json), "is_complete": self.is_complete,
        }
        if self.owner_user_id is not None:
            data["owner_user_id"] = self.owner_user_id
        else:
            data["latest_run_id"] = self.latest_run_id
            if self.stop_requested is not None:
                data["stop_requested"] = self.stop_requested
        if self.status is not None:
            data["status"] = self.status
        return data

    def to_simulation_record(self) -> SimulationRecord:
        """Validate executable settings, retaining this row's identity and metadata."""
        if self.is_complete is None:
            raise ValidationError("is_complete must be a boolean to build a simulation record")
        return SimulationRecord(
            id=self.id, owner_user_id=self.owner_user_id, sim_name=self.sim_name,
            created_at=self.created_at, updated_at=self.updated_at,
            source_status=self.status, current_version=self.current_version,
            latest_run_id=self.latest_run_id, stop_requested=self.stop_requested,
            is_complete=self.is_complete, settings_json=json.dumps(self.parameters),
        )


def unpack_simulations(value: Any) -> list[SimulationRow]:
    """Read an exported JSON array or list_simulations response, preserving order."""
    return unpack_rows(value, "simulations", SimulationRow.from_dict)
