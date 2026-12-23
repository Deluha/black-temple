"""File names: those that match no file, and files that nothing names."""

from __future__ import annotations

import re
from collections import Counter
from typing import TYPE_CHECKING
from urllib.parse import unquote

from black_temple._findings import UNMATCHED_NAME, UNROUTED_FILE, finding
from black_temple._setup.discovery import SKILL
from black_temple._setup.markdown import code_spans

if TYPE_CHECKING:
    from collections.abc import Iterator

    from black_temple._findings import Finding
    from black_temple._survey.context import Context

EXTENSION = r"\.(?:md|py|toml|json|ya?ml|sh|js|ts|cfg|txt|lock)"
"""The regular expression of an extension that marks a word as a file name."""

# Patterns and placeholders ("*", "{", "[") are left out: they name no single file.
_NAME = re.compile(rf"[\w./-]+{EXTENSION}")
_SKILL_ENTRY = re.compile(r"(?:.*/)?\.claude/skills/[^/]+/SKILL\.md", re.DOTALL)
# ASCII only: Chinese or Japanese prose puts no space between a name and the next word.
_WORD = re.compile(r"[\w.-]+", re.ASCII)


def unmatched_names(context: Context) -> Iterator[Finding]:
    """Yield file names written as code that match no file."""
    for guide in context.guides:
        for line, name in code_spans(guide.text):
            if _NAME.fullmatch(name) and not context.disk.names_a_file(guide.base, name):
                message = f"`{name}` matches no file; correct it if it should"
                yield finding(UNMATCHED_NAME, guide.path, line, message)


def unrouted_files(context: Context) -> Iterator[Finding]:
    """Yield the files of a skill that no other guidance file names, so no agent finds them."""
    words = {guide.path: _words(guide.text) for guide in context.guides}
    files_with = Counter(word for found in words.values() for word in found)
    for guide in context.guides:
        if guide.kind != SKILL or _SKILL_ENTRY.fullmatch(guide.path):
            continue
        own = words[guide.path]
        name = _words(guide.path.rpartition("/")[2])
        if any(files_with[word] == (word in own) for word in name):
            message = "no other guidance file links to it or names it; link to it or remove it"
            yield finding(UNROUTED_FILE, guide.path, 1, message)


def _words(text: str) -> set[str]:
    """Return the pieces of ``text`` that can be part of a file name."""
    return {word.strip("._-") for word in _WORD.findall(unquote(text))}
