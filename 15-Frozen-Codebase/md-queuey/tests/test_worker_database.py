"""Offline checks for daemon-only SQL calls and transactional admission."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.service.allowlist import Allowlist
from src.service.config import Config
from src.service.database import DatabaseError, OwnershipLost, RejectedRun, UnconfirmedClaim, WorkerDatabase
from src.unpacker import PendingSimulation, unpack_claim
from src.unpacker.validation import ValidationError
from tests.test_migration_007 import OTHER_ID, RUN_ID, claim_payload


def pending(data):
    return {key: data[key] for key in ("run_id", "simulation_id", "simulation_version",
                                       "requested_at", "owner_user_id") if key in data}


class AllowlistTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.users = self.directory / "allowed_uids.txt"
        self.ids = self.directory / "allowed_simulations.txt"
        self.users.write_text("  # comment\n\nOwnerA\n OwnerA \n")
        self.ids.write_text(OTHER_ID.upper() + "\n")

    def test_authorize_simulation_or_owner_on_both_responses(self):
        policy = Allowlist.load(self.directory)
        self.assertEqual(policy.user_ids, {"OwnerA"})
        self.assertEqual(policy.simulation_ids, {OTHER_ID})
        original = claim_payload()["simulation_id"]
        for owner, simulation, expected in [
            (None, original, False), (None, OTHER_ID, True), ("OwnerA", original, True),
            ("OwnerA", OTHER_ID, True), ("ownera", original, False), ("unlisted", OTHER_ID, True),
        ]:
            with self.subTest(owner=owner, simulation=simulation):
                data = dict(claim_payload(), simulation_id=simulation)
                if owner:
                    data["owner_user_id"] = owner
                row = PendingSimulation.from_dict(pending(data))
                claim = unpack_claim(data)
                self.assertEqual(policy.allows(row), expected)
                self.assertEqual(policy.allows(claim), expected)
                self.assertEqual(unpack_claim(claim.to_dict()), claim)
                self.assertEqual(claim.to_dict().get("owner_user_id"), owner)
                self.assertEqual(row.to_dict(), pending(data))

    def test_empty_missing_malformed_and_run_id(self):
        self.users.write_text("")
        for contents in ("", RUN_ID):
            self.ids.write_text(contents)
            self.assertFalse(Allowlist.load(self.directory).allows(unpack_claim(claim_payload())))
        self.ids.write_text("# ID\ninvalid")
        with self.assertRaisesRegex(ValidationError, "line 2"):
            Allowlist.load(self.directory)
        self.users.unlink()
        with self.assertRaises(FileNotFoundError):
            Allowlist.load(self.directory)
        with self.assertRaises(ValidationError):
            unpack_claim(dict(claim_payload(), owner_user_id=123))

    def test_config_file_is_explicit_and_never_prints_dsn(self):
        env = self.directory / ".env.local"
        env.write_text("DAEMON_CONNECTION_STRING='private'\nMD_QUEUEY_POLL_INTERVAL=12\n")
        with patch.dict("os.environ", {}, clear=True):
            self.assertFalse(Config.from_args([]).dsn)
            config = Config.from_args(["--env-file", str(env)])
        self.assertEqual(config.dsn, "private")
        self.assertNotIn("private", repr(config))
        self.assertEqual(config.poll_seconds, 12)
        with self.assertRaises(ValidationError):
            Config(heartbeat_seconds=100)


class SqlError(Exception):
    def __init__(self, code):
        super().__init__("secret server text")
        self.sqlstate = code


class WorkerDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.driver = MagicMock(Error=SqlError)
        self.driver.conninfo.conninfo_to_dict.return_value = {"host": "db.test"}
        module = patch.dict(sys.modules, {"psycopg": self.driver})
        module.start()
        self.addCleanup(module.stop)
        self.context = self.driver.connect.return_value
        self.conn = self.context.__enter__.return_value
        self.row = self.conn.execute.return_value.fetchone
        self.db = WorkerDatabase("private")
        self.policy = Allowlist(frozenset({"owner"}), frozenset({OTHER_ID}))

    def test_reject_actual_claim_in_same_transaction_even_after_approved_preview(self):
        preview = pending(dict(claim_payload(), run_id=OTHER_ID, simulation_id=OTHER_ID))
        receipt = dict(run_id=RUN_ID, status="failed", stop_requested=False)
        self.row.side_effect = [([preview],), (claim_payload(),), (receipt,)]
        self.assertTrue(self.policy.allows(self.db.pending(self.policy)[0]))
        rejected = self.db.claim("worker", self.policy)
        self.assertEqual(rejected, RejectedRun(RUN_ID, claim_payload()["simulation_id"]))
        self.assertIsNone(self.context.__exit__.call_args.args[0])
        self.assertEqual(self.driver.connect.call_count, 2)
        self.assertEqual(self.context.__exit__.call_count, 2)
        self.assertEqual(self.driver.connect.call_args.kwargs["sslmode"], "require")
        reserve, reject = self.conn.execute.call_args_list[1:]
        self.assertIn("daemon_claim_simulation", reserve.args[0])
        self.assertEqual(reserve.args[1], ("worker",))
        self.assertIn("daemon_update_status", reject.args[0])
        self.assertEqual(reject.args[1], (RUN_ID, "worker", "failed", "allowlist", rejected.error))

    def test_excluded_settings_need_no_decoding_but_approved_settings_are_validated(self):
        data = dict(claim_payload(), settings={})
        receipt = dict(run_id=RUN_ID, status="failed", stop_requested=False)
        self.row.side_effect = [(data,), (receipt,), (dict(data, simulation_id=OTHER_ID),)]
        self.assertIsInstance(self.db.claim("worker", self.policy), RejectedRun)
        with self.assertRaises(ValidationError):
            self.db.claim("worker", self.policy)
        self.assertIs(self.context.__exit__.call_args.args[0], ValidationError)

    def test_invalid_rejection_receipt_rolls_back_reservation(self):
        for run_id, status in [(OTHER_ID, "failed"), (RUN_ID, "running")]:
            self.row.side_effect = [(claim_payload(),), (dict(run_id=run_id, status=status, stop_requested=False),)]
            with self.assertRaisesRegex(ValidationError, "Mismatched status receipt"):
                self.db.claim("worker", self.policy)
            self.assertIs(self.context.__exit__.call_args.args[0], ValidationError)

    def test_lost_rejection_commit_never_returns_a_reservation_to_release(self):
        self.row.side_effect = [(claim_payload(),), (dict(run_id=RUN_ID, status="failed", stop_requested=False),)]
        self.context.__exit__.side_effect = SqlError(None)
        with self.assertRaises(DatabaseError) as caught:
            self.db.claim("worker", self.policy)
        self.assertNotIsInstance(caught.exception, UnconfirmedClaim)

    def test_approved_claim_after_excluded_preview_still_runs(self):
        self.row.side_effect = [([pending(claim_payload())],), (dict(claim_payload(), simulation_id=OTHER_ID),)]
        self.assertFalse(self.policy.allows(self.db.pending(self.policy)[0]))
        self.assertEqual(self.db.claim("worker", self.policy).simulation_id, OTHER_ID)
        self.assertEqual(self.conn.execute.call_count, 2)

    def test_filtered_overloads_and_empty_claim(self):
        db = WorkerDatabase("private", filtered=True)
        self.row.side_effect = [([],), (dict(claim_payload(), owner_user_id="owner"),), (None,)]
        self.assertEqual(db.pending(self.policy), [])
        self.assertEqual(self.conn.execute.call_args.args[1], (["owner"], [OTHER_ID]))
        self.assertEqual(db.claim("worker", self.policy).run_id, RUN_ID)
        self.assertEqual(self.conn.execute.call_args.args[1], ("worker", ["owner"], [OTHER_ID]))
        self.assertIsNone(db.claim("worker", self.policy))
        self.assertIsNone(self.context.__exit__.call_args.args[0])

    def test_lost_commit_identifies_the_uncertain_reservation(self):
        self.row.return_value = (dict(claim_payload(), simulation_id=OTHER_ID),)
        self.context.__exit__.side_effect = SqlError(None)
        with self.assertRaises(UnconfirmedClaim) as caught:
            self.db.claim("worker", self.policy)
        self.assertEqual(caught.exception.claim.run_id, RUN_ID)

    def test_status_receipt_and_idempotent_results(self):
        self.row.return_value = (dict(run_id=RUN_ID, status="running", stop_requested=True),)
        self.assertTrue(self.db.update(RUN_ID, "worker", "running", "md")["stop_requested"])
        self.row.return_value = (dict(run_id=RUN_ID, status="finished", already_recorded=True),)
        payload = {"exit_code": 0}
        self.assertTrue(self.db.results(RUN_ID, "worker", payload)["already_recorded"])
        self.assertEqual(json.loads(self.conn.execute.call_args.args[1][2]), payload)
        with self.assertRaises(ValidationError):
            self.db.results(OTHER_ID, "worker", payload)

    def test_safe_errors_ownership_and_tls(self):
        for code, error in [("PT404", OwnershipLost), ("PT409", OwnershipLost), (None, DatabaseError)]:
            self.conn.execute.side_effect = SqlError(code)
            with self.assertRaises(error) as caught:
                self.db.update(RUN_ID, "worker", "running")
            self.assertNotIn("secret", str(caught.exception))
        self.driver.conninfo.conninfo_to_dict.return_value = {"host": "db", "sslmode": "disable"}
        with self.assertRaisesRegex(DatabaseError, "TLS"):
            self.db.check()

    def test_rejects_pooled_neon_and_wrong_role_before_connecting(self):
        for host, user, message in [
            ("ep-private-pooler.us.aws.neon.tech", "neondb_owner", "daemon.*Connection pooling"),
            ("ep-private-pooler.us.aws.neon.tech", "daemon", "Connection pooling"),
            ("ep-private.us.aws.neon.tech", "neondb_owner", "dedicated daemon"),
        ]:
            with self.subTest(host=host, user=user):
                self.driver.conninfo.conninfo_to_dict.return_value = {"host": host, "user": user}
                with self.assertRaisesRegex(DatabaseError, message) as caught:
                    self.db.check()
                self.assertNotIn("private", str(caught.exception))
                self.driver.connect.assert_not_called()

    def test_direct_neon_login_failure_keeps_server_text_private(self):
        self.driver.conninfo.conninfo_to_dict.return_value = {
            "host": "ep-private.us.aws.neon.tech", "user": "daemon",
        }
        for code, detail in [(None, "password authentication failed"), ("28P01", "login rejected")]:
            error = SqlError(code)
            error.args = (f"{detail} for secret",)
            self.driver.connect.side_effect = error
            with self.assertRaisesRegex(DatabaseError, "daemon password") as caught:
                self.db.check()
            self.assertNotIn("secret", str(caught.exception))
            self.assertNotIn("private", str(caught.exception))

    def test_preflight_does_not_execute_mutating_functions(self):
        self.row.return_value = ("daemon",)
        self.conn.execute.return_value.fetchall.return_value = []
        self.db.check()
        for call in self.conn.execute.call_args_list:
            self.assertNotIn("SELECT worker.", call.args[0])
        self.conn.execute.return_value.fetchall.return_value = [("worker.missing()",)]
        with self.assertRaisesRegex(DatabaseError, "missing"):
            self.db.check()
        self.row.return_value = ("wrong_account",)
        with self.assertRaisesRegex(DatabaseError, "dedicated"):
            self.db.check()
