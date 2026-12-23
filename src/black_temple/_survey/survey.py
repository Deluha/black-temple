"""The survey itself: every check, run once, and the checks that need no reading of their own."""

from __future__ import annotations

from typing import TYPE_CHECKING

from black_temple._findings import MISSING_HOOK, NOT_LOADED, REPEATED_RULE, finding, shorten
from black_temple._setup.hooks import SETTINGS, started_scripts
from black_temple._setup.rules import normalise
from black_temple._survey.commands import unknown_commands
from black_temple._survey.context import Context
from black_temple._survey.links import dead_anchors, dead_links
from black_temple._survey.names import unmatched_names, unrouted_files

if TYPE_CHECKING:
    from collections.abc import Iterator

    from black_temple._findings import Finding
    from black_temple._setup.model import Setup
    from black_temple._setup.rules import Rule

_MIN_REPEATED_WORDS = 6  # shorter rules ("Be concise.") repeat without anyone having copied them


def survey(setup: Setup) -> tuple[Finding, ...]:
    """Report what is wrong with a setup, without running a model.

    The files are read again, so a survey sees the setup as it is now. Nothing is changed or run.

    Args:
        setup: The setup to look at, from ``load_setup``.

    Returns:
        The findings, sorted by path, line, kind and message.

    Raises:
        SetupError: A file of the setup can no longer be read.
    """
    context = Context(setup)
    checks = (
        dead_links,
        dead_anchors,
        missing_hooks,
        unmatched_names,
        unknown_commands,
        unrouted_files,
        repeated_rules,
        not_loaded,
    )
    found = {finding for check in checks for finding in check(context)}
    return tuple(sorted(found, key=lambda f: (f.path, f.line, f.kind, f.message)))


def missing_hooks(context: Context) -> Iterator[Finding]:
    """Yield the scripts that the settings start and the repository does not have."""
    if all(file.path != SETTINGS for file in context.setup.files):
        return
    for script in started_scripts(context.disk.read(SETTINGS)):
        if not script.guarded and context.disk.is_missing(script.path):
            message = (
                f"{shorten(script.key)} starts {shorten(script.path)}, which does not exist;"
                " add the script or remove the entry"
            )
            yield finding(MISSING_HOOK, SETTINGS, script.line, message)


def repeated_rules(context: Context) -> Iterator[Finding]:
    """Yield, at its first place, every longer rule that stands in several places."""
    places: dict[str, list[Rule]] = {}
    for rule in context.setup.rules:
        places.setdefault(normalise(rule.text).rstrip(".;"), []).append(rule)
    for text, (first, *others) in places.items():
        if others and len(text.split()) >= _MIN_REPEATED_WORDS:
            count = f"{len(others)} other place{'s' if len(others) > 1 else ''}"
            message = (
                f"the same text in {count}, first {shorten(others[0].path)}:{others[0].line};"
                " keep one and point to it"
            )
            yield finding(REPEATED_RULE, first.path, first.line, message)


def not_loaded(context: Context) -> Iterator[Finding]:
    """Yield every ``AGENTS.md`` that Claude Code passes over."""
    for file in context.setup.files:
        if not file.loaded:
            message = (
                "Claude Code reads the CLAUDE.md that applies here instead;"
                " import this file there, with @ and the path from there, or remove it"
            )
            yield finding(NOT_LOADED, file.path, 1, message)
