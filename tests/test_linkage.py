from qis_gate.linkage import describe_record, load_bundled_instrument_index


def _record(instrument_id, schedule_id="S-01-B", decision="PERMIT"):
    return {
        "recordId": "RG-TEST-000001",
        "decision": decision,
        "schedule": {
            "scheduleId": schedule_id, "version": "1.2",
            "attachesTo": {"instrumentId": instrument_id, "instrumentVersion": "1.0"},
        },
        "findings": [{"rowId": "S-01-B-004", "outcome": "PERMIT"}],
    }


def test_bundled_instrument_index_loads_and_has_the_five_real_instruments():
    index = load_bundled_instrument_index()
    assert set(index) == {"QIS-CL-001", "QIS-CL-002", "QIS-CL-003", "QIS-CL-004", "QIS-CL-005"}
    assert index["QIS-CL-001"]["marque"]["id"] == "QIS-MQ-01"
    assert index["QIS-CL-001"]["kya"]["id"] == "D01"


def test_describe_record_resolves_the_known_instrument():
    text = describe_record(_record("QIS-CL-001"))
    assert "QIS-MQ-01" in text
    assert "D01" in text
    assert "Authority" in text
    assert "S-01-B-004" in text


def test_describe_record_resolves_a_different_instrument_correctly():
    # QIS-CL-002 (the Kill-Switch Covenant) implements Drift/D03, not
    # Authority/D01 -- confirms the lookup is per-instrument, not a
    # hardcoded first-entry bug.
    text = describe_record(_record("QIS-CL-002", schedule_id="S-02-A"))
    assert "QIS-MQ-03" in text
    assert "D03" in text
    assert "Drift" in text
    assert "QIS-MQ-01" not in text


def test_describe_record_handles_an_unknown_instrument_gracefully():
    text = describe_record(_record("QIS-CL-999"))
    assert "not in the published instrument index" in text


def test_describe_record_handles_a_schedule_with_no_attaches_to():
    record = _record("QIS-CL-001")
    record["schedule"]["attachesTo"] = {}
    text = describe_record(record)
    assert "no linkage to resolve" in text
