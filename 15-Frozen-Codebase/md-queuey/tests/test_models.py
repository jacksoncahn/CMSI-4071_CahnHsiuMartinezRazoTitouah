import unittest

from src.demo_exclusive.models import MockSimulationJob
from src.unpacker.models import SimulationRecord
from src.unpacker.validation import ValidationError
from tests.helpers import entry, job


class ModelTests(unittest.TestCase):
    def test_owner_metadata_round_trips_through_mock_jobs_and_remains_optional_for_old_records(self):
        data = entry()
        self.assertNotIn("ownerUserId", MockSimulationJob.from_mock_entry(data).simulation.to_dict())
        data["simulation"]["ownerUserId"] = "AuthProvider|MixedCase-User"
        item = MockSimulationJob.from_mock_entry(data)
        self.assertEqual(item.simulation.owner_user_id, data["simulation"]["ownerUserId"])
        self.assertEqual(MockSimulationJob.from_mock_entry(item.to_mock_entry()), item)
        for value in (None, True, 42, []):
            with self.subTest(owner=value), self.assertRaisesRegex(ValidationError, "ownerUserId"):
                SimulationRecord.from_dict(dict(data["simulation"], ownerUserId=value))

    def test_reference_record_round_trip_preserves_source_status_and_completeness(self):
        item = job()
        self.assertTrue(item.simulation.is_complete)
        self.assertEqual(item.simulation.source_status, "unknown")
        self.assertEqual(MockSimulationJob.from_mock_entry(item.to_mock_entry()), item)

    def test_settings_are_an_immutable_snapshot(self):
        data = entry()
        item = MockSimulationJob.from_mock_entry(data)
        data["simulation"]["simulation_params"]["proteinId"] = "2XYZ"
        parameters = item.simulation.parameters
        parameters["verificationParams"]["temperature"] = False
        self.assertEqual(item.simulation.parameters["proteinId"], "1AKI")
        self.assertTrue(item.simulation.parameters["verificationParams"]["temperature"])

    def test_rejects_bad_ids_names_versions_timestamps_and_flags(self):
        cases = {
            "id": [1, "", "../outside", "not-a-uuid"],
            "simName": ["", "a" * 101, "test; rm -rf x", "test\ncommand"],
            "currentVersion": [0, -1, True, "1"],
            "created_at": [None, "yesterday", "2026-01-01", "2026-01-01T12:00:00"],
            "updated_at": ["not-a-date"],
            "status": ["queued", "failed", "interrupted", []],
            "isComplete": [1, "true", None],
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    data = entry()
                    data["simulation"][field] = value
                    with self.assertRaises(ValidationError):
                        MockSimulationJob.from_mock_entry(data)

    def test_local_controls_are_not_accepted_as_database_record_fields(self):
        for field in ("priority", "submitted_at", "script", "mock_failure"):
            with self.subTest(field=field):
                data = entry()
                data["simulation"][field] = "anything"
                with self.assertRaises(ValidationError):
                    MockSimulationJob.from_mock_entry(data)

    def test_drafts_can_be_inspected_but_cannot_be_submitted(self):
        data = entry()
        data["simulation"]["isComplete"] = False
        data["simulation"]["simulation_params"] = {"proteinId": None}
        record = SimulationRecord.from_dict(data["simulation"])
        self.assertFalse(record.is_complete)
        with self.assertRaisesRegex(ValidationError, "draft"):
            MockSimulationJob.from_mock_entry(data)

    def test_source_running_paused_and_complete_are_not_mock_submissions(self):
        for status in ("running", "paused", "complete"):
            with self.subTest(status=status):
                data = entry()
                data["simulation"]["status"] = status
                self.assertEqual(SimulationRecord.from_dict(data["simulation"]).source_status, status)
                with self.assertRaises(ValidationError):
                    MockSimulationJob.from_mock_entry(data)

    def test_complete_settings_reject_missing_and_unknown_fields(self):
        for field in ("proteinId", "gromacsVersion", "verificationParams", "ionConcentration", "maxIonWarnings"):
            with self.subTest(field=field):
                data = entry()
                del data["simulation"]["simulation_params"][field]
                with self.assertRaises(ValidationError):
                    MockSimulationJob.from_mock_entry(data)
        data = entry()
        data["simulation"]["simulation_params"]["bash"] = "echo nope"
        with self.assertRaises(ValidationError):
            MockSimulationJob.from_mock_entry(data)

    def test_settings_validation_covers_types_ranges_enums_and_nested_values(self):
        cases = {
            "gromacsVersion": ["bash", None, []],
            "proteinId": ["0ABC", "1A", "1AKI;echo hi", "[PDB_ID]"],
            "forceField": ["arbitrary", "$(echo nope)"],
            "waterModel": ["tip9p", []],
            "boxType": ["sphere"],
            "boxDistance": [0, -1, True, float("nan"), float("inf"), "1"],
            "cleanProtein": [1, "true", None],
            "ionConcentration": [False, float("inf"), "0.15"],
            "positiveIon": ["K"],
            "negativeIon": ["BR"],
            "solventGroup": ["OTHER"],
            "maxIonWarnings": [True, "1", 1.5],
            "verificationParams": [{"temperature": True}, {"temperature": 1, "pressure": False, "system_volume": False}],
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    data = entry()
                    data["simulation"]["simulation_params"][field] = value
                    with self.assertRaises(ValidationError):
                        MockSimulationJob.from_mock_entry(data)

    def test_force_field_and_water_compatibility_follows_backend_schema(self):
        data = entry()
        settings = data["simulation"]["simulation_params"]
        settings.update(forceField="gromos54a7", waterModel="tip3p")
        with self.assertRaisesRegex(ValidationError, "not supported"):
            MockSimulationJob.from_mock_entry(data)
        settings.update(forceField="amber03", waterModel="SPC216")
        MockSimulationJob.from_mock_entry(data)

    def test_metadata_requires_normalized_keyword_list(self):
        data = entry()
        metadata = {
            "entryId": "1AKI", "title": None, "deposited_atom_count": None,
            "experimental_method": None, "molecular_weight": None,
            "pdbx_database_id_DOI": None, "citation_title": None, "pdbx_keywords": [],
            "initial_release_date": None, "revision_date": None,
        }
        data["simulation"]["simulation_params"]["proteinMetadata"] = metadata
        MockSimulationJob.from_mock_entry(data)
        metadata["pdbx_keywords"] = "PROTEIN"
        with self.assertRaises(ValidationError):
            MockSimulationJob.from_mock_entry(data)

    def test_drafts_require_valid_values_inside_present_nested_objects(self):
        data = entry()["simulation"]
        data["isComplete"] = False
        metadata = {
            "entryId": "1AKI", "title": None, "deposited_atom_count": None,
            "experimental_method": None, "molecular_weight": None,
            "pdbx_database_id_DOI": None, "citation_title": None, "pdbx_keywords": [],
            "initial_release_date": None, "revision_date": None,
        }
        for params in (
            {"verificationParams": {"temperature": True, "pressure": None, "system_volume": False}},
            {"proteinMetadata": dict(metadata, entryId=None)},
            {"proteinMetadata": dict(metadata, pdbx_keywords=None)},
        ):
            with self.subTest(params=params):
                data["simulation_params"] = params
                with self.assertRaises(ValidationError):
                    SimulationRecord.from_dict(data)

    def test_local_priorities_failure_flags_and_submission_timestamps_are_strict(self):
        for field, values in {
            "priority": [0, 4, True, 2.0, "high", None],
            "mock_failure": [1, "false", None],
            "submitted_at": ["2026-01-01T12:00:00", "", None],
        }.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    data = entry()
                    data[field] = value
                    with self.assertRaises(ValidationError):
                        MockSimulationJob.from_mock_entry(data)

    def test_saved_mdp_fields_and_optional_density_survive_mapped_record_round_trip(self):
        data = entry()["simulation"]
        settings = data["simulation_params"]
        settings.update(temperatureK=310, pressureBar=None, nvtLengthPs=50, nptLengthPs=None,
                        productionLengthNs=0.5, bondConstraints="all-bonds", minimizationForceTolerance=500,
                        minimizationMaxSteps=10000, compressibility=4.5e-5, restrainProtein=False, energyIntervalPs=2)
        settings["verificationParams"]["density"] = True
        record = SimulationRecord.from_dict(data)
        self.assertEqual(record.parameters, settings)
        self.assertEqual(SimulationRecord.from_dict(record.to_dict()), record)
        for field, value in (("temperatureK", True), ("nvtLengthPs", "50"), ("minimizationMaxSteps", 2.5),
                             ("restrainProtein", 0), ("bondConstraints", False)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                SimulationRecord.from_dict(dict(data, simulation_params=dict(settings, **{field: value})))
        for value in (None, 1, "true"):
            settings["verificationParams"]["density"] = value
            with self.subTest(density=value), self.assertRaises(ValidationError):
                SimulationRecord.from_dict(data)

    def test_offsets_are_normalized_and_uuid_case_cannot_bypass_deduplication(self):
        data = entry()
        data["simulation"]["id"] = "A1234567-1234-4000-8000-000000000001"
        data["submitted_at"] = "2026-01-01T04:00:00-08:00"
        item = MockSimulationJob.from_mock_entry(data)
        self.assertEqual(item.id, data["simulation"]["id"].lower())
        self.assertEqual(item.submitted_at.isoformat(), "2026-01-01T12:00:00+00:00")
