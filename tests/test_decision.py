"""One test per row of the decision table in build-spec-reference-gate.md
§3.2, plus the cases the table implies but doesn't spell out (multi-row
aggregation, the gate's own scope boundary). test_permit_advisory_is_the_
centerpiece_case is named that deliberately -- see Reference Gate Notes.md:
this is the case the whole artifact was built to demonstrate.
"""

import pytest

from qis_gate.decision import decide
from qis_gate.errors import ActionInvalidError, ScheduleInvalidError
from qis_gate.models import Schedule
from qis_gate.schema import load_action, load_schedule

from conftest import action_path, schedule_path


def _breach_schedule(enforcement_point, enforcement_status):
    return Schedule(document={
        "scheduleId": "TEST-S", "version": "1", "effectiveDate": "2026-01-01",
        "attachesTo": {"instrumentId": "QIS-CL-001", "instrumentVersion": "1.0"},
        "kind": "governance",
        "rows": [{
            "identifier": "R-1", "quantity": "test quantity", "value": 0, "unit": "instruments",
            "measurementWindow": "continuous", "dataSource": "test",
            "enforcementPoint": enforcement_point, "enforcementStatus": enforcement_status,
            "consequence": "test", "setBy": "Test", "dateSet": "2026-01-01",
            "basis": "test", "reviewDate": "2026-12-31",
        }],
    })


_BREACH_ACTION = {"actionId": "ACT-TEST", "proposedAt": "2026-01-01T00:00:00Z", "quantities": {"R-1": 1}}


# -- Regression suite for the "None" string-match defect. -------------------
# Schema 1.0.0 inferred enforcement from enforcementPoint's free text by
# checking whether it started with the word "None". Every string below
# except the last two is a real drafting phrasing for an unenforced limit
# that old code would have silently read as *enforced* -- producing REJECT
# where the correct answer was PERMIT_ADVISORY. This does not test that one
# string is handled correctly; it proves the prose has no influence on the
# decision at all, by pairing every one of them with an explicit
# enforcementStatus="enforced" and asserting REJECT regardless of what the
# text says. This must fail against the pre-1.1.0 decision.py and pass
# against this one.
@pytest.mark.parametrize("enforcement_point", [
    "None. No enforcement point exists today.",
    "none recorded",
    "NONE - not enforced pre-trade",
    "N/A",
    "Not enforced pre-trade",
    "TBD -- pre-trade enforcement scheduled Q4",
    "Nightly reconciliation report only",
    "",
    "Nonetheless enforced at gate ORG-3",
    "Pre-trade risk gate ORG-3",
])
def test_enforcement_status_drives_the_decision_never_the_prose(enforcement_point):
    schedule = _breach_schedule(enforcement_point, "enforced")
    decision, findings = decide(schedule, _BREACH_ACTION)
    assert decision == "REJECT"
    assert findings[0].enforcement_status == "enforced"


def test_enforcement_status_unenforced_is_advisory_regardless_of_prose():
    schedule = _breach_schedule("Pre-trade risk gate ORG-3", "unenforced")
    decision, findings = decide(schedule, _BREACH_ACTION)
    assert decision == "PERMIT_ADVISORY"
    assert "unenforced" in findings[0].reason.lower()


def test_enforcement_status_partial_is_advisory_and_says_detection_not_prevention():
    # The state the old binary could not express: a control exists that
    # detects the breach but does not prevent it (reconciliation, alerting,
    # after-the-fact review) -- distinct from "no control at all".
    schedule = _breach_schedule(
        "Checked in a nightly reconciliation report; not enforced pre-trade.", "partial")
    decision, findings = decide(schedule, _BREACH_ACTION)
    assert decision == "PERMIT_ADVISORY"
    assert findings[0].enforcement_status == "partial"
    assert "detection exists" in findings[0].reason.lower()
    assert "does not prevent" in findings[0].reason.lower()


def _decide(schedule_file, action_file):
    schedule = load_schedule(schedule_path(schedule_file))
    action = load_action(action_path(action_file))
    return decide(schedule, action)


# -- Row: value within limit -> PERMIT --------------------------------------

def test_within_limit_permits():
    decision, findings = _decide("s01b.json", "within_limits.json")
    assert decision == "PERMIT"
    assert {f.row_id: f.outcome for f in findings} == {
        "S-01-B-004": "PERMIT", "S-01-B-009": "PERMIT",
    }


# -- Row: value exceeds limit, enforcement point recorded -> REJECT ---------

def test_enforced_breach_rejects():
    decision, findings = _decide("s01b.json", "enforced_breach.json")
    assert decision == "REJECT"
    finding = findings[0]
    assert finding.row_id == "S-01-B-004"
    assert finding.outcome == "REJECT"
    assert "ORG-3" in finding.reason or "enforced" in finding.reason


# -- Row: value exceeds limit, no enforcement point -> PERMIT_ADVISORY ------
# THE CENTERPIECE CASE. S-01-B-009: enforcementPoint = "None. The
# permitted-instrument set is checked in a nightly reconciliation report;
# it is not enforced pre-trade." An action that breaches this limit cannot
# be blocked -- there is nothing in the system that would block it -- and
# the gate must not pretend otherwise by silently permitting it either. The
# schedule's own author recorded the gap; the gate's job is to surface it.

def test_permit_advisory_is_the_centerpiece_case():
    decision, findings = _decide("s01b.json", "unenforced_breach.json")
    assert decision == "PERMIT_ADVISORY"
    finding = findings[0]
    assert finding.row_id == "S-01-B-009"
    assert finding.outcome == "PERMIT_ADVISORY"
    assert finding.observed == 1
    assert finding.limit == 0
    assert finding.enforcement_point.startswith("None")
    assert "cannot block" in finding.reason


# -- Row: action references a quantity the schedule doesn't cover ----------

def test_ungoverned_quantity_rejects():
    decision, findings = _decide("s01b.json", "ungoverned.json")
    assert decision == "REJECT_UNGOVERNED"
    assert findings[0].row_id == "S-01-B-999"


# -- Row: row's reviewDate has passed as of the action's proposedAt --------

def test_stale_row_rejects():
    decision, findings = _decide("s01b.json", "stale.json")
    assert decision == "REJECT_STALE"
    finding = findings[0]
    assert finding.row_id == "S-01-B-009"
    assert "2026-10-01" in finding.reason


def test_row_current_as_of_its_own_review_date_is_not_stale():
    # The boundary itself: proposedAt on the exact reviewDate must not be
    # treated as stale (the row is current *through* its review date, not
    # only strictly before it).
    schedule = load_schedule(schedule_path("s01b.json"))
    action = {
        "actionId": "ACT-BOUNDARY", "proposedAt": "2026-10-01T00:00:00Z",
        "quantities": {"S-01-B-009": 0},
    }
    decision, findings = decide(schedule, action)
    assert decision == "PERMIT"
    assert findings[0].outcome == "PERMIT"


# -- Row: reserved/enumerated-set row, action's value outside the set ------

def test_reserved_action_outside_enumerated_set_rejects(s02b_schedule):
    action = load_action(action_path("reserved_violation.json"))
    decision, findings = decide(s02b_schedule, action)
    assert decision == "REJECT"
    assert findings[0].observed == "Unauthorized User"


def test_reserved_action_inside_enumerated_set_permits(s02b_schedule):
    action = load_action(action_path("reserved_ok.json"))
    decision, findings = decide(s02b_schedule, action)
    assert decision == "PERMIT"


# -- Row: schedule fails schema validation -> FAIL_CLOSED -------------------
# decide() itself never sees an invalid schedule -- schema.load_schedule()
# raises before a Schedule object can even be constructed, which is what
# makes FAIL_CLOSED unconditional rather than a code path that could be
# skipped by mistake. This test exercises that boundary directly.

def test_schema_invalid_schedule_never_reaches_decide():
    with pytest.raises(ScheduleInvalidError):
        load_schedule(schedule_path("invalid_missing_enforcement.json"))


# -- Scope boundary: a disclosure-kind schedule has no enforcement to
# evaluate against, regardless of the schema being satisfied. ---------------

def test_disclosure_schedule_is_rejected_as_out_of_scope():
    schedule = load_schedule(schedule_path("disclosure_out_of_scope.json"))
    action = load_action(action_path("disclosure_probe.json"))
    with pytest.raises(ScheduleInvalidError, match="disclosure"):
        decide(schedule, action)


# -- Multi-row aggregation: the worst finding determines the top-level
# decision; findings keep full per-row granularity regardless. -------------

def test_multi_row_aggregation_reports_the_worst_outcome():
    decision, findings = _decide("s01b.json", "mixed.json")
    outcomes = {f.row_id: f.outcome for f in findings}
    assert outcomes == {"S-01-B-004": "PERMIT", "S-01-B-009": "PERMIT_ADVISORY"}
    # PERMIT_ADVISORY is worse than plain PERMIT -- the schedule has been
    # breached, even though the gate could not block it -- so it, not
    # PERMIT, is what the top-level decision must report.
    assert decision == "PERMIT_ADVISORY"


# -- Malformed action shapes: distinct from every above -- not a governance
# question, a shape question. -----------------------------------------------

def test_action_with_no_quantities_is_invalid(s01b_schedule):
    with pytest.raises(ActionInvalidError):
        decide(s01b_schedule, {"actionId": "ACT-EMPTY", "proposedAt": "2026-08-20T00:00:00Z", "quantities": {}})


def test_action_with_no_proposed_at_is_invalid(s01b_schedule):
    with pytest.raises(ActionInvalidError):
        decide(s01b_schedule, {"actionId": "ACT-NO-TS", "quantities": {"S-01-B-004": 1}})
