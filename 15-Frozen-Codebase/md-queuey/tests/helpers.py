from copy import deepcopy

from src.demo_exclusive.config import DEFAULT_FIXTURE
from src.json_io import read_json
from src.demo_exclusive.models import MockSimulationJob


def entry(number: int = 1, *, priority: int = 2, submitted_at: str = "2026-01-01T12:00:00Z", failure: bool = False) -> dict:
    data = deepcopy(read_json(DEFAULT_FIXTURE)["jobs"][0])
    data["simulation"]["id"] = f"00000000-0000-4000-8000-{number:012d}"
    data["simulation"]["simName"] = f"Simulation {number}"
    data.update(priority=priority, submitted_at=submitted_at, mock_failure=failure)
    return data


def job(number: int = 1, **kwargs) -> MockSimulationJob:
    return MockSimulationJob.from_mock_entry(entry(number, **kwargs))
