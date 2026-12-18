"""Local configuration only; no database credentials are needed or read."""

from __future__ import annotations

import argparse
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from ..unpacker.validation import ValidationError

DEFAULT_FIXTURE = Path(__file__).parent / "fixtures" / "demo.json"


@dataclass(frozen=True)
class Config:
    jobs_path: Path = DEFAULT_FIXTURE
    output_directory: Path = Path(".runs/demo")
    mock_duration_seconds: float = 0.05
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        if not math.isfinite(self.mock_duration_seconds) or self.mock_duration_seconds < 0:
            raise ValidationError("mock duration must be finite and nonnegative")
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ValidationError("log level must be DEBUG, INFO, WARNING, or ERROR")

    @classmethod
    def from_args(cls, argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> Config:
        env = os.environ if environ is None else environ
        parser = argparse.ArgumentParser(description="Run the local mock simulation queue once. No Bash, GROMACS, or Neon connection is used.")
        parser.add_argument("--jobs", type=Path, default=env.get("MD_QUEUEY_JOBS", str(DEFAULT_FIXTURE)), help="mock fixture JSON")
        parser.add_argument("--output-dir", type=Path, default=env.get("MD_QUEUEY_OUTPUT_DIR", ".runs/demo"), help="persistent local state and artifacts (default: .runs/demo)")
        parser.add_argument("--mock-duration", type=float, default=env.get("MD_QUEUEY_MOCK_DURATION_SECONDS", "0.05"), help="seconds to simulate each execution")
        parser.add_argument("--log-level", default=env.get("MD_QUEUEY_LOG_LEVEL", "INFO"), choices=("DEBUG", "INFO", "WARNING", "ERROR"))
        args = parser.parse_args(argv)
        return cls(args.jobs, args.output_dir, args.mock_duration, args.log_level)
