"""qis-gate: the reference gate's command-line interface.

Six subcommands. Three match build-spec-reference-gate.md §4 exactly:

    qis-gate evaluate --schedule <path|url> --action <path> [--ledger <path>]
    qis-gate verify --ledger <path>
    qis-gate explain --record <id> --ledger <path>

Three are not part of that spec, added because each closes a real,
specific gap rather than adding surface for its own sake:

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

`mcp` serves the gate over the Model Context Protocol on stdin and stdout,
so an agent can ask before it acts rather than a person asking after. See
mcp.py for why it is a local stdio server and not a hosted endpoint.

Exit codes, used consistently across the five subcommands that reach a
decision, so a script or pre-commit hook can branch on them without
parsing output (`mcp` is a server; it returns 0 when stdin closes):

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
from qis_gate.evaluate import (build_record as _build_record, evaluate as _evaluate,
                              exit_code_for as _exit_code_for, seal_record)
from qis_gate.hashing import content_hash
from qis_gate.ledger import Ledger
from qis_gate.linkage import describe_record
from qis_gate.models import EvaluationRecord, Finding
from qis_gate.schema import fetch_live_schema, load_action, load_schedule

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def _render(args: argparse.Namespace, record_dict: dict[str, Any]) -> int:
    if args.format == "json":
        print(json.dumps(record_dict, indent=2, sort_keys=True))
    else:
        print(render_explanation(record_dict))
    return _exit_code_for(record_dict["decision"])


def cmd_evaluate(args: argparse.Namespace) -> int:
    """The command line over evaluate.evaluate(). Everything specific to a
    terminal -- stderr detail, the exit code, JSON-or-prose rendering --
    lives here; the decision itself does not live here at all, so the gate
    cannot answer a CLI caller and an MCP caller differently."""
    schema_doc = None
    if args.live_schema:
        try:
            schema_doc = fetch_live_schema()
        except OSError as exc:
            print("error: could not fetch live schema: %s" % exc, file=sys.stderr)
            return 2

    result = _evaluate(args.schedule, args.action,
                       ledger_path=getattr(args, "ledger", None), schema_doc=schema_doc)

    if not result.decided:
        print("error: %s" % result.error, file=sys.stderr)
        return 2

    if result.record["decision"] == "FAIL_CLOSED" and result.messages:
        print("schedule failed validation -- gate fails closed:", file=sys.stderr)
        for message in result.messages:
            print("  - %s" % message, file=sys.stderr)

    return _render(args, result.record)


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
    if args.format != "json":
        print("Evaluating the real S-01-B worked example from the MARQUE working paper:")
        print("a documented limit (row S-01-B-009) declared partial -- detected, not prevented -- breached.\n")
    result = _evaluate(os.path.join(_DATA_DIR, "demo_schedule.json"),
                       os.path.join(_DATA_DIR, "demo_action.json"),
                       ledger_path=getattr(args, "ledger", None))
    if not result.decided:                   # bundled data -- unreachable in practice
        print("error: %s" % result.error, file=sys.stderr)
        return 2
    return _render(args, result.record)


def cmd_mcp(args: argparse.Namespace) -> int:
    """Serve the gate over MCP on stdin/stdout, for an agent to call before
    it acts. See mcp.py's module docstring for why this is a local stdio
    server rather than a hosted endpoint."""
    from qis_gate.mcp import serve

    return serve()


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

    p_mcp = subparsers.add_parser(
        "mcp", help="serve the gate to an agent over MCP (stdio); no arguments")
    p_mcp.set_defaults(func=cmd_mcp)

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
