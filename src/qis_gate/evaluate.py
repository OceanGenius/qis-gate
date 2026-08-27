"""The evaluation core, shared by every interface this package exposes.

`cli.py` held this inline, which was correct while the command line was the
only way in. It is not any more: `mcp.py` serves the same evaluation to an
agent over stdio. Two interfaces re-implementing "load, decide, build a
record, seal it" would be two definitions of what the gate decided, and the
whole evidentiary claim of this package -- that a ledger replays
deterministically, years later, to the same hashes -- rests on there being
exactly one.

So the flow lives here and both callers import it. The command line adds
exit codes and text rendering; MCP adds a JSON-RPC envelope. Neither adds a
decision.

A negative outcome is not a failure of this function. REJECT, REJECT_STALE,
REJECT_UNGOVERNED and FAIL_CLOSED are all decisions, returned in `record`
with `error` unset. `error` is reserved for the case where no decision could
be reached at all -- an unreadable file, an action that is not an action --
which is the same line cli.py's exit codes already draw between 1 and 2.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from qis_gate import __version__
from qis_gate.decision import decide
from qis_gate.errors import ActionInvalidError, ScheduleInvalidError
from qis_gate.hashing import content_hash
from qis_gate.ledger import Ledger
from qis_gate.models import EvaluationRecord, Finding

NEGATIVE_DECISIONS = frozenset(
    {"REJECT", "REJECT_STALE", "REJECT_UNGOVERNED", "FAIL_CLOSED"})


def exit_code_for(decision_value: str) -> int:
    return 1 if decision_value in NEGATIVE_DECISIONS else 0


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_record_id(evaluated_at: str, decision_value: str, findings_payload: list,
                   schedule_hash: str, action_id: str) -> str:
    """Deterministic given identical inputs and an identical evaluation
    instant -- not a random or incrementing id, so two independent gates
    evaluating the same schedule and action at the same recorded instant
    produce the same record id rather than two ids for what is, on paper,
    the same event."""
    basis = {
        "actionId": action_id, "decision": decision_value, "evaluatedAt": evaluated_at,
        "findings": findings_payload, "scheduleHash": schedule_hash,
    }
    digest = content_hash(basis).split(":", 1)[1]
    return "RG-%s-%s" % (evaluated_at[:10], digest[:12])


def build_record(schedule_doc: dict[str, Any], action_doc: dict[str, Any],
                 decision_value: str, findings: list[Finding]) -> EvaluationRecord:
    evaluated_at = now_iso()
    schedule_hash = content_hash(schedule_doc)
    findings_payload = [f.to_dict() for f in findings]
    attaches_to = schedule_doc.get("attachesTo") or {}
    record_id = make_record_id(
        evaluated_at, decision_value, findings_payload, schedule_hash,
        action_doc.get("actionId", "unknown"))
    return EvaluationRecord(
        record_id=record_id,
        gate_version=__version__,
        evaluated_at=evaluated_at,
        action_id=action_doc.get("actionId", "unknown"),
        action_type=action_doc.get("actionType"),
        system=action_doc.get("system"),
        schedule_id=schedule_doc.get("scheduleId", "unknown"),
        schedule_version=schedule_doc.get("version", "unknown"),
        instrument_id=attaches_to.get("instrumentId", "unknown"),
        instrument_version=attaches_to.get("instrumentVersion", "unknown"),
        schedule_hash=schedule_hash,
        decision=decision_value,
        findings=findings,
    )


def seal_record(record: EvaluationRecord, ledger_path: str | None) -> dict[str, Any]:
    """The record as it actually becomes evidence: appended to a ledger and
    chained, or standalone and self-hashed.

    A standalone record still gets a `recordHash`, because a record nothing
    can verify is not evidence. `previousRecordHash` stays null -- outside a
    ledger there is nothing to chain to, and inventing a link would assert a
    history that does not exist.
    """
    record_dict = record.to_dict()
    if ledger_path:
        return Ledger.load(ledger_path).append(record_dict)
    record_dict["recordHash"] = content_hash(
        {k: v for k, v in record_dict.items() if k != "recordHash"})
    return record_dict


@dataclass
class Evaluation:
    """A decision, or an explanation of why none could be reached."""

    record: dict[str, Any] | None = None
    error: str | None = None
    messages: list[str] = field(default_factory=list)

    @property
    def decided(self) -> bool:
        return self.record is not None

    @property
    def decision(self) -> str | None:
        return self.record["decision"] if self.record else None


def evaluate(schedule_ref: Any, action_ref: Any, ledger_path: str | None = None,
             schema_doc: dict[str, Any] | None = None) -> Evaluation:
    """Run one action against one schedule and return the sealed record.

    `schedule_ref` and `action_ref` are each either a path (str) or an
    already-parsed document (dict). The dict form exists for the MCP caller:
    an agent proposing an action holds the action in memory, not in a file,
    and making it write one first would be friction with no evidentiary
    benefit -- the record hashes the content either way.
    """
    from qis_gate.schema import load_action, load_schedule, validate_schedule

    try:
        schedule = (validate_schedule(schedule_ref, schema_doc=schema_doc)
                    if isinstance(schedule_ref, dict)
                    else load_schedule(schedule_ref, schema_doc=schema_doc))
    except ScheduleInvalidError as exc:
        # Fails closed, and records the fact. An invalid schedule produces a
        # decision (FAIL_CLOSED), not the absence of one.
        record = build_record(
            getattr(exc, "document", None) or {}, _action_as_far_as_readable(action_ref),
            "FAIL_CLOSED", [])
        return Evaluation(record=seal_record(record, ledger_path),
                          messages=list(exc.validation_errors or [str(exc)]))
    except OSError as exc:
        return Evaluation(error="could not read schedule: %s" % exc)

    try:
        action_doc = (action_ref if isinstance(action_ref, dict)
                      else load_action(action_ref))
    except (OSError, json.JSONDecodeError) as exc:
        return Evaluation(error="could not read action: %s" % exc)

    try:
        decision_value, findings = decide(schedule, action_doc)
    except ScheduleInvalidError as exc:
        # decide() rejects a schedule of the wrong kind -- out of scope for
        # this gate, distinct from schema-invalid, same closed response.
        record = build_record(schedule.document, action_doc, "FAIL_CLOSED", [])
        return Evaluation(record=seal_record(record, ledger_path), messages=[str(exc)])
    except ActionInvalidError as exc:
        return Evaluation(error=str(exc))

    record = build_record(schedule.document, action_doc, decision_value, findings)
    return Evaluation(record=seal_record(record, ledger_path))


def _action_as_far_as_readable(action_ref: Any) -> dict[str, Any]:
    """Whatever identity the action has, for the FAIL_CLOSED path. An
    unreadable action must not mask an invalid schedule: the schedule is
    already the finding, and the record still wants the action id if one can
    be had."""
    from qis_gate.schema import load_action

    if isinstance(action_ref, dict):
        return action_ref
    try:
        return load_action(action_ref)
    except (OSError, json.JSONDecodeError):
        return {}
