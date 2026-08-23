from qis_gate.decision import decide
from qis_gate.explain import render
from qis_gate.schema import load_action, load_schedule

from conftest import action_path, schedule_path


def _record_dict(schedule_file, action_file):
    schedule = load_schedule(schedule_path(schedule_file))
    action = load_action(action_path(action_file))
    decision, findings = decide(schedule, action)
    return {
        "recordId": "RG-TEST-000001", "gateVersion": "1.0.0", "evaluatedAt": "2026-08-20T14:22:03Z",
        "action": {"actionId": action["actionId"], "actionType": action.get("actionType"), "system": action.get("system")},
        "schedule": {"scheduleId": schedule.schedule_id, "version": schedule.version,
                     "attachesTo": schedule.document["attachesTo"], "scheduleHash": "sha256:test"},
        "decision": decision, "findings": [f.to_dict() for f in findings],
        "previousRecordHash": None, "recordHash": "sha256:test", "anchor": None,
    }


def test_render_includes_decision_and_every_row():
    record = _record_dict("s01b.json", "mixed.json")
    text = render(record)
    assert "PERMIT_ADVISORY" in text or "PERMIT (ADVISORY)" in text
    assert "S-01-B-004" in text
    assert "S-01-B-009" in text


def test_render_surfaces_the_enforcement_point_when_present():
    record = _record_dict("s01b.json", "enforced_breach.json")
    text = render(record)
    assert "ORG-3" in text


def test_render_does_not_crash_on_a_record_with_no_findings():
    record = _record_dict("s01b.json", "within_limits.json")
    record["findings"] = []
    text = render(record)
    assert "Findings (0)" in text
