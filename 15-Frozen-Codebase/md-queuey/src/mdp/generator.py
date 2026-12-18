"""Pure, deterministic MDP generation. No files, subprocesses, or network I/O."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from math import gcd
from types import MappingProxyType
from typing import Any, Mapping

from .models import GenerationLimits, MdpOptions, positive_decimal
from .profiles import DEFAULTS_VERSION, GENERATOR_VERSION, PROFILES, TARGET_GROMACS
from ..unpacker.models import REQUIRED_SETTINGS
from ..unpacker.mdp_fields import MDP_SETTINGS, validate_mdp_value
from ..unpacker.validation import ValidationError, object_fields


@dataclass(frozen=True)
class MdpBundle:
    files: Mapping[str, str]
    _metadata_json: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "files", MappingProxyType(dict(self.files)))

    @property
    def metadata(self) -> dict[str, Any]:
        """An independent copy of resolved settings, versions, and warnings."""
        return json.loads(self._metadata_json)

    @property
    def resolved_settings(self) -> dict[str, Any]:
        return self.metadata["resolved_settings"]

    @property
    def defaulted_fields(self) -> tuple[str, ...]:
        return tuple(self.metadata["defaulted_fields"])

    @property
    def warnings(self) -> tuple[str, ...]:
        return tuple(self.metadata["warnings"])

    def to_dict(self) -> dict[str, Any]:
        return {**self.metadata, "files": dict(self.files)}


def _format(value: Any) -> str:
    if type(value) is int:
        return str(value)
    if isinstance(value, (Decimal, float)):
        number = Decimal(str(value))
        # Preserve all input decimal digits independent of the caller's context.
        with localcontext() as context:
            context.prec = max(28, len(number.as_tuple().digits))
            return str(number.normalize()).lower()
    return str(value)


def _steps(value: Fraction, dt: Fraction, name: str) -> int:
    count = value / dt
    if count.denominator != 1:
        raise ValidationError(f"{name} must be an exact integer multiple of timeStepFs")
    return count.numerator


def generate_mdp(settings: dict[str, Any], mdp_options: dict[str, Any] | None = None, *,
                 limits: GenerationLimits = GenerationLimits()) -> MdpBundle:
    """Generate active-stage MDP files from unpacked settings and MDP overrides.

    Saved non-null MDP settings supply the base choices. Explicit mdp_options
    override them; missing/null saved values use versioned defaults. Resource
    policy remains daemon-owned. Verification flags do not become directives.
    """
    selection = object_fields(settings, {"forceField", "waterModel", "equilibrationOptions"},
                              REQUIRED_SETTINGS | {"proteinMetadata", *MDP_SETTINGS}, "settings")
    if not isinstance(limits, GenerationLimits):
        raise ValidationError("limits must be a daemon-owned GenerationLimits instance")
    force_field, water, equilibration = (selection[key] for key in ("forceField", "waterModel", "equilibrationOptions"))
    if isinstance(force_field, str) and force_field.startswith("gromos"):
        raise ValidationError("GROMOS generation is deferred pending review of modern cutoff compatibility")
    if not isinstance(force_field, str) or force_field not in PROFILES:
        raise ValidationError("forceField must select a supported built-in AMBER, OPLS-AA, or CHARMM27 profile")
    profile = PROFILES[force_field]
    # The existing frontend uses this spelling; GROMACS uses lower case.
    if water == "TIPS3P":
        water = "tips3p"
    if not isinstance(water, str) or water not in profile.water_models:
        raise ValidationError(f"waterModel is not supported with {force_field}; vacuum and coordinate-template names are not water models")
    if not isinstance(equilibration, str) or equilibration not in {"both", "nvt", "npt", "none"}:
        raise ValidationError("equilibrationOptions must explicitly select both, nvt, npt, or none")
    overrides = {} if mdp_options is None else mdp_options
    if not isinstance(overrides, dict):
        raise ValidationError("mdp_options must be a JSON object")
    effective = {}
    sources = {}
    coupling_names = {name.casefold(): name for name in ("V-rescale", "Nose-Hoover", "C-rescale", "Parrinello-Rahman")}
    for name, field in MDP_SETTINGS.items():
        value = selection.get(name)
        validate_mdp_value(value, field, "settings." + name)
        if value is not None:
            # Persisted GROMACS coupling names may use lowercase spelling. Raw
            # rows remain unchanged; generation emits the canonical names.
            if name in {"thermostat", "barostat"}:
                value = coupling_names.get(value.casefold(), value)
            effective[field.option] = value
            sources[field.option] = "settings." + name
    effective.update(overrides)
    sources.update({name: "mdp_options." + name for name in overrides})
    # Neon has one interval for energy and log output. An explicit legacy
    # logIntervalPs override can still opt out of that linkage for a local run.
    if "energyIntervalPs" in effective and "logIntervalPs" not in overrides:
        effective["logIntervalPs"] = effective["energyIntervalPs"]
        sources["logIntervalPs"] = sources["energyIntervalPs"]
    options = MdpOptions.from_dict(effective)
    resolved = options.to_dict()
    defaulted = sorted(set(resolved) - effective.keys())
    sources.update({name: "default" for name in defaulted})
    if options.minimizationAlgorithm == "cg" and water not in profile.flexible_water_models:
        raise ValidationError(f"cg minimization requires a supported flexible-water topology; {force_field}/{water} does not provide one")
    cutoff = profile.cutoff_nm if options.cutoffNm is None else options.cutoffNm
    switch = profile.switch_distance_nm if options.switchDistanceNm is None else options.switchDistanceNm
    if profile.switch_distance_nm is None and options.switchDistanceNm is not None:
        raise ValidationError("switchDistanceNm is only supported by the CHARMM27 force-switch profile")
    if switch is not None and positive_decimal(switch, "switchDistanceNm") >= positive_decimal(cutoff, "cutoffNm"):
        raise ValidationError("switchDistanceNm must be less than cutoffNm")
    resolved.update(cutoffNm=cutoff, switchDistanceNm=switch)
    warnings = ["Provisional protein-in-water defaults, limits, and force-field presets require scientific review."]
    if cutoff != profile.cutoff_nm or switch != profile.switch_distance_nm:
        warnings.append("Cutoff override differs from the force-field profile; review its physical suitability.")
    if options.barostat == "Parrinello-Rahman":
        warnings.append("Parrinello-Rahman can produce large pressure oscillations when the starting system is not equilibrated.")

    stages = {"both": ("nvt", "npt", "md"), "nvt": ("nvt", "md"), "npt": ("npt", "md"), "none": ("md",)}[equilibration]
    dt = Fraction(positive_decimal(options.timeStepFs, "timeStepFs")) / 1000
    durations = {"nvt": Fraction(Decimal(str(options.nvtDurationPs))), "npt": Fraction(Decimal(str(options.nptDurationPs))),
                 "md": Fraction(Decimal(str(options.productionDurationNs))) * 1000}
    stage_steps = {stage: _steps(durations[stage], dt, stage + " duration") for stage in stages}
    total = options.minimizationMaxSteps + sum(stage_steps.values())
    if total > limits.max_total_steps:
        raise ValidationError(f"requested {total} total minimization/dynamics steps exceeds daemon limit {limits.max_total_steps}")
    intervals = {}
    for name in ("frameIntervalPs", "energyIntervalPs", "logIntervalPs"):
        interval = Fraction(Decimal(str(getattr(options, name))))
        if interval < Fraction(Decimal(str(limits.min_output_interval_ps))):
            raise ValidationError(f"{name} must be at least {limits.min_output_interval_ps:g} ps under daemon policy")
        if any(interval > durations[stage] for stage in stages):
            raise ValidationError(f"{name} must not exceed the duration of any active dynamics stage")
        intervals[name] = _steps(interval, dt, name)

    metadata = {
        "format": "md-queuey.mdp-bundle.v1", "generator_version": GENERATOR_VERSION,
        "defaults_version": DEFAULTS_VERSION, "force_field_profile_version": profile.version,
        "target_gromacs": TARGET_GROMACS,
        "selection": {"forceField": force_field, "waterModel": water, "equilibrationOptions": equilibration},
        "resolved_settings": resolved, "defaulted_fields": defaulted, "option_sources": sources, "warnings": warnings,
        "limits": {"max_total_steps": limits.max_total_steps, "min_output_interval_ps": limits.min_output_interval_ps},
        "requested_steps": {"minim": options.minimizationMaxSteps, **stage_steps}, "total_steps": total,
    }
    # Embed the same complete provenance in every file, without timestamps,
    # simulation names, arbitrary strings, or host paths affecting determinism.
    header = ["; Generated by md-queuey; provisional protein-in-water parameters."]
    header += ["; " + line for line in json.dumps(metadata, sort_keys=True, indent=2, allow_nan=False).splitlines()]
    nonbonded = {
        "cutoff-scheme": "Verlet", "nstlist": 20, "pbc": "xyz",
        "coulombtype": "PME", "rcoulomb": cutoff, "pme-order": 4, "fourierspacing": 0.16,
        "vdwtype": "Cut-off", "vdw-modifier": profile.vdw_modifier, "rvdw": cutoff,
        "DispCorr": profile.dispersion_correction,
    }
    if switch is not None:
        nonbonded["rvdw-switch"] = switch

    def render(stage: str, parameters: dict[str, Any]) -> str:
        return "\n".join([*header, "; Stage: " + stage, "", *(f"{key} = {_format(value)}" for key, value in parameters.items()), ""])

    minim = {
        "integrator": "steep", "nsteps": 0, "emtol": options.minimizationTolerance, "emstep": 0.01,
        "constraints": "none", "tcoupl": "no", "pcoupl": "no", "gen-vel": "no",
        "nstxout": 0, "nstvout": 0, "nstfout": 0, "nstxout-compressed": 0,
        "nstenergy": 100, "nstlog": 100, **nonbonded,
    }
    # Ion placement starts with a charged system. It needs topology/coordinates,
    # not a PME energy evaluation (which grompp correctly warns against before
    # neutralization). This input must never be used for a simulation stage.
    ions = {**minim, "coulombtype": "Cut-off", "continuation": "yes"}
    for name in ("pme-order", "fourierspacing"):
        ions.pop(name)
    files = {"ions.mdp": render("ions (preprocessing only; do not run mdrun)", ions)}
    minim.update(integrator=options.minimizationAlgorithm, nsteps=options.minimizationMaxSteps)
    if options.minimizationAlgorithm == "cg":
        minim["define"] = "-DFLEXIBLE"
    files["minim.mdp"] = render("minim", minim)
    # Decimal division by 1000 is exact at sufficient precision, even when the
    # caller has changed the thread-local decimal context.
    with localcontext() as context:
        context.prec = max(28, len(str(options.timeStepFs)) + 4)
        timestep_ps = Decimal(str(options.timeStepFs)) / 1000
    for index, stage in enumerate(stages):
        parameters = {
            "integrator": "md", "dt": timestep_ps, "nsteps": stage_steps[stage],
            "continuation": "no" if index == 0 else "yes", "gen-vel": "yes" if index == 0 else "no",
            "constraints": options.constraints, "constraint-algorithm": "lincs", "lincs-order": 4, "lincs-iter": 1,
            "nstxout": 0, "nstvout": 0, "nstfout": 0, "nstxout-compressed": intervals["frameIntervalPs"],
            "compressed-x-grps": "System", "compressed-x-precision": 1000,
            "nstenergy": intervals["energyIntervalPs"], "nstlog": intervals["logIntervalPs"],
            "nstcalcenergy": gcd(100, gcd(intervals["energyIntervalPs"], intervals["logIntervalPs"])),
            **nonbonded,
            "tcoupl": options.thermostat, "tc-grps": "Protein non-Protein", "nsttcouple": 1,
            "tau-t": " ".join([_format(options.thermostatTauPs)] * 2),
            "ref-t": " ".join([_format(options.temperatureK)] * 2), "pcoupl": "no",
        }
        if index == 0:
            parameters.update({"gen-temp": options.temperatureK, "gen-seed": 1729})
        if stage != "nvt":
            parameters.update({"pcoupl": options.barostat, "pcoupltype": "isotropic", "nstpcouple": 1,
                               "tau-p": options.barostatTauPs, "ref-p": options.pressureBar,
                               "compressibility": options.compressibilityBarInverse})
        if stage != "md" and options.restrainProtein:
            parameters["define"] = "-DPOSRES"
            if stage == "npt":
                parameters["refcoord-scaling"] = "com"
        files[stage + ".mdp"] = render(stage, parameters)
    return MdpBundle(files, json.dumps(metadata, sort_keys=True, allow_nan=False))

