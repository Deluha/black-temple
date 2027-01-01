"""The finding type and the registry of finding kinds with their severity."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from black_temple._redact import Secrets
from black_temple._text import count, printable

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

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

NO_ERRORS = "Nothing to act on."
"""What to say of a setup without an error."""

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
    """The file it is in, relative to the root, with forward slashes. It is data, so a character
    that cannot be printed stays as it is."""

    line: int
    """The line it is on, counted from 1."""

    message: str
    """What is wrong and what to do about it, in one line; what cannot be printed is escaped."""


def finding(kind: str, path: str, line: int, message: str) -> Finding:
    """Return a finding with the severity of its kind."""
    return Finding(kind, KINDS[kind], path, line, printable(message))


def shorten(name: str, most: int = _MAX_NAME) -> str:
    """Return a name taken from the setup, cut to a length that keeps a message readable."""
    return name if len(name) <= most else f"{name[: most - 1]}…"


def tally(files: int, rules: int, severities: Sequence[str]) -> str:
    """Return how large a setup is, and how many findings of each severity it has."""
    errors, notes = (count(severities.count(each), each) for each in (ERROR, NOTE))
    return f"{count(files, 'file')}, {count(rules, 'rule')}: {errors}, {notes}."


def shown(name: str) -> str:
    """Return a name taken from the setup as a message shows it: without secrets, and shortened."""
    return shorten(Secrets().hide(name))  # hidden first: a secret that was cut is not recognised
