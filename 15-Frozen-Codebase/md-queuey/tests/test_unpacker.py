from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from pathlib import Path
import unittest

from src.json_io import read_json
from src.scheduler.models import SimulationJob
from src.unpacker import SimulationRecord, SimulationRow, unpack_simulations
from src.unpacker.mdp_fields import MDP_FIELDS, MDP_SETTING_COLUMNS
from src.unpacker.validation import ValidationError, parse_timestamp


FIXTURE = Path(__file__).parent / "fixtures" / "simulations.json"
SUBMITTED_AT = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
REQUIRED_COLUMNS = {"id", "owner_user_id", "sim_name", "status", "current_version", "created_at", "updated_at"}
VERSION_ONLY_COLUMNS = {"simulation_id", "version_number", "script_generator_version", "change_summary", "changed_fields"}


def snapshot(simulation):
    return simulation.to_simulation_record()


class SimulationUnpackerTests(unittest.TestCase):
    def setUp(self):
        self.rows = read_json(FIXTURE)

    def test_rows_without_mdp_columns_expand_to_63_without_changing_existing_values(self):
        simulations = unpack_simulations(self.rows)
        self.assertEqual(len(simulations), 3)
        for row, simulation in zip(self.rows, simulations):
            with self.subTest(simulation=simulation.id):
                self.assertEqual(len(row), 43)
                expected = {**dict.fromkeys([*MDP_FIELDS, "verification_density"]), **row,
                            **{key: parse_timestamp(row[key], key).isoformat() for key in ("created_at", "updated_at")}}
                self.assertEqual(len(simulation.to_dict()), 63)
                self.assertEqual(simulation.to_dict(), expected)
                self.assertEqual(SimulationRow.from_dict(simulation.to_dict()), simulation)
                self.assertEqual(SimulationRecord.from_dict(snapshot(simulation).to_dict()), snapshot(simulation))

    def test_flat_columns_map_to_frontend_settings_and_nested_objects(self):
        simulation = SimulationRow.from_dict(self.rows[2])
        self.assertEqual(simulation.parameters, {
            **dict.fromkeys(MDP_SETTING_COLUMNS.values()),
            "gromacsVersion": "gmx", "proteinId": "1AKI", "cleanProtein": None,
            "forceField": "amber99sb-ildn", "waterModel": "tip4p", "boxType": "octahedron",
            "boxDistance": 0.3, "positiveIon": "NA", "negativeIon": "CL", "solventGroup": "SOL",
            "ionConcentration": 0.25, "neutralizeSystem": True, "useGpu": True,
            "equilibrationOptions": None,
            "enableMaxIonsWarning": None, "maxIonWarnings": None,
            "enableMaxMinimizationWarning": None, "maxMinimizationWarnings": None,
            "enableMaxEquilibrationWarning": None, "maxEquilibrationWarnings": None,
            "enableRunSimulationWarning": None, "maxRunSimulationWarnings": None,
            "proteinMetadata": {
                "entryId": "1AKI",
                "title": "THE STRUCTURE OF THE ORTHORHOMBIC FORM OF HEN EGG-WHITE LYSOZYME AT 1.5 ANGSTROMS RESOLUTION",
                "deposited_atom_count": 1079, "experimental_method": "X-ray", "molecular_weight": 14.33,
                "pdbx_database_id_DOI": None,
                "citation_title": "The Structures of the Monoclinic and Orthorhombic Forms of Hen Egg-White Lysozyme at 6 Angstroms Resolution",
                "pdbx_keywords": ["HYDROLASE"], "initial_release_date": "1997-11-19T00:00:00Z",
                "revision_date": "2024-11-20T00:00:00Z",
            },
            "verificationParams": None,
        })

    def test_complete_row_converts_using_its_own_identity_owner_and_context(self):
        simulation = SimulationRow.from_dict(self.rows[1])
        record = snapshot(simulation)
        self.assertEqual(record.id, simulation.id)
        self.assertEqual(record.owner_user_id, simulation.owner_user_id)
        self.assertEqual(record.to_dict()["ownerUserId"], simulation.owner_user_id)
        self.assertEqual(record.current_version, simulation.current_version)
        self.assertEqual(record.created_at, simulation.created_at)
        self.assertEqual(record.updated_at, simulation.updated_at)
        self.assertEqual(record.source_status, simulation.status)
        self.assertTrue(record.is_complete)
        self.assertIsNone(record.parameters["proteinMetadata"])
        self.assertEqual(record.parameters["verificationParams"], {
            "temperature": True, "pressure": True, "system_volume": False, "density": False,
        })
        self.assertEqual(SimulationJob(record, SUBMITTED_AT).id, simulation.id)

    def test_batch_preserves_input_order_and_each_rows_metadata(self):
        rows = [self.rows[2], self.rows[0], self.rows[1]]
        simulations = unpack_simulations(rows)
        self.assertEqual([s.id for s in simulations], [row["id"] for row in rows])
        self.assertEqual([s.current_version for s in simulations], [row["current_version"] for row in rows])
        self.assertEqual([s.owner_user_id for s in simulations], [row["owner_user_id"] for row in rows])

    def test_omitted_nullable_columns_are_null_and_completeness_is_not_invented(self):
        required = {key: self.rows[0][key] for key in REQUIRED_COLUMNS}
        simulation = SimulationRow.from_dict(required)
        self.assertIsNone(simulation.is_complete)
        self.assertTrue(all(value is None for key, value in simulation.to_dict().items() if key not in required))
        with self.assertRaisesRegex(ValidationError, "is_complete"):
            snapshot(simulation)
        self.assertEqual(simulation.status, required["status"])
        self.assertTrue(VERSION_ONLY_COLUMNS.isdisjoint(simulation.to_dict()))

    def test_partial_nested_drafts_use_frontend_defaults_and_preserve_raw_values(self):
        row = self.rows[0]
        row.update(
            protein_metadata_title="Partial metadata", protein_metadata_entry_id="1AKI",
            protein_metadata_pdbx_keywords=None, protein_metadata_molecular_weight=0,
            verification_temperature=False, verification_pressure=None, max_ion_warnings=0,
            ion_concentration=0,
        )
        simulation = SimulationRow.from_dict(row)
        record = snapshot(simulation)
        metadata = record.parameters["proteinMetadata"]
        self.assertEqual(metadata["entryId"], "1AKI")
        self.assertEqual(metadata["pdbx_keywords"], [])
        self.assertEqual(metadata["molecular_weight"], 0)
        self.assertIs(record.parameters["useGpu"], False)
        self.assertEqual(record.parameters["maxIonWarnings"], 0)
        self.assertEqual(record.parameters["ionConcentration"], 0)
        self.assertEqual(record.parameters["verificationParams"], {
            "temperature": False, "pressure": False, "system_volume": False, "density": False,
        })
        self.assertIsNone(simulation.to_dict()["protein_metadata_pdbx_keywords"])
        self.assertIsNone(simulation.to_dict()["verification_pressure"])
        with self.assertRaisesRegex(ValidationError, "draft"):
            SimulationJob(record, SUBMITTED_AT)

    def test_frontend_metadata_presence_depends_on_the_lookup_entry_id(self):
        row = dict(self.rows[2], protein_metadata_entry_id=None)
        simulation = SimulationRow.from_dict(row)
        self.assertIsNone(simulation.parameters["proteinMetadata"])
        self.assertEqual(simulation.to_dict()["protein_metadata_title"], row["protein_metadata_title"])
        self.assertEqual(simulation.to_dict()["protein_metadata_pdbx_keywords"], ["HYDROLASE"])

    def test_untouched_verification_step_differs_from_an_explicit_false_flag(self):
        row = self.rows[0]
        self.assertIsNone(SimulationRow.from_dict(row).parameters["verificationParams"])
        row["verification_system_volume"] = False
        self.assertEqual(SimulationRow.from_dict(row).parameters["verificationParams"], {
            "temperature": False, "pressure": False, "system_volume": False, "density": False,
        })

    def test_complete_snapshots_use_the_frontend_normalized_nested_values(self):
        row = dict(self.rows[1], verification_pressure=None, protein_metadata_entry_id="1AKI")
        simulation = SimulationRow.from_dict(row)
        record = snapshot(simulation)
        self.assertFalse(record.parameters["verificationParams"]["pressure"])
        self.assertEqual(record.parameters["proteinMetadata"]["pdbx_keywords"], [])
        self.assertIsNone(simulation.to_dict()["verification_pressure"])
        self.assertIsNone(simulation.to_dict()["protein_metadata_pdbx_keywords"])

    def test_complete_flag_does_not_bypass_existing_execution_validation(self):
        for changes in (
            {"clean_protein": None}, {"force_field": "unsupported"}, {"box_distance": 0},
            {"force_field": "gromos54a7", "water_model": "tip3p"},
            {"verification_temperature": None, "verification_pressure": None, "verification_system_volume": None},
            {"protein_metadata_entry_id": "1AKI", "protein_metadata_title": "a" * 1001},
        ):
            with self.subTest(changes=changes):
                row = dict(self.rows[1], **changes)
                simulation = SimulationRow.from_dict(row)
                self.assertTrue(simulation.is_complete)
                with self.assertRaises(ValidationError):
                    snapshot(simulation)

    def test_records_and_returned_arrays_are_immutable_snapshots(self):
        row = self.rows[2]
        simulation = SimulationRow.from_dict(row)
        row["protein_metadata_pdbx_keywords"].append("SOURCE EDIT")
        simulation.parameters["proteinMetadata"]["pdbx_keywords"].append("PARAMETER EDIT")
        exported = simulation.to_dict()
        exported["protein_metadata_pdbx_keywords"].clear()
        self.assertEqual(simulation.parameters["proteinMetadata"]["pdbx_keywords"], ["HYDROLASE"])
        with self.assertRaises(FrozenInstanceError):
            simulation.sim_name = "changed"

    def test_required_columns_cannot_be_missing_or_null(self):
        for column in REQUIRED_COLUMNS - {"status"}:
            for missing in (True, False):
                with self.subTest(column=column, missing=missing):
                    row = deepcopy(self.rows[0])
                    if missing:
                        del row[column]
                    else:
                        row[column] = None
                    with self.assertRaisesRegex(ValidationError, column):
                        SimulationRow.from_dict(row)

    def test_database_column_types_are_strict(self):
        cases = {
            "id": [True, "not-a-uuid"], "owner_user_id": [1, True, []], "status": [None, 1, False, []],
            "current_version": [0, -1, True, 1.5, "1"], "sim_name": [1, []],
            "created_at": ["2026-01-01T00:00:00", "yesterday", 1],
            "updated_at": ["2026-01-01T00:00:00", "yesterday", 1],
            "gromacs_version": [[], 1], "protein_metadata_entry_id": [1],
            "protein_metadata_deposited_atom_count": [1.5, True],
            "protein_metadata_molecular_weight": [False, "14.33", float("nan")],
            "protein_metadata_pdbx_keywords": ["HYDROLASE", [None], [1]],
            "clean_protein": [1, "false"], "verification_temperature": [0, "true"],
            "box_distance": [True, "1", float("inf")], "ion_concentration": [float("nan")],
            "max_ion_warnings": [True, 1.5, "2"], "enable_run_simulation_warning": [1],
            "is_complete": [1, "false"],
        }
        for column, values in cases.items():
            for value in values:
                with self.subTest(column=column, value=value):
                    with self.assertRaisesRegex(ValidationError, column):
                        SimulationRow.from_dict(dict(self.rows[0], **{column: value}))

    def test_unknown_columns_and_non_row_inputs_are_rejected(self):
        for column in ("priority", "simulation_params", "script", *VERSION_ONLY_COLUMNS):
            with self.subTest(column=column):
                with self.assertRaisesRegex(ValidationError, "unknown fields"):
                    SimulationRow.from_dict(dict(self.rows[0], **{column: None}))
        for value in (None, [], "row", 1):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    SimulationRow.from_dict(value)

    def test_batch_requires_an_array_and_reports_the_bad_row(self):
        self.assertEqual(unpack_simulations([]), [])
        for value in (None, {}, "[]", tuple(self.rows)):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValidationError, "JSON array"):
                    unpack_simulations(value)
        with self.assertRaisesRegex(ValidationError, r"simulations\[1\].*id"):
            unpack_simulations([self.rows[0], dict(self.rows[1], id="invalid")])

    def test_uuid_is_canonicalized_but_owner_is_unmodified_text(self):
        row = dict(self.rows[0], id="A1234567-1234-4000-8000-000000000001",
                   owner_user_id="AuthProvider|MixedCase-User")
        simulation = SimulationRow.from_dict(row)
        self.assertEqual(simulation.id, row["id"].lower())
        self.assertEqual(simulation.owner_user_id, row["owner_user_id"])
        self.assertEqual(snapshot(simulation).owner_user_id, row["owner_user_id"])

    def test_status_is_preserved_and_execution_validation_is_separate(self):
        for status in ("unknown", "paused", "running", "complete"):
            with self.subTest(status=status):
                simulation = SimulationRow.from_dict(dict(self.rows[1], status=status))
                self.assertEqual(simulation.to_dict()["status"], status)
                self.assertEqual(snapshot(simulation).source_status, status)
        simulation = SimulationRow.from_dict(dict(self.rows[1], status="future-status"))
        self.assertEqual(simulation.status, "future-status")
        with self.assertRaisesRegex(ValidationError, "status"):
            snapshot(simulation)

    def test_new_schema_round_trip_mapping_and_simulation_conversion(self):
        row = read_json(FIXTURE.parent / "simulation_mdp.json")
        simulation = SimulationRow.from_dict(row)
        self.assertEqual(len(row), 63)
        expected_row = {**row, **{key: parse_timestamp(row[key], key).isoformat() for key in ("created_at", "updated_at")}}
        self.assertEqual(simulation.to_dict(), expected_row)
        self.assertTrue(VERSION_ONLY_COLUMNS.isdisjoint(simulation.to_dict()))
        expected = {
            "temperatureK": 310.0, "pressureBar": 1.5, "nvtLengthPs": 20.0, "nptLengthPs": 30.0,
            "productionLengthNs": 0.05, "frameIntervalPs": 2.0, "timeStepFs": 1.0,
            "bondConstraints": "all-bonds", "minimizationAlgorithm": "cg", "minimizationForceTolerance": 600.0,
            "minimizationMaxSteps": 2000, "thermostat": "nose-hoover", "thermostatTauPs": 0.2,
            "barostat": "parrinello-rahman", "barostatTauPs": 5.0, "compressibility": 5e-5,
            "restrainProtein": False, "energyIntervalPs": 2.0, "cutoffNm": 1.1,
        }
        self.assertEqual({key: simulation.parameters[key] for key in expected}, expected)
        self.assertTrue(simulation.parameters["verificationParams"]["density"])
        record = snapshot(simulation)
        self.assertEqual(record.parameters, simulation.parameters)
        self.assertEqual(SimulationRecord.from_dict(record.to_dict()), record)
        simulation.parameters["temperatureK"] = 999
        self.assertEqual(simulation.to_dict()["temperature_k"], 310.0)

    def test_new_columns_are_nullable_but_strictly_typed(self):
        numbers = ("temperature_k", "pressure_bar", "nvt_length_ps", "npt_length_ps", "production_length_ns",
                   "frame_interval_ps", "time_step_fs", "minimization_force_tolerance", "thermostat_tau_ps",
                   "barostat_tau_ps", "compressibility", "energy_interval_ps", "cutoff_nm")
        cases = {column: [True, "1", float("nan"), float("inf"), 10**400] for column in numbers}
        cases.update({column: [False, 1, []] for column in ("bond_constraints", "minimization_algorithm", "thermostat", "barostat")})
        cases.update(minimization_max_steps=[True, "2", 2.5], restrain_protein=[1, "false"], verification_density=[0, "true"])
        self.assertEqual(len(cases), 20)
        for column, invalid in cases.items():
            with self.subTest(null=column):
                self.assertIsNone(SimulationRow.from_dict(dict(self.rows[1], **{column: None})).to_dict()[column])
            for value in invalid:
                with self.subTest(column=column, value=value), self.assertRaisesRegex(ValidationError, column):
                    SimulationRow.from_dict(dict(self.rows[1], **{column: value}))

    def test_density_alone_initializes_verification_and_keeps_raw_nulls(self):
        row = dict(self.rows[0], verification_density=True)
        simulation = SimulationRow.from_dict(row)
        self.assertEqual(simulation.parameters["verificationParams"], {
            "temperature": False, "pressure": False, "system_volume": False, "density": True,
        })
        self.assertIsNone(simulation.to_dict()["verification_temperature"])
        row["verification_density"] = False
        self.assertFalse(any(SimulationRow.from_dict(row).parameters["verificationParams"].values()))
        row["verification_density"] = None
        self.assertIsNone(SimulationRow.from_dict(row).parameters["verificationParams"])

    def test_raw_mdp_values_are_not_replaced_by_defaults(self):
        row = dict(self.rows[1], temperature_k=0, restrain_protein=False, cutoff_nm=None, thermostat="future-method")
        simulation = SimulationRow.from_dict(row)
        self.assertEqual(simulation.parameters["temperatureK"], 0)
        self.assertIs(simulation.parameters["restrainProtein"], False)
        self.assertIsNone(simulation.parameters["cutoffNm"])
        self.assertEqual(simulation.to_dict()["thermostat"], "future-method")


class TimestampTests(unittest.TestCase):
    def test_postgres_and_iso_timestamps_work_on_python_310(self):
        for value, expected in (
            ("2026-11-23 08:01:35.65729+00", "2026-11-23T08:01:35.657290+00:00"),
            ("2026-11-23 08:01:35.1+00", "2026-11-23T08:01:35.100000+00:00"),
            ("2026-11-23 00:01:35.12-08", "2026-11-23T08:01:35.120000+00:00"),
            ("2026-11-23 13:31:35.1234+05:30", "2026-11-23T08:01:35.123400+00:00"),
            ("2026-11-23T08:01:35.12345Z", "2026-11-23T08:01:35.123450+00:00"),
            ("2026-11-23 08:01:35+00", "2026-11-23T08:01:35+00:00"),
            ("2026-11-23T08:01:35.123456Z", "2026-11-23T08:01:35.123456+00:00"),
            ("2026-11-23T00:01:35.123-08:00", "2026-11-23T08:01:35.123000+00:00"),
        ):
            with self.subTest(value=value):
                self.assertEqual(parse_timestamp(value, "created_at").isoformat(), expected)

    def test_invalid_dates_and_timezone_free_values_remain_invalid(self):
        for value in ("2026-11-23 08:01:35.123", "2026-02-30 08:01:35+00", "2026-11-23 08:01:35+25", ""):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_timestamp(value, "created_at")
