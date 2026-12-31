"""The operator contract: what a mutation changes, and the guard that it changes nothing else.

An operator is a pure function of the text of one file and a target in it: the same input gives the
same output, byte for byte. The text has a newline at each line break and no byte order mark, as
:func:`~black_temple._setup.discovery.read_text` gives it, and so has the result; whoever writes it
restores the line breaks of the file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._setup.markdown import imports
from black_temple._setup.rules import outline

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from black_temple._setup.rules import Section


@dataclass(frozen=True)
class Layout:
    """What a file tells the agent, in line order: an operator states it for its result."""

    sections: list[tuple[str, list[str]]]
    """The heading of each section with the texts of its rules."""

    imports: list[str]
    """The target of each import; one that stands alone is in no rule."""


@dataclass(frozen=True)
class Target:
    """What one mutation changes: one or more rules of one file."""

    path: str
    """The file, as in :class:`~black_temple._setup.rules.Rule`."""

    line: int
    """The line it starts on, counted from 1."""

    heading: str
    """The heading of its section, empty when there is none."""

    rules: tuple[str, ...]
    """The identifiers of its rules, in line order."""


@dataclass(frozen=True)
class Operator:
    """One way to change a guidance file."""

    name: str
    """What the experiment file, the records and the reports call it."""

    summary: str
    """What it does, in a few words."""

    targets: Callable[[str, str], list[Target]]
    """Return what it can be tried on, given the path and the text of a file."""

    apply: Callable[[str, Target], str | None]
    """Return the changed text of the target's file.

    None when it does not apply: the target is not in the text or is of another operator's kind, or
    no change leaves the other rules and imports alone. It never raises for a target.
    """


def layout(text: str, sections: Sequence[Section], *, without: Sequence[str] = ()) -> Layout:
    """Return the layout of a text with these sections.

    The rules whose identifiers are in ``without`` are left out, and so are the imports on their
    lines.
    """
    gone = {
        line
        for section in sections
        for placed in section.rules
        if placed.rule.id in without
        for line in range(placed.rule.line, placed.last + 1)
    }
    return Layout(
        [
            (section.heading, [p.rule.text for p in section.rules if p.rule.id not in without])
            for section in sections
        ],
        [target for line, target in imports(text) if line not in gone],
    )


def first_sound(path: str, candidates: Iterable[str], expected: Layout) -> str | None:
    """Return the first candidate that, read again, has the expected layout.

    Every operator returns its text through this guard, because a line can change what the lines
    around it mean. Equal texts in an equal order also mean equal identifiers, but for the number of
    a repeated rule.
    """
    return next((c for c in candidates if layout(c, outline(path, c)) == expected), None)
