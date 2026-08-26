"""qis-gate: the reference gate's command-line interface.

Five subcommands. Three match build-spec-reference-gate.md §4 exactly:

    qis-gate evaluate --schedule <path|url> --action <path> [--ledger <path>]
    qis-gate verify --ledger <path>
    qis-gate explain --record <id> --ledger <path>

Two are not part of that spec, added because each closes a real, specific
gap rather than adding surface for its own sake:

`demo` takes no arguments at all -- it evaluates a bundled copy of the
paper's own worked example so `pip install` to seeing PERMIT_ADVISORY
happen is one command, with nothing to point at a file for first. "Run it
yourself" is the whole credibility argument for a reference implementation,
and that argument is only as strong as how little friction stands between
installing this and seeing it work.

`inspect` answers a question `explain` deliberately does not: not just what
the gate decided, but which MARQUE question and KYA dimension that decision
actually implicates. A decision is only evidence *of* something if it is
legible against the framework it came from -- otherwise it's a ledger
entry nobody can place. See linkage.py's module docstring for what makes
this glue rather than a new subsystem.

Exit codes, used consistently across all five subcommands so a script or
pre-commit hook can branch on them without parsing output:

    0   A decision was reached and it was permissive (PERMIT or
        PERMIT_ADVISORY); or, for `verify`, the ledger's chain is intact.
    1   A decision was reached and it was negative (REJECT, REJECT_STALE,
        REJECT_UNGOVERNED, or FAIL_CLOSED). This is the gate doing its job,
        not a malfunction -- a CI step that treats exit 1 as "the pipeline
        is broken" rather than "the gate said no" has misread this tool.
    2   No decision could be reached at all: a malformed action file, an
        unreadable ledger, `explain` given a record id that doesn't exist,
        or a broken ledger chain found by `verify`. This is the tool
        telling its caller something is wrong with the invocation or the
        data, not a policy outcome.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any

from qis_gate import __version__
from qis_gate.decision import decide
from qis_gate.errors import ActionInvalidError, LedgerError, LedgerTamperError, ScheduleInvalidError
from qis_gate.explain import render as render_explanation
from qis_gate.hashing import content_hash
from qis_gate.ledger import Ledger
from qis_gate.linkage import describe_record
from qis_gate.models import EvaluationRecord, Finding
from qis_gate.schema import fetch_live_schema, load_action, load_schedule

_NEGATIVE_DECISIONS = frozenset({"REJECT", "REJECT_STALE", "REJECT_UNGOVERNED", "FAIL_CLOSED"})
_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def _exit_code_for(decision_value: str) -> int:
    return 1 if decision_value in _NEGATIVE_DECISIONS else 0


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_record_id(evaluated_at: str, decision_value: str, findings_payload: list, schedule_hash: str, action_id: str) -> str:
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


def _build_record(schedule_doc: dict[str, Any], action_doc: dict[str, Any],
                   decision_value: str, findings: list[Finding]) -> EvaluationRecord:
    evaluated_at = _now_iso()
    schedule_hash = content_hash(schedule_doc)
    findings_payload = [f.to_dict() for f in findings]
    attaches_to = schedule_doc.get("attachesTo") or {}
    record_id = _make_record_id(
        evaluated_at, decision_value, findings_payload, schedule_hash, action_doc.get("actionId", "unknown"))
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


def _finish(args: argparse.Namespace, record: EvaluationRecord) -> int:
    record_dict = record.to_dict()
    if getattr(args, "ledger", None):
        ledger = Ledger.load(args.ledger)
        record_dict = ledger.append(record_dict)
    else:
        # No ledger given: the record still needs to be internally
        # consistent evidence on its own, so it gets a hash even though
        # nothing chains to it. previousRecordHash stays null -- there is
        # nothing to chain to outside a ledger.
        record_dict["recordHash"] = content_hash(
            {k: v for k, v in record_dict.items() if k != "recordHash"})
    if args.format == "json":
        print(json.dumps(record_dict, indent=2, sort_keys=True))
    else:
        print(render_explanation(record_dict))
    return _exit_code_for(record_dict["decision"])


def cmd_evaluate(args: argparse.Namespace) -> int:
    schema_doc = None
    if args.live_schema:
        try:
            schema_doc = fetch_live_schema()
        except OSError as exc:
            print("error: could not fetch live schema: %s" % exc, file=sys.stderr)
            return 2

    try:
        schedule = load_schedule(args.schedule, schema_doc=schema_doc)
    except ScheduleInvalidError as exc:
        print("schedule failed validation -- gate fails closed:", file=sys.stderr)
        for message in (exc.validation_errors or [str(exc)]):
            print("  - %s" % message, file=sys.stderr)
        try:
            action_doc = load_action(args.action)
        except (OSError, json.JSONDecodeError):
            action_doc = {}
        schedule_doc = getattr(exc, "document", None) or {}
        record = _build_record(schedule_doc, action_doc, "FAIL_CLOSED", [])
        return _finish(args, record)
    except OSError as exc:
        print("error: could not read schedule %r: %s" % (args.schedule, exc), file=sys.stderr)
        return 2

    try:
        action_doc = load_action(args.action)
    except (OSError, json.JSONDecodeError) as exc:
        print("error: could not read action %r: %s" % (args.action, exc), file=sys.stderr)
        return 2

    try:
        decision_value, findings = decide(schedule, action_doc)
    except ScheduleInvalidError as exc:
        # decide() itself rejects a non-governance schedule -- an
        # out-of-scope schedule kind for this gate, distinct from a
        # schema-invalid one, but the same closed-by-default response.
        print("error: %s" % exc, file=sys.stderr)
        record = _build_record(schedule.document, action_doc, "FAIL_CLOSED", [])
        return _finish(args, record)
    except ActionInvalidError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    record = _build_record(schedule.document, action_doc, decision_value, findings)
    return _finish(args, record)


def cmd_verify(args: argparse.Namespace) -> int:
    ledger = Ledger.load(args.ledger)
    try:
        count = ledger.verify()
    except LedgerTamperError as exc:
        print("TAMPER DETECTED at record %r: %s" % (exc.record_id, exc), file=sys.stderr)
        return 2
    except LedgerError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    print("OK: %d record(s), chain intact." % count)
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    ledger = Ledger.load(args.ledger)
    record = ledger.get(args.record)
    if record is None:
        print("error: no record %r in ledger %r" % (args.record, args.ledger), file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(record, indent=2, sort_keys=True))
    else:
        print(render_explanation(record))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """No flags to set, nothing to point at a file for -- the point of this
    subcommand is that a reader can go from `pip install` to seeing
    PERMIT_ADVISORY happen in one line. The schedule and action are the
    same S-01-B / row S-01-B-009 worked example the README quotes, bundled
    as package data rather than left to a clone of the source tree, so
    this works from a plain `pip install` with no repository checked out."""
    schedule = load_schedule(os.path.join(_DATA_DIR, "demo_schedule.json"))
    action = load_action(os.path.join(_DATA_DIR, "demo_action.json"))
    if args.format != "json":
        print("Evaluating the real S-01-B worked example from the MARQUE working paper:")
        print("a documented limit (row S-01-B-009) declared partial -- detected, not prevented -- breached.\n")
    decision_value, findings = decide(schedule, action)
    record = _build_record(schedule.document, action, decision_value, findings)
    return _finish(args, record)


def cmd_inspect(args: argparse.Namespace) -> int:
    ledger = Ledger.load(args.ledger)
    record = ledger.get(args.record)
    if record is None:
        print("error: no record %r in ledger %r" % (args.record, args.ledger), file=sys.stderr)
        return 2
    print(describe_record(record))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qis-gate",
        description="Evaluate a proposed action against a governed-quantity schedule and record the decision.",
    )
    parser.add_argument("--version", action="version", version="qis-gate %s" % __version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_demo = subparsers.add_parser(
        "demo", help="evaluate the bundled worked example -- nothing to install or point at first")
    p_demo.add_argument("--format", choices=["text", "json"], default="text")
    p_demo.set_defaults(func=cmd_demo)

    p_eval = subparsers.add_parser("evaluate", help="evaluate an action against a schedule")
    p_eval.add_argument("--schedule", required=True, help="path or URL to a governed-quantity schedule document")
    p_eval.add_argument("--action", required=True, help="path to the proposed action document")
    p_eval.add_argument("--ledger", help="path to an evaluation ledger; the record is appended to it if given")
    p_eval.add_argument("--live-schema", action="store_true",
                         help="fetch the current schema from qisfund.com instead of using the bundled copy")
    p_eval.add_argument("--format", choices=["text", "json"], default="text")
    p_eval.set_defaults(func=cmd_evaluate)

    p_verify = subparsers.add_parser("verify", help="verify a ledger's hash chain is intact")
    p_verify.add_argument("--ledger", required=True, help="path to the ledger to verify")
    p_verify.set_defaults(func=cmd_verify)

    p_explain = subparsers.add_parser("explain", help="render one ledger record as a human-readable explanation")
    p_explain.add_argument("--record", required=True, help="record id to explain")
    p_explain.add_argument("--ledger", required=True, help="path to the ledger containing the record")
    p_explain.add_argument("--format", choices=["text", "json"], default="text")
    p_explain.set_defaults(func=cmd_explain)

    p_inspect = subparsers.add_parser(
        "inspect", help="show which MARQUE question and KYA dimension a recorded decision implicates")
    p_inspect.add_argument("--record", required=True, help="record id to inspect")
    p_inspect.add_argument("--ledger", required=True, help="path to the ledger containing the record")
    p_inspect.set_defaults(func=cmd_inspect)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 2


if __name__ == "__main__":
    sys.exit(main())
