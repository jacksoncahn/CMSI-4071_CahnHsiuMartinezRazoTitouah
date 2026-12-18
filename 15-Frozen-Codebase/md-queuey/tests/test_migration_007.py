"""Offline examples of the simulation, run and worker contracts in migration 007."""

from pathlib import Path
import unittest

from src.json_io import read_json
from src.mdp import GenerationLimits, generate_mdp
from src.scheduler.models import SubmittedJob
from src.unpacker import (
    SimulationRecord, SimulationResultRow, SimulationRow, SimulationRunRow,
    unpack_claim, unpack_pending_simulations, unpack_recovery, unpack_result_receipt,
    unpack_simulation_results, unpack_simulation_runs, unpack_simulations, unpack_status_update,
)
from src.unpacker.validation import ValidationError


FIXTURE = Path(__file__).parent / "fixtures" / "simulation_mdp.json"
RUN_ID = "a1234567-1234-4000-8000-000000000001"
OTHER_ID = "b1234567-1234-4000-8000-000000000002"
REQUESTED = "2026-12-10T10:00:00+00:00"
CLAIMED = "2026-12-10T10:01:00+00:00"
FINISHED = "2026-12-10T10:02:00+00:00"


def public_row():
    row = read_json(FIXTURE)
    del row["status"]
    return row


def view_row(status="ready", **changes):
    row = public_row()
    del row["owner_user_id"]
    row.update(status=status, is_complete=status != "incomplete", stop_requested=False,
               latest_run_id=None if status in ("ready", "incomplete") else RUN_ID)
    row.update(changes)
    return row


def claim_payload():
    settings = public_row()
    del settings["owner_user_id"]
    return {
        "run_id": RUN_ID, "simulation_id": settings.pop("id"),
        "simulation_version": settings.pop("current_version"),
        "requested_at": REQUESTED, "claimed_at": CLAIMED,
        "sim_name": settings.pop("sim_name"),
        "simulation_created_at": settings.pop("created_at"),
        "version_created_at": settings.pop("updated_at"),
        "is_complete": settings.pop("is_complete"), "settings": settings,
    }


class SimulationsTests(unittest.TestCase):
    def test_public_export_omits_status_and_keeps_owner(self):
        public, legacy = unpack_simulations([public_row(), read_json(FIXTURE)])
        self.assertIsNone(public.status)
        self.assertEqual(len(public.to_dict()), 62)
        self.assertNotIn("status", public.to_dict())
        self.assertEqual(public.parameters, legacy.parameters)
        record = public.to_simulation_record()
        self.assertNotIn("status", record.to_dict())
        self.assertEqual(record.to_dict()["ownerUserId"], public.owner_user_id)
        self.assertEqual(SimulationRecord.from_dict(record.to_dict()), record)

    def test_api_status_and_run_metadata_round_trip_separately_from_settings(self):
        for status in ("incomplete", "ready", "queued", "running", "finished", "failed"):
            with self.subTest(status=status):
                data = view_row(status, stop_requested=status == "running")
                row = SimulationRow.from_dict(data)
                self.assertEqual(len(row.to_dict()), 64)
                self.assertNotIn("owner_user_id", row.to_dict())
                self.assertEqual(SimulationRow.from_dict(row.to_dict()), row)
                record = row.to_simulation_record()
                mapped = record.to_dict()
                self.assertEqual(mapped["status"], status)
                self.assertEqual(mapped["latestRunId"], data["latest_run_id"])
                self.assertIs(mapped["stopRequested"], data["stop_requested"])
                self.assertNotIn("ownerUserId", mapped)
                self.assertEqual(record.parameters, SimulationRow.from_dict(public_row()).parameters)
                self.assertEqual(SimulationRecord.from_dict(mapped), record)

    def test_frontend_projection_can_omit_stop_flag_and_show_a_newer_draft(self):
        data = view_row("running", latest_run_id=RUN_ID.upper(), is_complete=False, protein_id=None)
        del data["stop_requested"]
        row = SimulationRow.from_dict(data)
        self.assertEqual(row.latest_run_id, RUN_ID)
        self.assertNotIn("stop_requested", row.to_dict())
        mapped = row.to_simulation_record().to_dict()
        self.assertNotIn("stopRequested", mapped)
        self.assertIsNone(SimulationRecord.from_dict(mapped).stop_requested)
        with self.assertRaises(ValidationError):
            SimulationRecord.from_dict(dict(mapped, latestRunId=None))
        with self.assertRaises(ValidationError):
            SimulationRecord.from_dict(dict(mapped, stopRequested=1))

    def test_inconsistent_api_state_and_mixed_shapes_are_rejected(self):
        invalid = [
            view_row("running", latest_run_id=None), view_row("queued", stop_requested=True),
            view_row("ready", is_complete=False), view_row("incomplete", is_complete=True),
            view_row("cancelled"), view_row("unknown"), view_row("finished", latest_run_id="invalid"),
            view_row(stop_requested=0), view_row(stop_requested=None), view_row(owner_user_id="owner"),
            dict(public_row(), latest_run_id=None), dict(public_row(), owner_user_id=None),
        ]
        for data in invalid:
            with self.subTest(status=data.get("status")), self.assertRaises(ValidationError):
                SimulationRow.from_dict(data)

    def test_explicit_submissions_survive_restart_and_do_not_reuse_a_previous_run_id(self):
        for data in (public_row(), view_row(latest_run_id=RUN_ID), read_json(FIXTURE)):
            with self.subTest(status=data.get("status")):
                job = SubmittedJob(row=SimulationRow.from_dict(data), limits=GenerationLimits())
                self.assertNotEqual(job.execution_id, RUN_ID)
                self.assertEqual(SubmittedJob.from_dict(job.to_dict()), job)
        for status in ("incomplete", "queued", "running", "finished", "failed"):
            with self.subTest(status=status), self.assertRaises(ValidationError):
                SubmittedJob(row=SimulationRow.from_dict(view_row(status)), limits=GenerationLimits())


class WorkerTests(unittest.TestCase):
    def test_pending_list_preserves_order_and_has_no_settings(self):
        pending = dict(run_id=RUN_ID, simulation_id=OTHER_ID, simulation_version=2, requested_at=REQUESTED)
        items = [pending, dict(pending, run_id=OTHER_ID, simulation_id=RUN_ID)]
        self.assertEqual([entry.to_dict() for entry in unpack_pending_simulations(items)], items)
        self.assertEqual(unpack_pending_simulations([]), [])
        with self.assertRaisesRegex(ValidationError, r"pending_simulations\[1\].*simulation_version"):
            unpack_pending_simulations([pending, dict(pending, simulation_version=True)])
        with self.assertRaises(ValidationError):
            unpack_claim(pending)
        self.assertIsNone(unpack_claim(None))

    def test_claim_is_an_immutable_pinned_version_and_generates_the_same_files(self):
        data = claim_payload()
        self.assertEqual(len(data["settings"]), 55)
        claim = unpack_claim(data)
        record = claim.to_simulation_record()
        self.assertEqual(record.id, data["simulation_id"])
        self.assertEqual(record.latest_run_id, RUN_ID)
        self.assertEqual(record.current_version, data["simulation_version"])
        self.assertEqual(record.updated_at, claim.version_created_at)
        self.assertEqual(unpack_claim(claim.to_dict()), claim)
        self.assertEqual(SimulationRecord.from_dict(record.to_dict()), record)
        data["settings"]["temperature_k"] = 330
        claim.settings["temperature_k"] = 340
        claim.parameters["temperatureK"] = 350
        source = SimulationRow.from_dict(public_row())
        edited = SimulationRow.from_dict(view_row("running", current_version=6, temperature_k=320))
        self.assertEqual(claim.parameters, source.parameters)
        self.assertEqual(generate_mdp(claim.parameters).files, generate_mdp(source.parameters).files)
        self.assertNotEqual(generate_mdp(claim.parameters).files, generate_mdp(edited.parameters).files)

    def test_claim_requires_a_complete_snapshot_and_no_version_or_run_fields_in_settings(self):
        data = claim_payload()
        for changes in ({"run_id": "bad"}, {"simulation_version": 0}, {"claimed_at": "2026-01-01"},
                        {"is_complete": 1}, {"is_complete": False}, {"status": "running"}, {"settings": []}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                unpack_claim(dict(data, **changes))
        for key in ("temperature_k", "verification_pressure", "protein_id", "version_number", "run_id", "script"):
            with self.subTest(key=key), self.assertRaisesRegex(ValidationError, key):
                unpack_claim(dict(data, settings=dict(data["settings"], **{key: None})))
        data["settings"].update(cutoff_nm=None, verification_density=None)
        claim = unpack_claim(data)
        self.assertIsNone(claim.settings["verification_density"])
        self.assertFalse(claim.parameters["verificationParams"]["density"])
        with self.assertRaises(ValidationError):
            SimulationRow.from_dict(data)

    def test_worker_replies_distinguish_cancellation_results_and_recovery(self):
        update = dict(run_id=RUN_ID, status="cancelled", stop_requested=True)
        receipt = dict(run_id=RUN_ID, status="finished", already_recorded=True)
        recovery = dict(requeued=[RUN_ID], cancelled=[OTHER_ID], failed=[])
        self.assertEqual(unpack_status_update(update), update)
        self.assertEqual(unpack_result_receipt(receipt), receipt)
        self.assertEqual(unpack_recovery(recovery), recovery)
        for parse, value in (
            (unpack_status_update, dict(update, status="finished")),
            (unpack_status_update, dict(update, stop_requested="true")),
            (unpack_result_receipt, dict(receipt, status="running")),
            (unpack_result_receipt, dict(receipt, already_recorded=0)),
            (unpack_recovery, dict(recovery, failed=["bad"])),
        ):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                parse(value)


class HistoryTests(unittest.TestCase):
    def test_public_and_api_run_history_obey_lifecycle_and_worker_visibility(self):
        queued = dict(id=RUN_ID, simulation_id=OTHER_ID, simulation_version=1, requested_at=REQUESTED,
                      status="queued", attempts=0)
        running = dict(queued, status="running", attempts=1, claimed_at=CLAIMED, current_step="nvt")
        stopped = dict(running, status="cancelled", stop_requested_at=CLAIMED, finished_at=FINISHED)
        cancelled = dict(queued, status="cancelled", finished_at=FINISHED)
        finished = dict(running, status="finished", finished_at=FINISHED, acknowledged_at=FINISHED)
        api = unpack_simulation_runs([queued, running, stopped, cancelled, finished])
        for run in api:
            self.assertEqual(len(run.to_dict()), 13)
            self.assertNotIn("claimed_by", run.to_dict())
            self.assertEqual(SimulationRunRow.from_dict(run.to_dict()), run)
        public = SimulationRunRow.from_dict(dict(running, claimed_by="worker-1"))
        self.assertEqual(public.to_dict()["claimed_by"], "worker-1")
        for invalid in (dict(running, claimed_by=None), dict(running, claimed_at=None),
                        dict(queued, stop_requested_at=CLAIMED), dict(queued, attempts=True),
                        dict(cancelled, acknowledged_at=FINISHED), dict(finished, finished_at=None)):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                SimulationRunRow.from_dict(invalid)

    def test_results_keep_summary_and_metrics_and_check_generated_duration(self):
        data = dict(run_id=RUN_ID, simulation_id=OTHER_ID, simulation_version=2, exit_code=0,
                    started_at=CLAIMED, finished_at=FINISHED, recorded_at=FINISHED, runtime_seconds=60,
                    summary={"files": ["md.log"]}, average_temperature_k=310, average_pressure_bar=-1.2,
                    average_density_kg_m3=980, final_potential_energy_kj_mol=-100, simulated_time_ps=50)
        result, = unpack_simulation_results([data])
        data["summary"]["files"].clear()
        self.assertEqual(result.summary["files"], ["md.log"])
        self.assertEqual(len(result.to_dict()), 17)
        self.assertEqual(SimulationResultRow.from_dict(result.to_dict()), result)
        for changes in ({"runtime_seconds": -1}, {"runtime_seconds": 1}, {"average_density_kg_m3": 0},
                        {"summary": []}, {"failed_step": "nvt"}, {"exit_code": False}, {"log_tail": "x" * 20001}):
            with self.subTest(field=next(iter(changes))), self.assertRaises(ValidationError):
                SimulationResultRow.from_dict(dict(data, **changes))
