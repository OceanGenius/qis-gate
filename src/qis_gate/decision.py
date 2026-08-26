"""The decision engine.

This module is the whole point of the artifact. Everything else in this
package -- schema loading, the ledger, the CLI -- exists to get a validated
schedule and a proposed action to ``decide()`` and to carry its result
somewhere durable. Read build-spec-reference-gate.md §3.2's decision table
before changing anything here; this is a direct implementation of it, row
for row, and a change that isn't traceable to a row in that table is scope
drift.

**Staleness is evaluated against the action's own `proposedAt`, never
against wall-clock time.** A decision is a pure function of its two input
documents. If it depended on the clock at evaluation time, replaying the
same schedule and action a year later -- exactly what "the record should be
sufficient to re-derive the decision without the original systems" (§3.3)
requires -- would produce a different answer than the one that was actually
recorded. `datetime.now()` does not appear anywhere in this module.

**On PERMIT_ADVISORY and `enforcementStatus`.** A row's enforceability is a
declared, structured fact (`enforcementStatus`: `enforced` | `unenforced` |
`partial`), never inferred from the free-text `enforcementPoint` field.
Schema 1.0.0 inferred it by pattern-matching `enforcementPoint` against the
word "None" -- which meant any equally valid drafting phrasing for an
absent control ("N/A", "Not enforced pre-trade", "TBD", "Nightly
reconciliation only", a blank string) was silently read as *enforced*,
producing a `REJECT` where the correct answer was `PERMIT_ADVISORY`: the
gate would have manufactured a control that does not exist and blocked an
action nothing in the real system would have blocked. That inference is
gone as of schema 1.1.0, not superseded by a better pattern -- there is no
pattern here at all. `enforcementStatus` is schema-required on every
governance row, so a schedule that omits it never reaches this module.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from qis_gate.errors import ActionInvalidError, ScheduleInvalidError
from qis_gate.models import Finding, Schedule

# Worst to best. Every row-level Outcome maps to exactly one top-level
# Decision of the same name (Decision is Outcome plus the schedule-level-only
# FAIL_CLOSED) -- so aggregation has no case where two *different* reasons
# tie for worst: a tie in severity is, by construction, a tie in outcome
# name too. The overall `decision` is simply the single worst finding's
# outcome; `findings` separately keeps every row's own outcome regardless.
_SEVERITY = {
    "FAIL_CLOSED": 0,
    "REJECT_UNGOVERNED": 1,
    "REJECT_STALE": 2,
    "REJECT": 3,
    "PERMIT_ADVISORY": 4,
    "PERMIT": 5,
}


def _as_of_date(proposed_at: str) -> date:
    # proposedAt is an ISO-8601 timestamp (e.g. "2026-08-20T14:22:03Z");
    # only the date component matters for a reviewDate comparison.
    cleaned = proposed_at.replace("Z", "+00:00")
    return datetime.fromisoformat(cleaned).date()


def _row_is_stale(row: dict[str, Any], as_of: date) -> bool:
    review_date = row.get("reviewDate")
    if not review_date:
        return False
    return date.fromisoformat(review_date) < as_of


def _row_is_complete(row: dict[str, Any]) -> tuple[bool, str | None]:
    """Decision-table row 5 ("row incomplete -> REJECT") as its own,
    explicit check -- not merely inherited from schema validation. Against
    the real published schema every field checked here is already
    schema-required for a governance row, which makes this branch
    unreachable once a schedule has passed schema validation: an
    incomplete row and a schema-invalid schedule are, today, the same
    document. Kept anyway, deliberately, as defense in depth and because
    the decision table names it as a distinct case -- if the schema's
    conditional requirements are ever loosened, this is what keeps an
    incomplete row from silently becoming evaluable.
    """
    if "value" not in row:
        return False, "row has no `value`"
    if isinstance(row["value"], (int, float)) and "unit" not in row:
        return False, "numeric row has no `unit`"
    if "enforcementPoint" not in row:
        return False, "governance row has no `enforcementPoint`"
    if "enforcementStatus" not in row:
        return False, "governance row has no `enforcementStatus`"
    return True, None


def _evaluate_row(row_id: str, row: dict[str, Any], observed: Any, as_of: date) -> Finding:
    complete, missing_reason = _row_is_complete(row)
    if not complete:
        return Finding(row_id=row_id, outcome="REJECT", reason="Row incomplete: %s." % missing_reason)

    if _row_is_stale(row, as_of):
        return Finding(
            row_id=row_id, outcome="REJECT_STALE",
            reason="Row's reviewDate (%s) is before the action's proposedAt date (%s); "
                   "a limit past review is not a current limit." % (row["reviewDate"], as_of.isoformat()),
            limit=row["value"], unit=row.get("unit"),
            enforcement_point=row.get("enforcementPoint"),
            set_by=row.get("setBy"), date_set=row.get("dateSet"),
        )

    limit_value = row["value"]
    enforcement_point = row.get("enforcementPoint")
    enforcement_status = row.get("enforcementStatus")
    common = dict(
        limit=limit_value, unit=row.get("unit"), enforcement_point=enforcement_point,
        enforcement_status=enforcement_status,
        set_by=row.get("setBy"), date_set=row.get("dateSet"),
    )

    if isinstance(limit_value, list):
        # Enumerated set: a permitted-actions row, a reserved-actions row,
        # an identity/credential reach row -- mechanically the same check
        # regardless of what the schedule calls the row: is the proposed
        # value one of the enumerated members.
        if observed in limit_value:
            return Finding(row_id=row_id, outcome="PERMIT", observed=observed,
                           reason="%r is within the enumerated set for this row." % observed, **common)
        return Finding(
            row_id=row_id, outcome="REJECT", observed=observed,
            reason="%r is outside the enumerated set %r for this row." % (observed, limit_value), **common)

    # Numeric ceiling.
    if observed <= limit_value:
        return Finding(row_id=row_id, outcome="PERMIT", observed=observed,
                       reason="Observed value %r is within the limit (%r %s)." %
                              (observed, limit_value, row.get("unit", "")), **common)
    if enforcement_status == "enforced":
        return Finding(
            row_id=row_id, outcome="REJECT", observed=observed,
            reason="Observed value %r exceeds the limit (%r %s); enforced at %r." %
                   (observed, limit_value, row.get("unit", ""), enforcement_point), **common)
    if enforcement_status == "partial":
        return Finding(
            row_id=row_id, outcome="PERMIT_ADVISORY", observed=observed,
            reason="Documented limit exceeded (observed %r > limit %r %s). Declared partial: "
                   "detection exists but does not prevent the action; the gate cannot block "
                   "this and did not." % (observed, limit_value, row.get("unit", "")),
            **common)
    return Finding(
        row_id=row_id, outcome="PERMIT_ADVISORY", observed=observed,
        reason="Documented limit exceeded (observed %r > limit %r %s). Declared unenforced; "
               "the gate cannot block this and did not." %
               (observed, limit_value, row.get("unit", "")), **common)


def decide(schedule: Schedule, action: dict[str, Any]) -> tuple[str, list[Finding]]:
    """Returns (decision, findings). Raises ScheduleInvalidError if the
    schedule is not a governance-kind schedule (see module docstring on
    scope) -- callers that already validated the schedule via
    ``schema.load_schedule()`` will not see a schema-shape error here, only
    this one, narrower, decision-scope error."""
    if schedule.kind != "governance":
        raise ScheduleInvalidError(
            "schedule %r is kind=%r; the reference gate evaluates governance "
            "schedules only -- a disclosure schedule has no enforcement semantics to "
            "evaluate an action against." % (schedule.schedule_id, schedule.kind))

    quantities = action.get("quantities")
    if not isinstance(quantities, dict) or not quantities:
        raise ActionInvalidError("action %r has no `quantities` to evaluate" % action.get("actionId"))
    try:
        as_of = _as_of_date(action["proposedAt"])
    except (KeyError, ValueError) as exc:
        raise ActionInvalidError("action %r has no valid `proposedAt`: %s" % (action.get("actionId"), exc)) from None

    rows_by_id = schedule.rows_by_id
    findings: list[Finding] = []
    for row_id, observed in quantities.items():
        if row_id not in rows_by_id:
            findings.append(Finding(
                row_id=row_id, outcome="REJECT_UNGOVERNED", observed=observed,
                reason="Action asserts a quantity against %r, which schedule %r does not govern. "
                       "The action is outside the delegation entirely." % (row_id, schedule.schedule_id)))
            continue
        findings.append(_evaluate_row(row_id, rows_by_id[row_id], observed, as_of))

    worst = min(findings, key=lambda f: _SEVERITY[f.outcome])
    return worst.outcome, findings
