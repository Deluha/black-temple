"""The finding type and the registry of finding kinds with their severity."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

ERROR = "error"
"""The files alone prove that something is broken."""
NOTE = "note"
"""Something is odd, but may be intended."""

DEAD_LINK = "dead-link"
DEAD_ANCHOR = "dead-anchor"
MISSING_HOOK = "missing-hook"
UNMATCHED_NAME = "unmatched-name"
UNKNOWN_COMMAND = "unknown-command"
UNROUTED_FILE = "unrouted-file"
REPEATED_RULE = "repeated-rule"
NOT_LOADED = "not-loaded"

KINDS: Mapping[str, str] = MappingProxyType(
    {
        DEAD_LINK: ERROR,
        DEAD_ANCHOR: ERROR,
        MISSING_HOOK: ERROR,
        UNMATCHED_NAME: NOTE,
        UNKNOWN_COMMAND: NOTE,
        UNROUTED_FILE: NOTE,
        REPEATED_RULE: NOTE,
        NOT_LOADED: NOTE,
    }
)
"""Every kind of finding with its severity, in the order a report lists them."""

_MAX_NAME = 100


@dataclass(frozen=True)
class Finding:
    """One thing to act on, or to look at, in a setup."""

    kind: str
    """What is wrong, for example ``dead-link``."""

    severity: str
    """``error`` when the files alone prove it, ``note`` when it may be intended."""

    path: str
    """The file it is in, relative to the root, with forward slashes."""

    line: int
    """The line it is on, counted from 1."""

    message: str
    """What is wrong and what to do about it, in one line."""


def finding(kind: str, path: str, line: int, message: str) -> Finding:
    """Return a finding with the severity of its kind."""
    return Finding(kind, KINDS[kind], path, line, message)


def shorten(name: str) -> str:
    """Return a name taken from the setup, cut to a length that keeps a message readable."""
    return name if len(name) <= _MAX_NAME else f"{name[: _MAX_NAME - 1]}…"
