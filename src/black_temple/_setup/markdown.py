"""The one Markdown reader: regions, code, links, imports, anchors and emphasis.

It understands what guidance files use, not all of CommonMark; reference-style link definitions are
not read. The text comes from the setup under survey, so every scan takes time linear in its length.
"""

from __future__ import annotations

import enum
import html
import posixpath
import re
import unicodedata
from bisect import bisect_left
from itertools import zip_longest
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

MARKER = r"(?:[-*+]|[0-9]{1,9}[.)])"
"""The regular expression of a list marker, without the space after it."""

_FENCE = re.compile(rf"([\s>]*)({MARKER}\s+)?(`{{3,}}|~{{3,}})(.*)")
_NOT_NEWLINE = re.compile(r"[^\n]")
_BLOCK_START = re.compile(rf"\s*(?:{MARKER}\s|#{{1,6}}\s|[|>])")
_BACKTICKS = re.compile(r"`+")
_BRACKET = re.compile(r"\\.|!?\[|\]|\n", re.DOTALL)
_TARGET = re.compile(
    r"""\(\s*
    (?: <(?P<angled>[^<>\n]*)> | (?P<bare>(?:[^\s()\\<]|\\.|\([^\s()]*\))+) )
    (?: \s+ (?:"[^"]*"|'[^']*'|\([^()]*\)) )?
    \s*\)""",
    re.VERBOSE,
)
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
_IMPORT = re.compile(r"(?<!\S)@((?:\\ |[^\s@])+)")
_CONTAINER = re.compile(rf"(?:[ \t>]|{MARKER}[ \t])*")
_ATX = re.compile(r"#{1,6}(?:[ \t]+(.*))?")
_SETEXT = re.compile(r"\s*(?:=+|-+)\s*")
_HTML_HEADING = re.compile(r"<h[1-6][^<>]*>([^<]*)</h[1-6]>", re.IGNORECASE)
_HTML_ID = re.compile(r"\b(?:id|name)\s*=\s*[\"']?([^\"'\s<>]+)", re.IGNORECASE)
_TAG = re.compile(r"</?[A-Za-z][^<>\0]*>")
_IMAGE = re.compile(r"!\[[^\[\]\0]*\]\([^()\0]*\)")
_LINK = re.compile(r"\[([^\[\]]*)\](?:\([^()\0]*\)|\[[^\[\]\0]*\])")
_EMPHASIS = re.compile(r"\\.|\*+|_+", re.DOTALL)


class Region(enum.Enum):
    """What a line of a Markdown file belongs to."""

    TEXT = enum.auto()
    CODE = enum.auto()
    COMMENT = enum.auto()
    FRONT_MATTER = enum.auto()


def classify(text: str) -> Iterator[tuple[int, str, Region]]:
    """Yield each line with its number and region; a line that opens or closes a fence is code."""
    for number, line, region, _ in _scan(text):
        yield number, line, region


def masked(text: str, *, code_spans: bool) -> str:
    """Return ``text`` with everything outside its text regions blanked.

    Length and line breaks stay, so a position in the result is one in ``text``. ``code_spans``
    blanks inline code as well.
    """
    blanked = "\n".join(
        line if region is Region.TEXT else " " * len(line) for _, line, region in classify(text)
    )
    if not code_spans:
        return blanked
    parts = []
    position = 0
    for start, end, _ in _code_ranges(blanked):
        parts += [blanked[position:start], _NOT_NEWLINE.sub(" ", blanked[start:end])]
        position = end
    return "".join([*parts, blanked[position:]])


def code_spans(text: str) -> list[tuple[int, str]]:
    """Return the line and content of every inline code span."""
    blanked = masked(text, code_spans=False)
    spans = list(_code_ranges(blanked))
    contents = (blanked[a + width : b - width].replace("\n", " ").strip() for a, b, width in spans)
    return list(zip(_lines_at(text, (start for start, _, _ in spans)), contents, strict=True))


def code_lines(text: str) -> list[tuple[int, str]]:
    """Return the line number and content of every line inside a fenced code block."""
    return [
        (number, line)
        for number, line, region, fence in _scan(text)
        if region is Region.CODE and not fence
    ]


def links(text: str) -> list[tuple[int, str]]:
    """Return the line and target of every inline link; images are left out."""
    # A regular expression for the whole link would rescan the rest of the file at every "[".
    source = masked(text, code_spans=True)
    found = []
    opened: list[tuple[int, int, bool]] = []  # position, line, whether it is an image
    line = 1
    for token in _BRACKET.finditer(source):
        if token[0] in {"\n", "\\\n"}:
            line += 1
        elif token[0] in {"[", "!["}:
            opened.append((token.start(), line, token[0] == "!["))
        elif token[0] == "]" and opened:
            _, start, image = opened.pop()
            target = _TARGET.match(source, token.end())
            if target and not image and line - start <= 1:
                bare = target["bare"]
                found.append((start, target["angled"] if bare is None else _unescape(bare)))
    return found


def imports(text: str) -> list[tuple[int, str]]:
    """Return the line and target of every ``@path`` import outside code."""
    source = masked(text, code_spans=True)
    found = [
        match
        for match in _IMPORT.finditer(source)
        # Blanked inline code looks like a space: `pkg`@latest is not an import.
        if match.start() == 0 or text[match.start() - 1].isspace()
    ]
    targets = (match[1].replace("\\ ", " ").rstrip(".,;:!?)") for match in found)
    lines = _lines_at(text, (match.start() for match in found))
    return [(line, target) for line, target in zip(lines, targets, strict=True) if target]


def anchors(text: str) -> set[str]:
    """Return every anchor a link can name, in lower case: heading slugs and explicit HTML ids.

    In doubt a line counts as a heading: a missing anchor is reported as an error, a spare one is
    not.
    """
    source = masked(text, code_spans=True)
    found: set[str] = set()
    repeats: dict[str, int] = {}
    for title in _headings(text):
        base = slug = _slug(title)
        while slug in found:
            repeats[base] = repeats.get(base, 0) + 1
            slug = f"{base}-{repeats[base]}"
        found.add(slug)
    return found | {match[1].lower() for match in _HTML_ID.finditer(source)}


def heading(content: str) -> str | None:
    """Return the title of a ``#`` heading, given its line without indentation; else None."""
    match = _ATX.fullmatch(content)
    if match is None:
        return None
    title = match[1] or ""
    bare = title.rstrip("#")  # closing hashes count as such only after a space
    return bare.rstrip() if not bare or bare[-1] in " \t" else title


def strip_emphasis(text: str) -> str:
    """Return ``text`` without its paired ``*`` and ``_`` markers; inline code stays as it is."""
    return _outside_code(text, _without_emphasis)


def target_path(source: str, target: str) -> str | None:
    """Return the path a target written in the file ``source`` names, both relative to the root.

    None when the target is absolute, in the home directory or outside the root. A colon (a drive, a
    scheme) or a backslash is refused too: Windows would read either as a way out of the root.
    """
    if target.startswith(("/", "~")) or ":" in target or "\\" in target:
        return None
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    return None if path == ".." or path.startswith("../") else path


def _scan(text: str) -> Iterator[tuple[int, str, Region, bool]]:
    """Yield number, line, region and whether the line opens or closes a fence."""
    lines = text.split("\n")
    body = _front_matter_end(lines)
    fence = margin = ""
    comment = False
    for number, line in enumerate(lines, start=1):
        if number <= body:
            yield number, line, Region.FRONT_MATTER, False
        elif fence:
            closing = line.strip(margin)
            closes = len(closing) >= len(fence) and set(closing) == {fence[0]}
            yield number, line, Region.CODE, closes
            fence = "" if closes else fence
        elif comment or line.lstrip().startswith("<!--"):
            comment = "-->" not in line
            yield number, line, Region.COMMENT, False
        elif (opening := _FENCE.fullmatch(line)) and not (opening[3][0] == "`" in opening[4]):
            fence = opening[3]
            margin = " \t>" if ">" in opening[1] else " \t"
            # After a list marker the line still starts the item, so it stays text.
            region = Region.TEXT if opening[2] else Region.CODE
            yield number, line, region, True
        else:
            yield number, line, Region.TEXT, False


def _front_matter_end(lines: list[str]) -> int:
    """Return the number of the line that closes the front matter, 0 without one."""
    if lines[0].rstrip() != "---":
        return 0
    return next((n for n, line in enumerate(lines[1:], start=2) if line.rstrip() == "---"), 0)


def _code_ranges(text: str) -> Iterator[tuple[int, int, int]]:
    """Yield start, end and delimiter width of every inline code span."""
    for offset, chunk in _chunks(text):
        for start, end, width in _chunk_code_ranges(chunk):
            yield offset + start, offset + end, width


def _chunks(text: str) -> Iterator[tuple[int, str]]:
    """Split at blank lines and new blocks, so that a stray backtick spoils only its own block."""
    offset = position = 0
    chunk: list[str] = []
    for line in text.split("\n"):
        if not line.strip() or _BLOCK_START.match(line):
            yield offset, "\n".join(chunk)
            offset, chunk = position, []
        chunk.append(line)
        position += len(line) + 1
    yield offset, "\n".join(chunk)


def _chunk_code_ranges(chunk: str) -> Iterator[tuple[int, int, int]]:
    runs = [match.span() for match in _BACKTICKS.finditer(chunk)]
    closers: dict[int, list[int]] = {}  # width -> starts, the next one last
    for start, end in reversed(runs):
        closers.setdefault(end - start, []).append(start)
    position = 0
    for start, end in runs:
        if start < position:
            continue
        opening = start + _is_escaped(chunk, start)
        width = end - opening
        candidates = closers.get(width, [])
        while candidates and candidates[-1] < end:
            candidates.pop()
        if candidates:
            position = candidates[-1] + width
            yield opening, position, width


def _is_escaped(text: str, position: int) -> bool:
    first = position
    while first and text[first - 1] == "\\":
        first -= 1
    return (position - first) % 2 == 1


def _lines_at(text: str, positions: Iterable[int]) -> list[int]:
    """Return the line number of each position."""
    breaks = [match.start() for match in re.finditer("\n", text)]
    return [bisect_left(breaks, position) + 1 for position in positions]


def _unescape(target: str) -> str:
    return _ESCAPED.sub(r"\1", target)


def _headings(text: str) -> Iterator[str]:
    """Yield the raw title of every heading, also of those inside a list or a quotation."""
    paragraph: list[str] = []
    for _, line, region in classify(text):
        content = _CONTAINER.sub("", line, count=1).strip()
        if region is not Region.TEXT or not content:
            paragraph = []
        elif (title := heading(content)) is not None:
            yield title
            paragraph = []
        elif paragraph and _SETEXT.fullmatch(line):
            yield " ".join(paragraph)
            paragraph = []
        else:
            if _BLOCK_START.match(line):
                paragraph = []
            paragraph.append(content)
    for match in _HTML_HEADING.finditer(masked(text, code_spans=False)):
        yield match[1].strip()


def _slug(title: str) -> str:
    """Return the anchor GitHub gives a heading, before repeats are numbered."""
    plain = _outside_code(title, _without_markup).lower()
    return "".join(
        "-" if char == " " else char
        for char in plain
        # Marks count as part of a word: without them Hindi or Thai headings lose their vowels.
        if char in " -_" or char.isalnum() or unicodedata.category(char) in {"Mn", "Mc", "Me", "Pc"}
    )


def _without_markup(text: str) -> str:
    text = _LINK.sub(r"\1", _IMAGE.sub("", _TAG.sub("", text)))
    return html.unescape(_without_emphasis(text))


def _outside_code(text: str, change: Callable[[str], str]) -> str:
    """Apply ``change`` to ``text`` with each inline code span reduced to one NUL.

    ``change`` keeps every NUL, so the spans find their places again.
    """
    text = text.replace("\0", "\ufffd")
    outside = []
    spans = []
    position = 0
    for start, end, _ in _code_ranges(text):
        outside.append(text[position:start])
        spans.append(text[start:end])
        position = end
    outside.append(text[position:])
    parts = change("\0".join(outside)).split("\0")
    return "".join(part + span for part, span in zip_longest(parts, spans, fillvalue=""))


def _without_emphasis(text: str) -> str:
    """Remove paired emphasis markers, by CommonMark's rules for what may open and close."""
    kept = list(text)
    opened: dict[str, list[tuple[int, int, bool]]] = {"*": [], "_": []}
    for run in _EMPHASIS.finditer(text):
        mark = run[0][0]
        if mark == "\\":
            continue
        start, end = run.span()
        opens, closes = _flanks(text, start, end)
        openers, others = opened[mark], opened["_" if mark == "*" else "*"]
        while closes and start < end and openers:
            first, last, both = openers[-1]
            # CommonMark's rule of three: it keeps the ** and * of a glob from pairing up.
            if (both or opens) and (last - first + end - start) % 3 == 0 and (end - start) % 3:
                break
            openers.pop()
            width = min(last - first, end - start)
            kept[last - width : last] = kept[start : start + width] = [""] * width
            start += width
            if first < last - width:
                openers.append((first, last - width, both))
            while others and others[-1][0] > first:
                others.pop()
        if opens and start < end:
            openers.append((start, end, closes))
    return "".join(kept)


def _flanks(text: str, start: int, end: int) -> tuple[bool, bool]:
    """Return whether the run of markers at ``start:end`` may open and may close emphasis."""
    before = text[start - 1] if start else " "
    after = text[end] if end < len(text) else " "
    left = not after.isspace() and (after.isalnum() or not before.isalnum())
    right = not before.isspace() and (before.isalnum() or not after.isalnum())
    if text[start] == "*":
        return left, right
    return left and not before.isalnum(), right and not after.isalnum()
