"""Single-worker orchestration with durable transitions around execution."""

from __future__ import annotations

import logging
from dataclasses import replace

from .models import JobStatus, SimulationJob
from ..unpacker.validation import utc_now
from ..runner.results_processor import create_working_directory, save_result
from ..runner.simulation_runner import RunResult, SimulationRunner
from .state_store import JobStore

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, store: JobStore, runner: SimulationRunner) -> None:
        self.store = store
        self.runner = runner
        self.executed_ids: list[str] = []
        self.failed = False

    def run_until_empty(self) -> None:
        self.failed = bool(self.store.recover_interrupted())
        while (job := self.store.claim_next()) is not None:
            self._run_one(job)

    def _run_one(self, job: SimulationJob) -> None:
        self.executed_ids.append(job.id)
        logger.info("execution_started", extra={
            "simulation_id": job.id, "simulation_name": job.simulation.sim_name, "priority": int(job.priority),
            "execution_id": job.execution_id,
        })
        started_at = utc_now()
        # Artifact/state I/O failures stop the worker. They must not be mistaken
        # for an ordinary simulation failure or cause existing files to be overwritten.
        working_directory = create_working_directory(self.store.directory, job)
        try:
            result = self.runner.run(job, working_directory)
        except KeyboardInterrupt:
            self.store.transition(job.id, JobStatus.INTERRUPTED, error="Worker interrupted; partial artifacts preserved, no automatic retry")
            raise
        except OSError:
            # Runners translate transport and command errors to domain failures.
            # Local persistence errors must stop the worker.
            raise
        except Exception as exc:
            result = RunResult(
                job.id, self.runner.mode, 1, started_at, utc_now(),
                artifacts=tuple(sorted(path.name for path in working_directory.iterdir() if path.is_file())),
                error=f"{type(exc).__name__}: {exc}",
            )
        if job.execution_id is not None and result.execution_id is None:
            result = replace(result, execution_id=job.execution_id)
        save_result(job, working_directory, result)
        status = JobStatus.COMPLETE if result.exit_code == 0 else JobStatus.FAILED
        if status == JobStatus.FAILED:
            self.failed = True
            logger.error("execution_failed", extra={
                "simulation_id": job.id, "execution_id": job.execution_id, "error": result.error,
            })
        self.store.transition(job.id, status, result=result, error=result.error)
