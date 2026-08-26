# qis-gate — QIS Reference Gate (RG-01)

[![license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![test](https://github.com/OceanGenius/qis-gate/actions/workflows/test.yml/badge.svg)](https://github.com/OceanGenius/qis-gate/actions/workflows/test.yml)
[![python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

A governed-quantity schedule — the record an institution files as evidence
of a limit — is executable, not just filed. Given a schedule (conforming to
the published
[governed-quantity schema](https://qisfund.com/api/governed-quantity.schema.json))
and a proposed action, `qis-gate` answers one question — *does this action
respect the limits and enforcement points this schedule declares?* — and
writes down a self-contained, replayable record of how it got there.

Nothing to configure and nothing to point at a file for first:

```
$ pip install git+https://github.com/OceanGenius/qis-gate
$ qis-gate demo
```

reproduces the worked example below directly. `evaluate` is the same
command pointed at your own files:

```
$ qis-gate evaluate --schedule s01b.json --action unenforced_breach.json
========================================================================
DECISION: PERMIT (ADVISORY)
========================================================================

Record    RG-2026-08-26-2fc928cd7af0
Evaluated 2026-08-26T01:52:05Z  (qis-gate 1.0.0)
Action    ACT-2026-08-20-0003  (order.submit)
System    OMS-1
Schedule  S-01-B v1.2 -> QIS-CL-001 v1.0

Findings (1)
------------------------------------------------------------------------
  [PERMIT (ADVISORY)] row S-01-B-009
      observed 1 vs. limit 0 instruments
      enforcement: None. The permitted-instrument set is checked in a nightly reconciliation report; it is not enforced pre-trade.
      set by [Name], Head of Market Risk on 2026-06-24
      Documented limit exceeded (observed 1 > limit 0 instruments). No enforcement point recorded; the gate cannot block this and did not.

------------------------------------------------------------------------
scheduleHash     sha256:40001d4ea661a2ff3d6a2fc48f5f108677fe2c1ef1ff76e5f2113d671787f7b3
recordHash       sha256:cd0e90a39296b781f176da9b45666656ace4c72f1a9bd4a35d0dd068d3a6fe0f
previousRecordHash  (first record in ledger)
========================================================================
```

Real output from this repository's own test fixtures
(`gate/tests/fixtures/`) — `recordId`, `evaluatedAt`, and both hashes will
differ on your own run, since they're computed at evaluation time; the
decision and every finding will not.

That case — a documented limit with no enforcement point, breached — is
the reason this tool exists. See "The centerpiece case" below.

## What this is

- A pure function from (schedule, action) to (decision, findings), driven
  by the eight-row decision table below.
- A CLI (`qis-gate evaluate|verify|explain`) built for a ten-minute
  review: a model-validation reviewer, a compliance analyst, or a CI step
  gets a decision and the specific reason for it, in one command.
- A local, hash-chained record of every evaluation (the *ledger*), so a
  sequence of decisions can be replayed and checked for tampering without
  the systems that produced them.
- Deterministic: the same schedule and action, evaluated at different
  times, produce the same decision and the same findings. Only the
  record's own metadata (its id, its timestamp, its position in a ledger)
  varies between runs — never the decision itself.
- Fails closed: a schedule that does not validate against the published
  schema never reaches the decision logic at all.

## The boundary of what it does

It reads two documents and returns a decision about the one action it was
asked about — nothing wider. It does not place, route, or modify an order,
does not set or adjust a schedule's values, and has no persistent connection
to any order management, position keeping, or market data system. A
`PERMIT` is not legal or regulatory sign-off and a `REJECT` is not a
finding of wrongdoing — each is the schedule's own answer to the question
it was asked, recorded exactly, and no wider claim should be read into
either one. The ledger is a local, hash-chained, append-only file with one
writer — content hashing for tamper evidence, not a distributed system;
see *The ledger* below for exactly what that does and does not provide.

## Install

```
pip install git+https://github.com/OceanGenius/qis-gate
qis-gate --version
```

Or clone and install editable for development:

```
git clone https://github.com/OceanGenius/qis-gate
pip install -e qis-gate/ -r qis-gate/requirements-dev.txt
```

Requires Python 3.10+. The only runtime dependency is `jsonschema`; the
governed-quantity schema itself ships inside the package
(`qis_gate/data/governed-quantity.schema.json`), so `qis-gate evaluate`
makes zero network calls by default. Pass `--live-schema` to validate
against whatever is published at qisfund.com right now instead of the
version this copy of the package shipped with — the only network call
this package ever makes, and only on that explicit request.

## The decision table

Every finding is one row's outcome; the top-level `decision` is the worst
outcome among all of an action's findings (FAIL_CLOSED, if it applies,
always wins — a schedule that fails validation is never partially
evaluated).

| # | Condition | Outcome |
|---|---|---|
| 1 | Proposed value is within the row's limit | `PERMIT` |
| 2 | Value exceeds the limit; the row records an enforcement point | `REJECT` |
| 3 | Value exceeds the limit; the row records no enforcement point | `PERMIT_ADVISORY` |
| 4 | Row's `reviewDate` has passed as of the action's `proposedAt` | `REJECT_STALE` |
| 5 | Action references a quantity the schedule does not govern | `REJECT_UNGOVERNED` |
| 6 | Row is an enumerated set; the proposed value is outside it | `REJECT` |
| 7 | Row is incomplete | `REJECT` |
| 8 | Schedule fails schema validation | `FAIL_CLOSED` |

**A note on row 7.** Against the schema this package validates against
today, every field row 7 checks is already required on a governance row —
which means an incomplete row and a schema-invalid schedule are, in
practice, the same document, and row 7 is not reachable as a distinct case
once row 8 has already run. The check is implemented anyway
(`decision._row_is_complete`), as defense in depth: if the schema's
requirements are ever loosened, this is what stops an incomplete row from
silently becoming evaluable. This is stated here rather than left for a
reader to discover by noticing a code path they can't trigger.

### The centerpiece case

Row 3 is why this tool exists. A schedule is allowed to record a limit
with no enforcement point — the published worked example does exactly
this (`S-01-B-009`, in the MARQUE working paper: a permitted-instrument
count, checked only in a nightly reconciliation report, "recorded rather
than omitted so that the gap is visible on the schedule"). When an action
breaches a limit like that, two wrong answers are available: silently
permit it (the gap disappears), or reject it (the gate blocks something
nothing in the actual system would have blocked, which is not true). This
gate does neither — it returns `PERMIT_ADVISORY`, permitting the action
exactly as the real system would, while the finding says plainly that a
documented limit was exceeded and nothing stopped it.

The convention for "no enforcement point" is a string, not `null` — the
schema requires `enforcementPoint` to be a non-empty string on every
governance row. This package recognizes an absent enforcement point as a
value that starts with the word "None" (`decision._is_enforced`, matched
at a word boundary — a value like "Nonetheless enforced at gate ORG-3"
is *not* treated as absent). This is not a heuristic invented here; it is
the exact convention the published worked example establishes.

## The ledger

`--ledger <path>` appends each evaluation's record to a local, append-only
file — one JSON object per line, oldest first. Every record after the
first includes the previous record's content hash
(`previousRecordHash`); `qis-gate verify --ledger <path>` recomputes every
record's hash from its own content and confirms the chain still
reconciles. Change one byte of any record and every hash computed from it
forward stops matching — `verify` reports the exact record where the
chain first breaks, not merely that something, somewhere, is wrong.

This is content hashing for tamper evidence — SHA-256 over a canonical
JSON encoding — and nothing more elaborate than that. Every record also
carries an `anchor` field, deliberately left `null` in this version: a
place reserved for a future external timestamp, not implemented here.

## CLI reference

```
qis-gate demo [--format text|json]

qis-gate evaluate --schedule <path|url> --action <path> [--ledger <path>]
                   [--live-schema] [--format text|json]

qis-gate verify --ledger <path>

qis-gate explain --record <id> --ledger <path> [--format text|json]

qis-gate inspect --record <id> --ledger <path>
```

`inspect` answers what `explain` deliberately doesn't: not what the gate
decided, but which MARQUE question and KYA evidence dimension that
decision actually implicates, resolved from the schedule's own
`attachesTo.instrumentId` against the bundled instrument index (also
published at
[`qisfund.com/api/instrument-index.json`](https://qisfund.com/api/instrument-index.json)).
A decision is only evidence *of* something if it's legible against the
framework it came from.

**Exit codes** are consistent across all five subcommands:

| Code | Meaning |
|---|---|
| `0` | A decision was reached and it was permissive (`PERMIT` / `PERMIT_ADVISORY`); or, for `verify`, the ledger's chain is intact. |
| `1` | A decision was reached and it was negative (`REJECT`, `REJECT_STALE`, `REJECT_UNGOVERNED`, `FAIL_CLOSED`) — the gate doing its job, not a malfunction. |
| `2` | No decision could be reached: a malformed action file, an unreadable ledger, an unknown record id, or a broken ledger chain. The tool telling its caller something is wrong with the invocation or the data, not a policy outcome. |

## The test corpus

`tests/fixtures/` holds one schedule per decision-table scenario and one
action per outcome, built primarily around the real worked example
(`S-01-B`) from the MARQUE working paper rather than synthetic data. Run
it with:

```
pip install -e . -r requirements-dev.txt
pytest tests/
```

Every mechanism this package makes a durable claim about — the decision
table's eight outcomes, the "None" enforcement-point convention, the
ledger's tamper detection, and determinism across repeated evaluations —
has a fault-injection or boundary test in this corpus, not only a
happy-path one. `tests/test_ledger.py` and `tests/test_cli.py`
deliberately corrupt a persisted ledger and assert `verify` names the
exact broken record.

This same corpus is also published, computed and not hand-typed, at
[`qisfund.com/api/reference-gate-corpus.json`](https://qisfund.com/api/reference-gate-corpus.json)
— one case per decision-table row with the actual (schedule, action,
decision, findings) this build's own code produces for it, so a
third-party implementation in another language can be validated against
it directly.

## Context

qis-gate is the reference implementation for the governed-quantity record
defined by the [Schedule Set](https://qistrust.com/clause-library/schedule-set),
instrument five of the QIS clause library, itself grounded in
*[Governing Delegated Authority in Autonomous Finance: The MARQUE Framework
for Institutional Accountability Beyond Model
Risk](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7285180)*. Page
with the worked example and its relationship to MARQUE/KYA:
[qistrust.com/reference-gate](https://qistrust.com/reference-gate/).
