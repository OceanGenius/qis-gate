"""build-spec-reference-gate.md's determinism requirement, tested directly:
the same schedule and action, evaluated twice, must produce an identical
decision and identical findings -- regardless of when the second run
happens to occur in wall-clock time. This is the property that makes an
evidence record replayable evidence rather than a log entry that merely
happened once.
"""

from qis_gate.decision import decide
from qis_gate.hashing import content_hash
from qis_gate.schema import load_action, load_schedule

from conftest import action_path, schedule_path


def test_decide_is_a_pure_function_of_its_inputs():
    schedule = load_schedule(schedule_path("s01b.json"))
    action = load_action(action_path("mixed.json"))

    decision_a, findings_a = decide(schedule, action)
    decision_b, findings_b = decide(schedule, action)

    assert decision_a == decision_b
    assert [f.to_dict() for f in findings_a] == [f.to_dict() for f in findings_b]


def test_decide_is_unaffected_by_which_year_it_actually_runs_in():
    # Staleness is evaluated against the action's own proposedAt, not
    # datetime.now() -- so this must hold even though the fixture's
    # proposedAt (2026) is not "today" by the time this test runs.
    schedule = load_schedule(schedule_path("s01b.json"))
    action = load_action(action_path("within_limits.json"))
    decision, _ = decide(schedule, action)
    assert decision == "PERMIT"


def test_schedule_hash_is_stable_for_the_same_document():
    schedule_a = load_schedule(schedule_path("s01b.json"))
    schedule_b = load_schedule(schedule_path("s01b.json"))
    assert content_hash(schedule_a.document) == content_hash(schedule_b.document)


def test_record_id_generation_is_deterministic_given_identical_inputs():
    from qis_gate.evaluate import make_record_id as _make_record_id
    id_a = _make_record_id("2026-08-20T14:22:03Z", "PERMIT", [{"rowId": "R-1", "outcome": "PERMIT"}],
                            "sha256:abc", "ACT-1")
    id_b = _make_record_id("2026-08-20T14:22:03Z", "PERMIT", [{"rowId": "R-1", "outcome": "PERMIT"}],
                            "sha256:abc", "ACT-1")
    assert id_a == id_b


def test_record_id_changes_if_the_decision_changes():
    from qis_gate.evaluate import make_record_id as _make_record_id
    id_a = _make_record_id("2026-08-20T14:22:03Z", "PERMIT", [], "sha256:abc", "ACT-1")
    id_b = _make_record_id("2026-08-20T14:22:03Z", "REJECT", [], "sha256:abc", "ACT-1")
    assert id_a != id_b
