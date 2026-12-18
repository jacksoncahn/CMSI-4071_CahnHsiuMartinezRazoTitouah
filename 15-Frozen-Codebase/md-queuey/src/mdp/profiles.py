"""Versioned, provisional protein-in-water profiles for GROMACS 2025.3.

Water capabilities were checked against the installed release's watermodels.dat
and water topologies. These engineering presets still need scientific review.
"""

from dataclasses import dataclass
from types import MappingProxyType


GENERATOR_VERSION = "1.1.0"
DEFAULTS_VERSION = "protein-water-poc-v1"
TARGET_GROMACS = "2025.3"


@dataclass(frozen=True)
class ForceFieldProfile:
    family: str
    version: str
    water_models: frozenset[str]
    flexible_water_models: frozenset[str]
    cutoff_nm: float
    switch_distance_nm: float | None
    vdw_modifier: str
    dispersion_correction: str


_AMBER_WATER = frozenset({"tip3p", "tip4p", "tip4pew", "tip5p", "spc", "spce"})
_CHARMM_WATER = frozenset({"tip3p", "tip4p", "tips3p", "tip5p", "spc", "spce"})
_OPLS_WATER = _AMBER_WATER | {"tip5pe"}
_AMBER = ForceFieldProfile("AMBER", "amber-poc-v1", _AMBER_WATER, _AMBER_WATER, 1.0, None, "Potential-shift", "EnerPres")
_CHARMM = ForceFieldProfile("CHARMM27", "charmm27-poc-v1", _CHARMM_WATER, _CHARMM_WATER, 1.2, 1.0, "Force-switch", "no")
_OPLS = ForceFieldProfile("OPLS-AA", "oplsaa-poc-v1", _OPLS_WATER, _AMBER_WATER, 1.0, None, "Potential-shift", "EnerPres")
PROFILES = MappingProxyType({
    **{name: _AMBER for name in ("amber03", "amber94", "amber96", "amber99", "amber99sb", "amber99sb-ildn", "ambergs")},
    "charmm27": _CHARMM,
    "oplsaa": _OPLS,
})

