"""Typed options and daemon-owned limits, independent of database columns."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from decimal import Decimal
import math
from typing import Any

from ..unpacker.validation import ValidationError, object_fields


def positive_decimal(value: Any, name: str) -> Decimal:
    # bool is an int in Python, but never a numerical simulation setting.
    if type(value) not in (int, float):
        raise ValidationError(f"{name} must be a finite positive number")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValidationError(f"{name} must be a finite positive number")
    number = Decimal(str(value))
    if not number.is_finite() or number <= 0:
        raise ValidationError(f"{name} must be a finite positive number")
    return number


@dataclass(frozen=True)
class GenerationLimits:
    """Only trusted daemon code may supply a different policy; never job JSON."""

    max_total_steps: int = 5_000_000
    min_output_interval_ps: float = 1.0

    def __post_init__(self) -> None:
        if type(self.max_total_steps) is not int or not 1 <= self.max_total_steps <= 2_147_483_647:
            raise ValidationError("max_total_steps must be an integer between 1 and 2147483647")
        positive_decimal(self.min_output_interval_ps, "min_output_interval_ps")


@dataclass(frozen=True)
class MdpOptions:
    """Public option names include units; omitted cutoff values use the profile.

    from_dict rejects explicit nulls, including for profile-derived cutoffs.
    Defaults belong to DEFAULTS_VERSION in profiles.py.
    """

    temperatureK: float = 300.0
    pressureBar: float = 1.0
    nvtDurationPs: float = 100.0
    nptDurationPs: float = 100.0
    productionDurationNs: float = 1.0
    frameIntervalPs: float = 10.0
    energyIntervalPs: float = 10.0
    logIntervalPs: float = 10.0
    timeStepFs: float = 2.0
    constraints: str = "h-bonds"
    minimizationAlgorithm: str = "steep"
    minimizationTolerance: float = 1000.0
    minimizationMaxSteps: int = 50_000
    thermostat: str = "V-rescale"
    thermostatTauPs: float = 0.1
    barostat: str = "C-rescale"
    barostatTauPs: float = 2.0
    compressibilityBarInverse: float = 4.5e-5
    restrainProtein: bool = True
    cutoffNm: float | None = None
    switchDistanceNm: float | None = None

    def __post_init__(self) -> None:
        choices = {
            "constraints": {"none", "h-bonds", "all-bonds"},
            "minimizationAlgorithm": {"steep", "cg"},
            "thermostat": {"V-rescale", "Nose-Hoover"},
            "barostat": {"C-rescale", "Parrinello-Rahman"},
        }
        for name, allowed in choices.items():
            value = getattr(self, name)
            if not isinstance(value, str) or value not in allowed:
                raise ValidationError(f"{name} must be one of: {', '.join(sorted(allowed))}")
        if type(self.restrainProtein) is not bool:
            raise ValidationError("restrainProtein must be a boolean")
        if type(self.minimizationMaxSteps) is not int or self.minimizationMaxSteps < 1:
            raise ValidationError("minimizationMaxSteps must be a positive integer")
        for field in fields(self):
            if field.name in {*choices, "restrainProtein", "minimizationMaxSteps"}:
                continue
            value = getattr(self, field.name)
            if value is None and field.name in {"cutoffNm", "switchDistanceNm"}:
                continue
            positive_decimal(value, field.name)
        maximum = 1 if self.constraints == "none" else 2
        if positive_decimal(self.timeStepFs, "timeStepFs") > maximum:
            raise ValidationError(f"timeStepFs must not exceed {maximum} fs with constraints={self.constraints}")

    @classmethod
    def from_dict(cls, value: Any) -> MdpOptions:
        data = object_fields(value, set(), {field.name for field in fields(cls)}, "mdp_options")
        for name, item in data.items():
            if item is None:
                raise ValidationError(f"mdp_options.{name} cannot be null; omit it to use its default")
        return cls(**data)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

