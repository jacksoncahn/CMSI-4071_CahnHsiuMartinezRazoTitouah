"""Operator approval of submitted simulations. Never authorize by run ID."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..unpacker import ClaimedSimulation, PendingSimulation
from ..unpacker.validation import canonical_id


SOURCE_DIR = Path(__file__).resolve().parents[1]


def _entries(path: Path, *, uuids: bool = False) -> frozenset[str]:
    values = set()
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        value = line.strip()
        if value and not value.startswith("#"):
            values.add(canonical_id(value, f"{path.name} line {number}") if uuids else value)
    return frozenset(values)


@dataclass(frozen=True)
class Allowlist:
    user_ids: frozenset[str]
    simulation_ids: frozenset[str]

    @classmethod
    def load(cls, directory: Path = SOURCE_DIR) -> Allowlist:
        return cls(
            user_ids=_entries(directory / "allowed_uids.txt"),
            simulation_ids=_entries(directory / "allowed_simulations.txt", uuids=True),
        )

    def allows(self, run: PendingSimulation | ClaimedSimulation) -> bool:
        return run.simulation_id in self.simulation_ids or (
            run.owner_user_id is not None and run.owner_user_id in self.user_ids
        )
