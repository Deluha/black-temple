"""The operator that takes the emphasis out of a rule and leaves what it says."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from black_temple._mutate.contract import (
    Operator,
    Target,
    each_rule,
    find_rule,
    first_sound,
    layout,
)
from black_temple._setup.markdown import cut_code, emphasis_pairs, put_back
from black_temple._setup.rules import blocks, normalise, outline, split

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

# What gives an instruction its force, and the labels that announce one. Any other word in capitals
# may be a name or an abbreviation.
_LOUD = (
    r"MUST|NEVER|ALWAYS|DON['\u2019]T|DO|NOT|ONLY|SHOULD|SHALL"
    r"|IMPORTANT|CRITICAL|REQUIRED|MANDATORY|WARNING"
)
# A loud word is no part of a name, as in READ-ONLY, and no type of an alert, as in [!WARNING].
_TOKEN = re.compile(
    rf"(?P<loud>(?<![\w!\\-])(?:{_LOUD})(?![\w-]|['\u2019]\w))|(?P<end>[.!?|])|[^\W_]+|\x01"
)
_KEPT = re.compile(
    r"""\0  # inline code, or a comment
    | ^<!--.*  # a comment in an item whose end is not in the rule's text
    | (?<=\])\([^()]*+(?:\([^()]*+\)[^()]*+)*+\)  # the target of a link
    | </?[A-Za-z][^<>]*>
    | (?<!\w)__[a-z][a-z0-9_]*__(?!\w)  # a name of Python, such as __all__
    | (?<!\*)\*\.\[[^\[\]\s]*+\]\w*+  # a glob such as *.[oa]
    # Maybe a path, a glob or an assignment, whose value may be in quotes. Of the stars in front of
    # it only those of a glob belong to it: "*.lock", "*-test" and "**/test", but not "**.env**".
    | (?P<word> (?: (?<!\*)\*++(?=/) | (?<!\*)\*(?=[.-]\w|\.\{|_\w++\.\w) | [\w~@/%+\#&=$-] )
      [\w.*~@:/%+\#?&=$,;!{}-]*+ (?: (?<==) (?: "[^"\n]*" | '[^'\n]*' ) )? )""",
    re.VERBOSE | re.MULTILINE,
)
_AROUND_CODE = "*_.,:;!?"
# Stars between letters count in ASCII only: a script without spaces has emphasis there.
_IS_CODE = re.compile(r"[/=]|^[@*]|[\w*]\.\w|[A-Za-z0-9_-]\*+[A-Za-z0-9_-]")
# The markers of such a word that are a glob's for certain, so they pair with nothing.
_GLOB = re.compile(r"^\*[*_]*|(?<=/)\*+(?=[/.])")
# Here a star ends emphasis or is one of a glob, as in "src/*, lib/*" and "Bash(a:*), Bash(b:*)".
# Markdown would let the first one start emphasis that the second one ends. After a space, as in
# "git push *", a quote behind the star has to be a closing one.
_NO_START = re.compile(
    r"""(?<=[^\s*\\])\*++(?=[,:;!?)\]}|]|[."'](?!\w))
    | (?<=\s)\*(?=[,;)\]}|]|["'](?=[\s,;:)\]}|]|$|[.!?](?!\w)|[*_]++(?!["'])))""",
    re.VERBOSE,
)
# Markers without a partner that are no emphasis: escaped, inside a name or alone as in "2 * 3".
_LITERAL = re.compile(
    r"""\\[*_] | (?<=\w)_+(?=\w)
    | (?<![^\s(\[|])[*_]++(?![^\s)\]|"'.,:;!?]) | (?<=["'])[*_]++(?=["'])""",
    re.VERBOSE,
)
# The same where no pair goes: the end of a glob, and the start or the end of a private name.
_ANY_GLOB_END = re.compile(r"(?<=\w)_?\*(?![\w*])|(?<=[\x01/:.-])\*++(?!\w)")
_PRIVATE = re.compile(r"(?<![\w*])_{1,2}(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])_{1,2}(?![\w*])")
# The same beside a pair that goes: what cannot be the end of emphasis around plain words.
_GLOB_END = re.compile(r"(?:(?<=[/-])|(?<=\w)_)\*++(?!\w)|(?<=[\w\x01]:)\*(?=[)\]])")
_CUT = "\x01"  # stands for a character that is no emphasis; Markdown takes it for punctuation


def _quiet(block: str) -> str | None:
    """Return a paragraph without emphasis; code, comments, link targets and tags stay as written.

    Code is also what looks like it without backticks: a path, a glob, an assignment, a product.
    None when emphasis outside of these would stay or move to other words, or may do so.
    """
    if "\0" in block:  # it marks places in the text
        return block
    outside, spans = cut_code(block, comments=True)
    # Of equal length, so that a position means the same in each: without what is kept, and
    # without the markers that are a glob's for certain.
    bare, read = list(outside), list(outside)
    for match in _KEPT.finditer(outside):
        piece, start = match[0], match.start()
        glob = _CUT * len(piece)
        if match["word"]:
            piece = piece.rstrip(_AROUND_CODE) if piece[0] == "*" else piece.strip(_AROUND_CODE)
            if not _IS_CODE.search(piece):
                continue
            start += match[0].index(piece)
            glob = _GLOB.sub(lambda stars: _CUT * len(stars[0]), piece)
        span = slice(start, start + len(piece))
        bare[span], read[span] = _CUT * len(piece), glob
    gone = {position for pair in _pairs(bare) for position in pair}
    left = [position for position in range(len(outside)) if position not in gone]
    if len(gone) < read.count("*") + read.count("_") and (
        _pairs_up_anew(bare, read, left) or _leaves_emphasis(outside, bare, gone)
    ):
        return None
    plain = _in_lower_case("".join(bare[position] for position in left))
    shown = (
        outside[position] if char == _CUT else char
        for position, char in zip(left, plain, strict=True)
    )
    return put_back("".join(shown), spans)


def _pairs(chars: list[str]) -> Iterator[tuple[int, int]]:
    """Yield the positions of paired markers, without emphasis that only a glob's star starts."""
    text = "".join(chars)
    return emphasis_pairs(text, {match.start() for match in _NO_START.finditer(text)})


def _pairs_up_anew(bare: list[str], read: list[str], left: list[int]) -> bool:
    """Tell whether markers that are left over become a pair that they were not before.

    A kept word may hold one marker of a pair, as ``*pre*-commit`` does. Then the other one stays
    too, or the two halves pair up with others.
    """
    within = {pair for pair in _pairs(read) if all(bare[end] == _CUT for end in pair)}
    pairs = _pairs([read[position] for position in left])
    return any((left[first], left[last]) not in within for first, last in pairs)


def _leaves_emphasis(outside: str, bare: list[str], gone: set[int]) -> bool:
    """Tell whether a marker that is neither kept nor removed may be one of emphasis.

    Markdown pairs no markers in ``**a****b**``, and takes the star of a glob for the end of the
    emphasis around it. So a marker that is left over is a glob's only where it looks like one and
    no pair ends like a glob.
    """
    text = "".join(
        "\x02" if position in gone else outside[position] if outside[position] in "/-" else char
        for position, char in enumerate(bare)
    )
    text = _LITERAL.sub("", text)
    if not any(outside[position] == "_" for position in gone):
        text = _PRIVATE.sub("", text)
    if not gone:
        text = _ANY_GLOB_END.sub("", text)
    elif not any(
        outside[position - 1] in "/_-"
        or (outside[position - 1] in ".:\"'(" and position + 1 not in gone)  # one star, no bold
        for position in gone
        if position
    ):
        text = _GLOB_END.sub("", text)
    return "*" in text or "_" in text


def _in_lower_case(text: str) -> str:
    """Return ``text`` with its loud words in lower case, but for the capital of a sentence."""
    starts_sentence = True

    def lower(match: re.Match[str]) -> str:
        nonlocal starts_sentence
        was_start, starts_sentence = starts_sentence, match["end"] is not None
        if match["loud"] is None:
            return match[0]
        return match[0].capitalize() if was_start else match[0].lower()

    return _TOKEN.sub(lower, text)


def _changes(text: str) -> list[tuple[str, str]]:
    """Return each line of a rule's text before and after, none when it cannot lose its emphasis."""
    changes: list[tuple[str, str]] = []
    for block, is_code in blocks(text):
        after = block if is_code else _quiet(block)
        if after is None:
            return []
        changes += zip(block.split("\n"), after.split("\n"), strict=True)
    result = _replaced(text, changes)
    # What is left can read differently: "**1.** a" would become an item of a list.
    is_same = normalise(result).casefold() == normalise(text).casefold()
    return changes if is_same and result != text else []


def _replaced(text: str, changes: Iterable[tuple[str, str]]) -> str:
    """Return ``text`` with each line replaced, whatever markers and indentation are around it."""
    parts = []
    position = 0
    for before, after in changes:
        start = text.index(before, position)
        parts += [text[position:start], after]
        position = start + len(before)
    return "".join([*parts, text[position:]])


def _emphatic(path: str, text: str) -> list[Target]:
    rules = split(path, text)
    return [t for t, r in zip(each_rule(path, text), rules, strict=True) if _changes(r.text)]


def _weaken_rule(text: str, target: Target) -> str | None:
    sections = outline(target.path, text)
    placed = find_rule(sections, target)
    changes = _changes(placed.rule.text) if placed else []
    if placed is None or not changes:
        return None
    expected = layout(text, sections)
    section = next(n for n, section in enumerate(sections) if placed in section.rules)
    expected.sections[section][1][sections[section].rules.index(placed)] = _replaced(
        placed.rule.text, changes
    )
    lines = text.split("\n")
    span = slice(placed.rule.line - 1, placed.last)
    lines[span] = [_replaced("\n".join(lines[span]), changes)]
    return first_sound(target.path, ["\n".join(lines)], expected)


WEAKEN_RULE = Operator("weaken-rule", "takes the emphasis out of one rule", _emphatic, _weaken_rule)
