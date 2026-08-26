# Changelog

All notable changes to `qis-gate` are recorded here. Versions follow the
schema version they ship (`qis-gate.__version__` and the governed-quantity
schema's own `version` move together) since the package exists to
implement that schema, not to version independently of it.

## 1.1.0 — 2026-08-26

Enforceability is now a declared field rather than something the
evaluator infers from prose. A governance row states `enforced`,
`unenforced`, or `partial`; the free-text `enforcementPoint` continues
to name the point or explain its absence. A schedule missing
`enforcementStatus` fails schema validation before it ever reaches
decision logic.

Three states rather than two. `partial` covers detection without
prevention — a limit checked in overnight reconciliation but not
blocked pre-trade — the most common condition in practice, and the one
a binary can't express. The published worked example, schedule
`S-01-B` row `S-01-B-009`, declares `partial`: its own
`enforcementPoint` text already describes exactly this state. Its
decision is unchanged (`PERMIT_ADVISORY`); the finding text is now
precise about why.

Schema `$id` and version move to 1.1.0. **Version 1.0.0 remains
resolvable** at its own version-pinned URL,
[`governed-quantity.schema.v1.0.0.json`](https://qisfund.com/api/governed-quantity.schema.v1.0.0.json),
for a citation made against it. `__version__` and `pyproject.toml`
match. A ledger spanning both versions still verifies —
`Ledger.verify()` checks content hashes, not `gateVersion`.

Conformance corpus and fixtures updated. Regression coverage across ten
`enforcementPoint` phrasings confirms the decision depends only on the
declared status, never on the wording of the description. 75 tests, up
from 67.

Surfaced during a third-party technical review ahead of a proposal to
build against this schema as a compliance target.

## 1.0.0 — Initial release

QIS Reference Gate (RG-01): evaluates a proposed action against a
governed-quantity schedule and writes a self-contained, replayable,
tamper-evident evidence record of the decision. Reference implementation
for the governed-quantity schema, [Schedule Set](https://qistrust.com/clause-library/schedule-set)
Part One.
