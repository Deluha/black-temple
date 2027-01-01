"""The operator contract: what a mutation changes, and the guard that it changes nothing else.

An operator is a pure function of the text of one file and a target in it: the same input gives the
same output, byte for byte. The text has a newline at each line break and no byte order mark, as
:func:`~black_temple._setup.discovery.read_text` gives it, and so has the result; whoever writes it
restores the line breaks of the file.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._setup.markdown import Tag, imports, link_definitions, tags
from black_temple._setup.rules import outline, split

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterable, Iterator, Sequence

    from black_temple._setup.rules import Placed, Section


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

    rule_by_rule: str = ""
    """The operator that tries each rule of a target alone, empty when a target is one rule."""


def each_rule(path: str, text: str) -> list[Target]:
    """Return every rule of a file as a target of its own."""
    return [Target(path, rule.line, rule.heading, (rule.id,)) for rule in split(path, text)]


def find_rule(sections: Sequence[Section], target: Target) -> Placed | None:
    """Return the rule that is the whole target, None when there is none."""
    return next((p for s in sections for p in s.rules if (p.rule.id,) == target.rules), None)


def staying(text: str, lines: range) -> list[int] | None:
    """Return which of these lines stay where they are when an operator takes the others out.

    That is a tag whose partner is not among them, because without it the rules between the two
    would be in another context, which their layout does not show; and a link reference definition,
    which other rules may use. None when such a tag shares its line with something that has to go.
    """
    opened: defaultdict[str, list[Tag]] = defaultdict(list)
    unpaired: list[Tag] = []
    torn: set[int] = set()  # the lines of tags whose partner goes from another line
    for tag in tags(text):
        if tag.line not in lines:
            continue
        if not tag.is_closing:
            opened[tag.name].append(tag)
        elif not opened[tag.name]:
            unpaired.append(tag)
        elif (partner := opened[tag.name].pop()).line != tag.line:
            torn |= {partner.line, tag.line}
    unpaired += [tag for left in opened.values() for tag in left]
    if any(not tag.is_alone or tag.line in torn for tag in unpaired):
        return None
    definitions = {line for line in link_definitions(text) if line in lines}
    return sorted(definitions | {tag.line for tag in unpaired})


def layout(
    text: str,
    sections: Sequence[Section],
    *,
    gone: Container[int] = (),
    stay: Container[int] = (),
) -> Layout:
    """Return the layout of a text with these sections.

    The sections, rules and imports that start on a line in ``gone`` are left out, but for an import
    on a line in ``stay``.
    """
    return Layout(
        [
            (section.heading, [p.rule.text for p in section.rules if p.rule.line not in gone])
            for section in sections
            if section.first not in gone
        ],
        [target for line, target in imports(text) if line not in gone or line in stay],
    )


def without_lines(text: str, gone: range, stay: Iterable[int]) -> Iterator[str]:
    """Yield the text without these lines, but for those that stay, then with a blank line there.

    The blank line is for neighbours that only these lines kept apart; what stays may need one on
    either side.
    """
    lines = text.split("\n")
    above, below = lines[: gone.start - 1], lines[gone.stop - 1 :]
    kept = [lines[number - 1] for number in stay]
    yield "\n".join([*above, *kept, *below])
    yield "\n".join([*above, "", *kept, *below])
    if kept:
        yield "\n".join([*above, "", *kept, "", *below])


def first_sound(path: str, candidates: Iterable[str], expected: Layout) -> str | None:
    """Return the first candidate that, read again, has the expected layout.

    Every operator returns its text through this guard, because a line can change what the lines
    around it mean. Equal texts in an equal order also mean equal identifiers, but for the number of
    a repeated rule.
    """
    return next((c for c in candidates if layout(c, outline(path, c)) == expected), None)
