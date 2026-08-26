"""Natural-language command parsing.

Turns "check these two files for hardcoded secrets" into a structured plan the
existing engine already knows how to execute.
"""

from codesentry.nl.parser import Action, Intent, parse
from codesentry.nl.resolver import resolve_targets

__all__ = ["Action", "Intent", "parse", "resolve_targets"]
