"""The evaluation ledger.

An append-only record of every evaluation, each record linked to the one
before it by a content hash of that prior record. This is what lets
``qis-gate verify`` detect a ledger that has been edited after the fact:
change one byte of any record and every hash computed from it forward stops
matching, from that record to the end of the file. That is the entire
mechanism -- content hashing plus an explicit chain -- and it is described
here exactly that plainly and no further. Per Reference Gate Notes.md: no
cryptographic, blockchain, or distributed-ledger vocabulary appears in this
module, its docs, or its commit history, because none of those are what
this is. There is one writer, one file, and a hash chain. The ``anchor``
field on every record is reserved, and left null in this version, for a
future external timestamping step this package does not implement.

Storage is JSON Lines: one evaluation record object per line, oldest first.
Line-oriented so a new record can be appended without rewriting the file,
and so a ledger under version control diffs one added line per evaluation
rather than a rewritten array.
"""

from __future__ import annotations

import json
import os
from typing import Any, Iterator

from qis_gate.errors import LedgerError, LedgerTamperError
from qis_gate.hashing import content_hash

_HASH_FIELD = "recordHash"
_PREV_FIELD = "previousRecordHash"


def _hashable(record: dict[str, Any]) -> dict[str, Any]:
    """The bytes a record's own hash is computed over: everything in the
    record except the hash field itself, which obviously cannot include
    itself. `previousRecordHash` IS included -- that's what turns a list of
    independently-hashed records into a chain, since record N's hash
    changes if record N-1's hash (and therefore record N-1's content)
    changes."""
    return {k: v for k, v in record.items() if k != _HASH_FIELD}


class Ledger:
    """Wraps a single ledger file. Records are plain dicts in the exact
    shape ``EvaluationRecord.to_dict()`` produces -- this class never
    constructs or depends on that dataclass, so storing and verifying a
    record does not require reconstructing every Finding object on the way
    back out."""

    def __init__(self, path: str, records: list[dict[str, Any]] | None = None):
        self.path = path
        self._records: list[dict[str, Any]] = list(records) if records else []

    @classmethod
    def load(cls, path: str) -> "Ledger":
        """An empty or not-yet-created ledger is not an error -- the first
        `evaluate --ledger <path>` against a fresh path starts the chain."""
        if not os.path.exists(path):
            return cls(path, [])
        records = []
        with open(path, encoding="utf-8") as f:
            for line_no, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise LedgerError("%s:%d is not valid JSON: %s" % (path, line_no, exc)) from None
        return cls(path, records)

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self) -> Iterator[dict[str, Any]]:
        return iter(self._records)

    @property
    def last(self) -> dict[str, Any] | None:
        return self._records[-1] if self._records else None

    def get(self, record_id: str) -> dict[str, Any] | None:
        for record in self._records:
            if record.get("recordId") == record_id:
                return record
        return None

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        """Fills in `previousRecordHash` (the current last record's hash,
        or None for the first record in the ledger) and `recordHash`, then
        writes the completed record as one line and adds it in memory.
        Returns the completed record -- the caller's record dict is not
        mutated in place, since the version with hashes filled in is a
        different, later state of the same record."""
        completed = dict(record)
        completed[_PREV_FIELD] = self.last[_HASH_FIELD] if self.last else None
        completed[_HASH_FIELD] = content_hash(_hashable(completed))

        line = json.dumps(completed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
        self._records.append(completed)
        return completed

    def verify(self) -> int:
        """Walks the chain from the first record. Returns the number of
        records verified. Raises LedgerTamperError, carrying the id of the
        first record where the chain no longer reconciles, the instant one
        is found -- it does not keep checking past the first break, because
        everything after an already-broken link is unverifiable by
        definition, not merely also-broken."""
        expected_prev = None
        for i, record in enumerate(self._records):
            record_id = record.get("recordId", "<record at index %d, no recordId>" % i)
            recomputed = content_hash(_hashable(record))
            if record.get(_HASH_FIELD) != recomputed:
                raise LedgerTamperError(
                    record_id,
                    "record %r: stored recordHash does not match its content. "
                    "The record was altered after it was appended." % record_id)
            if record.get(_PREV_FIELD) != expected_prev:
                raise LedgerTamperError(
                    record_id,
                    "record %r: previousRecordHash does not match the preceding record's hash. "
                    "A record was inserted, removed, or reordered." % record_id)
            expected_prev = record[_HASH_FIELD]
        return len(self._records)
