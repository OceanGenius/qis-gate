# Changelog

All notable changes to `qis-gate` are recorded here. Versions follow the
schema version they ship (`qis-gate.__version__` and the governed-quantity
schema's own `version` move together) since the package exists to
implement that schema, not to version independently of it.

## Build 39 — `enforcementStatus`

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
