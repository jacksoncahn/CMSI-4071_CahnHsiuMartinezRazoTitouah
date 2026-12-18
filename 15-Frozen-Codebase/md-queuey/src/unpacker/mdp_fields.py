"""Persisted MDP column types and their settings/generator names.

The simulations schema permits null for all these fields in drafts. Keep row
type validation separate from the generator's physical/algorithm constraints.
"""

from types import MappingProxyType
from typing import Any, NamedTuple

from .validation import ValidationError, _number


class MdpField(NamedTuple):
    setting: str
    option: str
    kind: str


MDP_FIELDS = MappingProxyType({
    "temperature_k": MdpField("temperatureK", "temperatureK", "number"),
    "pressure_bar": MdpField("pressureBar", "pressureBar", "number"),
    "nvt_length_ps": MdpField("nvtLengthPs", "nvtDurationPs", "number"),
    "npt_length_ps": MdpField("nptLengthPs", "nptDurationPs", "number"),
    "production_length_ns": MdpField("productionLengthNs", "productionDurationNs", "number"),
    "frame_interval_ps": MdpField("frameIntervalPs", "frameIntervalPs", "number"),
    "time_step_fs": MdpField("timeStepFs", "timeStepFs", "number"),
    "bond_constraints": MdpField("bondConstraints", "constraints", "text"),
    "minimization_algorithm": MdpField("minimizationAlgorithm", "minimizationAlgorithm", "text"),
    "minimization_force_tolerance": MdpField("minimizationForceTolerance", "minimizationTolerance", "number"),
    "minimization_max_steps": MdpField("minimizationMaxSteps", "minimizationMaxSteps", "integer"),
    "thermostat": MdpField("thermostat", "thermostat", "text"),
    "thermostat_tau_ps": MdpField("thermostatTauPs", "thermostatTauPs", "number"),
    "barostat": MdpField("barostat", "barostat", "text"),
    "barostat_tau_ps": MdpField("barostatTauPs", "barostatTauPs", "number"),
    "compressibility": MdpField("compressibility", "compressibilityBarInverse", "number"),
    "restrain_protein": MdpField("restrainProtein", "restrainProtein", "boolean"),
    "energy_interval_ps": MdpField("energyIntervalPs", "energyIntervalPs", "number"),
    "cutoff_nm": MdpField("cutoffNm", "cutoffNm", "number"),
})
MDP_SETTING_COLUMNS = MappingProxyType({column: field.setting for column, field in MDP_FIELDS.items()})
MDP_SETTINGS = MappingProxyType({field.setting: field for field in MDP_FIELDS.values()})


def validate_mdp_value(value: Any, field: MdpField, name: str) -> None:
    """Validate one nullable saved column/setting without filling in a default."""
    if value is None:
        return
    if field.kind in {"number", "integer"}:
        _number(value, name, integer=field.kind == "integer")
    elif field.kind == "boolean":
        if type(value) is not bool:
            raise ValidationError(f"{name} must be a boolean or null")
    elif not isinstance(value, str):
        raise ValidationError(f"{name} must be a string or null")
