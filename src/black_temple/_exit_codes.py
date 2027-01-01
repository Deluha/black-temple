"""The exit-code table, shared by every command."""

import enum


class ExitCode(enum.IntEnum):
    """What a command's exit code means.

    When two apply, ``ERROR`` wins, then ``FINDINGS``, then ``BUDGET``.
    """

    NOTHING = 0
    """Nothing to act on."""

    FINDINGS = 1
    """There is something to act on."""

    ERROR = 2
    """A usage, file or internal error, an unexpected crash included."""

    BUDGET = 3
    """The budget ran out before a decision, or too few trials of a rehearsal counted to decide."""
