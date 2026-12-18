"""Submit local simulations JSON and drain the single-workstation GROMACS queue."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any, Sequence

from .json_io import read_json
from .logging_utils import configure_logging
from .mdp import GenerationLimits
from .runner.gromacs_runner import GromacsSimulationRunner, RunnerConfig, build_bundle
from .scheduler.local_store import LocalQueue
from .scheduler.models import SubmittedJob
from .scheduler.scheduler import Scheduler
from .unpacker import SimulationRow
from .unpacker.validation import ValidationError, utc_now


logger = logging.getLogger(__name__)


def load_submissions(path: Path, limits: GenerationLimits) -> tuple[list[SubmittedJob], list[dict[str, Any]]]:
    document = read_json(path)
    if isinstance(document, dict):
        document = [document]
    if not isinstance(document, list) or not document:
        raise ValidationError("expected one simulations row or a nonempty array of rows")
    accepted = []
    rejected = []
    for index, item in enumerate(document):
        try:
            job = SubmittedJob(row=SimulationRow.from_dict(item), limits=limits)
            # Validate before replacement. Re-render from the persisted settings
            # and admission limit when claimed, including after process restart.
            build_bundle(job)
        except (ValueError, ArithmeticError) as exc:
            rejected.append({"index": index, "source": path.name, "at": utc_now().isoformat(), "error": str(exc)})
            logger.error("submission_rejected", extra={"error": f"rows[{index}]: {exc}"})
            continue
        accepted.append(job)
    return accepted, rejected


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Queue and run GROMACS simulations from local JSON.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--jobs", type=Path, help="one raw simulations row or an array of rows")
    source.add_argument("--resume", action="store_true", help="drain existing pending jobs without submitting more")
    parser.add_argument("--output-dir", type=Path, default=Path(".runs/worker"))
    parser.add_argument("--max-total-steps", type=int, default=GenerationLimits().max_total_steps,
                        help="maximum total steps for each newly submitted row (default 5000000)")
    defaults = RunnerConfig()
    parser.add_argument("--gmx", default=defaults.gmx, help="local thread-MPI executable")
    parser.add_argument("--gmx-mpi", default=defaults.gmx_mpi, help="external MPI executable")
    parser.add_argument("--mpirun", default=defaults.mpirun, help="local MPI launcher")
    parser.add_argument("--threads", type=int, default=defaults.threads, help="OpenMP threads per rank")
    parser.add_argument("--mpi-ranks", type=int, default=defaults.mpi_ranks, help="local external MPI ranks")
    parser.add_argument("--timeout", type=float, default=defaults.timeout_seconds, help="seconds per command")
    args = parser.parse_args(argv)
    configure_logging()
    try:
        runner = GromacsSimulationRunner(RunnerConfig(
            gmx=args.gmx, gmx_mpi=args.gmx_mpi, mpirun=args.mpirun,
            threads=args.threads, mpi_ranks=args.mpi_ranks, timeout_seconds=args.timeout,
        ))
        limits = GenerationLimits(max_total_steps=args.max_total_steps)
        jobs, rejected = load_submissions(args.jobs, limits) if args.jobs else ([], [])
        with LocalQueue(args.output_dir) as store:
            owner = store.submit(jobs, rejected)
            scheduler = Scheduler(store, runner)
            if owner:
                scheduler.run_until_empty()
            print(json.dumps({
                "status": "drained" if owner else "worker_active", "accepted": len(jobs),
                "rejected": rejected, "executed": scheduler.executed_ids,
                "summary": str(store.directory / "summary.json"),
            }))
            return 1 if rejected or scheduler.failed else 0
    except KeyboardInterrupt:
        logger.warning("worker_interrupted")
        return 130
    except (ValueError, OSError, RuntimeError) as exc:
        logger.error("worker_error", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
