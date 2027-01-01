"""The rule model: a guidance file split into rules, each with a stable identifier."""

from __future__ import annotations

import enum
import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from typing import TYPE_CHECKING

from black_temple._setup.markdown import (
    CODE_INDENT,
    FENCE,
    MARKER,
    SETEXT,
    THEMATIC_BREAK,
    Region,
    classify,
    fence_end,
    heading,
    is_bare_markup,
    may_interrupt,
    strip_emphasis,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

_ITEM = re.compile(rf"({MARKER})(?:[ \t]+(.*))?")
_MARKERS = re.compile(rf"(?:{MARKER}[ \t]+)+(?=\S)")
_NUMBER = re.compile(r"[0-9]+")
_DELIMITER_CELL = re.compile(r"\s*:?-+:?\s*")
_CELL_END = re.compile(r"(?<!\\)\|")  # an escaped pipe belongs to its cell, even in code
_WRITTEN = frozenset((Region.TEXT, Region.HTML))  # instructions wrapped in a tag are still rules


@dataclass(frozen=True)
class Rule:
    """One rule of a guidance file."""

    id: str
    """The file and a hash of the normalised text, as in ``CLAUDE.md#af818af190``. A second
    identical rule in the file ends in ``-2``, a third in ``-3``."""

    path: str
    """The file, relative to the root, with forward slashes."""

    line: int
    """The line the rule starts on, counted from 1."""

    heading: str
    """The nearest heading above the rule, empty when there is none."""

    text: str
    """The rule as written, without its own list marker or outer table pipes."""


@dataclass(frozen=True)
class Placed:
    """A rule and the lines it takes."""

    rule: Rule

    last: int
    """The line the rule ends on; it starts on ``rule.line``. What stands between the two and says
    nothing, such as a comment, is not in the rule's text."""

    is_row: bool = False
    """Whether it is a row of a table, which says nothing without the head of its table."""

    @property
    def lines(self) -> range:
        """The numbers of all its lines."""
        return range(self.rule.line, self.last + 1)


@dataclass(frozen=True)
class Section:
    """A heading of any level with the rules up to the next one."""

    heading: str

    first: int
    """The line the heading starts on; 0 for what stands above the first heading."""

    last: int
    """The line the heading ends on, which is a later one when it is underlined."""

    rules: tuple[Placed, ...]


def split(path: str, text: str) -> list[Rule]:
    """Return the rules of the file ``path`` with the content ``text``, in line order."""
    return [placed.rule for section in outline(path, text) for placed in section.rules]


def outline(path: str, text: str) -> list[Section]:
    """Return the sections of a file in line order, those without a rule included.

    What stands above the first heading is always the first section, even when it is empty.
    """
    splitter = _Splitter()
    for (number, line, region), (_, below, region_below) in pairwise(
        (*classify(text), (0, "", Region.TEXT))
    ):
        if region is Region.CODE:
            splitter.code(number, line)
        elif region not in _WRITTEN or not line.strip():
            splitter.gap()
        else:
            header = "|" in line and region_below in _WRITTEN and _is_delimiter_row(below, line)
            splitter.text(number, line, header=header)
    seen: Counter[str] = Counter()
    return [
        Section(section.heading, section.first, section.last, tuple(_placed(path, section, seen)))
        for section in splitter.sections
    ]


def _placed(path: str, section: _DraftSection, seen: Counter[str]) -> Iterator[Placed]:
    """Yield the rules among a section's drafts; ``seen`` counts the identical ones of the file."""
    for draft in section.drafts:
        content = "\n".join(draft.lines)
        if not draft.lines or (not draft.is_kept and is_bare_markup(content)):
            continue
        digest = hashlib.sha256(normalise(content).encode()).hexdigest()[:10]
        seen[digest] += 1
        suffix = f"-{seen[digest]}" if seen[digest] > 1 else ""
        rule = Rule(f"{path}#{digest}{suffix}", path, draft.first, section.heading, content)
        yield Placed(rule, draft.last, draft.is_row)


def normalise(text: str) -> str:
    """Return what identifies a rule: its text without list and emphasis markers or line wrapping.

    Case, punctuation, code and link targets stay, because they carry meaning.
    """
    plain = (
        block if is_code else strip_emphasis(block)
        for block, is_code in blocks(unicodedata.normalize("NFC", text))
    )
    return " ".join(" ".join(plain).split())


def blocks(text: str) -> Iterator[tuple[str, bool]]:
    """Yield the blocks of a rule's text, and whether each is code.

    A block is a line of code, or the lines of a paragraph or nested item without their indentation
    and its marker.
    """
    # A rule's text is no Markdown file: only its code kept the indentation. So a fence counts at
    # any depth, and any other line that is indented as far as code is code.
    prose: list[str] = []
    in_quotation = False
    next_numbers: set[int] = set()  # what may stand before the next item of an open list
    end: re.Pattern[str] | None = None  # of the open fence
    for number, line in enumerate(text.split("\n")):
        content = line.strip()
        marker = None if end else _MARKERS.match(content)
        # The first line has lost its own marker, so before a pipe stands the first cell of a row.
        if marker and number == 0 and content.startswith("|", marker.end()):
            marker = None
        numbers = [int(digits) for digits in _NUMBER.findall(marker[0])] if marker else []
        # "... released in\n2024. Next" is a wrapped line, not item 2024, unless a list got so far.
        # Without its indentation nothing else tells the two apart.
        if (
            marker
            and prose
            and not may_interrupt(marker[0])
            and next_numbers.isdisjoint(numbers[:1])
        ):
            marker = None
        body = content[marker.end() :] if marker else content
        is_code = end is not None or line.expandtabs(4).startswith(" " * CODE_INDENT)
        if end is None:
            in_quotation = body.startswith(">")
        bare = body.lstrip("> \t") if in_quotation else body
        if end:
            end = None if end.search(bare) else end
        elif fence := FENCE.match(bare):
            end = fence_end(fence[0])
            is_code = marker is None  # behind a marker it is the first line of the item
        if prose and (marker or is_code or not content):
            yield "\n".join(prose), False
            prose = []
        if is_code:
            yield line, True
        elif content:
            prose.append(body)
            if marker:  # some lists repeat one number
                next_numbers.update(n + step for n in numbers for step in (0, 1))
    yield "\n".join(prose), False


@dataclass
class _Draft:
    first: int
    last: int
    lines: list[str]
    is_kept: bool = False  # it has code, or is a table row: its cells were judged one by one
    is_row: bool = False


@dataclass
class _DraftSection:
    heading: str
    first: int
    last: int
    drafts: list[_Draft] = field(default_factory=list)


class _Open(enum.Enum):
    """The block that the next line may continue."""

    NOTHING = enum.auto()
    PARAGRAPH = enum.auto()
    ITEM = enum.auto()
    TABLE_HEADER = enum.auto()
    TABLE = enum.auto()


class _Splitter:
    """Collects the rules of one file, line by line."""

    def __init__(self) -> None:
        self.sections = [_DraftSection("", 0, 0)]
        self._open = _Open.NOTHING
        self._indent = 0  # of the open item's marker
        self._lazy = False  # whether an unindented line still continues the open item
        self._gaps = 0

    @property
    def _drafts(self) -> list[_Draft]:
        return self.sections[-1].drafts

    def gap(self) -> None:
        """Take a line that says nothing: a blank line, a comment or front matter."""
        self._gaps += 1
        self._end_paragraph()

    def code(self, number: int, line: str) -> None:
        """Take a line of code: it belongs to the rule before it, if its section has one."""
        if self._drafts:
            self._extend(number, line)
        else:
            self._start(number, [line], _Open.NOTHING)
        self._drafts[-1].is_kept = True
        self._end_paragraph()

    def text(self, number: int, line: str, *, header: bool) -> None:
        """Take any other line; ``header`` says that a table's delimiter row follows."""
        content = line.strip()
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip())
        if self._open is _Open.TABLE_HEADER:  # so this is the delimiter row
            self._open = _Open.TABLE
        elif self._open is _Open.ITEM and indent > self._indent:
            self._extend(number, content)
            self._lazy = True
        elif indent >= CODE_INDENT or not self._starts_block(number, content, indent):
            self._plain(number, content, header=header)

    def _plain(self, number: int, content: str, *, header: bool) -> None:
        if self._open is _Open.ITEM and self._lazy:
            self._extend(number, content)
        elif self._open is _Open.TABLE:
            row = content.removeprefix("|").removesuffix("|").strip()
            # Each cell on its own: "[WARN]:" beside "retry" is no link definition.
            if any(cell.strip() and not is_bare_markup(cell) for cell in _cells(content)):
                self._start(number, [row], _Open.TABLE)
                self._drafts[-1].is_kept = self._drafts[-1].is_row = True
        elif header:
            self._open = _Open.TABLE_HEADER
        elif self._open is _Open.PARAGRAPH:
            self._extend(number, content)
        else:
            self._start(number, [content], _Open.PARAGRAPH)

    def _starts_block(self, number: int, content: str, indent: int) -> bool:
        """Take a heading, a thematic break or a list item; return whether it was one."""
        if (title := heading(content)) is not None:
            self._start_section(title, number, number)
        elif self._open is _Open.PARAGRAPH and SETEXT.fullmatch(content):
            title_draft = self._drafts.pop()
            self._start_section(" ".join(title_draft.lines), title_draft.first, number)
        elif THEMATIC_BREAK.fullmatch(content):
            self._open = _Open.NOTHING
        elif (item := _ITEM.fullmatch(content)) and (
            self._open is not _Open.PARAGRAPH or (item[2] and may_interrupt(item[1]))
        ):
            self._start(number, [item[2]] if item[2] else [], _Open.ITEM)
            self._indent = indent
            self._lazy = True
        else:
            return False
        return True

    def _start_section(self, title: str, first: int, last: int) -> None:
        self.sections.append(_DraftSection(title, first, last))
        self._open = _Open.NOTHING

    def _start(self, number: int, lines: list[str], block: _Open) -> None:
        self._drafts.append(_Draft(number, number, lines))
        self._open = block
        self._gaps = 0

    def _extend(self, number: int, line: str) -> None:
        self._drafts[-1].last = number
        lines = self._drafts[-1].lines
        if lines:
            lines += [""] * self._gaps
        self._gaps = 0
        lines.append(line)

    def _end_paragraph(self) -> None:
        """Close the open block; an item stays open for lines indented deeper than its marker."""
        self._lazy = False
        if self._open is not _Open.ITEM:
            self._open = _Open.NOTHING


def _is_delimiter_row(line: str, head: str) -> bool:
    """Return whether ``line`` makes a table of the line above it, ``head``."""
    cells = _cells(line)
    return (
        "|" in line
        and cells != []
        and all(map(_DELIMITER_CELL.fullmatch, cells))
        and len(cells) == len(_cells(head))
    )


def _cells(row: str) -> list[str]:
    """Return the cells of a table row, whose outer pipes are optional."""
    cells = _CELL_END.split(row.strip())
    return cells[not cells[0] : len(cells) - (not cells[-1])]
