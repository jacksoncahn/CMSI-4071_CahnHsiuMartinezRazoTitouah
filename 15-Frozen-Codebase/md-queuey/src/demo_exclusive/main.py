"""Runnable first milestone: validate fixtures, schedule, execute, summarize."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence

from .config import Config
from ..json_io import read_json
from ..logging_utils import configure_logging
from .models import MockSimulationJob
from ..scheduler.models import JobStatus
from ..unpacker.validation import ValidationError, object_fields
from .summary import save_summary
from ..scheduler.scheduler import Scheduler
from .mock_runner import MockSimulationRunner
from .state_store import LocalJobStore

logger = logging.getLogger(__package__)
FIXTURE_FORMAT = "md-queuey.mock-jobs.v1"


def load_mock_jobs(path: Path) -> list[MockSimulationJob]:
    data = object_fields(read_json(path), {"format", "jobs"}, set(), "fixture")
    if data["format"] != FIXTURE_FORMAT or not isinstance(data["jobs"], list):
        raise ValidationError("expected a md-queuey.mock-jobs.v1 fixture with a jobs array")
    jobs = []
    seen: dict[str, MockSimulationJob] = {}
    for index, entry in enumerate(data["jobs"]):
        try:
            job = MockSimulationJob.from_mock_entry(entry)
            if job.id in seen and seen[job.id] != job:
                raise ValidationError("same simulation ID has conflicting fixture entries")
        except ValidationError as exc:
            raise ValidationError(f"jobs[{index}]: {exc}") from exc
        jobs.append(job)
        seen[job.id] = job
    return jobs


def main(argv: Sequence[str] | None = None) -> int:
    configure_logging()
    try:
        config = Config.from_args(argv)
        configure_logging(config.log_level)
        # Validate the entire input before changing any persistent state.
        jobs = load_mock_jobs(config.jobs_path)
        with LocalJobStore(config.output_directory) as store:
            for job in jobs:
                if not store.add(job):
                    logger.info("duplicate_skipped", extra={"simulation_id": job.id})
            scheduler = Scheduler(store, MockSimulationRunner(config.mock_duration_seconds))
            try:
                scheduler.run_until_empty()
            finally:
                summary = save_summary(store.directory, store.all_states(), scheduler.executed_ids)
            logger.info("demo_finished", extra={
                "counts": summary["counts"], "output_directory": str(store.directory),
                "executed_this_run": len(scheduler.executed_ids),
            })
            return 1 if any(s.status in (JobStatus.FAILED, JobStatus.INTERRUPTED) for s in store.all_states()) else 0
    except KeyboardInterrupt:
        logger.warning("worker_interrupted")
        return 130
    except (ValueError, OSError, RuntimeError) as exc:
        logger.error("worker_error", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
