"""An MCP server, so an agent can ask the gate before it acts.

Everything else in this package answers a person at a terminal or a step in
CI -- after the fact, or beside the fact. This answers the agent itself, at
the moment it is deciding, which is the only moment at which a governed
limit can still change what happens.

THREE DECISIONS, EACH DELIBERATE
--------------------------------

**stdio, not a hosted endpoint.** The schedule is an institution's record of
what it authorised and to whom; the ledger is its evidence. Neither should
have to cross a network to be evaluated, and a hosted evaluator would mean a
bank posting its authority limits to someone else's server to find out
whether its own agent may act. This server runs as a local subprocess, reads
local files, and writes the local ledger. It makes no network calls at all
unless the caller explicitly asks for the live schema.

**No new dependencies.** MCP is JSON-RPC 2.0 over stdin and stdout, and that
is small enough to implement outright. The package keeps its single runtime
dependency (jsonschema), which is what lets it sit in a pre-commit hook or an
air-gapped build without argument. An SDK would have bought convenience at
the cost of the property that makes this auditable.

**A REJECT is not a tool error.** `isError` is true only when no decision
could be reached -- an unreadable schedule, an action that is not an action.
Every reached decision, including REJECT, REJECT_STALE, REJECT_UNGOVERNED and
FAIL_CLOSED, returns `isError: false` with the record. This is the same line
cli.py's exit codes already draw between 1 and 2, and it matters more here:
an agent whose framework retries or escalates on tool errors would treat
"you are not authorised to do this" as a transient fault and try again.
The gate saying no is the gate working.

RUN IT

    qis-gate mcp

Register it with any MCP client as a stdio server with that command. The
tools are `evaluate_action`, `verify_ledger`, and `explain_decision`.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable

from qis_gate import __version__
from qis_gate.errors import LedgerError, LedgerTamperError
from qis_gate.evaluate import evaluate as _evaluate
from qis_gate.ledger import Ledger
from qis_gate.linkage import describe_record

# Revisions this server knows how to speak. If a client asks for one of
# these, it is echoed back and used. If it asks for anything else the newest
# known revision is offered instead and the client decides whether to
# proceed -- which is the negotiation the spec describes, and is why an
# unrecognised future revision does not become a hard failure here.
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

SCHEMA_URI = "https://qisfund.com/api/governed-quantity.schema.json"

_SCHEDULE_PROPERTY = {
    "anyOf": [
        {"type": "string",
         "description": "Path to a governed-quantity schedule JSON file, or a URL."},
        {"type": "object",
         "description": "The schedule document itself, already parsed."},
    ],
    "description": (
        "The governed-quantity schedule to evaluate against -- a path, a URL, or "
        "the document inline. It is validated against the published schema first; "
        "a schedule that does not validate yields FAIL_CLOSED and never reaches "
        "the decision logic."
    ),
}

_ACTION_PROPERTY = {
    "anyOf": [
        {"type": "object", "description": "The proposed action, inline."},
        {"type": "string", "description": "Path to a proposed-action JSON file."},
    ],
    "description": (
        "The action being proposed. Inline is the normal form for an agent: you "
        "hold the action, not a file. Must carry actionId, actionType, system, "
        "and proposedAt; staleness is judged against proposedAt, never wall-clock "
        "time, so the same inputs replay to the same decision years later."
    ),
}

TOOLS = [
    {
        "name": "evaluate_action",
        "title": "Evaluate a proposed action against a governed limit",
        "description": (
            "Decide whether a proposed action is within a documented, governed "
            "limit, and return a sealed evidence record. Call this BEFORE acting, "
            "not after.\n\n"
            "Decisions: PERMIT (within an enforced limit); PERMIT_ADVISORY (a "
            "documented limit was breached but no runtime enforcement point "
            "exists -- the action proceeds exactly as the real system would, and "
            "the gap is recorded); REJECT (breach of an enforced limit); "
            "REJECT_STALE (the governing row is past its review date); "
            "REJECT_UNGOVERNED (nothing in the schedule governs this action); "
            "FAIL_CLOSED (the schedule itself did not validate).\n\n"
            "A REJECT is a successful evaluation, not a tool failure. Do not "
            "retry it -- escalate to a human, or change the action."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "schedule": _SCHEDULE_PROPERTY,
                "action": _ACTION_PROPERTY,
                "ledger": {
                    "type": "string",
                    "description": (
                        "Optional path to a JSON Lines ledger. When given, the record "
                        "is appended and hash-chained to the previous one, which is "
                        "what makes the history tamper-evident. When omitted the "
                        "record is still self-hashed but chains to nothing."
                    ),
                },
            },
            "required": ["schedule", "action"],
        },
    },
    {
        "name": "verify_ledger",
        "title": "Verify a ledger's hash chain is intact",
        "description": (
            "Re-walk a ledger and confirm every record still hashes to what the "
            "next one claims. Any alteration of a historical record breaks the "
            "chain and is reported with the record id where it broke."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ledger": {"type": "string", "description": "Path to the JSON Lines ledger."},
            },
            "required": ["ledger"],
        },
    },
    {
        "name": "explain_decision",
        "title": "Place a recorded decision against MARQUE and KYA",
        "description": (
            "Resolve one ledger record to the governance framework it came from: "
            "the instrument it evaluated, the MARQUE question that instrument "
            "answers, and the KYA dimension it supplies evidence for. A decision "
            "is only evidence of something if it is legible against the framework "
            "it came from."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ledger": {"type": "string", "description": "Path to the JSON Lines ledger."},
                "record": {"type": "string", "description": "The recordId to explain."},
            },
            "required": ["ledger", "record"],
        },
    },
]


def _text(payload: Any) -> str:
    return payload if isinstance(payload, str) else json.dumps(payload, indent=2, sort_keys=True)


def _result(payload: Any, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": _text(payload)}], "isError": is_error}


# --------------------------------------------------------------------- tools


def tool_evaluate_action(args: dict[str, Any]) -> dict[str, Any]:
    schedule = args.get("schedule")
    action = args.get("action")
    if schedule is None or action is None:
        return _result("evaluate_action requires both 'schedule' and 'action'.", True)

    result = _evaluate(schedule, action, ledger_path=args.get("ledger"))
    if not result.decided:
        # No decision was reachable. This is the only tool-error case.
        return _result("no decision could be reached: %s" % result.error, True)

    payload: dict[str, Any] = {"record": result.record, "decision": result.record["decision"]}
    if result.messages:
        payload["validationErrors"] = result.messages
    return _result(payload)


def tool_verify_ledger(args: dict[str, Any]) -> dict[str, Any]:
    path = args.get("ledger")
    if not path:
        return _result("verify_ledger requires 'ledger'.", True)
    try:
        count = Ledger.load(path).verify()
    except LedgerTamperError as exc:
        # A broken chain is a finding about the evidence, not a malfunction of
        # this tool -- but it is also not a decision, and a caller must not be
        # able to mistake it for one. Reported as an error with the record id.
        return _result({"intact": False, "brokenAt": exc.record_id, "detail": str(exc)}, True)
    except (LedgerError, OSError) as exc:
        return _result("could not read ledger: %s" % exc, True)
    return _result({"intact": True, "records": count})


def tool_explain_decision(args: dict[str, Any]) -> dict[str, Any]:
    path, record_id = args.get("ledger"), args.get("record")
    if not path or not record_id:
        return _result("explain_decision requires 'ledger' and 'record'.", True)
    try:
        record = Ledger.load(path).get(record_id)
    except (LedgerError, OSError) as exc:
        return _result("could not read ledger: %s" % exc, True)
    if record is None:
        return _result("no record %r in ledger %r" % (record_id, path), True)
    return _result(describe_record(record))


TOOL_HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "evaluate_action": tool_evaluate_action,
    "verify_ledger": tool_verify_ledger,
    "explain_decision": tool_explain_decision,
}


# ------------------------------------------------------------------ protocol


def _resources() -> list[dict[str, Any]]:
    return [{
        "uri": SCHEMA_URI,
        "name": "governed-quantity-schema",
        "title": "Governed Quantity Record schema",
        "description": ("The schema every schedule is validated against. Served from "
                        "the bundled copy -- this returns what the gate actually "
                        "enforces, not what a URL currently says."),
        "mimeType": "application/json",
    }]


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    """One JSON-RPC request in, one response out. Returns None for a
    notification, which by the spec takes no response at all."""
    method = request.get("method")
    request_id = request.get("id")
    params = request.get("params") or {}

    def ok(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    if request_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
        return ok({
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False},
                             "resources": {"listChanged": False, "subscribe": False}},
            "serverInfo": {"name": "qis-gate", "title": "QIS Reference Gate (RG-01)",
                           "version": __version__},
            "instructions": (
                "Call evaluate_action before taking an action that a governed limit "
                "might cover. A REJECT is a decision, not a fault: do not retry it. "
                "A PERMIT_ADVISORY means the limit exists on paper but nothing "
                "enforces it at runtime -- the action is permitted and the gap is "
                "now on the record."
            ),
        })

    if method == "ping":
        return ok({})

    if method == "tools/list":
        return ok({"tools": TOOLS})

    if method == "tools/call":
        name = params.get("name")
        handler = TOOL_HANDLERS.get(name)
        if handler is None:
            return err(-32602, "unknown tool: %r" % name)
        try:
            return ok(handler(params.get("arguments") or {}))
        except Exception as exc:                      # noqa: BLE001 -- see below
            # A crash inside a tool is reported as a tool result, not a
            # protocol error: the caller is an agent that must be able to read
            # what went wrong and choose, and a JSON-RPC error would surface to
            # it as the server being broken rather than the request being bad.
            return ok(_result("%s: %s" % (type(exc).__name__, exc), True))

    if method == "resources/list":
        return ok({"resources": _resources()})

    if method == "resources/read":
        uri = params.get("uri")
        if uri != SCHEMA_URI:
            return err(-32602, "unknown resource: %r" % uri)
        from qis_gate.schema import load_bundled_schema
        return ok({"contents": [{"uri": uri, "mimeType": "application/json",
                                 "text": json.dumps(load_bundled_schema(), indent=2)}]})

    return err(-32601, "method not found: %r" % method)


def serve(stdin: Any = None, stdout: Any = None) -> int:
    """Read newline-delimited JSON-RPC from stdin, write responses to stdout.

    Nothing is ever written to stdout except responses -- stdout is the
    transport, and a stray print would corrupt the stream. Diagnostics go to
    stderr.
    """
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "parse error: %s" % exc}}
        else:
            if not isinstance(request, dict):
                response = {"jsonrpc": "2.0", "id": None,
                            "error": {"code": -32600, "message": "invalid request"}}
            else:
                response = handle(request)
        if response is None:
            continue
        stdout.write(json.dumps(response) + "\n")
        stdout.flush()
    return 0
