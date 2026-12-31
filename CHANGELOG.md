# Changelog

All notable changes to `qis-gate` are recorded here.

The package and the governed-quantity schema version separately, as of
Build 40. They moved together until then, on the reasoning that the package
exists to implement the schema and should not version independently of it —
which held for as long as every change to the package *was* a change to the
record format. The MCP interface is the case that broke it: a new way to
call the gate, over a new transport, against a record format that did not
move. Pinning the package to the schema would have told everyone who
installed it that nothing had changed; moving the schema instead would have
told every conforming implementation to re-check a format that had not
changed. Each record still stamps the `gateVersion` that produced it, and
`verify.py` checks the package version agrees across `pyproject.toml`,
`__init__.py` and `CITATION.cff`.

## 1.3.0 — license change

The package moves from the MIT License to the QIS Ecosystem Dual License v1.1 (https://qistrust.com/legal).
Educational and attributed reference use is free with credit. Any commercial use requires QIS's express prior signed
written consent.

Versions 1.0.0 to 1.2.0 were published under the MIT License. Copies received under it keep those terms.

No decision rule, schema or interface changes. Each record stamps the version that made it, so records made by 1.3.0
carry `gateVersion` 1.3.0, and their record hashes differ from 1.2.0's for the same inputs.

## 1.2.0 — Build 40 — MCP: the gate answers the agent

`qis-gate mcp` serves the gate over the Model Context Protocol on stdin and
stdout. An agent calls `evaluate_action` before it acts, with the action
inline, and gets back the same sealed record the command line produces.
`verify_ledger` and `explain_decision` are there too.

Three decisions worth stating, because each was a fork.

**Local stdio, not a hosted endpoint.** A schedule is an institution's record
of what authority it granted and to whom; a ledger is its evidence. A hosted
evaluator would mean a firm posting its own authority limits to someone
else's server to find out whether its own agent may act. This runs as a
subprocess on the caller's machine and makes no network calls.

**No new dependencies.** MCP is JSON-RPC 2.0 over two pipes, implemented
here directly. The package keeps its single runtime dependency, which is
what lets it sit in a pre-commit hook or an air-gapped build without
argument.

**A REJECT is not a tool error.** `isError` is true only when no decision
could be reached. Every reached decision — REJECT, REJECT_STALE,
REJECT_UNGOVERNED, FAIL_CLOSED included — returns `isError: false` with the
record. An agent framework that retries or escalates on tool errors would
otherwise read "you are not authorised to do this" as a transient fault and
try again, turning a governance control into a retry loop.

The evaluation flow moved to `evaluate.py` and both the command line and the
MCP server now call it. They previously would have been two implementations
of "load, decide, build a record, seal it", and the claim that a ledger
replays to the same hashes rests on there being exactly one.

The package goes to **1.2.0**; the schema stays at **1.1.0**. This is the
release that separated them, for the reason given at the top of this file:
the gate gained an interface, not a record format. Test corpus 75 → 95.

## 1.1.0 — Build 39 — `enforcementStatus`

Enforceability is now a declared field rather than something the
evaluator infers from prose. A governance row states `enforced`,
`unenforced`, or `partial`; the free-text `enforcementPoint` continues
to name the point or explain its absence.

Three states rather than two. `partial` covers detection without
prevention — a limit checked in overnight reconciliation but not
blocked pre-trade — which is the most common condition in practice and
the one a binary cannot express.

Schema to 1.1.0; 1.0.0 remains resolvable. Conformance corpus and
fixtures updated. Regression coverage across ten phrasings confirms the
decision no longer depends on the wording of the description.

## 1.0.0 — Initial release

QIS Reference Gate (RG-01): evaluates a proposed action against a
governed-quantity schedule and writes a self-contained, replayable,
tamper-evident evidence record of the decision. Reference implementation
for the governed-quantity schema, [Schedule Set](https://qistrust.com/clause-library/schedule-set)
Part One.
