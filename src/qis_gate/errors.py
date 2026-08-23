"""Exception hierarchy for the reference gate.

Every error a caller can hit is one of these, deliberately -- a bare
``Exception``/``KeyError`` escaping to a CLI user is a defect in this
package, not an acceptable failure mode for a tool a model-validation team
is evaluating in ten minutes. Each carries enough structure that ``cli.py``
never has to guess what went wrong.
"""


class GateError(Exception):
    """Base for every error this package raises on purpose."""


class ScheduleInvalidError(GateError):
    """The schedule does not conform to the published governed-quantity
    schema. This is always the trigger for a FAIL_CLOSED decision -- never
    caught and reinterpreted as anything softer than that.

    ``document`` carries the raw, invalid document (when one was parsed at
    all) so the caller can still write a FAIL_CLOSED evidence record that
    names what schedule was rejected, rather than losing that context the
    moment validation fails."""

    def __init__(self, message, validation_errors=None, document=None):
        super().__init__(message)
        self.validation_errors = validation_errors or []
        self.document = document


class ActionInvalidError(GateError):
    """The proposed-action document itself is malformed -- not a schedule
    question, a shape question. Distinct from an ungoverned quantity: an
    ungoverned quantity is a well-formed action asserting something the
    schedule doesn't cover (a REJECT_UNGOVERNED finding, not this)."""


class LedgerError(GateError):
    """Base for ledger read/write/verification failures."""


class LedgerTamperError(LedgerError):
    """`verify` found a broken hash chain. Carries the id of the first
    record where the chain no longer reconciles, because "the ledger is
    broken" is not an actionable finding and "record RG-2026-08-20-000042
    is broken" is."""

    def __init__(self, record_id, message):
        super().__init__(message)
        self.record_id = record_id
