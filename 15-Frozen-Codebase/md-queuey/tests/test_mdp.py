import json
import unittest
from copy import deepcopy
from decimal import Decimal, localcontext
from pathlib import Path

from src.json_io import read_json
from src.mdp import GenerationLimits, MdpOptions, generate_mdp
from src.mdp.profiles import DEFAULTS_VERSION, GENERATOR_VERSION, PROFILES
from src.unpacker import unpack_simulations
from src.unpacker.validation import ValidationError


SETTINGS = {"forceField": "amber99sb-ildn", "waterModel": "tip3p", "equilibrationOptions": "both"}


def parameters(content):
    return dict(line.split(" = ", 1) for line in content.splitlines() if line and not line.startswith(";"))


class MdpGeneratorTests(unittest.TestCase):
    def test_default_files_parameters_and_provenance(self):
        result = generate_mdp(SETTINGS)
        self.assertEqual(list(result.files), ["ions.mdp", "minim.mdp", "nvt.mdp", "npt.mdp", "md.mdp"])
        self.assertEqual(result.metadata["total_steps"], 650000)
        self.assertEqual(result.metadata["requested_steps"], {"minim": 50000, "nvt": 50000, "npt": 50000, "md": 500000})
        self.assertEqual(result.metadata["defaults_version"], DEFAULTS_VERSION)
        self.assertEqual(result.metadata["generator_version"], GENERATOR_VERSION)
        md = parameters(result.files["md.mdp"])
        self.assertEqual(md["nsteps"], "500000")
        self.assertEqual(md["dt"], "0.002")
        self.assertEqual(md["nstxout-compressed"], "5000")
        self.assertEqual(md["tc-grps"], "Protein non-Protein")
        self.assertEqual([Decimal(n) for n in md["ref-t"].split()], [300, 300])
        self.assertEqual([Decimal(n) for n in md["tau-t"].split()], [Decimal("0.1"), Decimal("0.1")])
        self.assertEqual(md["pcoupl"], "C-rescale")
        self.assertEqual(md["pbc"], "xyz")
        self.assertTrue(result.warnings)
        for content in result.files.values():
            self.assertTrue(content.endswith("\n"))
            encoded = "\n".join(line[2:] for line in content.splitlines()[1:] if line.startswith("; ") and not line.startswith("; Stage:"))
            self.assertEqual(json.loads(encoded), result.metadata)
            self.assertNotIn("@", content)

    def test_every_equilibration_path_initializes_velocities_once(self):
        for choice, stages in {"both": ["nvt", "npt", "md"], "nvt": ["nvt", "md"], "npt": ["npt", "md"], "none": ["md"]}.items():
            with self.subTest(choice=choice):
                result = generate_mdp({**SETTINGS, "equilibrationOptions": choice})
                self.assertEqual(set(result.files), {"ions.mdp", "minim.mdp", *(s + ".mdp" for s in stages)})
                for index, stage in enumerate(stages):
                    mdp = parameters(result.files[stage + ".mdp"])
                    self.assertEqual(mdp["gen-vel"], "yes" if index == 0 else "no")
                    self.assertEqual(mdp["continuation"], "no" if index == 0 else "yes")
                    self.assertEqual("gen-seed" in mdp, index == 0)
                    self.assertEqual("gen-temp" in mdp, index == 0)
                    self.assertEqual(mdp["pcoupl"], "no" if stage == "nvt" else "C-rescale")
                    self.assertEqual("define" in mdp, stage != "md")
                    self.assertEqual("refcoord-scaling" in mdp, stage == "npt")

    def test_ions_and_minimization_have_no_dynamics(self):
        result = generate_mdp(SETTINGS)
        for name in ("ions", "minim"):
            mdp = parameters(result.files[name + ".mdp"])
            self.assertEqual(mdp["integrator"], "steep")
            self.assertEqual(mdp["nsteps"], "0" if name == "ions" else "50000")
            for key in ("tcoupl", "pcoupl", "gen-vel"):
                self.assertEqual(mdp[key], "no")
            self.assertNotIn("dt", mdp)
            self.assertNotIn("define", mdp)
            self.assertEqual(mdp["nstxout-compressed"], "0")
            self.assertEqual(mdp["constraints"], "none")
            self.assertEqual(mdp["coulombtype"], "Cut-off" if name == "ions" else "PME")

    def test_every_profile_and_water_pair(self):
        for force_field, profile in PROFILES.items():
            for water in profile.water_models:
                with self.subTest(force_field=force_field, water=water):
                    result = generate_mdp({**SETTINGS, "forceField": force_field, "waterModel": water})
                    mdp = parameters(result.files["md.mdp"])
                    self.assertEqual(float(mdp["rvdw"]), 1.2 if force_field == "charmm27" else 1.0)
                    self.assertEqual(mdp["rcoulomb"], mdp["rvdw"])
                    self.assertEqual(mdp["DispCorr"], "no" if force_field == "charmm27" else "EnerPres")
                    self.assertEqual(mdp["vdw-modifier"], "Force-switch" if force_field == "charmm27" else "Potential-shift")
                    self.assertEqual("rvdw-switch" in mdp, force_field == "charmm27")
        alias = generate_mdp({**SETTINGS, "forceField": "charmm27", "waterModel": "TIPS3P"})
        self.assertEqual(alias.metadata["selection"]["waterModel"], "tips3p")

    def test_unsupported_selections_and_raw_content_are_rejected(self):
        invalid = [{"forceField": "gromos53a6"}, {"forceField": "charmm36"}, {"forceField": "../custom"},
                   {"forceField": None}, {"forceField": []}, {"waterModel": "SPC216"}, {"waterModel": "None"},
                   {"waterModel": "TIPS3P"}, {"waterModel": "tip5pe"}, {"waterModel": []},
                   {"equilibrationOptions": None}, {"equilibrationOptions": "NVT"}, {"equilibrationOptions": []},
                   {"script": "arbitrary"}, {"mdp": "integrator = md"}]
        for override in invalid:
            with self.subTest(override=override), self.assertRaises(ValidationError):
                generate_mdp({**SETTINGS, **override})
        for key in SETTINGS:
            with self.subTest(missing=key), self.assertRaises(ValidationError):
                generate_mdp({k: v for k, v in SETTINGS.items() if k != key})

    def test_all_advanced_options_and_restraint_disable(self):
        overrides = {"temperatureK": 310, "pressureBar": 2, "nvtDurationPs": 20, "nptDurationPs": 30,
                     "productionDurationNs": 0.2, "frameIntervalPs": 2, "energyIntervalPs": 3,
                     "logIntervalPs": 4, "timeStepFs": 1, "constraints": "all-bonds",
                     "minimizationAlgorithm": "cg", "minimizationTolerance": 500, "minimizationMaxSteps": 1000,
                     "thermostat": "Nose-Hoover", "thermostatTauPs": 0.2, "barostat": "Parrinello-Rahman",
                     "barostatTauPs": 5, "compressibilityBarInverse": 4e-5, "restrainProtein": False,
                     "cutoffNm": 1.1, "switchDistanceNm": 0.9}
        result = generate_mdp({**SETTINGS, "forceField": "charmm27"}, overrides)
        self.assertEqual(result.defaulted_fields, ())
        self.assertEqual(result.resolved_settings, overrides)
        minim = parameters(result.files["minim.mdp"])
        self.assertEqual(minim["integrator"], "cg")
        self.assertEqual(minim["define"], "-DFLEXIBLE")
        self.assertEqual(minim["constraints"], "none")
        self.assertEqual(minim["nsteps"], "1000")
        for stage in ("nvt", "npt", "md"):
            mdp = parameters(result.files[stage + ".mdp"])
            self.assertNotIn("define", mdp)
            self.assertNotIn("refcoord-scaling", mdp)
            self.assertEqual(mdp["tcoupl"], "Nose-Hoover")
            self.assertEqual(mdp["constraints"], "all-bonds")
            self.assertEqual(mdp["nstxout-compressed"], "2000")
            self.assertEqual(mdp["nstenergy"], "3000")
            self.assertEqual(mdp["nstlog"], "4000")
            self.assertEqual(float(mdp["rvdw-switch"]), 0.9)
        self.assertTrue(any("Cutoff override" in warning for warning in result.warnings))
        self.assertTrue(any("Parrinello-Rahman" in warning for warning in result.warnings))

    def test_flexible_water_compatibility_for_cg(self):
        for force_field, profile in PROFILES.items():
            for water in profile.water_models:
                settings = {**SETTINGS, "forceField": force_field, "waterModel": water}
                with self.subTest(force_field=force_field, water=water):
                    if water in profile.flexible_water_models:
                        mdp = parameters(generate_mdp(settings, {"minimizationAlgorithm": "cg"}).files["minim.mdp"])
                        self.assertEqual(mdp["define"], "-DFLEXIBLE")
                    else:
                        with self.assertRaisesRegex(ValidationError, "flexible-water"):
                            generate_mdp(settings, {"minimizationAlgorithm": "cg"})

    def test_defaults_do_not_change_saved_simulations(self):
        simulations = unpack_simulations(read_json(Path(__file__).parent / "fixtures" / "simulations.json"))
        simulation = next(v for v in simulations if v.is_complete)
        before = simulation.to_dict()
        settings = simulation.parameters
        original = deepcopy(settings)
        result = generate_mdp(settings)
        self.assertEqual(settings, original)
        self.assertEqual(simulation.to_dict(), before)
        self.assertIn("temperatureK", result.defaulted_fields)
        self.assertEqual(result.resolved_settings["temperatureK"], 300)
        self.assertEqual(len(simulation.to_dict()), 63)

    def test_result_is_deterministic_and_copies_do_not_mutate_it(self):
        options = {"temperatureK": 310, "energyIntervalPs": 5}
        before = deepcopy(options)
        result = generate_mdp(SETTINGS, options)
        self.assertEqual(options, before)
        self.assertEqual(result.to_dict(), generate_mdp(dict(reversed(list(SETTINGS.items()))), dict(reversed(list(options.items())))).to_dict())
        with self.assertRaises(TypeError):
            result.files["md.mdp"] = "bad"
        result.resolved_settings["temperatureK"] = 20
        result.metadata["warnings"].clear()
        copy = result.to_dict()
        copy["files"]["md.mdp"] = "bad"
        self.assertEqual(result.resolved_settings["temperatureK"], 310)
        self.assertTrue(result.warnings)
        self.assertNotEqual(result.files["md.mdp"], "bad")
        self.assertNotIn("temperatureK", result.defaulted_fields)

    def test_null_nonfinite_invalid_types_and_unsupported_options(self):
        for name, value in MdpOptions().to_dict().items():
            with self.subTest(null=name), self.assertRaises(ValidationError):
                generate_mdp(SETTINGS, {name: None})
            if type(value) in (float, int) or name in {"cutoffNm", "switchDistanceNm"}:
                for bad in (True, "1", float("nan"), float("inf"), 10**400, -1, 0):
                    with self.subTest(name=name, bad=bad), self.assertRaises(ValidationError):
                        generate_mdp(SETTINGS, {name: bad})
        for bad in ({"minimizationMaxSteps": 10.5}, {"restrainProtein": 1}, {"constraints": []},
                    {"barostat": "Berendsen"}, {"thermostat": "no"}, {"minimizationAlgorithm": "md"},
                    {"gen_vel": True}, {"extra": "pbc = no"}, {"max_total_steps": 99999999}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                generate_mdp(SETTINGS, bad)
        for bad in ([], "raw text", 3):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                generate_mdp(SETTINGS, bad)

    def test_constraint_and_cutoff_boundaries(self):
        generate_mdp(SETTINGS, {"constraints": "none", "timeStepFs": 1})
        for bad in ({"constraints": "none"}, {"timeStepFs": 2.01}, {"switchDistanceNm": 0.8}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                generate_mdp(SETTINGS, bad)
        for bad in ({"switchDistanceNm": 1.2}, {"cutoffNm": 0.9}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValidationError, "switchDistanceNm"):
                generate_mdp({**SETTINGS, "forceField": "charmm27"}, bad)
        result = generate_mdp(SETTINGS, {"cutoffNm": 1.0})
        self.assertFalse(any("Cutoff override" in warning for warning in result.warnings))

    def test_decimal_step_conversion_and_energy_calculation_interval(self):
        overrides = {"timeStepFs": 1.6, "frameIntervalPs": 1.0016, "energyIntervalPs": 1.0032, "logIntervalPs": 1.0064}
        result = generate_mdp(SETTINGS, overrides)
        mdp = parameters(result.files["md.mdp"])
        self.assertEqual(mdp["nsteps"], "625000")
        self.assertEqual(mdp["nstxout-compressed"], "626")
        for name in ("nstenergy", "nstlog"):
            self.assertEqual(int(mdp[name]) % int(mdp["nstcalcenergy"]), 0)
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(generate_mdp(SETTINGS, overrides).to_dict(), result.to_dict())
        for override in ({"nvtDurationPs": 100.001}, {"productionDurationNs": 1.0000001}, {"frameIntervalPs": 1.0001}):
            with self.subTest(override=override), self.assertRaisesRegex(ValidationError, "exact integer"):
                generate_mdp(SETTINGS, override)

    def test_resource_limits_and_inactive_stages(self):
        none = {**SETTINGS, "equilibrationOptions": "none"}
        result = generate_mdp(none, {"productionDurationNs": 9.9})
        self.assertEqual(result.metadata["total_steps"], 5000000)
        with self.assertRaisesRegex(ValidationError, "exceeds daemon limit"):
            generate_mdp(none, {"productionDurationNs": 9.900002})
        generate_mdp(SETTINGS, {"frameIntervalPs": 1, "energyIntervalPs": 1, "logIntervalPs": 1})
        for name in ("frameIntervalPs", "energyIntervalPs", "logIntervalPs"):
            for value in (0.5, 101):
                with self.subTest(name=name, value=value), self.assertRaises(ValidationError):
                    generate_mdp(SETTINGS, {name: value})
        # Omitted stages do not consume step budget or restrict save intervals.
        generate_mdp(none, {"nvtDurationPs": 0.0001, "nptDurationPs": 1e10})
        with self.assertRaisesRegex(ValidationError, "exceeds daemon limit"):
            generate_mdp(SETTINGS, limits=GenerationLimits(max_total_steps=100000))
        with self.assertRaisesRegex(ValidationError, "at least"):
            generate_mdp(SETTINGS, limits=GenerationLimits(min_output_interval_ps=20))
        with self.assertRaises(ValidationError):
            generate_mdp(SETTINGS, limits={"max_total_steps": 999999999})

    def test_invalid_daemon_policy(self):
        for options in ({"max_total_steps": True}, {"max_total_steps": 0}, {"max_total_steps": 2**31},
                        {"min_output_interval_ps": 0}, {"min_output_interval_ps": float("nan")}):
            with self.subTest(options=options), self.assertRaises(ValidationError):
                GenerationLimits(**options)
