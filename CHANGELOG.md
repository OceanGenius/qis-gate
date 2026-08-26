# Changelog

All notable changes to `qis-gate` are recorded here. Versions follow the
schema version they ship (`qis-gate.__version__` and the governed-quantity
schema's own `version` move together) since the package exists to
implement that schema, not to version independently of it.

## 1.1.0 — 2026-08-26

### Fixed

**Enforcement status was inferred from free text; it is now a required,
declared field.** Schema 1.0.0 (shipped in Build 35) determined whether a
schedule row's limit was enforceable by pattern-matching the free-text
`enforcementPoint` field against the word "None"
(`decision._is_enforced()`, `^\s*none\b`, case-insensitive). That check
was correct only for the exact phrasing used in the one published
worked example. Any other real drafting phrasing for an unenforced
limit — `N/A`, `Not enforced pre-trade`, `TBD — pre-trade enforcement
scheduled Q4`, `Nightly reconciliation report only`, or a blank
string — was silently read as *enforced*, producing `REJECT` on a
breach instead of `PERMIT_ADVISORY`: the gate would have blocked an
action nothing in the real system would have blocked.

The fix adds `enforcementStatus` (`enforced` | `unenforced` | `partial`)
as a schema-required field on every governance row. `enforcementPoint`
is unchanged and still required — it names the control, or explains its
absence — but no longer drives the decision. `decision.py` no longer
contains any comparison against `enforcementPoint`'s text; the string
match was deleted outright, not kept as a fallback for schedules that
omit the new field, so a schedule missing `enforcementStatus` fails
schema validation and never reaches decision logic (`FAIL_CLOSED`).

`partial` is new, not a renaming of `unenforced`: it is the state a
two-value field could not express — a control exists that *detects* a
breach (reconciliation, alerting, after-the-fact review) but does not
*prevent* it, as distinct from no control at all. The published
worked example, schedule `S-01-B` row `S-01-B-009`, is reclassified
from the binary's inferred "unenforced" to the accurate `partial`: its
own `enforcementPoint` text says the permitted-instrument set is
checked in a nightly reconciliation report but is not enforced
pre-trade — detection without prevention. The decision this row
produces is unchanged (`PERMIT_ADVISORY`); the finding text is now more
precise about why.

This defect was surfaced by a third party's technical review of the
codebase ahead of proposing the governed-quantity schema as a
compliance target for a product under development.

### Compatibility

- Schema `$id` now serves 1.1.0. **Version 1.0.0 remains resolvable** at
  its own version-pinned URL,
  [`governed-quantity.schema.v1.0.0.json`](https://qisfund.com/api/governed-quantity.schema.v1.0.0.json),
  frozen as of this release — a citation made against 1.0.0 continues to
  resolve.
- This is a breaking schema change for new validation: a schedule
  written for 1.0.0 that omits `enforcementStatus` will fail validation
  against 1.1.0 and must be updated to declare it.
- Ledger records are unaffected. A ledger containing records written by
  `qis-gate` 1.0.0 alongside records written by 1.1.0 still verifies —
  `Ledger.verify()` checks content hashes, not `gateVersion`.

## 1.0.0 — Initial release

QIS Reference Gate (RG-01): evaluates a proposed action against a
governed-quantity schedule and writes a self-contained, replayable,
tamper-evident evidence record of the decision. Reference implementation
for the governed-quantity schema, [Schedule Set](https://qistrust.com/clause-library/schedule-set)
Part One.
