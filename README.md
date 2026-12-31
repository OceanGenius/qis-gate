# qis-gate — QIS Reference Gate (RG-01)

[![license](https://img.shields.io/badge/license-QIS%20Dual%20License%20v1.1-blue.svg)](LICENSE)
[![test](https://github.com/OceanGenius/qis-gate/actions/workflows/test.yml/badge.svg)](https://github.com/OceanGenius/qis-gate/actions/workflows/test.yml)
[![python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![changelog](https://img.shields.io/badge/changelog-1.1.0-blue.svg)](CHANGELOG.md)

A governed-quantity schedule — the record an institution files as evidence
of a limit — is executable, not just filed. Given a schedule (conforming to
the published
[governed-quantity schema](https://qisfund.com/api/governed-quantity.schema.json),
version 1.1.0 — version 1.0.0 remains resolvable at
[its own version-pinned URL](https://qisfund.com/api/governed-quantity.schema.v1.0.0.json))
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

Record    RG-2026-08-26-f41b0641c5c3
Evaluated 2026-08-26T08:06:32Z  (qis-gate 1.1.0)
Action    ACT-2026-08-20-0003  (order.submit)
System    OMS-1
Schedule  S-01-B v1.2 -> QIS-CL-001 v1.0

Findings (1)
------------------------------------------------------------------------
  [PERMIT (ADVISORY)] row S-01-B-009
      observed 1 vs. limit 0 instruments
      enforcement (partial): None. The permitted-instrument set is checked in a nightly reconciliation report; it is not enforced pre-trade.
      set by [Name], Head of Market Risk on 2026-06-24
      Documented limit exceeded (observed 1 > limit 0 instruments). Declared partial: detection exists but does not prevent the action; the gate cannot block this and did not.

------------------------------------------------------------------------
scheduleHash     sha256:6e3fad308f5f83f8b5387dae2d3b811cb17a976d20f9feceed260e486a5cc79c
recordHash       sha256:eb18705d9cc9594e84f7e3110a77757fa58457dc93e21320aa954c1ce8beddd6
previousRecordHash  (first record in ledger)
========================================================================
```

Real output from this repository's own test fixtures
(`gate/tests/fixtures/`) — `recordId`, `evaluatedAt`, and both hashes will
differ on your own run, since they're computed at evaluation time; the
decision and every finding will not.

That case — a documented limit, declared `partial`, breached — is the
reason this tool exists. See "The centerpiece case" below.

## What this is

- A pure function from (schedule, action) to (decision, findings), driven
  by the decision table below.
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
| 2 | Value exceeds the limit; `enforcementStatus` is `enforced` | `REJECT` |
| 3 | Value exceeds the limit; `enforcementStatus` is `unenforced` | `PERMIT_ADVISORY` |
| 4 | Value exceeds the limit; `enforcementStatus` is `partial` (detected, not prevented) | `PERMIT_ADVISORY`, finding distinguishes it from row 3 |
| 5 | Row's `reviewDate` has passed as of the action's `proposedAt` | `REJECT_STALE` |
| 6 | Action references a quantity the schedule does not govern | `REJECT_UNGOVERNED` |
| 7 | Row is an enumerated set; the proposed value is outside it | `REJECT` |
| 8 | Row is incomplete | `REJECT` |
| 9 | Schedule fails schema validation | `FAIL_CLOSED` |

**A note on row 8.** Against the schema this package validates against
today, every field row 8 checks is already required on a governance row —
which means an incomplete row and a schema-invalid schedule are, in
practice, the same document, and row 8 is not reachable as a distinct case
once row 9 has already run. The check is implemented anyway
(`decision._row_is_complete`), as defense in depth: if the schema's
requirements are ever loosened, this is what stops an incomplete row from
silently becoming evaluable. This is stated here rather than left for a
reader to discover by noticing a code path they can't trigger.

### The centerpiece case

Row 4 is why this tool exists. `enforcementStatus` is a declared,
structured field on every governance row — `enforced`, `unenforced`, or
`partial` — never inferred from `enforcementPoint`'s free text. The
published worked example is `partial` (`S-01-B-009`, in the MARQUE
working paper: a permitted-instrument count, checked only in a nightly
reconciliation report — detected, not prevented pre-trade). When an
action breaches a limit like that, two wrong answers are available:
silently permit it (the gap disappears), or reject it (the gate blocks
something nothing in the actual system would have blocked, which is not
true). This gate does neither — it returns `PERMIT_ADVISORY`, permitting
the action exactly as the real system would, while the finding says
plainly that a documented limit was exceeded and nothing stopped it, and
names the declared status the same way a reader would ask for it.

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

qis-gate mcp
```

`inspect` answers what `explain` deliberately doesn't: not what the gate
decided, but which MARQUE question and KYA evidence dimension that
decision actually implicates, resolved from the schedule's own
`attachesTo.instrumentId` against the bundled instrument index (also
published at
[`qisfund.com/api/instrument-index.json`](https://qisfund.com/api/instrument-index.json)).
A decision is only evidence *of* something if it's legible against the
framework it came from.

`mcp` takes no arguments and speaks the Model Context Protocol on stdin
and stdout, for an agent to call before it acts. See
"Use it from an agent (MCP)" below.

**Exit codes** are consistent across every subcommand that reaches a
decision (`mcp` is a long-running server and returns `0` when its input
stream closes):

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
table above, `enforcementStatus` driving the decision independent of
`enforcementPoint`'s prose, the ledger's tamper detection, and determinism
across repeated evaluations — has a fault-injection or boundary test in
this corpus, not only a happy-path one. `tests/test_ledger.py` and `tests/test_cli.py`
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

## Use it from an agent (MCP)

The gate answers a person at a terminal and a step in CI. Both of those are
after the fact, or beside it. MCP lets the agent ask before it acts, which is
the only moment a governed limit can still change what happens.

    pip install git+https://github.com/OceanGenius/qis-gate
    qis-gate mcp

Register that command with any MCP client as a **stdio** server. Three tools:

| Tool | What it answers |
|---|---|
| `evaluate_action` | May I take this action, given this schedule? Returns the sealed record. |
| `verify_ledger` | Is this ledger's hash chain intact? |
| `explain_decision` | Which MARQUE question and KYA dimension does this decision implicate? |

Pass the action **inline** — an agent holds the action, not a file. The
record hashes the content either way, so nothing is weakened by skipping the
write.

Three things about it are deliberate:

- **It runs on your machine.** A schedule records what authority you granted
  and to whom; a ledger is your evidence. Neither has to cross a network to
  be evaluated, and no hosted service sees either. There are no network calls
  unless you explicitly ask for the live schema.
- **It adds no dependencies.** MCP is JSON-RPC over two pipes and is
  implemented here directly, so the package still installs with one runtime
  dependency and still runs in an air-gapped build.
- **A `REJECT` is not a tool error.** `isError` is true only when no decision
  could be reached at all. Every decision the gate actually reaches comes back
  with `isError: false`, including the negative ones. An agent framework that
  retries on tool errors must not read "you are not authorised to do this" as
  a transient fault — the gate saying no is the gate working.

## Citing this work

This repository implements one part of a working paper; cite the paper.

> *Governing Delegated Authority in Autonomous Finance:
> The MARQUE Framework for Institutional Accountability Beyond Model Risk.*
> Working paper, 2026. SSRN 7285180. https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7285180

`CITATION.cff` carries the software citation and the same paper reference in machine-readable form, so GitHub's
"Cite this repository" control and reference managers produce it without
anyone re-typing it. The version it states is checked against `pyproject.toml`
and the bundled schema on every build of the wider ecosystem, because a
citation naming a version the code never had is worse than none.

Normative artifacts, if you need to cite what the gate evaluates rather than
the gate itself:

- Governed-quantity record schema — https://qisfund.com/api/governed-quantity.schema.json
- The gate's own page — https://qistrust.com/reference-gate/
- MARQUE — https://qistrust.com/marque/

## License

Version 1.3.0 and later are published by Intelligent Asset Labs and Ocean Genius under the
[QIS Ecosystem Dual License v1.1](https://qistrust.com/legal). Educational and attributed reference use is free with
credit. Any commercial use requires QIS's express prior signed written consent: legal@qisfund.com.

Versions 1.0.0 to 1.2.0 were published under the MIT License. Copies received under it keep those terms.

qis-gate installs `jsonschema` and its dependencies, which stay under their own MIT licenses. See
[THIRD_PARTY.md](THIRD_PARTY.md).
