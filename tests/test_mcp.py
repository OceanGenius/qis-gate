"""The MCP server: protocol shape, and the semantics an agent depends on.

The load-bearing test in this file is
`test_a_rejection_is_not_a_tool_error`. An agent framework that retries or
escalates on `isError` would, if the gate reported a REJECT as an error,
treat "you are not authorised to do this" as a transient fault and try
again. Getting that boundary wrong turns a governance control into a retry
loop, so it is asserted directly rather than left to follow from the code.
"""

from __future__ import annotations

import io
import json
import os

import pytest

from qis_gate import __version__
from qis_gate.mcp import (LATEST_PROTOCOL_VERSION, SUPPORTED_PROTOCOL_VERSIONS,
                          TOOLS, handle, serve)

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src", "qis_gate", "data")
DEMO_SCHEDULE = os.path.join(DATA, "demo_schedule.json")
DEMO_ACTION = os.path.join(DATA, "demo_action.json")


def call(name, arguments, request_id=1):
    return handle({"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                   "params": {"name": name, "arguments": arguments}})


def payload_of(response):
    """The JSON a tool returned, parsed."""
    return json.loads(response["result"]["content"][0]["text"])


def text_of(response):
    return response["result"]["content"][0]["text"]


def demo_action():
    with open(DEMO_ACTION, encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------ protocol


def test_initialize_reports_the_package_version_and_echoes_a_known_protocol():
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26"}})
    assert r["result"]["serverInfo"]["name"] == "qis-gate"
    assert r["result"]["serverInfo"]["version"] == __version__
    # A version this server knows is used, not silently upgraded.
    assert r["result"]["protocolVersion"] == "2025-03-26"


def test_initialize_offers_its_newest_revision_when_asked_for_an_unknown_one():
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "1999-01-01"}})
    assert r["result"]["protocolVersion"] == LATEST_PROTOCOL_VERSION
    assert LATEST_PROTOCOL_VERSION in SUPPORTED_PROTOCOL_VERSIONS


def test_notifications_get_no_response_at_all():
    assert handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_unknown_method_is_a_jsonrpc_error():
    r = handle({"jsonrpc": "2.0", "id": 9, "method": "no/such/method"})
    assert r["error"]["code"] == -32601


def test_every_declared_tool_has_a_handler_and_a_schema():
    from qis_gate.mcp import TOOL_HANDLERS

    for tool in TOOLS:
        assert tool["name"] in TOOL_HANDLERS
        assert tool["inputSchema"]["type"] == "object"
        assert tool["description"].strip()
    assert set(TOOL_HANDLERS) == {t["name"] for t in TOOLS}


# --------------------------------------------------------------- evaluation


def test_evaluate_action_reaches_the_papers_worked_example():
    r = call("evaluate_action", {"schedule": DEMO_SCHEDULE, "action": demo_action()})
    body = payload_of(r)
    assert body["decision"] == "PERMIT_ADVISORY"
    assert body["record"]["recordHash"].startswith("sha256:")


def test_an_inline_schedule_decides_the_same_as_the_file():
    with open(DEMO_SCHEDULE, encoding="utf-8") as fh:
        schedule = json.load(fh)
    from_file = payload_of(call("evaluate_action", {"schedule": DEMO_SCHEDULE, "action": demo_action()}))
    inline = payload_of(call("evaluate_action", {"schedule": schedule, "action": demo_action()}))
    assert from_file["decision"] == inline["decision"]
    # The schedule hash is over content, so the two must agree exactly --
    # this is what lets an agent hold a schedule in memory without weakening
    # the evidence.
    assert from_file["record"]["schedule"] == inline["record"]["schedule"]


def test_a_rejection_is_not_a_tool_error():
    """The boundary an agent framework keys off. A reached decision is never
    isError, however negative it is."""
    action = demo_action()
    action["proposedAt"] = "1999-01-01T00:00:00Z"        # far outside any review window
    r = call("evaluate_action", {"schedule": DEMO_SCHEDULE, "action": action})
    assert r["result"]["isError"] is False
    assert payload_of(r)["decision"].startswith(("REJECT", "PERMIT"))


def test_an_invalid_schedule_fails_closed_and_is_still_a_decision():
    r = call("evaluate_action", {"schedule": {"not": "a schedule"}, "action": demo_action()})
    assert r["result"]["isError"] is False
    body = payload_of(r)
    assert body["decision"] == "FAIL_CLOSED"
    assert body["validationErrors"]


def test_an_unreadable_schedule_is_a_tool_error():
    """No decision could be reached at all -- the one case that is an error."""
    r = call("evaluate_action", {"schedule": os.path.join(DATA, "no-such-file.json"),
                                 "action": demo_action()})
    assert r["result"]["isError"] is True


def test_missing_arguments_are_reported_not_crashed():
    r = call("evaluate_action", {"schedule": DEMO_SCHEDULE})
    assert r["result"]["isError"] is True


# ------------------------------------------------------------------- ledger


def test_evaluate_then_verify_round_trips_through_a_ledger(tmp_path):
    ledger = str(tmp_path / "ledger.jsonl")
    call("evaluate_action", {"schedule": DEMO_SCHEDULE, "action": demo_action(), "ledger": ledger})
    r = call("verify_ledger", {"ledger": ledger})
    assert r["result"]["isError"] is False
    assert payload_of(r) == {"intact": True, "records": 1}


def test_verify_ledger_reports_tampering_as_an_error(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    call("evaluate_action", {"schedule": DEMO_SCHEDULE, "action": demo_action(),
                             "ledger": str(ledger)})
    record = json.loads(ledger.read_text(encoding="utf-8").strip())
    record["decision"] = "PERMIT"                        # rewrite history
    ledger.write_text(json.dumps(record) + "\n", encoding="utf-8")
    r = call("verify_ledger", {"ledger": str(ledger)})
    assert r["result"]["isError"] is True
    assert payload_of(r)["intact"] is False


def test_explain_decision_places_a_record_against_the_framework(tmp_path):
    ledger = str(tmp_path / "ledger.jsonl")
    evaluated = payload_of(call("evaluate_action", {
        "schedule": DEMO_SCHEDULE, "action": demo_action(), "ledger": ledger}))
    r = call("explain_decision", {"ledger": ledger, "record": evaluated["record"]["recordId"]})
    assert r["result"]["isError"] is False
    # The point of this tool is that a decision resolves to the framework, so
    # assert the framework identifiers themselves: the MARQUE question the
    # instrument answers, and the KYA dimension it evidences.
    body = text_of(r)
    assert "QIS-CL-001" in body            # the instrument evaluated
    assert "QIS-MQ-01" in body             # MARQUE Q1 -- Authority
    assert "D01" in body                   # KYA dimension it supplies evidence for


def test_explain_decision_on_a_missing_record_is_an_error(tmp_path):
    ledger = str(tmp_path / "ledger.jsonl")
    call("evaluate_action", {"schedule": DEMO_SCHEDULE, "action": demo_action(), "ledger": ledger})
    r = call("explain_decision", {"ledger": ledger, "record": "RG-nope"})
    assert r["result"]["isError"] is True


# ---------------------------------------------------------------- resources


def test_the_schema_resource_returns_what_the_gate_actually_enforces():
    from qis_gate.schema import load_bundled_schema

    listed = handle({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
    uri = listed["result"]["resources"][0]["uri"]
    read = handle({"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": uri}})
    assert json.loads(read["result"]["contents"][0]["text"]) == load_bundled_schema()


def test_an_unknown_resource_is_rejected():
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                "params": {"uri": "https://example.invalid/x.json"}})
    assert r["error"]["code"] == -32602


# ---------------------------------------------------------------- transport


def test_serve_writes_one_response_per_request_and_skips_notifications():
    stdin = io.StringIO(
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n")
    stdout = io.StringIO()
    serve(stdin=stdin, stdout=stdout)
    lines = [json.loads(x) for x in stdout.getvalue().strip().splitlines()]
    assert [x["id"] for x in lines] == [1, 2]            # the notification produced nothing


def test_malformed_input_is_a_parse_error_not_a_crash():
    stdout = io.StringIO()
    serve(stdin=io.StringIO("{not json\n"), stdout=stdout)
    assert json.loads(stdout.getvalue())["error"]["code"] == -32700


def test_stdout_carries_nothing_but_responses():
    """stdout is the transport. A stray print corrupts the stream, so every
    line it emits must parse as JSON-RPC."""
    stdin = io.StringIO(
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "evaluate_action",
                               "arguments": {"schedule": DEMO_SCHEDULE,
                                             "action": demo_action()}}}) + "\n")
    stdout = io.StringIO()
    serve(stdin=stdin, stdout=stdout)
    for line in stdout.getvalue().strip().splitlines():
        assert json.loads(line)["jsonrpc"] == "2.0"
