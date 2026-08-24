"""End-to-end tests: invoke the CLI exactly as a user or a CI step would,
via ``python -m qis_gate``, and check its actual exit codes and text/JSON
output -- not the internal functions those subcommands call. If the
package isn't importable in this interpreter (it isn't installed), every
test in this module is skipped rather than failed, since that is an
environment problem, not a defect in the gate.
"""

import json
import subprocess
import sys

import pytest

from conftest import action_path, schedule_path

pytest.importorskip("qis_gate")


def run_cli(*args):
    result = subprocess.run(
        [sys.executable, "-m", "qis_gate", *args],
        capture_output=True, text=True, timeout=30,
    )
    return result


def test_demo_reproduces_permit_advisory_with_no_flags():
    # The whole point: pip install, then this, with nothing to point at a
    # file for and no repository checkout required.
    result = run_cli("demo")
    assert result.returncode == 0, result.stderr
    assert "PERMIT_ADVISORY" in result.stdout or "PERMIT (ADVISORY)" in result.stdout
    assert "S-01-B-009" in result.stdout


def test_demo_json_format_matches_the_evaluate_path():
    result = run_cli("demo", "--format", "json")
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)
    assert record["decision"] == "PERMIT_ADVISORY"
    assert record["schedule"]["scheduleId"] == "S-01-B"


def test_version_flag():
    result = run_cli("--version")
    assert result.returncode == 0
    assert "qis-gate" in result.stdout


def test_evaluate_permit_exits_zero():
    result = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                      "--action", action_path("within_limits.json"))
    assert result.returncode == 0, result.stderr
    assert "PERMIT" in result.stdout


def test_evaluate_permit_advisory_exits_zero_and_names_the_row():
    result = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                      "--action", action_path("unenforced_breach.json"))
    assert result.returncode == 0, result.stderr
    assert "PERMIT_ADVISORY" in result.stdout or "PERMIT (ADVISORY)" in result.stdout
    assert "S-01-B-009" in result.stdout


def test_evaluate_enforced_breach_exits_one():
    result = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                      "--action", action_path("enforced_breach.json"))
    assert result.returncode == 1
    assert "REJECT" in result.stdout


def test_evaluate_invalid_schedule_fails_closed_and_exits_one():
    result = run_cli("evaluate", "--schedule", schedule_path("invalid_missing_enforcement.json"),
                      "--action", action_path("within_limits.json"))
    assert result.returncode == 1
    assert "FAIL" in result.stdout
    assert "enforcementPoint" in result.stderr


def test_evaluate_missing_action_file_exits_two_not_a_traceback():
    result = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                      "--action", action_path("does_not_exist.json"))
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert "could not read action" in result.stderr


def test_evaluate_json_format_is_valid_json_matching_decision():
    result = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                      "--action", action_path("within_limits.json"), "--format", "json")
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)
    assert record["decision"] == "PERMIT"
    assert record["schedule"]["scheduleId"] == "S-01-B"
    assert record["recordHash"].startswith("sha256:")


def test_evaluate_with_ledger_then_verify_then_explain(tmp_path):
    ledger_path = str(tmp_path / "ledger.jsonl")

    r1 = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                 "--action", action_path("within_limits.json"),
                 "--ledger", ledger_path, "--format", "json")
    assert r1.returncode == 0, r1.stderr
    record1 = json.loads(r1.stdout)

    r2 = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                 "--action", action_path("unenforced_breach.json"),
                 "--ledger", ledger_path, "--format", "json")
    assert r2.returncode == 0, r2.stderr
    record2 = json.loads(r2.stdout)
    assert record2["previousRecordHash"] == record1["recordHash"]

    rv = run_cli("verify", "--ledger", ledger_path)
    assert rv.returncode == 0, rv.stderr
    assert "2 record" in rv.stdout

    re = run_cli("explain", "--record", record2["recordId"], "--ledger", ledger_path)
    assert re.returncode == 0, re.stderr
    assert "PERMIT_ADVISORY" in re.stdout or "PERMIT (ADVISORY)" in re.stdout
    assert record2["recordId"] in re.stdout


def test_verify_detects_tampering_via_the_cli(tmp_path):
    ledger_path = tmp_path / "ledger.jsonl"
    run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
            "--action", action_path("within_limits.json"), "--ledger", str(ledger_path))

    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["decision"] = "REJECT"
    ledger_path.write_text(json.dumps(tampered) + "\n", encoding="utf-8")

    result = run_cli("verify", "--ledger", str(ledger_path))
    assert result.returncode == 2
    assert "TAMPER" in result.stderr


def test_explain_unknown_record_exits_two(tmp_path):
    ledger_path = str(tmp_path / "ledger.jsonl")
    run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
            "--action", action_path("within_limits.json"), "--ledger", ledger_path)
    result = run_cli("explain", "--record", "RG-DOES-NOT-EXIST", "--ledger", ledger_path)
    assert result.returncode == 2


def test_evaluate_disclosure_schedule_fails_closed():
    result = run_cli("evaluate", "--schedule", schedule_path("disclosure_out_of_scope.json"),
                      "--action", action_path("disclosure_probe.json"))
    assert result.returncode == 1
    assert "FAIL" in result.stdout


def test_inspect_shows_marque_and_kya_for_a_recorded_decision(tmp_path):
    ledger_path = str(tmp_path / "ledger.jsonl")
    r1 = run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
                 "--action", action_path("within_limits.json"),
                 "--ledger", ledger_path, "--format", "json")
    assert r1.returncode == 0, r1.stderr
    record_id = json.loads(r1.stdout)["recordId"]

    result = run_cli("inspect", "--record", record_id, "--ledger", ledger_path)
    assert result.returncode == 0, result.stderr
    assert "QIS-MQ-01" in result.stdout
    assert "D01" in result.stdout
    assert "Agent Authority Grant" in result.stdout


def test_inspect_unknown_record_exits_two(tmp_path):
    ledger_path = str(tmp_path / "ledger.jsonl")
    run_cli("evaluate", "--schedule", schedule_path("s01b.json"),
            "--action", action_path("within_limits.json"), "--ledger", ledger_path)
    result = run_cli("inspect", "--record", "RG-DOES-NOT-EXIST", "--ledger", ledger_path)
    assert result.returncode == 2
