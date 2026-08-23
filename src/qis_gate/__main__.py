"""Enables ``python -m qis_gate`` as an equivalent of the ``qis-gate``
console script, for a caller who has the package importable but hasn't (or
can't) install the entry point -- a sandboxed CI step, for instance."""

import sys

from qis_gate.cli import main

if __name__ == "__main__":
    sys.exit(main())
