import json

import pytest

from qis_gate.errors import ScheduleInvalidError
from qis_gate.schema import load_bundled_schema, load_schedule

from conftest import schedule_path


def test_bundled_schema_loads_and_is_the_governed_quantity_schema():
    schema_doc = load_bundled_schema()
    assert schema_doc["$id"] == "https://qisfund.com/api/governed-quantity.schema.json"


def test_load_schedule_accepts_the_real_worked_example(s01b_schedule):
    assert s01b_schedule.schedule_id == "S-01-B"
    assert s01b_schedule.kind == "governance"
    assert set(s01b_schedule.rows_by_id) == {"S-01-B-004", "S-01-B-009"}


def test_load_schedule_rejects_a_row_missing_enforcement_point():
    with pytest.raises(ScheduleInvalidError) as excinfo:
        load_schedule(schedule_path("invalid_missing_enforcement.json"))
    exc = excinfo.value
    assert exc.validation_errors, "a schema failure must report at least one specific error"
    assert any("enforcementPoint" in msg for msg in exc.validation_errors)
    # The raw (invalid) document must still be attached, so a caller can
    # build a FAIL_CLOSED record that names what was rejected.
    assert exc.document is not None
    assert exc.document["scheduleId"] == "S-99-X"


def test_load_schedule_rejects_a_governance_row_missing_enforcement_status():
    # enforcementStatus is required on every governance row as of schema
    # 1.1.0 -- a schedule that omits it must never reach decide().
    with pytest.raises(ScheduleInvalidError) as excinfo:
        load_schedule(schedule_path("invalid_missing_enforcement_status.json"))
    exc = excinfo.value
    assert any("enforcementStatus" in msg for msg in exc.validation_errors)
    assert exc.document["scheduleId"] == "S-99-Y"


def test_load_schedule_rejects_an_unrecognized_enforcement_status():
    # "sort-of" is not enforced/unenforced/partial -- the schema's enum
    # rejects it rather than decide() silently treating an unknown value
    # as one of the three.
    with pytest.raises(ScheduleInvalidError) as excinfo:
        load_schedule(schedule_path("invalid_bad_enforcement_status.json"))
    exc = excinfo.value
    assert exc.document["scheduleId"] == "S-99-Z"


def test_load_schedule_rejects_unparseable_json(tmp_path):
    bad = tmp_path / "not_json.json"
    bad.write_text("{ this is not json", encoding="utf-8")
    with pytest.raises(ScheduleInvalidError):
        load_schedule(str(bad))


def test_load_schedule_missing_file_is_an_os_error_not_a_schedule_error(tmp_path):
    with pytest.raises(OSError):
        load_schedule(str(tmp_path / "does_not_exist.json"))


def test_disclosure_schedule_is_schema_valid():
    # Confirms the disclosure fixture is a *legitimate* document -- the
    # gate's rejection of it (tested in test_decision.py) is a scope
    # decision made in decide(), not a schema failure.
    sched = load_schedule(schedule_path("disclosure_out_of_scope.json"))
    assert sched.kind == "disclosure"
