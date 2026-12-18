"""Short-lived, transactional calls to the PostgreSQL worker functions."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from .allowlist import Allowlist
from ..unpacker import (
    ClaimedSimulation, PendingSimulation, unpack_claim, unpack_pending_simulations,
    unpack_result_receipt, unpack_status_update,
)
from ..unpacker.validation import ValidationError


class DatabaseError(RuntimeError):
    """A safe diagnostic without credentials, settings or server exception text."""


class OwnershipLost(DatabaseError):
    """The run has disappeared or another worker owns it."""


@dataclass(frozen=True)
class RejectedRun:
    """A submission already marked failed in the reservation transaction."""

    run_id: str
    simulation_id: str
    step = "allowlist"
    error = "Simulation failed the worker's allowlist check. Execution never started."


class UnconfirmedClaim(DatabaseError):
    """The server returned a reservation but the commit reply was lost."""

    def __init__(self, claim: ClaimedSimulation):
        super().__init__("Reservation commit could not be confirmed")
        self.claim = claim


class WorkerDatabase:
    def __init__(self, dsn: str, *, filtered: bool = False) -> None:
        self._dsn = dsn
        self.filtered = filtered

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        if not self._dsn:
            raise DatabaseError("Set DAEMON_CONNECTION_STRING in the environment or --env-file")
        try:
            import psycopg
        except ImportError:
            raise DatabaseError("Install MD-Queuey with psycopg[binary] to connect") from None
        try:
            try:
                options = psycopg.conninfo.conninfo_to_dict(self._dsn)
            except (ValueError, psycopg.Error):
                raise DatabaseError("Invalid DAEMON_CONNECTION_STRING") from None
            if not options.get("host") or options["host"].startswith("/"):
                raise DatabaseError("Use a direct PostgreSQL hostname")
            # Neon's pooler rejects the startup timeouts before we can check session_user.
            host = options["host"].lower().rstrip(".")
            if host.endswith(".neon.tech") and host.partition(".")[0].endswith("-pooler"):
                raise DatabaseError(
                    "Pooled Neon URL. In Neon Connect, select the daemon role, turn off "
                    "Connection pooling and copy the full URL into DAEMON_CONNECTION_STRING."
                )
            if "user" in options and options["user"] != "daemon":
                raise DatabaseError(
                    "Wrong database role. Use the full connection string for the dedicated daemon login."
                )
            tls = options.get("sslmode", "require")
            if tls not in ("require", "verify-ca", "verify-full"):
                raise DatabaseError("The daemon connection requires TLS")
            with psycopg.connect(
                self._dsn, sslmode=tls, connect_timeout=5, application_name="md-queuey",
                keepalives=1, keepalives_idle=10, keepalives_interval=5, keepalives_count=3,
                options="-c statement_timeout=8000 -c lock_timeout=4000",
            ) as conn:
                if not conn.pgconn.ssl_in_use:
                    raise DatabaseError("The daemon connection requires TLS")
                yield conn
        except psycopg.Error as exc:
            if exc.sqlstate in ("PT404", "PT409"):
                raise OwnershipLost("Run no longer held by this worker") from None
            if exc.sqlstate == "28P01" or "password authentication failed" in str(exc).lower():
                raise DatabaseError(
                    "Database authentication failed. Check the daemon password for the selected branch."
                ) from None
            raise DatabaseError(f"Database request failed ({exc.sqlstate or type(exc).__name__})") from None

    def check(self) -> None:
        required = [
            "worker.daemon_get_pending_simulations(text[],uuid[],integer)" if self.filtered
            else "worker.daemon_get_pending_simulations(integer)",
            "worker.daemon_claim_simulation(text,text[],uuid[])" if self.filtered
            else "worker.daemon_claim_simulation(text)",
            "worker.daemon_update_status(uuid,text,text,text,text)",
            "worker.daemon_add_sim_results(uuid,text,jsonb)",
        ]
        with self._connection() as conn:
            if conn.execute("SELECT session_user").fetchone()[0] != "daemon":
                raise DatabaseError("Use the dedicated daemon login")
            missing = conn.execute(
                "SELECT sig FROM unnest(%s::text[]) AS f(sig) "
                "WHERE has_function_privilege(session_user, to_regprocedure(sig), 'EXECUTE') IS NOT TRUE",
                (required,),
            ).fetchall()
            if missing:
                raise DatabaseError("Missing or inaccessible worker function " + missing[0][0])

    def pending(self, allowed: Allowlist) -> list[PendingSimulation]:
        with self._connection() as conn:
            if self.filtered:
                row = conn.execute(
                    "SELECT worker.daemon_get_pending_simulations(%s::text[], %s::uuid[], 100)",
                    (sorted(allowed.user_ids), sorted(allowed.simulation_ids)),
                ).fetchone()
            else:
                row = conn.execute("SELECT worker.daemon_get_pending_simulations(100)").fetchone()
            return unpack_pending_simulations(row[0])

    def claim(self, worker: str, allowed: Allowlist) -> ClaimedSimulation | RejectedRun | None:
        """Reserve an approved run or atomically fail the actual excluded run."""
        claim = None
        try:
            with self._connection() as conn:
                if self.filtered:
                    row = conn.execute(
                        "SELECT worker.daemon_claim_simulation(%s, %s::text[], %s::uuid[])",
                        (worker, sorted(allowed.user_ids), sorted(allowed.simulation_ids)),
                    ).fetchone()
                else:
                    row = conn.execute("SELECT worker.daemon_claim_simulation(%s)", (worker,)).fetchone()
                if row[0] is None:
                    return None
                # A preview can be stale. Only the reservation identifies the run we hold.
                run = PendingSimulation.from_claim(row[0])
                if not allowed.allows(run):
                    rejected = RejectedRun(run.run_id, run.simulation_id)
                    self._update_status(conn, run.run_id, worker, "failed", rejected.step, rejected.error)
                    return rejected
                claim = unpack_claim(row[0])
        except DatabaseError:
            if claim is not None:
                raise UnconfirmedClaim(claim) from None
            raise
        return claim

    def update(self, run_id: str, worker: str, status: str, step: str | None = None,
               error: str | None = None) -> dict[str, Any]:
        with self._connection() as conn:
            return self._update_status(conn, run_id, worker, status, step, error)

    @staticmethod
    def _update_status(conn: Any, run_id: str, worker: str, status: str, step: str | None,
                       error: str | None) -> dict[str, Any]:
        row = conn.execute(
            "SELECT worker.daemon_update_status(%s, %s, %s, %s, %s)",
            (run_id, worker, status, step, error),
        ).fetchone()
        reply = unpack_status_update(row[0])
        valid = {status, "cancelled"} if status == "queued" else {status}
        if reply["run_id"] != run_id or reply["status"] not in valid:
            raise ValidationError("Mismatched status receipt")
        return reply

    def results(self, run_id: str, worker: str, results: dict[str, Any]) -> dict[str, Any]:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT worker.daemon_add_sim_results(%s, %s, %s::jsonb)",
                (run_id, worker, json.dumps(results, allow_nan=False)),
            ).fetchone()
            reply = unpack_result_receipt(row[0])
            if reply["run_id"] != run_id:
                raise ValidationError("Mismatched result receipt")
            return reply
