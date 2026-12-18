"""Local console settings. Loading configuration never opens a connection."""

from __future__ import annotations

import argparse
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from .allowlist import SOURCE_DIR
from ..mdp import GenerationLimits
from ..runner.gromacs_runner import RunnerConfig
from ..unpacker.validation import ValidationError


def load_environment_file(path: Path, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Read simple KEY=VALUE entries; existing process values take precedence.

    No shell evaluation, variable interpolation, inline comments, or multiline
    values. Single/double outer quotes are removed without interpreting escapes.
    """
    values: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) is None or key in values:
            raise ValidationError(f"Environment file has an invalid or repeated key on line {number}")
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValidationError(f"Environment file has unmatched quotes on line {number}")
            value = value[1:-1]
        values[key] = value
    return {**values, **(os.environ if environ is None else environ)}


@dataclass(frozen=True)
class Config:
    dsn: str = field(default="", repr=False)
    directory: Path = Path(".runs/service")
    allowlist_dir: Path = SOURCE_DIR
    poll_seconds: float = 30
    heartbeat_seconds: float = 30
    filtered_rpcs: bool = False
    runner: RunnerConfig = field(default_factory=RunnerConfig)
    limits: GenerationLimits = field(default_factory=GenerationLimits)

    def __post_init__(self) -> None:
        if not math.isfinite(self.poll_seconds) or self.poll_seconds < 1:
            raise ValidationError("Polling interval must be at least one second")
        if not 1 <= self.heartbeat_seconds <= 30:
            raise ValidationError("Heartbeat interval must be between 1 and 30 seconds")

    @classmethod
    def from_args(cls, argv: Sequence[str] | None = None) -> Config:
        parser = argparse.ArgumentParser(description="MD-Queuey single-worker console. Polling starts off.")
        parser.add_argument("--env-file", type=Path, help="read a private environment file")
        parser.add_argument("--output-dir", type=Path)
        parser.add_argument("--allowlist-dir", type=Path, default=SOURCE_DIR,
                            help="directory with allowed_simulations.txt and allowed_uids.txt (required for wheel installs)")
        parser.add_argument("--poll-interval", type=float, help="seconds between queue checks")
        parser.add_argument("--heartbeat-interval", type=float, help="seconds between progress reports (1-30)")
        parser.add_argument("--filtered-rpcs", action="store_true", help="use the proposed owner-aware SQL overloads")
        parser.add_argument("--gmx", default="gmx", help="local thread-MPI executable")
        parser.add_argument("--threads", type=int, default=RunnerConfig().threads)
        parser.add_argument("--timeout", type=float, default=RunnerConfig().timeout_seconds)
        parser.add_argument("--max-total-steps", type=int, default=GenerationLimits().max_total_steps)
        args = parser.parse_args(argv)
        env = load_environment_file(args.env_file) if args.env_file else os.environ
        return cls(
            dsn=env.get("DAEMON_CONNECTION_STRING", "").strip(),
            directory=(args.output_dir or Path(env.get("MD_QUEUEY_OUTPUT_DIR", ".runs/service"))).resolve(),
            allowlist_dir=args.allowlist_dir.resolve(),
            poll_seconds=(args.poll_interval if args.poll_interval is not None
                          else float(env.get("MD_QUEUEY_POLL_INTERVAL", 30))),
            heartbeat_seconds=(args.heartbeat_interval if args.heartbeat_interval is not None
                               else float(env.get("MD_QUEUEY_HEARTBEAT_INTERVAL", 30))),
            filtered_rpcs=args.filtered_rpcs,
            runner=RunnerConfig(gmx=args.gmx, threads=args.threads, timeout_seconds=args.timeout),
            limits=GenerationLimits(max_total_steps=args.max_total_steps),
        )
