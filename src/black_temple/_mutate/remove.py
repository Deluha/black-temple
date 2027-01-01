"""The operators that remove something from the guidance."""

from __future__ import annotations

from itertools import pairwise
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
from black_temple._setup.rules import outline

if TYPE_CHECKING:
    from collections.abc import Iterator


def _remove(text: str, path: str, gone: range) -> str | None:
    stay = staying(text, gone)
    if stay is None:
        return None
    expected = layout(text, outline(path, text), gone=gone, stay=stay)
    return first_sound(path, without_lines(text, gone, stay), expected)


def _remove_rule(text: str, target: Target) -> str | None:
    placed = find_rule(outline(target.path, text), target)
    return _remove(text, target.path, placed.lines) if placed else None


def _sections(path: str, text: str) -> Iterator[tuple[Target, range]]:
    """Yield each section that has rules, and the lines that go with it."""
    sections = outline(path, text)
    end = text.removesuffix("\n").count("\n") + 2  # a line break at the end stays
    starts = [*(section.first for section in sections), end]
    for section, (first, below) in zip(sections, pairwise(starts), strict=True):
        if section.rules:
            rules = [placed.rule for placed in section.rules]
            # Above the first heading may stand what is no guidance, such as front matter.
            lines = (
                range(first, below) if first else range(rules[0].line, section.rules[-1].last + 1)
            )
            yield Target(path, lines.start, section.heading, tuple(r.id for r in rules)), lines


def _each_section(path: str, text: str) -> list[Target]:
    return [target for target, _ in _sections(path, text)]


def _remove_section(text: str, target: Target) -> str | None:
    lines = dict(_sections(target.path, text)).get(target)
    return _remove(text, target.path, lines) if lines else None


REMOVE_RULE = Operator("remove-rule", "removes one rule", each_rule, _remove_rule)
REMOVE_SECTION = Operator(
    "remove-section",
    "removes a heading with its rules",
    _each_section,
    _remove_section,
    rule_by_rule=REMOVE_RULE.name,
)
