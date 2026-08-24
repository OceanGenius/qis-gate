"""Linking one evaluation record back to the governance framework it belongs to.

Everything else in this package answers "what did the gate decide." This
module answers a different, narrower question: given a decision that has
already been made and recorded, what part of the wider framework does it
actually implicate -- which MARQUE question, which KYA evidence dimension?
That question was, until this module existed, only answerable by a human
manually cross-referencing a schedule's `attachesTo.instrumentId` against
the QIS knowledge graph by hand.

Nothing here is a new fact. `instrument-index.json` is the exact
implements/verifies mapping build.py already uses to emit graph edges (see
that file's own module docstring); this module only looks a record's own
`schedule.attachesTo.instrumentId` up in it and assembles what comes back
into something readable. That is deliberate -- this is glue, not a new
subsystem, and it should read like glue.

Named `linkage`, not `inspect`, to avoid shadowing the standard library's
`inspect` module for any code in this package that needs it; `qis-gate
inspect` (cli.py) is the command that calls this module's functions.
"""

from __future__ import annotations

import json
import os
from typing import Any

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def load_bundled_instrument_index() -> dict[str, Any]:
    with open(os.path.join(_DATA_DIR, "instrument-index.json"), encoding="utf-8") as f:
        return json.load(f)["instruments"]


def describe_record(record: dict[str, Any], index: dict[str, Any] | None = None) -> str:
    """Returns a short, human-readable summary of what the evaluation record
    actually implicates in the wider framework: the instrument its schedule
    attaches to, and that instrument's MARQUE question and KYA dimension --
    plus which specific rows were evaluated and how. Every fact quoted here
    already exists either on the record itself or in the published
    instrument index; nothing is inferred or invented."""
    if index is None:
        index = load_bundled_instrument_index()

    schedule = record.get("schedule", {}) or {}
    instrument_id = (schedule.get("attachesTo") or {}).get("instrumentId")
    entry = index.get(instrument_id) if instrument_id else None

    lines: list[str] = []
    lines.append("Record     %s" % record.get("recordId", "?"))
    lines.append("Decision   %s" % record.get("decision", "?"))
    lines.append("Schedule   %s v%s -> instrument %s%s" % (
        schedule.get("scheduleId", "?"), schedule.get("version", "?"),
        instrument_id or "?", ("  (%s)" % entry["title"]) if entry else "",
    ))
    lines.append("")

    if entry:
        if "marque" in entry:
            lines.append("Implements  %s -- %s" % (entry["marque"]["id"], entry["marque"]["name"]))
        if "kya" in entry:
            lines.append("Verifies    %s -- %s" % (entry["kya"]["id"], entry["kya"]["name"]))
    elif instrument_id:
        lines.append(
            "Instrument %r is not in the published instrument index -- its MARQUE/KYA "
            "linkage cannot be resolved. This is not necessarily an error: only the five "
            "clause-library instruments are indexed today." % instrument_id)
    else:
        lines.append("Schedule does not declare an attachesTo.instrumentId -- no linkage to resolve.")

    findings = record.get("findings", [])
    lines.append("")
    lines.append("Rows evaluated (%d):" % len(findings))
    for f in findings:
        lines.append("  %-16s %s" % (f.get("rowId", "?"), f.get("outcome", "?")))

    return "\n".join(lines)
