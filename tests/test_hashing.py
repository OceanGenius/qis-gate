from qis_gate.hashing import canonical_bytes, content_hash


def test_content_hash_is_stable_across_key_order():
    a = {"z": 1, "a": 2, "m": {"y": 3, "x": 4}}
    b = {"a": 2, "m": {"x": 4, "y": 3}, "z": 1}
    assert content_hash(a) == content_hash(b)


def test_content_hash_is_sensitive_to_value_change():
    a = {"limit": 100}
    b = {"limit": 101}
    assert content_hash(a) != content_hash(b)


def test_content_hash_prefix():
    h = content_hash({"x": 1})
    assert h.startswith("sha256:")
    assert len(h) == len("sha256:") + 64


def test_canonical_bytes_no_insignificant_whitespace():
    b = canonical_bytes({"a": 1, "b": [1, 2, 3]})
    assert b"  " not in b
    assert b"\n" not in b


def test_canonical_bytes_keeps_unicode_literal():
    b = canonical_bytes({"name": "José"})
    assert "José".encode("utf-8") in b
