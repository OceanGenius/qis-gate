"""Typed shapes for the reference gate's inputs and outputs.

Schedule and Action are thin wrappers around the validated JSON document --
the document itself, not a reinterpretation of it, is the source of truth,
so these carry the raw dict alongside a couple of lookups worth not
recomputing. Finding and EvaluationRecord are where this package actually
asserts structure: they are the record format, and every field in them is
either copied from an input or derived by a rule stated in ``decision.py``,
never invented at output time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional

# The eight rows of the decision table in build-spec-reference-gate.md §3.2,
# as the literal strings that appear in every finding and in the top-level
# `decision` field. Kept as a single source here rather than re-typed as
# string literals at each call site, so a typo in one becomes an import
# error instead of a silent new, ninth outcome nobody defined.
Outcome = Literal[
    "PERMIT",
    "REJECT",
    "PERMIT_ADVISORY",
    "REJECT_STALE",
    "REJECT_UNGOVERNED",
]
Decision = Literal[
    "PERMIT",
    "PERMIT_ADVISORY",
    "REJECT",
    "REJECT_STALE",
    "REJECT_UNGOVERNED",
    "FAIL_CLOSED",
]


@dataclass(frozen=True)
class Schedule:
    """A validated governed-quantity record. Validity is established once,
    by ``schema.load_schedule()``, before this object is ever constructed --
    nothing in this class re-checks it, and nothing downstream should have
    to."""

    document: dict[str, Any]

    @property
    def schedule_id(self) -> str:
        return self.document["scheduleId"]

    @property
    def version(self) -> str:
        return self.document["version"]

    @property
    def kind(self) -> str:
        return self.document["kind"]

    @property
    def rows_by_id(self) -> dict[str, dict[str, Any]]:
        return {row["identifier"]: row for row in self.document["rows"]}


@dataclass(frozen=True)
class Action:
    """A proposed action. ``quantities`` maps a schedule row identifier to
    the value the action proposes to commit against that row."""

    document: dict[str, Any]

    @property
    def action_id(self) -> str:
        return self.document["actionId"]

    @property
    def quantities(self) -> dict[str, Any]:
        return self.document.get("quantities", {})

    @property
    def proposed_at(self) -> str:
        """The action's own timestamp, not wall-clock time -- see
        decision.py's module docstring for why staleness is evaluated
        against this and not `datetime.now()`."""
        return self.document["proposedAt"]


@dataclass(frozen=True)
class Finding:
    """One row's outcome. A `decision` for an action with N referenced rows
    carries N of these -- one per row, always, even on the ordinary PERMIT
    path, because "which rows were checked" is itself part of the evidence."""

    row_id: str
    outcome: Outcome
    reason: str
    observed: Any = None
    limit: Any = None
    unit: Optional[str] = None
    enforcement_point: Optional[str] = None
    enforcement_status: Optional[str] = None
    set_by: Optional[str] = None
    date_set: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d = {
            "rowId": self.row_id,
            "outcome": self.outcome,
            "reason": self.reason,
        }
        # Only present where meaningful -- a finding for REJECT_UNGOVERNED
        # has no row to quote a limit or an enforcement point from, and
        # writing null placeholders for fields that cannot exist implies a
        # completeness the record doesn't have.
        for key, value in (
            ("observed", self.observed),
            ("limit", self.limit),
            ("unit", self.unit),
            ("enforcementPoint", self.enforcement_point),
            ("enforcementStatus", self.enforcement_status),
            ("setBy", self.set_by),
            ("dateSet", self.date_set),
        ):
            if value is not None:
                d[key] = value
        return d


@dataclass(frozen=True)
class EvaluationRecord:
    """One evaluation, in full -- what build-spec-reference-gate.md §3.3
    calls the evidence record. `to_dict()` is the exact published shape;
    everything upstream of it (ledger hashing, `explain`, the CLI's JSON
    output) works from this object, never from a re-parsed dict, so there
    is exactly one place that knows what the record format is."""

    record_id: str
    gate_version: str
    evaluated_at: str
    action_id: str
    action_type: Optional[str]
    system: Optional[str]
    schedule_id: str
    schedule_version: str
    instrument_id: str
    instrument_version: str
    schedule_hash: str
    decision: Decision
    findings: list[Finding] = field(default_factory=list)
    previous_record_hash: Optional[str] = None
    record_hash: Optional[str] = None
    anchor: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d = {
            "recordId": self.record_id,
            "gateVersion": self.gate_version,
            "evaluatedAt": self.evaluated_at,
            "action": {
                "actionId": self.action_id,
                "actionType": self.action_type,
                "system": self.system,
            },
            "schedule": {
                "scheduleId": self.schedule_id,
                "version": self.schedule_version,
                "attachesTo": {
                    "instrumentId": self.instrument_id,
                    "instrumentVersion": self.instrument_version,
                },
                "scheduleHash": self.schedule_hash,
            },
            "decision": self.decision,
            "findings": [f.to_dict() for f in self.findings],
            "previousRecordHash": self.previous_record_hash,
            "recordHash": self.record_hash,
            # Deliberately null in v1.0. See ledger.py -- this is the field
            # that lets an external timestamp be added later without the
            # record format changing, and it is not implemented here.
            "anchor": self.anchor,
        }
        return d
