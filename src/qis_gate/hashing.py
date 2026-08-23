"""Canonical serialization and content hashing.

Two functions, and the only ones this package needs: a deterministic byte
representation of a JSON-compatible value, and a hash of those bytes. Both
use the standard library only (``json`` and ``hashlib``) -- there is no
dependency here beyond what every Python install already has.

Deliberately unnamed anything else. This is content hashing for tamper
evidence, not a cryptographic protocol, and it should read as exactly that
plain -- see the module docstring in ``ledger.py`` for why the vocabulary
matters here specifically.
"""

import hashlib
import json


def canonical_bytes(value):
    """The same logical JSON value must hash the same way regardless of
    what order its keys happened to be constructed in, or this stops being
    useful the moment two implementations serialize a dict differently.
    Sorted keys, no insignificant whitespace, and Unicode kept as Unicode
    rather than escaped -- one unambiguous byte string per value."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def content_hash(value):
    """Returns "sha256:<hex digest>" of ``value``'s canonical bytes. The
    "sha256:" prefix is not decoration -- it is what lets a future hash
    algorithm be introduced without every existing hash in a published
    ledger becoming ambiguous about which function produced it."""
    digest = hashlib.sha256(canonical_bytes(value)).hexdigest()
    return "sha256:" + digest
