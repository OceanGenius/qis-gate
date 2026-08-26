import json

import pytest

from qis_gate.errors import LedgerTamperError
from qis_gate.ledger import Ledger


def _bare_record(record_id, decision="PERMIT", gate_version="1.0.0"):
    return {
        "recordId": record_id, "gateVersion": gate_version, "evaluatedAt": "2026-08-20T00:00:00Z",
        "action": {"actionId": "ACT-1", "actionType": None, "system": None},
        "schedule": {"scheduleId": "S-01-B", "version": "1.2",
                     "attachesTo": {"instrumentId": "QIS-CL-001", "instrumentVersion": "1.0"},
                     "scheduleHash": "sha256:deadbeef"},
        "decision": decision, "findings": [], "anchor": None,
    }


def test_verify_passes_across_a_ledger_spanning_two_gate_versions(tmp_path):
    # verify() checks content hashes, not gateVersion -- a record written
    # by 1.0.0 must remain valid and readable once the gate that appended
    # the next record is 1.1.0. gateVersion is metadata on the record, not
    # an input to the chain-integrity check.
    ledger = Ledger(str(tmp_path / "ledger.jsonl"))
    ledger.append(_bare_record("R-1", gate_version="1.0.0"))
    ledger.append(_bare_record("R-2", gate_version="1.1.0"))
    assert ledger.verify() == 2


def test_empty_ledger_loads_and_verifies(tmp_path):
    ledger = Ledger.load(str(tmp_path / "does_not_exist_yet.jsonl"))
    assert len(ledger) == 0
    assert ledger.verify() == 0


def test_append_sets_hash_and_null_previous_for_first_record(tmp_path):
    ledger = Ledger(str(tmp_path / "ledger.jsonl"))
    record = ledger.append(_bare_record("R-1"))
    assert record["previousRecordHash"] is None
    assert record["recordHash"].startswith("sha256:")


def test_append_chains_to_the_prior_record(tmp_path):
    ledger = Ledger(str(tmp_path / "ledger.jsonl"))
    r1 = ledger.append(_bare_record("R-1"))
    r2 = ledger.append(_bare_record("R-2"))
    assert r2["previousRecordHash"] == r1["recordHash"]


def test_ledger_round_trips_through_disk(tmp_path):
    path = str(tmp_path / "ledger.jsonl")
    ledger = Ledger(path)
    ledger.append(_bare_record("R-1"))
    ledger.append(_bare_record("R-2"))

    reloaded = Ledger.load(path)
    assert len(reloaded) == 2
    assert reloaded.get("R-2")["previousRecordHash"] == reloaded.get("R-1")["recordHash"]
    assert reloaded.verify() == 2


def test_get_returns_none_for_unknown_record(tmp_path):
    ledger = Ledger(str(tmp_path / "ledger.jsonl"))
    ledger.append(_bare_record("R-1"))
    assert ledger.get("R-DOES-NOT-EXIST") is None


# -- Fault-injection: deliberately corrupt a persisted ledger and confirm
# verify() names the exact broken record rather than merely failing. -------

def test_verify_detects_a_record_edited_after_the_fact(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = Ledger(str(path))
    ledger.append(_bare_record("R-1"))
    ledger.append(_bare_record("R-2", decision="PERMIT"))

    lines = path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[1])
    tampered["decision"] = "PERMIT_ADVISORY"  # content changed, hash not recomputed
    lines[1] = json.dumps(tampered)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    reloaded = Ledger.load(str(path))
    with pytest.raises(LedgerTamperError) as excinfo:
        reloaded.verify()
    assert excinfo.value.record_id == "R-2"


def test_verify_detects_a_reordered_or_removed_record(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = Ledger(str(path))
    ledger.append(_bare_record("R-1"))
    ledger.append(_bare_record("R-2"))
    ledger.append(_bare_record("R-3"))

    lines = path.read_text(encoding="utf-8").splitlines()
    del lines[1]  # remove R-2; R-3's previousRecordHash now points at nothing present
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    reloaded = Ledger.load(str(path))
    with pytest.raises(LedgerTamperError) as excinfo:
        reloaded.verify()
    assert excinfo.value.record_id == "R-3"


def test_verify_passes_on_an_untampered_multi_record_ledger(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = Ledger(str(path))
    for i in range(5):
        ledger.append(_bare_record("R-%d" % i))
    assert Ledger.load(str(path)).verify() == 5
