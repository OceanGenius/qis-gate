import json
import os

import pytest

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
SCHEDULES_DIR = os.path.join(FIXTURES_DIR, "schedules")
ACTIONS_DIR = os.path.join(FIXTURES_DIR, "actions")


def schedule_path(name: str) -> str:
    return os.path.join(SCHEDULES_DIR, name)


def action_path(name: str) -> str:
    return os.path.join(ACTIONS_DIR, name)


def load_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def s01b_schedule():
    from qis_gate.schema import load_schedule
    return load_schedule(schedule_path("s01b.json"))


@pytest.fixture
def s02b_schedule():
    from qis_gate.schema import load_schedule
    return load_schedule(schedule_path("s02b.json"))
