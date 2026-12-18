"""Shared validation of JSON fields, identities, numbers, and timestamps."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any, Callable, TypeVar
from uuid import UUID


class ValidationError(ValueError):
    """A record or local fixture does not satisfy the documented contract."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be an ISO 8601 timestamp with a timezone")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    # PostgreSQL exports use +00 and variable microsecond precision. Python
    # 3.10's fromisoformat requires a full offset and 3 or 6 fractional digits.
    match = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?([+-]\d{2}(?::\d{2})?)",
        normalized,
    )
    if match is not None:
        timestamp, fraction, offset = match.groups()
        if fraction is not None:
            timestamp += "." + fraction.ljust(6, "0")
        normalized = timestamp + (offset + ":00" if len(offset) == 3 else offset)
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(f"{field} must be an ISO 8601 timestamp") from exc
    return aware_utc(parsed, field)


def aware_utc(value: datetime, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError(f"{field} must include a timezone")
    return value.astimezone(timezone.utc)


def canonical_id(value: Any, field: str = "simulation id") -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a UUID string")
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise ValidationError(f"{field} must be a UUID string") from exc


def positive_version(value: Any, field: str) -> int:
    if type(value) is not int or value < 1:
        raise ValidationError(f"{field} must be a positive integer")
    return value


_Record = TypeVar("_Record")


def unpack_rows(value: Any, name: str, parse: Callable[[Any], _Record]) -> list[_Record]:
    if not isinstance(value, list):
        raise ValidationError(f"{name} must be a JSON array")
    records = []
    for index, row in enumerate(value):
        try:
            records.append(parse(row))
        except ValidationError as exc:
            raise ValidationError(f"{name}[{index}]: {exc}") from exc
    return records


def object_fields(value: Any, required: set[str], optional: set[str], field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError(f"{field} must be a JSON object")
    missing = required - value.keys()
    extra = value.keys() - required - optional
    if missing:
        raise ValidationError(f"{field} is missing: {', '.join(sorted(missing))}")
    if extra:
        raise ValidationError(f"{field} has unknown fields: {', '.join(sorted(extra))}")
    return value


def _number(value: Any, field: str, *, integer: bool = False) -> None:
    if type(value) not in (int, float) or (integer and type(value) is not int):
        raise ValidationError(f"{field} must be {'an integer' if integer else 'a number'}")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValidationError(f"{field} must be finite")
