"""The one Markdown reader: regions, code, links, imports, anchors, tags and emphasis.

It understands what guidance files use, not all of CommonMark; a link reference definition is known
as one, but its target is not read. The text comes from the setup under survey, so every scan takes
time linear in its length.
"""

from __future__ import annotations

import enum
import html
import posixpath
import re
import unicodedata
from bisect import bisect_left
from itertools import zip_longest
from typing import TYPE_CHECKING, Literal, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterable, Iterator

MARKER = r"(?:[-*+]|[0-9]{1,9}[.)])"
"""The regular expression of a list marker, without the space after it."""
FENCE = re.compile(r"`{3,}(?=[^`]*$)|~{3,}")
"""What a line that opens a fenced code block starts with."""
SETEXT = re.compile(r"=+|-+")
"""The line below a paragraph that makes it a heading."""
THEMATIC_BREAK = re.compile(r"(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,}")
CODE_INDENT = 4
"""A line indented this far is code, or goes on with a paragraph."""

_ITEM_START = re.compile(rf"({MARKER})(?:( +)|$)")
_RAW_TAG = re.compile(r"<(?:pre|script|style|textarea)(?=[\s>]|$)", re.IGNORECASE)
_RAW_TAG_END = re.compile(r"</(?:pre|script|style|textarea)>", re.IGNORECASE)
_BLOCK_TAG = re.compile(
    r"""</?(?:address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd
    |details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head
    |header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|p|param
    |search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul)(?:\s|/?>|$)""",
    re.VERBOSE | re.IGNORECASE,
)
_WHOLE_TAG = re.compile(r"""</?[A-Za-z][A-Za-z0-9-]*(?:\s(?:[^<>"']|"[^"]*"|'[^']*')*)?/?>""")
_NOT_NEWLINE = re.compile(r"[^\n]")
_NOT_SPACE = re.compile(r"\S")
_SPAN_START = re.compile(r"`+|<!--")
_BRACKET = re.compile(r"\\.|!?\[|\]|\n", re.DOTALL)
_BARE_TARGET = r"(?:[^\s()\\<]|\\.|\([^\s()]*\))+"
_LINK_TITLE = r"""(?:"[^"]*"|'[^']*'|\([^()]*\))"""
_TARGET = re.compile(
    rf"""\(\s*
    (?: <(?P<angled>[^<>\n]*)> | (?P<bare>{_BARE_TARGET}) )
    (?: \s+ {_LINK_TITLE} )?
    \s*\)""",
    re.VERBOSE,
)
# The lengths are CommonMark's; without a limit Python refuses to convert the number.
_ENTITY = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_ESCAPED = re.compile(rf"\\([!-/:-@\[-`{{-~])|{_ENTITY.pattern}")
_IMPORT = re.compile(r"(?<!\S)@((?:\\ |[^\s@])+)")
_BEHIND_IMPORT = ".,;:!?)"  # punctuation that is no part of the path
# Not that of a footnote, "[^1]: text", whose text is on the page.
_LINK_LABEL = r"\[(?!\^|\s*\])(?:[^\[\]\\]|\\.)+\]"
_OUTER_MARK = rf"(?:[ \t>]|{MARKER}(?!\S))"
_OUTER_MARKS = re.compile(rf"^{_OUTER_MARK}+", re.MULTILINE)
_DEFINITION = rf"{_LINK_LABEL}:\s*(?:<[^<>\n]*>|{_BARE_TARGET})(?:\s+{_LINK_TITLE})?[ \t]*$"
_LINK_DEFINITION = re.compile(rf"^{_OUTER_MARK}*{_DEFINITION}", re.MULTILINE)
# Wider than CommonMark's, because guidance has names like <good_example>. It may go on in the next
# line, but not behind a blank one.
_TAG_NAME = r"[A-Za-z][\w.-]*"
_TAG_REST = r"(?=\s|/?>)(?:[^<>\n]|\n(?![ \t]*\n))*>"
_ANY_TAG = re.compile(rf"(?<!\\)<(/?)({_TAG_NAME}){_TAG_REST}")
# Without a capturing group: up to Python 3.12 one inside a possessive repeat can raise SystemError.
_ONLY_TAGS = re.compile(rf"(?:\s|(?<!\\)</?{_TAG_NAME}{_TAG_REST}|<!--(?:(?!-->).)*+-->)*+")
# HTML gives these no closing tag.
_VOID_TAG = re.compile("area|base|br|col|embed|hr|img|input|link|meta|param|source|track|wbr")
# One piece of what a reader of the page does not see. A text may be cut in several ways: "@a\ <b>"
# is one import, or the import "@a\" and a tag. So the pieces are matched one by one and never taken
# back; a repeat in the pattern would try every combination.
_BARE_PIECE = re.compile(
    "|".join(
        (
            r"\s+",
            # Never closed on its line: the rest of the comment was no text, so it is not here.
            r"^<!--(?!-?>|.*-->).*$",
            r"<!--(?:-?>|(?s:.*?)-->)",
            _WHOLE_TAG.pattern,
            rf"(?!@[{_BEHIND_IMPORT}]+(?!\S)){_IMPORT.pattern}(?!\S)",
            rf"^{_DEFINITION}",
        )
    ),
    re.MULTILINE,
)
_YAML_KEY = re.compile(r"\s*[\w-]+:\s")
_PATHS_KEY = re.compile(r"""^(["']?)paths\1[ \t]*:(?:\s|\Z)""", re.MULTILINE)
_ATX = re.compile(r"#{1,6}(?:[ \t]+(.*))?")
# Starts prose, not a title: "#92](address)" of a wrapped line, "#[test]", "#{name}", "#!/bin/sh".
_ACCIDENTAL = re.compile(r"#(?:[\[{!]|[0-9]+\b(?!\.))")
_HTML_HEADING = re.compile(r"<h[1-6][^<>]*>([^<]*(?:<(?!/?h[1-6])[^<]*)*)</h[1-6]>", re.IGNORECASE)
_HTML_ID = re.compile(r"\b(?:id|name)\s*=\s*[\"']?([^\"'\s<>]+)", re.IGNORECASE)
_ATTRIBUTES = re.compile(r"\{[^#{}]*#([^\s{}]+)(?:\s[^{}]*)?\}")  # {#my-id}, {: .class #my-id }
# At the end of a heading and without markup, so a host that shows it shows it as written.
_TRAILING_ID = re.compile(r"\{[^#{}<&\[\0]*#[^\s{}<&\[\0][^{}<&\[\0]*\}\s*\Z")
_MYST_TARGET = re.compile(r"^[ \t>]*\(([^()\n]+)\)=[ \t]*$", re.MULTILINE)
# An option of a MyST directive, ":name: my-id" or in YAML. The same line in front matter or in an
# example matches too: that only accepts one anchor more.
_MYST_OPTION = re.compile(r"^[ \t>]*:?(?:name|label):[ \t]*(.+?)(?:[ \t]#.*)?$", re.MULTILINE)
_COMMENT = re.compile(r"<!--(?:(?!-->|<!--).)*-->", re.DOTALL)
# Python-Markdown takes <host:port>, <std::vector> and <mailto:a@b.org> for tags or alters them.
_AUTOLINK = re.compile(r"<((?:https?|ftp)://[^\s<>\0]*|[^\s<>@:\0]+@[^\s<>@:\0]+)>", re.IGNORECASE)
# Without markup in an attribute: a host that shows the tag as text reads that too.
_TAG = re.compile(
    r"""</?[A-Za-z][A-Za-z0-9-]*
    (?:\s(?: [^<>{&\[\0"'] | "[^<>{&\[\0"]*" | '[^<>{&\[\0']*' )*)?/?>""",
    re.VERBOSE,
)
# Only the plain form, [text](address "title"), and not behind a "]", where it may be a reference.
_LINK = re.compile(
    r'(?<![!\]^])\[(?!\^)([^\[\]]*)\]\((?:[^\s()<>\0]|\([^\s()<>\0]*\))*(?:\s+"[^"\0]*")?\)'
)
_ESCAPED_MARKUP = re.compile(r"\\[\[\]()<>!&`\\]")
# In this order: attributes and templates, images, footnotes, other links, references, nested
# brackets, what is no plain tag (<skill_name>), mathematics, emoji codes.
_DOUBTFUL = re.compile(
    r"[{}]|!\[|\[\^|\^\[|\]\(|\]\s?\[|\[[^\[\]]*\[|<[A-Za-z/!?%]|\$[^$]*\$|:[\w+-]+:"
)
# What puts the headings of another file, or of a Python module, into the page. A template tag may
# go on in the next line, as that of include-markdown usually does. Searched in code too: templates
# and snippets are filled in before the Markdown is read, and for the rest it only costs a check.
_INCLUDE = re.compile(
    r"""[`~:]{3}[ ]?\{(?:include|eval-rst|auto\w++)\}  # MyST
    | \.\.[ ](?:include|auto\w++)::  # reStructuredText in MyST
    | -8<-  # MkDocs snippets
    | \{![^!{}\n]++!(?:lines=[0-9 -]*+)?\}  # markdown-include
    | :::[ ]?[^\W\d]\w*+(?:\.\w++)++[ \t]*+$  # mkdocstrings
    | \{%[+-]?\s*+include  # Jekyll, MkDocs macros and include-markdown
    | \{\{[<%]\s*+(?:include|readfile)\b  # Hugo
    | \{\{-?\s*+include\w*+\(  # MkDocs macros
    | \{\{\#(?:rustdoc_)?include\s  # mdBook
    | ::include\{  # GitLab
    | \[!include\b  # Microsoft Learn
    | <!--[ \t]*+@include:  # VitePress
    | ^import\b[^"'\n]*+["'][^"'\n]*+(?:(?<=\.md)|(?<=\.mdx))["']  # Docusaurus""",
    re.VERBOSE | re.IGNORECASE | re.MULTILINE,
)
# "::: demo" shows a top-level package in mkdocstrings, but "::: tip" opens a box in VitePress and
# Docusaurus. Only a box has a closing line. Two patterns, because looking ahead for that line from
# every name would take quadratic time. At the end of a line, "B:::store" is a class in Mermaid.
_PLAIN_MODULE = re.compile(r"^[ \t]*+(?:\#{1,6}[ ]*+)?:::[ ]?[^\W\d]\w*+[ \t]*+$", re.MULTILINE)
_BOX_END = re.compile(r"^[ \t]*+:{3,}+[ \t]*+$", re.MULTILINE)
# Python-Markdown counts such an id up: the second "Step_1" is step_2.
_COUNTED = re.compile(r"_[0-9]+\W*\Z", re.ASCII)
_LEADING_DIGITS = re.compile(r"\A\d+")
# How docutils writes the letters of living European languages that have no accent to drop.
_DOCUTILS_LETTERS = str.maketrans("øđħıłŧǥ", "odhiltg") | {
    ord("ß"): "sz",
    ord("æ"): "ae",
    ord("œ"): "oe",
}
_EMPHASIS = re.compile(r"\\.|\*+|_+", re.DOTALL)


class Region(enum.Enum):
    """What a line of a Markdown file belongs to."""

    TEXT = enum.auto()
    CODE = enum.auto()
    HTML = enum.auto()
    COMMENT = enum.auto()
    FRONT_MATTER = enum.auto()


def classify(text: str) -> Iterator[tuple[int, str, Region]]:
    """Yield each line with its number and region.

    A line that opens or closes a fence is code. A line that starts a list item is text, whatever
    block starts behind the marker. When that is a comment, so is what stands behind its end, and
    the rest of that line is blanked.
    """
    in_item_comment = False
    for number, line in enumerate(_scan(text), start=1):
        shown, region = line.text, line.region
        if line.opens_item:
            in_item_comment = region is Region.COMMENT and line.is_fence  # still open
            region = Region.TEXT
        elif in_item_comment:
            comment, end, behind = shown.partition("-->")
            if region is Region.COMMENT and behind.strip():
                # The indentation stays: it tells that the text belongs to the item.
                shown = _NOT_SPACE.sub(" ", comment + end) + behind
                region = Region.TEXT
            in_item_comment = region is Region.COMMENT and not end
        yield number, shown, region


def masked(text: str, *, code_spans: bool, html: bool = False) -> str:
    """Return ``text`` with everything outside its text regions, and every comment, blanked.

    Length and line breaks stay, so a position in the result is one in ``text``. ``code_spans``
    blanks inline code as well; ``html`` keeps the HTML blocks and what stands beside a comment.
    """
    return "\n".join(_masked_blocks(text, code_spans=code_spans, html=html))


def code_spans(text: str) -> list[tuple[int, str]]:
    """Return the line and content of every inline code span."""
    found = []
    first = 1
    for block in _blocks(text, html=False):
        spans = [span for span in _spans(block) if span[2]]
        lines = _lines_at(block, (start for start, _, _ in spans))
        for line, (start, end, width) in zip(lines, spans, strict=True):
            content = block[start + width : end - width].replace("\n", " ").strip()
            found.append((first + line - 1, content))
        first += block.count("\n") + 1
    return found


def code_lines(text: str) -> list[tuple[int, str]]:
    """Return the line number and content of every line inside a code block, without its fences."""
    return [
        (number, line.text)
        for number, line in enumerate(_scan(text), start=1)
        if line.region is Region.CODE and not line.is_fence
    ]


def links(text: str) -> list[tuple[int, str]]:
    """Return the line and target of every inline link; images are left out."""
    found = []
    first = 1
    for block in _masked_blocks(text, code_spans=True, html=False):
        found += [(first + line, target) for line, target in _block_links(block)]
        first += block.count("\n") + 1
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
    targets = (match[1].replace("\\ ", " ").rstrip(_BEHIND_IMPORT) for match in found)
    lines = _lines_at(text, (match.start() for match in found))
    return [(line, target) for line, target in zip(lines, targets, strict=True) if target]


class Tag(NamedTuple):
    """An opening or a closing tag."""

    line: int
    """The line it starts on, counted from 1."""

    name: str
    """Its name in lower case."""

    is_closing: bool

    is_alone: bool
    """Whether its line has nothing but tags and comments."""


def tags(text: str) -> list[Tag]:
    """Return every tag outside code and comments that has, or should have, a partner."""
    source = _without_comments(text, code_spans=True)
    found = [
        match
        for match in _ANY_TAG.finditer(source)
        if not match[0].endswith("/>") and not _VOID_TAG.fullmatch(match[2].lower())
    ]
    lines = text.split("\n")
    numbers = _lines_at(text, (match.start() for match in found))
    alone = {number for number in set(numbers) if _ONLY_TAGS.fullmatch(lines[number - 1])}
    return [
        Tag(number, match[2].lower(), match[1] == "/", number in alone)
        for number, match in zip(numbers, found, strict=True)
    ]


def link_definitions(text: str) -> set[int]:
    """Return the number of every line that belongs to a link reference definition."""
    source = _without_comments(text, code_spans=False)
    found = list(_LINK_DEFINITION.finditer(source))
    first = _lines_at(source, (match.start() for match in found))
    last = _lines_at(source, (match.end() for match in found))
    return {n for start, end in zip(first, last, strict=True) for n in range(start, end + 1)}


def anchors(text: str) -> set[str] | None:
    """Return the :func:`anchor_key` of every anchor a link can name: headings and explicit ids.

    None when hosts may read a heading in more ways than are compared, or the page shows another
    file too, because nothing then proves that an anchor is missing. For the same reason a line
    counts as a heading in doubt.
    """
    if _INCLUDE.search(text) or (_PLAIN_MODULE.search(text) and not _BOX_END.search(text)):
        return None
    # What was read as front matter may be text below a thematic break.
    front = _front_matter(text)
    parts = (text, front)
    # Unless it starts with a key: no page shows "description: Use <skill_name>" as a heading that
    # somebody links to, and a skill with it would never be judged.
    is_yaml = _YAML_KEY.match(front) is not None
    titles = [(title, False) for title in _headings(text)]
    titles += [(title, is_yaml) for title in _headings(front)]
    found: set[str] = set()
    repeats: dict[str, int] = {}
    for title, may_be_doubtful in titles:
        keys = _heading_keys(title)
        if keys is None and not may_be_doubtful:
            return None
        for base in keys or ():
            if base in found and _COUNTED.search(title):
                return None
            key = base
            while key in found or not key:  # a heading without a letter gets only a number
                repeats[base] = repeats.get(base, 0) + 1
                key = f"{base}{repeats[base]}"
            found.add(key)
    for part in parts:
        source = masked(part, code_spans=True, html=True)
        for explicit in (_HTML_ID, _ATTRIBUTES, _MYST_TARGET):
            found |= {anchor_key(match[1]) for match in explicit.finditer(source)}
    # In the raw text, because the body of a directive is a block of code.
    options = {anchor_key(match[1]) for match in _MYST_OPTION.finditer(text)}
    found |= options | {f"equation{key}" for key in options}  # Sphinx writes a formula's so
    return found - {""}


def is_for_paths(text: str) -> bool:
    """Return whether the front matter of a rules file has ``paths``, so that it waits for them."""
    return _PATHS_KEY.search(_front_matter(text)) is not None


def anchor_key(name: str) -> str:
    """Return the letters and digits of a heading, an id or a link's fragment, in lower case.

    Hosts write the anchor of one heading differently in punctuation, spaces, emoji, accents and
    vowel marks, so only what they agree on can prove that an anchor is missing.
    """
    # Python writes a sigma at the end of a word in its final form, GitHub and Pandoc do not.
    letters = _decomposed(name.lower().replace("\u03c2", "\u03c3"), "NFD")
    return "".join(char for char in letters if char.isalpha() or char.isdecimal())


def heading(content: str) -> str | None:
    """Return the title of a ``#`` heading, given its line without indentation; else None."""
    match = _ATX.fullmatch(content)
    if match is None:
        return None
    title = match[1] or ""
    bare = title.rstrip("#")  # closing hashes count as such only after a space
    return bare.rstrip() if not bare or bare[-1] in " \t" else title


def is_bare_markup(text: str) -> bool:
    """Return whether a rule's text holds only comments, tags, imports and link definitions.

    The markers of nested items and quotations around them do not count, but do not suffice either.
    """
    unmarked = _OUTER_MARKS.sub("", text).strip()
    # As written too: a ">" at the start of a line may also be the end of a tag.
    return unmarked != "" and any(
        all(map(_holds_only_markup, re.split(r"\n{2,}", form))) for form in (unmarked, text.strip())
    )


def strip_emphasis(text: str) -> str:
    """Return ``text`` without its paired ``*`` and ``_`` markers; inline code stays as it is."""
    outside, spans = cut_code(text)
    kept = list(outside)
    for pair in emphasis_pairs(outside):
        for position in pair:
            kept[position] = ""
    return put_back("".join(kept), spans)


def emphasis_pairs(text: str, closing: Container[int] = ()) -> Iterator[tuple[int, int]]:
    """Yield the positions of each paired marker, by CommonMark's rules for what opens and closes.

    The runs of markers that start at a position in ``closing`` may only close.
    """
    opened: dict[str, list[tuple[int, int, bool]]] = {"*": [], "_": []}
    for run in _EMPHASIS.finditer(text):
        mark = run[0][0]
        if mark == "\\":
            continue
        start, end = run.span()
        opens, closes = _flanks(text, start, end)
        opens = opens and start not in closing
        openers, others = opened[mark], opened["_" if mark == "*" else "*"]
        while closes and start < end and openers:
            first, last, both = openers[-1]
            # CommonMark's rule of three: it keeps the ** and * of a glob from pairing up.
            if (both or opens) and (last - first + end - start) % 3 == 0 and (end - start) % 3:
                break
            openers.pop()
            width = min(last - first, end - start)
            yield from ((last - 1 - n, start + n) for n in range(width))
            start += width
            if first < last - width:
                openers.append((first, last - width, both))
            while others and others[-1][0] > first:
                others.pop()
        if opens and start < end:
            openers.append((start, end, closes))


def cut_code(text: str, *, comments: bool = False) -> tuple[str, list[str]]:
    """Return ``text`` with each inline code span reduced to one NUL, and the spans.

    ``comments`` cuts out the comments as well.
    """
    text = text.replace("\0", "\ufffd")
    outside = []
    spans = []
    position = 0
    for start, end, width in _spans(text):
        if not width and not comments:
            continue
        outside.append(text[position:start])
        spans.append(text[start:end])
        position = end
    outside.append(text[position:])
    return "\0".join(outside), spans


def put_back(text: str, spans: list[str]) -> str:
    """Return ``text`` with the spans in place of its NULs, of which it kept every one."""
    return "".join(part + span for part, span in zip_longest(text.split("\0"), spans, fillvalue=""))


def target_path(source: str, target: str) -> str | None:
    """Return the path a target written in the file ``source`` names, both relative to the root.

    None when the target is absolute, in the home directory or outside the root. A colon (a drive, a
    scheme) or a backslash is refused too: Windows would read either as a way out of the root.
    """
    if target.startswith(("/", "~")) or ":" in target or "\\" in target:
        return None
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    return None if path == ".." or path.startswith("../") else path


def may_interrupt(marker: str) -> bool:
    """Return whether a list marker starts an item right below a line of a paragraph."""
    number = re.match("[0-9]+", marker)
    return number is None or int(number[0]) == 1


def fence_end(fence: str) -> re.Pattern[str]:
    """Return the pattern of a line that closes the code block opened by ``fence``."""
    return re.compile(rf"^ {{0,3}}{fence[0]}{{{len(fence)},}}$")


class _Line(NamedTuple):
    text: str
    region: Region
    content: str = ""  # without indentation and the markers of quotations and list items
    continues: bool = False  # whether it goes on with the paragraph of the line above
    opens_item: bool = False
    is_fence: bool = False  # whether it opens or closes a block of code


def _scan(text: str) -> Iterator[_Line]:
    """Yield every line with what it belongs to."""
    lines = text.split("\n")
    body = _front_matter_end(lines)
    for line in lines[:body]:
        yield _Line(line, Region.FRONT_MATTER)
    scanner = _Scanner()
    for line in lines[body:]:
        yield scanner.read(line)


class _Scanner:
    """The blocks that are open after a line, nested as in CommonMark.

    It departs from CommonMark in one way: a fence or a comment counts inside an HTML block too.
    Guidance wraps examples in tags, and a blank line in such an example would otherwise turn the
    rest of the file inside out.
    """

    def __init__(self) -> None:
        # The width of each list item's indentation and marker; 0 stands for a quotation.
        self._containers: list[int] = []
        self._quotations: list[int] = []  # their places in that list
        self._in_paragraph = False
        self._in_html = False  # in a block that ends at a blank line
        # Tells whether the open fence, comment or <pre> ends in the rest of a line.
        self._end: Callable[[str], object] | None = None
        self._region = Region.TEXT  # up to that end

    def read(self, text: str) -> _Line:
        line = text.expandtabs(4).rstrip()
        depth, position = self._continued(line)
        if depth < len(self._containers):
            self._end = None
            self._in_html = False
        if self._end:
            ends = bool(self._end(line[position:]))
            if ends:
                self._end = None
            return _Line(text, self._region, is_fence=ends)
        opens_item = False
        if not self._in_html:
            depth, position, opens_item = self._open_containers(line, depth, position)
        content = line[position:].lstrip(" ")
        region, continues = self._leaf(content, len(line) - position - len(content), depth)
        return _Line(text, region, content, continues, opens_item, self._end is not None)

    def _continued(self, line: str) -> tuple[int, int]:
        """Return how many containers go on in ``line``, and where their content starts."""
        position = quotations = 0
        indent = _indent(line, 0)
        for depth, width in enumerate(self._containers):
            if position + indent == len(line):  # a blank line ends a quotation, but no list item
                # Looked up, because thousands of such lines may follow thousands of markers.
                if quotations < len(self._quotations):
                    return self._quotations[quotations], position
                break
            if width and indent >= width:
                position += width
                indent -= width
            elif not width and indent < CODE_INDENT and line[position + indent] == ">":
                quotations += 1
                position = _behind_quotation_mark(line, position + indent)
                indent = _indent(line, position)
            else:
                return depth, position
        return len(self._containers), position

    def _open_containers(self, line: str, depth: int, position: int) -> tuple[int, int, bool]:
        """Open what starts in ``line``; return the new depth and position, and if an item did."""
        opens_item = False
        marker = ""
        interrupts = self._in_paragraph and depth == len(self._containers)
        while (indent := _indent(line, position)) < CODE_INDENT and position + indent < len(line):
            first = position + indent
            if line[first] == ">":
                width = 0
                marker = ""
                position = _behind_quotation_mark(line, first)
            else:
                item = _ITEM_START.match(line, first)
                if not item or (interrupts and not (item[2] and may_interrupt(item[1]))):
                    break
                # Behind an equal marker the answer is the same, and a long line full of them slow.
                if item[1] != marker and THEMATIC_BREAK.fullmatch(line, first):
                    break
                marker = item[1]
                spaces = len(item[2] or "")
                width = indent + len(marker) + (spaces if spaces <= CODE_INDENT else 1)
                width += not spaces  # an empty item
                position += width
                opens_item = True
            self._close(depth)
            if not width:
                self._quotations.append(depth)
            self._containers.append(width)
            depth += 1
            interrupts = self._in_paragraph = False
        return depth, position, opens_item

    def _leaf(self, content: str, indent: int, depth: int) -> tuple[Region, bool]:
        """Return the region of a line's content, and whether it goes on with a paragraph."""
        in_paragraph, self._in_paragraph = self._in_paragraph, False
        in_html, self._in_html = self._in_html, False
        is_deep = indent >= CODE_INDENT
        is_underline = depth == len(self._containers) and SETEXT.fullmatch(content)
        if in_paragraph and content and (is_deep or is_underline):
            self._in_paragraph = is_deep
            return Region.TEXT, True
        if not is_deep and self._opens_raw(content):
            self._in_html = in_html
            self._close(depth)
            return self._region, False
        opens_html = _BLOCK_TAG.match(content) or (
            not in_paragraph and _WHOLE_TAG.fullmatch(content)
        )
        if content and (in_html or (opens_html and not is_deep)):
            self._in_html = True
            self._close(depth)
            return Region.HTML, False
        is_block = heading(content) is not None or THEMATIC_BREAK.fullmatch(content)
        if in_paragraph and content and not is_block:
            self._in_paragraph = True  # even without the marks of its containers
            return Region.TEXT, True
        self._close(depth)
        if content and is_deep:
            return Region.CODE, False
        self._in_paragraph = bool(content) and not is_block
        return Region.TEXT, False

    def _opens_raw(self, content: str) -> bool:
        """Open a fence, a comment or a tag like <pre>, whose end is written out."""
        if fence := FENCE.match(content):
            self._region, self._end = Region.CODE, fence_end(fence[0]).search
        elif content.startswith("<!--"):
            self._region = Region.COMMENT
            self._end = None if _ends_comment(content) else _ends_comment
        elif _RAW_TAG.match(content):
            self._region = Region.HTML
            self._end = None if _RAW_TAG_END.search(content) else _RAW_TAG_END.search
        else:
            return False
        return True

    def _close(self, depth: int) -> None:
        """Close every container below the first ``depth``."""
        del self._containers[depth:]
        while self._quotations and self._quotations[-1] >= depth:
            self._quotations.pop()


def _ends_comment(line: str) -> bool:
    # Not at "--!>": a browser ends the comment there, but CommonMark goes on with the block.
    return "-->" in line


def _indent(line: str, position: int) -> int:
    """Return how many spaces follow ``position``."""
    end = position
    while line[end : end + 1] == " ":
        end += 1
    return end - position


def _behind_quotation_mark(line: str, position: int) -> int:
    """Return where the content behind the ``>`` at ``position`` starts."""
    return position + (2 if line[position + 1 : position + 2] == " " else 1)


def _front_matter_end(lines: list[str]) -> int:
    """Return the number of the line that closes the front matter, 0 without one."""
    if lines[0].rstrip() != "---":
        return 0
    return next((n for n, line in enumerate(lines[1:], start=2) if line.rstrip() == "---"), 0)


def _front_matter(text: str) -> str:
    """Return the front matter with the line that closes it, empty without one."""
    lines = text.split("\n")
    return "\n".join(lines[1 : _front_matter_end(lines)])


def _blocks(text: str, *, html: bool) -> Iterator[str]:
    """Yield the lines of each paragraph or table row together, and every other line on its own.

    A stray backtick thus spoils only its own block. Lines outside the text regions are blanked;
    ``html`` keeps those of HTML blocks, and of comments, which may have a tag beside them.
    """
    kept = {Region.TEXT, Region.HTML, Region.COMMENT} if html else {Region.TEXT}
    block: list[str] = []
    for line in _scan(text):
        if block and (not line.continues or line.content.startswith("|")):
            yield "\n".join(block)
            block = []
        block.append(line.text if line.region in kept else " " * len(line.text))
    yield "\n".join(block)


def _masked_blocks(text: str, *, code_spans: bool, html: bool) -> Iterator[str]:
    """Yield the same blocks with their comments blanked, and with ``code_spans`` their code."""
    for block in _blocks(text, html=html):
        parts = []
        position = 0
        for start, end, width in _spans(block):
            if code_spans or not width:
                parts += [block[position:start], _NOT_NEWLINE.sub(" ", block[start:end])]
                position = end
        yield "".join([*parts, block[position:]])


def _without_comments(text: str, *, code_spans: bool) -> str:
    """Return ``text`` masked with its HTML kept, and comments of several lines blanked as well."""
    lines = masked(text, code_spans=code_spans, html=True).split("\n")
    for number, line in enumerate(_scan(text)):
        # Only a line that opens a comment has content here. One that ends on its line is masked.
        if line.region is Region.COMMENT and (line.is_fence or not line.content):
            goes_on = line.content or not line.is_fence
            end = len(line.text) if goes_on else line.text.index("-->") + 3
            lines[number] = " " * end + lines[number][end:]
    return "\n".join(lines)


def _spans(block: str) -> Iterator[tuple[int, int, int]]:
    """Yield start, end and delimiter width of every inline code span; a comment has width 0."""
    starts = [match.span() for match in _SPAN_START.finditer(block)]
    closers: dict[int, list[int]] = {}  # width -> starts, the next one last
    for start, end in reversed(starts):
        if block[start] == "`":
            closers.setdefault(end - start, []).append(start)
    last_comment_end = block.rfind("-->")
    position = 0
    for start, end in starts:
        if start < position:
            continue
        if block[start] == "<":
            if start + 2 <= last_comment_end and not _is_escaped(block, start):
                position = block.index("-->", start + 2) + 3
                yield start, position, 0
            continue
        opening = start + _is_escaped(block, start)
        width = end - opening
        candidates = closers.get(width, [])
        while candidates and candidates[-1] < end:
            candidates.pop()
        if candidates:
            position = candidates[-1] + width
            yield opening, position, width


def _holds_only_markup(paragraph: str) -> bool:
    position = 0
    while piece := _BARE_PIECE.match(paragraph, position):
        position = piece.end()
    return position == len(paragraph)


def _is_escaped(text: str, position: int) -> bool:
    first = position
    while first and text[first - 1] == "\\":
        first -= 1
    return (position - first) % 2 == 1


def _lines_at(text: str, positions: Iterable[int]) -> list[int]:
    """Return the line number of each position."""
    breaks = [match.start() for match in re.finditer("\n", text)]
    return [bisect_left(breaks, position) + 1 for position in positions]


def _block_links(block: str) -> Iterator[tuple[int, str]]:
    """Yield the line within ``block``, counted from 0, and the target of every inline link."""
    # A regular expression for the whole link would rescan the rest of the block at every "[".
    opened: list[tuple[int, bool]] = []  # line, whether it is an image
    outer = 0  # the first of them that hold a link already, so they are none themselves
    line = end = 0
    for token in _BRACKET.finditer(block):
        if token[0] in {"\n", "\\\n"}:
            line += 1
        elif token.start() < end:  # in the target of the link before
            continue
        elif token[0] in {"[", "!["}:
            opened.append((line, token[0] == "!["))
        elif token[0] == "]" and opened:
            start, is_image = opened.pop()
            target = _TARGET.match(block, token.end())
            is_link = target and not is_image and len(opened) >= outer
            outer = len(opened) if is_link else min(outer, len(opened))
            if target:
                end = target.end()
                if is_link and line - start <= 1:
                    yield start, _unescape(target["angled"] or target["bare"] or "")


def _unescape(target: str) -> str:
    return _ESCAPED.sub(lambda match: match[1] or html.unescape(match[0]), target)


def _headings(text: str) -> Iterator[str]:
    """Yield the raw title of every heading, also of those inside a list or a quotation."""
    paragraph: list[str] = []
    for line in _scan(text):
        if not line.continues:
            paragraph = []
        if line.region not in {Region.TEXT, Region.HTML}:
            continue
        if (title := heading(line.content)) is not None:
            yield title
        elif line.content.startswith("#"):
            title = line.content.lstrip("#")  # a heading for Python-Markdown, which needs no space
            # An accidental one is left out when in doubt: nobody links to its anchor.
            if not _ACCIDENTAL.match(line.content) or _heading_keys(title) is not None:
                yield title
        if paragraph and SETEXT.fullmatch(line.content):
            yield "\n".join(paragraph)
            paragraph = []
        else:
            paragraph.append(line.content)
    for match in _HTML_HEADING.finditer(masked(text, code_spans=False, html=True)):
        yield match[1]


def _heading_keys(title: str) -> Iterable[str] | None:
    """Return the keys that a heading may have, None when hosts may read it in other ways too.

    Repeats are not numbered yet.
    """
    outside, spans = cut_code(title)
    bare = _TRAILING_ID.sub("", outside)
    shown = _as_shown(bare)
    if shown is None:
        return None
    # Some hosts take the id block for text, some all markup.
    names = (shown, shown + outside[len(bare) :], bare, outside)
    readings = [put_back(name, spans) for name in names]
    lowered = [reading.lower() for reading in readings]
    # Python-Markdown and docutils drop what is not ASCII; of a title in another script nothing is
    # left. Docutils first replaces some letters.
    in_ascii = [
        _decomposed(name, "NFKD").encode("ascii", "ignore").decode()
        for name in (*lowered, *(name.translate(_DOCUTILS_LETTERS) for name in lowered))
    ]
    keys = [*map(anchor_key, readings), *filter(None, map(anchor_key, in_ascii))]
    # Pandoc and docutils start an anchor at the first letter.
    return dict.fromkeys([*keys, *filter(None, (_LEADING_DIGITS.sub("", key) for key in keys))])


def _as_shown(text: str) -> str | None:
    """Return a heading's text outside code as a page shows it, None when hosts differ on that."""
    uncommented = _COMMENT.sub("", text)
    untagged = _TAG.sub("", uncommented)
    addressed = _AUTOLINK.sub(r"\1", untagged)
    unlinked = _LINK.sub(r"\1", addressed)
    shown = _ENTITY.sub(lambda match: html.unescape(match[0]), unlinked)
    # Some hosts show comments or tags as text. With one kind of markup that is the heading as
    # written; with two it would be a reading of its own.
    kinds = (text != uncommented) + (uncommented != untagged) + (addressed != shown)
    is_doubtful = kinds > 1 or _ESCAPED_MARKUP.search(text) or _DOUBTFUL.search(unlinked)
    return None if is_doubtful else shown


def _decomposed(text: str, form: Literal["NFD", "NFKD"]) -> str:
    """Return ``text`` with every character taken apart into its letter and its marks."""
    if text.isascii():  # has nothing to take apart
        return text
    # One by one: normalising a long run of alternating marks at once takes quadratic time in some
    # Python releases, such as 3.11.9.
    return "".join(unicodedata.normalize(form, char) for char in text)


def _flanks(text: str, start: int, end: int) -> tuple[bool, bool]:
    """Return whether the run of markers at ``start:end`` may open and may close emphasis."""
    before = text[start - 1] if start else " "
    after = text[end] if end < len(text) else " "
    left = not after.isspace() and (after.isalnum() or not before.isalnum())
    right = not before.isspace() and (before.isalnum() or not after.isalnum())
    if text[start] == "*":
        return left, right
    return left and not before.isalnum(), right and not after.isalnum()
