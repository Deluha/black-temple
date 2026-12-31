"""The operators that remove something from the guidance."""

from __future__ import annotations

from black_temple._mutate.contract import Operator, Target, first_sound, layout
from black_temple._setup.rules import outline, split


def _each_rule(path: str, text: str) -> list[Target]:
    return [Target(path, rule.line, rule.heading, (rule.id,)) for rule in split(path, text)]


def _remove_rule(text: str, target: Target) -> str | None:
    sections = outline(target.path, text)
    placed = next((p for s in sections for p in s.rules if (p.rule.id,) == target.rules), None)
    if placed is None:
        return None
    lines = text.split("\n")
    above, below = lines[: placed.rule.line - 1], lines[placed.last :]
    # The blank line is for neighbours that only the rule kept apart.
    candidates = ("\n".join([*above, *between, *below]) for between in ([], [""]))
    return first_sound(target.path, candidates, layout(text, sections, without=target.rules))


REMOVE_RULE = Operator("remove-rule", "removes one rule", _each_rule, _remove_rule)
