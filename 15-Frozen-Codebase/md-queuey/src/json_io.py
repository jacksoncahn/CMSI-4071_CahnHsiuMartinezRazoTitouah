"""Strict reads and atomic replacement of local JSON documents."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .unpacker.validation import ValidationError


def _reject_constant(value: str) -> None:
    raise ValidationError(f"JSON cannot contain {value}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"JSON object repeats field {key}")
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream, parse_constant=_reject_constant, object_pairs_hook=_unique_object)


def write_json(path: Path, value: Any) -> None:
    """Keep the old document intact if serialization or replacement fails."""
    encoded = json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
