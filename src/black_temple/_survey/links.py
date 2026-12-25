"""Links, imports and anchors that lead nowhere."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import unquote

from black_temple._findings import DEAD_ANCHOR, DEAD_LINK, finding, shorten
from black_temple._setup.discovery import INSTRUCTIONS
from black_temple._setup.markdown import anchor_key, anchors, imports, links, target_path

if TYPE_CHECKING:
    from collections.abc import Iterator

    from black_temple._findings import Finding
    from black_temple._survey.context import Context, Guide

_PLACEHOLDER = re.compile(r"[<{$*]")
# Anything else may be a user (@alice), a package (@solana/web3.js) or run into the next words.
_FILE = re.compile(r".*\.md|\.\.?/[\w./ -]+", re.DOTALL | re.IGNORECASE | re.ASCII)
# GitHub and Bitbucket put these before every anchor in the page.
_HOST_PREFIX = re.compile(r"^(?:user-content-|markdown-header-)")
# Fragments a browser or a host may understand in any file: lines, a text, footnotes, the README and
# the other tabs of a repository, a tab of MkDocs Material, and what replaces a heading without a
# usable letter: _1 or -_1 in MkDocs, anchor-1 in GitLab, section in Pandoc, section-1 or id1 in
# docutils.
_BUILT_IN = re.compile(
    r"""top | readme | [\w.-]+-ov-file | -?_[0-9]+ | anchor-[0-9]+ | section(?:-[0-9]+)? | id[0-9]+
    | __tabbed_[0-9]+_[0-9]+ | l[0-9]+(?:[c,][0-9]+)?(?:-l?[0-9]+(?:[c,][0-9]+)?)?
    | lines-[0-9]+(?:[:,][0-9]+)* | :~:.* | fn(?:ref)?[0-9:-].*""",
    re.VERBOSE | re.DOTALL | re.IGNORECASE,
)


def dead_links(context: Context) -> Iterator[Finding]:
    """Yield links whose file does not exist, and imports in the instructions that find none."""
    for guide in context.guides:
        for line, target in links(guide.text):
            path, _ = _destination(guide, target)
            if path is not None and context.disk.is_missing(path):
                message = (
                    f"the link to {shorten(target)} leads nowhere; fix the path or remove the link"
                )
                yield finding(DEAD_LINK, guide.path, line, message)
        for line, target in imports(guide.text) if guide.kind == INSTRUCTIONS else ():
            if _PLACEHOLDER.search(target) or not _FILE.fullmatch(target):
                continue
            path = target_path(guide.base, target)
            if path is not None and context.disk.is_missing(path):
                message = (
                    f"the import of @{shorten(target)} finds no file;"
                    " fix the path or remove the import"
                )
                yield finding(DEAD_LINK, guide.path, line, message)


def dead_anchors(context: Context) -> Iterator[Finding]:
    """Yield links to a heading that an existing Markdown file does not have."""
    known: dict[str, set[str] | None] = {}  # None for a file that cannot be judged
    for guide in context.guides:
        for line, target in links(guide.text):
            path, fragment = _destination(guide, target)
            if path is None or not path.lower().endswith(".md"):
                continue
            anchor = _HOST_PREFIX.sub("", fragment)
            key = anchor_key(anchor)
            # Without a letter or a digit there is nothing to compare.
            if not key or _BUILT_IN.fullmatch(anchor):
                continue
            if path not in known:
                text = context.disk.read_if_possible(path)
                known[path] = None if text is None else anchors(text)
            present = known[path]
            if present is not None and present.isdisjoint((key, anchor_key(fragment))):
                message = (
                    f"the link to {shorten(target)} names no heading there;"
                    " fix the part after the #"
                )
                yield finding(DEAD_ANCHOR, guide.path, line, message)


def _destination(guide: Guide, target: str) -> tuple[str | None, str]:
    """Return the path and the fragment a link leads to; no path when it is not one to look up."""
    if _PLACEHOLDER.search(target):
        return None, ""
    address, _, fragment = target.partition("#")
    address = address.partition("?")[0]
    fragment = unquote(fragment)
    if not address:
        return guide.base, fragment
    # A file name need not be UTF-8: keep such bytes as the operating system's functions do.
    return target_path(guide.base, unquote(address, errors="surrogateescape")), fragment
