"""Human-readable rendering of an evaluation record.

`qis-gate evaluate` and `qis-gate explain` both end up here. The audience
this module is written for is named directly in Reference Gate Notes.md and
build-spec-reference-gate.md §8: a model-validation reviewer who has ten
minutes and no prior context, deciding whether a decision the gate made
was the right one. That reader needs the answer on the first line and the
reasoning in the order they'll ask for it -- not a formatted dump of the
JSON they could already see with `--format json`.
"""

from __future__ import annotations

from typing import Any

_DECISION_GLYPH = {
    "PERMIT": "PERMIT",
    "PERMIT_ADVISORY": "PERMIT (ADVISORY)",
    "REJECT": "REJECT",
    "REJECT_STALE": "REJECT (STALE)",
    "REJECT_UNGOVERNED": "REJECT (UNGOVERNED)",
    "FAIL_CLOSED": "FAIL CLOSED",
}


def _fmt_value(value: Any) -> str:
    if isinstance(value, list):
        return "{" + ", ".join(str(v) for v in value) + "}"
    return str(value)


def render(record: dict[str, Any]) -> str:
    """Returns the full explanation as text. Does not print -- callers
    (the CLI, tests) decide where it goes."""
    lines: list[str] = []
    action = record.get("action", {})
    schedule = record.get("schedule", {})
    decision = record.get("decision", "?")

    lines.append("=" * 72)
    lines.append("DECISION: %s" % _DECISION_GLYPH.get(decision, decision))
    lines.append("=" * 72)
    lines.append("")
    lines.append("Record    %s" % record.get("recordId", "?"))
    lines.append("Evaluated %s  (qis-gate %s)" % (record.get("evaluatedAt", "?"), record.get("gateVersion", "?")))
    lines.append("Action    %s%s" % (
        action.get("actionId", "?"),
        "  (%s)" % action["actionType"] if action.get("actionType") else "",
    ))
    if action.get("system"):
        lines.append("System    %s" % action["system"])
    lines.append("Schedule  %s v%s -> %s v%s" % (
        schedule.get("scheduleId", "?"), schedule.get("version", "?"),
        schedule.get("attachesTo", {}).get("instrumentId", "?"),
        schedule.get("attachesTo", {}).get("instrumentVersion", "?"),
    ))
    lines.append("")
    lines.append("Findings (%d)" % len(record.get("findings", [])))
    lines.append("-" * 72)

    for finding in record.get("findings", []):
        glyph = _DECISION_GLYPH.get(finding.get("outcome", "?"), finding.get("outcome", "?"))
        lines.append("  [%s] row %s" % (glyph, finding.get("rowId", "?")))
        if "observed" in finding and "limit" in finding:
            lines.append("      observed %s vs. limit %s%s" % (
                _fmt_value(finding["observed"]), _fmt_value(finding["limit"]),
                " %s" % finding["unit"] if finding.get("unit") else "",
            ))
        elif "observed" in finding:
            lines.append("      observed %s" % _fmt_value(finding["observed"]))
        if finding.get("enforcementPoint"):
            status = finding.get("enforcementStatus")
            label = "enforcement (%s)" % status if status else "enforcement"
            lines.append("      %s: %s" % (label, finding["enforcementPoint"]))
        if finding.get("setBy"):
            lines.append("      set by %s on %s" % (finding.get("setBy", "?"), finding.get("dateSet", "?")))
        lines.append("      %s" % finding.get("reason", ""))
        lines.append("")

    lines.append("-" * 72)
    lines.append("scheduleHash     %s" % schedule.get("scheduleHash", "?"))
    lines.append("recordHash       %s" % record.get("recordHash", "?"))
    lines.append("previousRecordHash  %s" % (record.get("previousRecordHash") or "(first record in ledger)"))
    if record.get("anchor"):
        lines.append("anchor           %s" % record["anchor"])
    lines.append("=" * 72)
    return "\n".join(lines)
