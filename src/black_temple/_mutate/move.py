"""The operator that changes only the place of a rule."""

from __future__ import annotations

from typing import TYPE_CHECKING

from black_temple._mutate.contract import (
    Operator,
    Target,
    each_rule,
    find_rule,
    first_sound,
    layout,
    staying,
    without_lines,
)
from black_temple._setup.markdown import imports
from black_temple._setup.rules import outline

if TYPE_CHECKING:
    from collections.abc import Sequence

    from black_temple._setup.rules import Placed


def _not_last(path: str, text: str) -> list[Target]:
    targets = each_rule(path, text)
    # With a heading below it even the last rule can move.
    return targets[:-1] if outline(path, text)[-1].rules else targets


def _move_rule(text: str, target: Target) -> str | None:
    sections = outline(target.path, text)
    placed = find_rule(sections, target)
    # At the end a row would be a paragraph, which its text only shows when it has outer pipes.
    if placed is None or placed.is_row or placed in sections[-1].rules[-1:]:
        return None
    stay = staying(text, placed.lines)
    if stay is None:
        return None
    expected = layout(text, sections, gone=placed.lines, stay=stay)
    expected.sections[-1][1].append(_without(placed.rule.text, placed, stay))
    going = [number for number in placed.lines if number not in stay]
    expected.imports.extend(name for line, name in imports(text) if line in going)
    moved = _without("\n".join(text.split("\n")[placed.rule.line - 1 : placed.last]), placed, stay)
    end = "\n" if text.endswith("\n") else ""
    candidates = (
        rest.rstrip("\n") + "\n\n" + moved + end for rest in without_lines(text, placed.lines, stay)
    )
    return first_sound(target.path, candidates, expected)


def _without(text: str, placed: Placed, stay: Sequence[int]) -> str:
    """Return the text or the lines of a rule without the lines that stay."""
    if not stay:  # a code block that is never closed keeps the blank lines at its end
        return text
    lines = text.split("\n")
    # Counted from the end, because the text lacks the first line of an item that starts empty.
    first = placed.last - len(lines) + 1
    left = (line for number, line in enumerate(lines, first) if number not in stay)
    return "\n".join(left).strip("\n")


MOVE_RULE = Operator("move-rule", "moves one rule to the end of its file", _not_last, _move_rule)
