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
from black_temple._setup.markdown import cut_code, put_back, strip_emphasis
from black_temple._setup.rules import blocks, normalise, outline, split

if TYPE_CHECKING:
    from collections.abc import Iterable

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
_IS_CODE = re.compile(r"[/=]|^[@*]|[\w*]\.\w|[\w-]\*+[\w-]")
# Here a star ends emphasis or is one of a glob, as in "src/*, lib/*" and "Bash(a:*), Bash(b:*)".
# Markdown would let the first one start emphasis that the second one ends.
_NO_START = re.compile(r"""(?<=[^\s*])(?=\*+(?:[,:;!?)\]}|]|[."'](?!\w)))""")
_LETTER = "\u3164"  # a letter that no text needs; behind a letter such a star cannot start emphasis


def _quiet(block: str) -> str:
    """Return a paragraph without emphasis; code, comments, link targets and tags stay as written.

    Code is also what looks like it without backticks: a path, a glob, an assignment, a product.
    """
    if any(mark in block for mark in ("\0", "\x01", _LETTER)):  # they mark places in the text
        return block
    kept: list[str] = []

    def cut(match: re.Match[str]) -> str:
        piece = match[0]
        if match["word"]:
            piece = piece.rstrip(_AROUND_CODE) if piece[0] == "*" else piece.strip(_AROUND_CODE)
            if not _IS_CODE.search(piece):
                return match[0]
        kept.append(piece)
        return match[0].replace(piece, "\x01", 1)

    outside, spans = cut_code(block, comments=True)
    marked = _NO_START.sub(_LETTER, _KEPT.sub(cut, outside))
    plain = _in_lower_case(strip_emphasis(marked).replace(_LETTER, ""))
    return put_back(put_back(plain.replace("\x01", "\0"), kept), spans)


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
    """Return each line of a rule's text before and after, none when the rule has no emphasis."""
    changes: list[tuple[str, str]] = []
    for block, is_code in blocks(text):
        after = block if is_code else _quiet(block)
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
