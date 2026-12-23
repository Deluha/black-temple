"""Links, imports and anchors that lead nowhere."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import unquote

from black_temple._findings import DEAD_ANCHOR, DEAD_LINK, finding
from black_temple._setup.discovery import INSTRUCTIONS
from black_temple._setup.markdown import anchors, imports, links, target_path
from black_temple._survey.names import EXTENSION

if TYPE_CHECKING:
    from collections.abc import Iterator

    from black_temple._findings import Finding
    from black_temple._survey.context import Context, Guide

_PLACEHOLDER = re.compile(r"[<{$*]")
# Without a known extension it may be a user (@alice) or a package (@types/node).
_FILE = re.compile(rf".*{EXTENSION}", re.DOTALL)
# Fragments a browser or a code host understands in any file.
_BUILT_IN = re.compile(r"top|l[0-9]+(?:-l[0-9]+)?|:~:.*", re.DOTALL)


def dead_links(context: Context) -> Iterator[Finding]:
    """Yield links whose file does not exist, and imports in the instructions that find none."""
    for guide in context.guides:
        for line, target in links(guide.text):
            path, _ = _destination(guide, target)
            if path is not None and context.disk.is_missing(path):
                message = f"the link to {target} leads nowhere; fix the path or remove the link"
                yield finding(DEAD_LINK, guide.path, line, message)
        for line, target in imports(guide.text) if guide.kind == INSTRUCTIONS else ():
            if _PLACEHOLDER.search(target) or not _FILE.fullmatch(target):
                continue
            path = target_path(guide.base, target)
            if path is not None and context.disk.is_missing(path):
                message = (
                    f"the import of @{target} finds no file; fix the path or remove the import"
                )
                yield finding(DEAD_LINK, guide.path, line, message)


def dead_anchors(context: Context) -> Iterator[Finding]:
    """Yield links to a heading that an existing Markdown file does not have."""
    known: dict[str, set[str] | None] = {}
    for guide in context.guides:
        for line, target in links(guide.text):
            path, fragment = _destination(guide, target)
            if path is None or not path.lower().endswith(".md"):
                continue
            if not fragment or _BUILT_IN.fullmatch(fragment):
                continue
            if path not in known:
                text = context.disk.read_if_possible(path)
                known[path] = None if text is None else anchors(text)
            present = known[path]
            if present is not None and fragment not in present:
                message = f"the link to {target} names no heading there; fix the part after the #"
                yield finding(DEAD_ANCHOR, guide.path, line, message)


def _destination(guide: Guide, target: str) -> tuple[str | None, str]:
    """Return the path and the fragment a link leads to; no path when it is not one to look up."""
    if _PLACEHOLDER.search(target):
        return None, ""
    address, _, fragment = target.partition("#")
    address = address.partition("?")[0]
    fragment = unquote(fragment).lower()
    if not address:
        return guide.base, fragment
    # A file name need not be UTF-8: keep such bytes as the operating system's functions do.
    return target_path(guide.base, unquote(address, errors="surrogateescape")), fragment
