"""qis_gate -- the QIS Reference Gate (RG-01).

A reference implementation demonstrating that a QIS governed-quantity
record (the schema Instrument 05, the Schedule Set, defines) is executable:
the same artifact an institution files as evidence of a limit can also be
the thing that evaluates a proposed action against it.

This package is not a trading system, not a certification, and not a
compliance determination. See README.md for what it is and is not, stated
once, in one place, rather than repeated in every module's docstring.
"""

__version__ = "1.2.0"

from qis_gate.decision import decide
from qis_gate.ledger import Ledger
from qis_gate.models import Action, EvaluationRecord, Finding, Schedule

__all__ = ["decide", "Ledger", "Action", "EvaluationRecord", "Finding", "Schedule", "__version__"]
