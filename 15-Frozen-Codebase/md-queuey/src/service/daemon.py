"""One worker slot. Only the controller thread may reserve or finalize a run."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from threading import Event, RLock, Thread
from time import monotonic
from typing import Any, Callable
from uuid import uuid4

from ..runner.gromacs import RunControl
from ..runner.gromacs_runner import GromacsSimulationRunner
from ..runner.results_processor import create_working_directory, save_result
from ..scheduler.locking import acquire_lock
from ..scheduler.models import ClaimedJob
from ..unpacker import ClaimedSimulation, PendingSimulation
from ..unpacker.validation import ValidationError, utc_now
from .allowlist import Allowlist
from .config import Config
from .database import DatabaseError, OwnershipLost, RejectedRun, UnconfirmedClaim, WorkerDatabase
from .reports import Journal, deliver, result_payload


# Migration 007 recovers a run after 600 seconds without a heartbeat.
STOP_AFTER_SECONDS = 540


@dataclass
class ActiveRun:
    claim: ClaimedSimulation
    control: RunControl = field(default_factory=RunControl)
    started: float = field(default_factory=monotonic)
    last_contact: float = field(default_factory=monotonic)
    reason: str | None = None


class Daemon:
    def __init__(self, config: Config, db: WorkerDatabase | None = None, *,
                 runner_factory: Callable = GromacsSimulationRunner) -> None:
        self.config = config
        self.db = db or WorkerDatabase(config.dsn, filtered=config.filtered_rpcs)
        self.runner_factory = runner_factory
        self.worker = "worker-" + uuid4().hex
        self.polling = False
        self._activated = False
        self.active: ActiveRun | None = None
        self.queue: list[tuple[PendingSimulation, bool]] = []
        self.activity: deque[str] = deque(maxlen=200)
        self.follow: Callable[[str], None] | None = None
        self.lock = RLock()
        self._wake = Event()
        self._closing = False
        self._controller = Thread(target=self._loop, name="queue-controller")

    def __enter__(self) -> Daemon:
        directory = self.config.directory
        directory.mkdir(parents=True, exist_ok=True)
        self._owner = acquire_lock(directory / ".worker.lock")
        try:
            self.journal = Journal(directory)
            self._controller.start()
        except BaseException:
            self._owner.close()
            raise
        return self

    def __exit__(self, *args: object) -> None:
        with self.lock:
            self._closing = True
            self.polling = False
            self._wake.set()
        self._controller.join()
        self._owner.close()

    def log(self, message: str) -> None:
        with self.lock:
            self.activity.append(f"{utc_now():%H:%M:%S} UTC  {message}")
            if self.follow:
                self.follow(self.activity[-1])

    def preflight(self) -> None:
        Allowlist.load(self.config.allowlist_dir)
        self.db.check()
        self.runner_factory(self.config.runner, control=RunControl()).check_installation(self.config.directory)
        self.log("Database functions, allowlists, output and GROMACS checked")

    def toggle(self) -> None:
        if not self.polling:
            self.preflight()
        with self.lock:
            self.polling = not self.polling
            self._activated = True
            self.log("Polling enabled" if self.polling else "Polling paused. Active reporting continues.")
            self._wake.set()

    def preview(self) -> list[tuple[PendingSimulation, bool]]:
        allowed = Allowlist.load(self.config.allowlist_dir)
        rows = [(run, allowed.allows(run)) for run in self.db.pending(allowed)]
        with self.lock:
            self.queue = [(run, ok) for run, ok in rows if not self.active or self.active.claim.run_id != run.run_id]
            self.log(f"Queue preview: {sum(ok for _, ok in rows)} eligible of {len(rows)} visible")
            return self.queue.copy()

    def cancel_waiting(self, run_id: str) -> None:
        with self.lock:
            if not any(row.run_id == run_id and ok for row, ok in self.queue):
                raise ValidationError("Run is no longer waiting or is excluded")
            self.journal.cancelled.add(run_id)
            self.journal.save()
            self.log(f"Local cancellation saved for {run_id}")
            self._wake.set()

    def stop_active(self, run_id: str) -> None:
        with self.lock:
            if not self.active or self.active.claim.run_id != run_id:
                raise ValidationError("That run is no longer active")
            self._stop(self.active, "operator")

    def _stop(self, active: ActiveRun, reason: str) -> None:
        with self.lock:
            if active.reason is None or reason in ("frontend", "ownership_lost"):
                active.reason = reason
                active.control.stop.set()
                self.log(f"Stopping {active.claim.run_id} ({reason})")

    def _heartbeat(self, active: ActiveRun) -> None:
        reply = self.db.update(active.claim.run_id, self.worker, "running", active.control.step)
        active.last_contact = monotonic()
        self.log(f"Reported {active.control.step} for {active.claim.run_id}")
        if reply["stop_requested"]:
            self._stop(active, "frontend")

    def _monitor(self, active: ActiveRun, finished: Event) -> None:
        next_preview = monotonic() + self.config.poll_seconds
        next_beat = monotonic() + self.config.heartbeat_seconds
        while not finished.wait(max(0, min(next_beat, next_preview) - monotonic())):
            if monotonic() >= next_beat:
                next_beat = monotonic() + self.config.heartbeat_seconds
                try:
                    self._heartbeat(active)
                except OwnershipLost:
                    self._stop(active, "ownership_lost")
                    return
                except (DatabaseError, ValidationError) as exc:
                    self.log(str(exc))
                    if monotonic() - active.last_contact >= STOP_AFTER_SECONDS:
                        self._stop(active, "disconnected")
                        return
            if monotonic() >= next_preview:
                next_preview = monotonic() + self.config.poll_seconds
                if self.polling and not finished.is_set():
                    try:
                        self.preview()
                    except (DatabaseError, OSError, ValueError) as exc:
                        self.log(f"Preview failed: {exc}")

    def _execute(self, active: ActiveRun, *, confirmed: bool) -> dict[str, Any]:
        claim = active.claim
        report = dict(worker=self.worker, run_id=claim.run_id, simulation_id=claim.simulation_id,
                      step="starting", status="failed", error=None, results=None)
        if not confirmed:
            return dict(report, status="queued")
        if claim.run_id in self.journal.cancelled:
            return dict(report, error="Cancelled by the operator before execution")
        if not self.polling:
            return dict(report, status="queued")
        try:
            self._heartbeat(active)
        except OwnershipLost:
            return dict(report, status="ownership_lost")
        except (DatabaseError, ValidationError) as exc:
            self.log(str(exc))
            return dict(report, status="queued")
        if active.reason == "frontend":
            return dict(report, status="cancelled")
        if active.reason == "operator":
            return dict(report, error="Stopped by the operator before execution")
        if not self.polling:
            return dict(report, status="queued")

        finished = Event()
        monitor = Thread(target=self._monitor, args=(active, finished), name="run-monitor")
        monitor.start()
        try:
            job = ClaimedJob(claim=claim, limits=self.config.limits)
            directory = create_working_directory(self.config.directory, job, attempt=uuid4().hex)
            runner = self.runner_factory(self.config.runner, control=active.control)
            self.log(f"Started {claim.sim_name} v{claim.simulation_version} in {directory}")
            result = runner.run(job, directory)
            save_result(job, directory, result)
            report.update(status="results", results=result_payload(result, active.control.step, directory))
        except OSError as exc:
            self.polling = False
            report["error"] = f"Local storage failure ({type(exc).__name__}). Polling paused."
        except Exception as exc:
            report["error"] = f"Runner failed before producing a valid result ({type(exc).__name__})"
        finally:
            finished.set()
            monitor.join()
        report["step"] = active.control.step
        if active.reason == "ownership_lost":
            return dict(report, status="ownership_lost", results=None, error=active.reason)
        if active.reason == "disconnected":
            return dict(report, status="failed", results=None, error="Stopped after losing database contact")
        if active.reason == "frontend":
            return dict(report, status="cancelled", results=None, error=None)
        if active.reason == "operator":
            return dict(report, status="failed", results=None, error="Stopped by the operator during execution")
        return report

    def _flush(self) -> None:
        report = self.journal.pending
        if report is None:
            return
        status = deliver(self.db, report)
        with self.lock:
            self.journal.record(report, status)
            self.log(f"{report['run_id']}  {status}")

    def _cycle(self) -> bool:
        """Return true when another cycle should run immediately."""
        if self.journal.pending:
            self._flush()
            return True
        self.preview()
        if not self.polling:
            return False
        # Even an empty preview needs a claim check for 007's stale-run recovery.
        try:
            claim = self.db.claim(self.worker, Allowlist.load(self.config.allowlist_dir))
            confirmed = True
        except UnconfirmedClaim as exc:
            # Resolve this reservation by worker name before requesting another.
            self.log(str(exc))
            claim = exc.claim
            confirmed = False
        if claim is None:
            return False
        with self.lock:
            self.queue = [(row, ok) for row, ok in self.queue if row.run_id != claim.run_id]
            if isinstance(claim, RejectedRun):
                self.journal.record(dict(worker=self.worker, run_id=claim.run_id, simulation_id=claim.simulation_id,
                                         step=claim.step, error=claim.error, results=None), "failed")
                self.log(f"Excluded simulation {claim.simulation_id} marked failed. Checking the next submission.")
                return True
            self.active = active = ActiveRun(claim)
        report = self._execute(active, confirmed=confirmed)
        with self.lock:
            self.active = None
            if report["status"] == "ownership_lost":
                self.journal.record(report, "ownership_lost")
                self.log(f"{claim.run_id} stopped without uploading results. Ownership lost.")
                return False
            self.journal.pending = report
            self.journal.save()
        self._flush()
        return report["status"] != "queued"

    def _loop(self) -> None:
        retry = 1
        while True:
            self._wake.clear()
            if self._closing:
                return
            if not self.polling and not (self._activated and self.journal.pending):
                self._wake.wait()
                continue
            try:
                immediate = self._cycle()
                retry = 1
                if not immediate:
                    self._wake.wait(self.config.poll_seconds)
            except DatabaseError as exc:
                self.log(f"{exc}. Retrying in {retry}s")
                self._wake.wait(retry)
                retry = min(30, retry * 2)
            except (OSError, ValueError, RuntimeError) as exc:
                self.polling = False
                self.log(f"Polling paused: {exc}")
                self._wake.wait()
