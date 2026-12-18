"""Local process locks. The OS releases ownership when the descriptor closes."""

from __future__ import annotations

import fcntl
from pathlib import Path
from typing import BinaryIO


class RunDirectoryBusyError(RuntimeError):
    """Another local worker owns this run directory."""


def acquire_lock(path: Path, *, wait: bool = False) -> BinaryIO:
    stream = path.open("a+b")
    try:
        flags = fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(stream.fileno(), flags)
    except BlockingIOError as exc:
        stream.close()
        raise RunDirectoryBusyError(f"output directory is locked by another worker: {path.parent}") from exc
    except BaseException:
        stream.close()
        raise
    return stream
