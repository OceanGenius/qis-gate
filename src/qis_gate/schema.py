"""Loading and validating a governed-quantity schedule.

Zero network calls by default: the published JSON Schema ships inside this
package (``data/governed-quantity.schema.json``) rather than being fetched
on every run, which is what makes ``qis-gate evaluate`` usable as a
pre-commit or CI step with no external dependency to flake on. That bundled
copy is not a second, hand-maintained source of truth -- ``build.py``
writes it from the exact same call that produces
``api/governed-quantity.schema.json``, so the two cannot drift apart
without the site's own build failing first. See build.py's own comment at
the write site.

Fetching the live schema instead is available (``--live-schema``) for a
caller who specifically wants to validate against whatever is published
right now rather than the version this package shipped with -- the one
network call the build spec's scope section allows.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

import jsonschema

from qis_gate.errors import ScheduleInvalidError
from qis_gate.models import Schedule

_BUNDLED_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "data", "governed-quantity.schema.json")
LIVE_SCHEMA_URL = "https://qisfund.com/api/governed-quantity.schema.json"


def load_bundled_schema() -> dict[str, Any]:
    with open(_BUNDLED_SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def fetch_live_schema(timeout: float = 10.0) -> dict[str, Any]:
    """The one network call this package ever makes, and only when a
    caller explicitly asks for it with --live-schema."""
    with urllib.request.urlopen(LIVE_SCHEMA_URL, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _read_document(path_or_url: str) -> dict[str, Any]:
    if path_or_url.startswith(("http://", "https://")):
        with urllib.request.urlopen(path_or_url, timeout=10.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    with open(path_or_url, encoding="utf-8") as f:
        return json.load(f)


def validate_schedule(document: Any, *, schema_doc: dict[str, Any] | None = None,
                      source: str = "<document>") -> Schedule:
    """Validates an already-parsed schedule against the governed-quantity
    schema (the bundled copy unless ``schema_doc`` is given).

    Split out of ``load_schedule`` so that a caller holding a schedule in
    memory validates through exactly the same code as a caller holding a
    path. The MCP server is that caller. Two validation paths would be two
    answers to "is this schedule conformant", which is the one question this
    package exists to answer the same way every time.
    """
    schema_doc = schema_doc if schema_doc is not None else load_bundled_schema()
    validator_cls = jsonschema.validators.validator_for(schema_doc)
    validator = validator_cls(schema_doc)
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
    if errors:
        messages = ["%s: %s" % ("/".join(str(p) for p in e.absolute_path) or "<root>", e.message)
                    for e in errors]
        raise ScheduleInvalidError(
            "schedule %r fails schema validation (%d error(s))" % (source, len(errors)),
            validation_errors=messages,
            document=document,
        )
    return Schedule(document=document)


def load_schedule(path_or_url: str, *, schema_doc: dict[str, Any] | None = None) -> Schedule:
    """Reads a schedule from a local path or a URL and validates it against
    the governed-quantity schema (the bundled copy unless ``schema_doc`` is
    given). Raises ScheduleInvalidError on any validation failure -- this is
    the function that makes FAIL_CLOSED possible: a schedule that doesn't
    reach ``decision.decide()`` at all is a schedule that can't be
    partially, accidentally evaluated.
    """
    try:
        document = _read_document(path_or_url)
    except json.JSONDecodeError as exc:
        # Unparseable, not merely non-conformant -- still a schedule the
        # gate cannot trust, so it is still a FAIL_CLOSED trigger rather
        # than a bare crash. A missing file (OSError) is left to propagate:
        # that is a usage error (a wrong path), not a question about the
        # schedule's validity.
        raise ScheduleInvalidError("schedule %r is not valid JSON: %s" % (path_or_url, exc)) from None
    return validate_schedule(document, schema_doc=schema_doc, source=path_or_url)


def load_action(path: str) -> dict[str, Any]:
    """The action object has no published schema of its own (build-spec
    §3.1 gives its minimum shape, not a formal one) -- structural checks on
    it live in decision.py, which is where the specific fields it needs are
    actually used, rather than here against a schema that doesn't exist."""
    return _read_document(path)
