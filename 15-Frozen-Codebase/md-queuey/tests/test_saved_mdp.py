"""Check the supplied Neon schema through unpacking and actual MDP rendering."""

from copy import deepcopy
from pathlib import Path
import unittest

from src.json_io import read_json
from src.mdp import generate_mdp
from src.unpacker import SimulationRow
from src.unpacker.mdp_fields import MDP_FIELDS
from src.unpacker.validation import ValidationError
from tests.test_mdp import parameters, SETTINGS


FIXTURE = Path(__file__).parent / "fixtures" / "simulation_mdp.json"


class SavedMdpTests(unittest.TestCase):
    def setUp(self):
        self.row = read_json(FIXTURE)

    def test_all_persisted_choices_drive_the_generated_files(self):
        simulation = SimulationRow.from_dict(self.row)
        result = generate_mdp(simulation.parameters)
        self.assertEqual(result.defaulted_fields, ("switchDistanceNm",))
        self.assertEqual(result.metadata["requested_steps"], {"minim": 2000, "nvt": 20000, "npt": 30000, "md": 50000})
        self.assertEqual(result.metadata["total_steps"], 102000)
        expected = {
            "temperatureK": 310, "pressureBar": 1.5, "nvtDurationPs": 20, "nptDurationPs": 30,
            "productionDurationNs": 0.05, "frameIntervalPs": 2, "timeStepFs": 1,
            "constraints": "all-bonds", "minimizationAlgorithm": "cg", "minimizationTolerance": 600,
            "minimizationMaxSteps": 2000, "thermostat": "Nose-Hoover", "thermostatTauPs": 0.2,
            "barostat": "Parrinello-Rahman", "barostatTauPs": 5, "compressibilityBarInverse": 5e-5,
            "restrainProtein": False, "energyIntervalPs": 2, "logIntervalPs": 2,
            "cutoffNm": 1.1, "switchDistanceNm": None,
        }
        self.assertEqual(result.resolved_settings, expected)
        self.assertEqual(result.metadata["option_sources"]["constraints"], "settings.bondConstraints")
        self.assertEqual(result.metadata["option_sources"]["nvtDurationPs"], "settings.nvtLengthPs")
        self.assertEqual(result.metadata["option_sources"]["logIntervalPs"], "settings.energyIntervalPs")
        minim = parameters(result.files["minim.mdp"])
        self.assertEqual(minim["integrator"], "cg")
        self.assertEqual(minim["define"], "-DFLEXIBLE")
        self.assertEqual(float(minim["emtol"]), 600)
        self.assertEqual(minim["nsteps"], "2000")
        for stage, count in (("nvt", 20000), ("npt", 30000), ("md", 50000)):
            mdp = parameters(result.files[stage + ".mdp"])
            self.assertEqual(int(mdp["nsteps"]), count)
            self.assertEqual(float(mdp["dt"]), 0.001)
            self.assertEqual(mdp["constraints"], "all-bonds")
            self.assertEqual(mdp["tcoupl"], "Nose-Hoover")
            self.assertEqual(list(map(float, mdp["ref-t"].split())), [310, 310])
            self.assertEqual(list(map(float, mdp["tau-t"].split())), [0.2, 0.2])
            self.assertEqual(mdp["nstenergy"], "2000")
            self.assertEqual(mdp["nstlog"], "2000")
            self.assertEqual(mdp["nstxout-compressed"], "2000")
            self.assertEqual(float(mdp["rvdw"]), 1.1)
            self.assertEqual(float(mdp["rcoulomb"]), 1.1)
            self.assertNotIn("define", mdp)
            if stage != "nvt":
                self.assertEqual(mdp["pcoupl"], "Parrinello-Rahman")
                self.assertEqual(float(mdp["ref-p"]), 1.5)
                self.assertEqual(float(mdp["tau-p"]), 5)
                self.assertEqual(float(mdp["compressibility"]), 5e-5)
        self.assertEqual(float(parameters(result.files["nvt.mdp"])["gen-temp"]), 310)

    def test_missing_and_null_saved_choices_use_recorded_defaults(self):
        for column in MDP_FIELDS:
            self.row[column] = None
        result = generate_mdp(SimulationRow.from_dict(self.row).parameters)
        baseline = generate_mdp(SETTINGS)
        self.assertEqual(result.to_dict(), baseline.to_dict())
        self.assertTrue(all(source == "default" for source in result.metadata["option_sources"].values()))
        for column in MDP_FIELDS:
            del self.row[column]
        self.assertEqual(generate_mdp(SimulationRow.from_dict(self.row).parameters).to_dict(), baseline.to_dict())

    def test_local_overrides_win_and_are_recorded_without_mutating_the_snapshot(self):
        simulation = SimulationRow.from_dict(self.row)
        before = simulation.to_dict()
        saved = simulation.parameters
        original = deepcopy(saved)
        result = generate_mdp(saved, {"temperatureK": 315, "nvtDurationPs": 40, "energyIntervalPs": 3})
        self.assertEqual(result.resolved_settings["temperatureK"], 315)
        self.assertEqual(result.resolved_settings["nvtDurationPs"], 40)
        self.assertEqual(result.resolved_settings["pressureBar"], 1.5)
        self.assertEqual(result.resolved_settings["logIntervalPs"], 3)
        self.assertEqual(result.metadata["option_sources"]["temperatureK"], "mdp_options.temperatureK")
        self.assertEqual(result.metadata["option_sources"]["logIntervalPs"], "mdp_options.energyIntervalPs")
        self.assertEqual(saved, original)
        self.assertEqual(simulation.to_dict(), before)
        separate_log = generate_mdp(saved, {"energyIntervalPs": 3, "logIntervalPs": 4})
        self.assertEqual(separate_log.resolved_settings["logIntervalPs"], 4)
        self.assertEqual(separate_log.metadata["option_sources"]["logIntervalPs"], "mdp_options.logIntervalPs")

    def test_false_and_invalid_saved_values_are_not_replaced_with_defaults(self):
        result = generate_mdp(SimulationRow.from_dict(self.row).parameters)
        self.assertIs(result.resolved_settings["restrainProtein"], False)
        for column, value in (("temperature_k", 0), ("pressure_bar", -1), ("energy_interval_ps", 0),
                              ("minimization_algorithm", "unsupported"), ("bond_constraints", "unknown"),
                              ("thermostat", "unavailable"), ("barostat", "unavailable")):
            with self.subTest(column=column):
                simulation = SimulationRow.from_dict(dict(self.row, **{column: value}))
                self.assertEqual(simulation.to_dict()[column], value)
                with self.assertRaises(ValidationError):
                    generate_mdp(simulation.parameters)
        with self.assertRaises(ValidationError):
            generate_mdp({**SETTINGS, "temperatureK": True}, {"temperatureK": 310})

    def test_saved_choices_still_obey_physics_and_daemon_limits(self):
        for changes, message in (({"production_length_ns": 100}, "exceeds daemon limit"),
                                 ({"energy_interval_ps": 0.5}, "at least"),
                                 ({"bond_constraints": "none", "time_step_fs": 2}, "timeStepFs"),
                                 ({"frame_interval_ps": 0.5}, "at least")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValidationError, message):
                generate_mdp(SimulationRow.from_dict(dict(self.row, **changes)).parameters)

    def test_density_is_preserved_as_verification_without_an_mdp_directive(self):
        yes = SimulationRow.from_dict(self.row)
        no = SimulationRow.from_dict(dict(self.row, verification_density=False))
        self.assertTrue(yes.parameters["verificationParams"]["density"])
        self.assertFalse(no.parameters["verificationParams"]["density"])
        self.assertEqual(generate_mdp(yes.parameters).files, generate_mdp(no.parameters).files)
        self.assertNotIn("verification_density", parameters(generate_mdp(yes.parameters).files["md.mdp"]))

    def test_simulation_metadata_and_mapped_conversion_do_not_change_mdp_output(self):
        original = SimulationRow.from_dict(self.row)
        changed = SimulationRow.from_dict(dict(
            self.row, id="a1234567-1234-4000-8000-000000000001", owner_user_id="another-owner",
            sim_name="Renamed simulation", status="paused", current_version=17,
            created_at="2026-12-01T00:00:00Z", updated_at="2026-12-07T01:00:00Z",
        ))
        self.assertNotEqual(original.to_dict(), changed.to_dict())
        expected = generate_mdp(original.parameters).to_dict()
        self.assertEqual(generate_mdp(changed.parameters).to_dict(), expected)
        self.assertEqual(generate_mdp(changed.to_simulation_record().parameters).to_dict(), expected)
