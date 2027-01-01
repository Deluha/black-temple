"""The rule model: what counts as a rule, where it starts, and what keeps its identifier."""

from __future__ import annotations

import re
from functools import partial
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from black_temple._setup.rules import Rule, normalise, outline, split

if TYPE_CHECKING:
    from collections.abc import Callable

R4 = "**R4** No files the user didn't ask for; every test lives under `tests/`."
LINES = (
    *("", "", "a", "b *c*", "- a", "  - b", "  c", "-", "1. a", "2. b", "    d", "# h", "==="),
    *("---", "***", "a | b", "|--|--|", "| 1 | 2 |", "```", "~~~", "- ```", "> q", "<!-- x"),
    *("-->", "`", "\t- e", "\0", "\u2028"),
)
CHARACTERS = "ab -*_`~#|<>!:1.\té\u2028"
MARKDOWN = st.lists(
    st.sampled_from(LINES) | st.text(alphabet=CHARACTERS, max_size=8), max_size=14
).map("\n".join)
WORDS = st.text(alphabet="abcdefg ", min_size=1, max_size=12).filter(str.strip)


def texts(text: str) -> list[str]:
    return [rule.text for rule in split("CLAUDE.md", text)]


def identifier(text: str) -> str:
    (rule,) = split("CLAUDE.md", text)
    return rule.id


def test_a_rule_knows_its_place() -> None:
    text = f"---\nname: x\n---\nIntro.\n\n# One\n## Hard *rules* ##\n\n- {R4}\n- b\n\nTwo\n===\nc"
    rules = split("CLAUDE.md", text)
    assert rules[1] == Rule("CLAUDE.md#af818af190", "CLAUDE.md", 9, "Hard *rules*", R4)
    assert [(rule.line, rule.heading, rule.text) for rule in rules] == [
        (4, "", "Intro."),
        (9, "Hard *rules*", R4),
        (10, "Hard *rules*", "b"),
        (14, "Two", "c"),
    ]


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("a\nb\n\nc", ["a\nb", "c"]),
        ("a\n    b", ["a\nb"]),
        ("a\n# h\nb\n***\nc\n- d", ["a", "b", "c", "d"]),
        ("> a\n> b", ["> a\n> b"]),
        ("a\n<!-- x\ny -->\nb", ["a", "b"]),
        ("#a\n####### b", ["#a\n####### b"]),
    ],
    ids=["blank-line", "indented-line", "other-blocks", "quotation", "comment", "no-heading"],
)
def test_a_paragraph_is_a_rule(text: str, rules: list[str]) -> None:
    assert texts(text) == rules


@pytest.mark.parametrize(
    "text",
    [
        "",
        "---\na: 1\n- b\n---",
        "# a\n   ## b\n#",
        "a\nb\n===\nc\n---",
        "***\n- - -\n___",
        "-\n*\n1.",
        "<!-- a\n\n- b\n-->",
        "a | b\n--|--",
        "| a |\n|---|\n|   |",
    ],
    ids=[
        *("empty", "front-matter", "atx", "setext", "breaks", "empty-items", "comment"),
        *("table-header", "empty-row"),
    ],
)
def test_what_is_no_rule(text: str) -> None:
    assert texts(text) == []


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("- a\n* b\n+ c\n1. d\n2) e", ["a", "b", "c", "d", "e"]),
        ("-a\n1234567890. b", ["-a\n1234567890. b"]),
        ("- a\nb\n  c", ["a\nb\nc"]),
        ("- a\n\n  b\n\n\n  c\nd", ["a\n\nb\n\n\nc\nd"]),
        ("- a\n\nb", ["a", "b"]),
        ("- a\n  - b\n    1. c\n  - d\n- e", ["a\n- b\n1. c\n- d", "e"]),
        ("- a\n\n  - b", ["a\n\n- b"]),
        ("- a\n\t- b", ["a\n- b"]),
        ("  - a\n- b", ["a", "b"]),
        ("-\n  a", ["a"]),
        ("- a\n  # b\n  ---\n  | c |\n  |---|\n  | d |", ["a\n# b\n---\n| c |\n|---|\n| d |"]),
        ("- a\n# h\n  b", ["a", "b"]),
        ("- a\n---\nb", ["a", "b"]),
        ("- a\n  <!-- x -->\n  b", ["a\n\nb"]),
        ("- a\n    - b\n\n        - c\n- d", ["a\n- b\n\n- c", "d"]),
        ("1.  a\n\n    b\n\n    - c\n2.  d", ["a\n\nb\n\n- c", "d"]),
    ],
    ids=[
        *("markers", "no-marker", "lazy", "after-blank-lines", "ended", "nested"),
        *("nested-after-blank", "tab", "less-indented", "late-text", "blocks-inside"),
        *("heading-ends", "break-ends", "comment-inside", "deep-after-blank", "wide-marker"),
    ],
)
def test_a_list_item_is_a_rule_with_everything_in_it(text: str, rules: list[str]) -> None:
    assert texts(text) == rules


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        (
            "<important>\n- a\n  - b\n- c\n</important>",
            ["a\n- b", "c\n</important>"],
        ),
        ("<important>\n\n- a\n\n</important>\n- b", ["a", "b"]),
        ("<div>\n# h\n| a |\n|---|\n| 1 |\n</div>", ["1"]),
        ("<pre>\na\n\nb\n</pre>", ["<pre>\na", "b\n</pre>"]),
    ],
    ids=["items", "blank-lines", "heading-and-table", "raw"],
)
def test_text_wrapped_in_a_tag_is_split_like_any_other(text: str, rules: list[str]) -> None:
    assert texts(text) == rules


@pytest.mark.parametrize(
    "text",
    [
        *("- <!-- x -->", "- <!-- x\n  y\n\n  z -->", "- a -->\n- <!-- <!-- x -->"),
        *("- <!-->", "- <b> <!-- x\n  y -->"),
        *("<b>", "</b>", "<br/>", "<!-- x -->\n<b>\n\n</b>", "<a b=\"> c\"\n d='e'>"),
        *("@a.md", "- @a\\ b.md,\n- @c.md", "1. @~/a.md @b.md"),
        *("[a]: b.md", "- [a b]: <c d> 'e'", '[a]:\n  /b(c)\n  "d\n  e"\n[f]: g (h)', "[a]: <>"),
        *("> <b>\n> @a.md", "- <b>\n  - <!-- x -->\n\n  2. @a.md", "- <b> @a.md\n  [a]: b"),
        *("| a | b |\n|---|---|\n| <!-- x --> | <br> |", "a |\n-- |\n@a.md |"),
        *("<details\n  open\n>", '- <div class="x"\n  >', "> <b\n> a>", "<img\n a='b'\n/>"),
        *("- <!-- x\n  y --> <b>", "- <!-- x\n  y --> @a.md\n  </b>"),
    ],
)
def test_a_comment_a_tag_an_import_or_a_link_definition_alone_is_no_rule(text: str) -> None:
    assert [rule for rule in texts(text) if rule != "a -->"] == []


@pytest.mark.parametrize(
    "text",
    [
        *("<!--> b", "<b> b", "b\n</b>", "<b>\nb\n</b>", "a <!-- x -->"),
        *("<a_b>", "< b>", "<https://a.b>", "`<b>`", r"\<b>", "<b", '<a b="c>', "<!DOCTYPE html>"),
        *("@a.md b", "See @a.md", "`@a.md`", "a@b.c", "<b>@a.md", "@", "@!"),
        *("[a]: b c", '[a]: b "c" d', '[a]: b\n"c" d', "[a]: b\nc", "c\n[a]: b", "<b> [a]: b"),
        *("[a]:", "[ ]: b", "[a] : b", "[a[b]: c", r"[a\]: b", "[a]: b(c", "[^1]: b", "[a](b)"),
        *("[!NOTE]", "`[a]: b`", ">", "<!-- x -->\n- a", "<b>\n\nb", "[a]: b\n- c"),
    ],
)
def test_anything_beside_them_is_a_rule_as_written(text: str) -> None:
    assert texts("- " + text.replace("\n", "\n  ")) == [text]


def test_markup_alone_is_a_rule_with_its_code_and_ends_none() -> None:
    assert texts("<b>\n```\n@a.md\n```\n</b>") == ["<b>\n```\n@a.md\n```"]
    assert texts("- @a.md\n\n      <b>") == ["@a.md\n\n      <b>"]
    assert texts("- a\n- <!-- x\n  y -->\n  b <!-- z -->") == ["a", "<!-- x\n\nb <!-- z -->"]
    assert texts("- <!-- x\n\nb") == ["b"]
    assert texts("a\n\n@b.md\n\nc") == ["a", "c"]


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("- <!-- x\n  y --> Run.", ["<!-- x\nRun."]),
        ("- <!-- x\n  y\n\n  z --> Run.\n  b\n- c", ["<!-- x\n\n\nRun.\nb", "c"]),
        ("- a\n\t- b\n\t\t- <!-- x\n\t\t\t--> c", ["a\n- b\n- <!-- x\nc"]),
        ("1. a\n\t2. <!-- x\n\t--> b\n3. c", ["a\n2. <!-- x\n--> b", "c"]),
        ("- <!-- x\n  --> a <!-- y -->\n  <!-- z\n  --> b", ["<!-- x\na <!-- y -->"]),
        ("- <!-- x\ny --> a", ["<!-- x\ny --> a"]),
        ("- <!-- x -->\n  <!-- y --> a\n- b", ["b"]),
    ],
    ids=["item", "lines", "tabs", "end-of-the-item", "next-comment", "lazy-line", "one-line"],
)
def test_text_behind_the_comment_that_starts_an_item_is_kept(text: str, rules: list[str]) -> None:
    assert texts(text) == rules


@pytest.mark.parametrize(
    "row",
    [
        *("[WARN]: | retry", "[FAQ]: | docs/faq.md", "1. | @docs/a.md", "- | @c.md", "@c.md | -"),
        *("<!-- TODO | text", "text | <!-- TODO", "@a.md | b"),
    ],
)
def test_each_cell_of_a_row_is_judged_on_its_own(row: str) -> None:
    assert texts(f"| a | b |\n|---|---|\n| {row} |") == [row]


def test_a_numbered_marker_interrupts_a_paragraph_only_with_one() -> None:
    assert texts("a\n2. b") == ["a\n2. b"]
    assert texts("a\n1. b\n2. c") == ["a", "b", "c"]
    assert texts("a\n- b") == ["a", "b"]
    assert texts("a\n*\n1.") == ["a\n*\n1."]
    assert texts("- a\n2. b") == ["a", "b"]
    assert texts("a\n\n2. b") == ["a", "b"]


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("| a | b |\n|:--|--:|\n| 1 | 2 |\n| `x` |  |", ["1 | 2", "`x` |"]),
        ("a | b\n- | -\n1 | 2\n3", ["1 | 2", "3"]),
        ("| a |\n| - |\n| 1 |\n\n| 2 |", ["1", "| 2 |"]),
        ("| a |\n|---|\n| 1 |\n- b\n\n| c |\n|---|\n| 2 |\n# h", ["1", "b", "2"]),
        ("intro\n| a |\n|---|\n| 1 |", ["intro", "1"]),
        ("a | b\n\nc", ["a | b", "c"]),
        ("a | b\n---", []),
        ("- x\n| a |\n|---|\n| 1 |", ["x\n| a |\n|---|\n| 1 |"]),
        ("a | b\n-- |", ["a | b\n-- |"]),
        ("| a |\n|---|---|\n| 1 | 2 |", ["| a |\n|---|---|\n| 1 | 2 |"]),
        ("| a | b\n---|---\n1 | 2", ["1 | 2"]),
        ("a | b |\n|---|---\n1 | 2", ["1 | 2"]),
        ("a \\| b | c\n--|--\n1 | 2", ["1 | 2"]),
        ("a \\| b\n--|--", ["a \\| b\n--|--"]),
        ("| `a \\| b` |\n|--|\n| 1 |", ["1"]),
        ("a | | b\n--|--|--\n1", ["1"]),
        ("a |\n|", ["a |\n|"]),
        ("a | b\n-- |\n-- |\n1", ["a | b", "1"]),
    ],
    ids=[
        *("outer-pipes", "without", "blank-line-ends", "block-ends", "after-text"),
        *("no-delimiter", "setext-instead", "lazy-in-an-item"),
        *("fewer-delimiters", "more-delimiters", "pipe-before", "pipe-behind"),
        *("escaped-pipe", "only-an-escaped-pipe", "escaped-in-code", "empty-head-cell"),
        *("lone-pipe", "head-below-prose"),
    ],
)
def test_a_table_row_is_a_rule(text: str, rules: list[str]) -> None:
    assert texts(text) == rules


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("a\n```\nx\n\n y\n```\nb", ["a\n```\nx\n\n y\n```", "b"]),
        ("a\n\n\n~~~\nx\n~~~", ["a\n\n\n~~~\nx\n~~~"]),
        ("a\n# h\n```\nx\n```\n\n```\ny\n```\nb", ["a", "```\nx\n```\n\n```\ny\n```", "b"]),
        ("a\n\n***\n```\nx\n```", ["a\n\n```\nx\n```"]),
        ("|a|\n|-|\n|1|\n```\nx\n```", ["1\n```\nx\n```"]),
        ("- a\n  ```\n  x\n  ```\n  b\n- c", ["a\n  ```\n  x\n  ```\nb", "c"]),
        ("- a\n```\nx\n```\nb", ["a\n```\nx\n```", "b"]),
        ("- a\n```\nx\n```\n  b", ["a\n```\nx\n```\nb"]),
        ("- ```sh\n  x\n  ```\n  a", ["```sh\n  x\n  ```\na"]),
        ("a\n\n    x\n\n    - y\n\nb", ["a\n\n    x\n\n    - y", "b"]),
        ("# h\n    x", ["    x"]),
        ("- a\n\n      x\n\n  b\n- c", ["a\n\n      x\n\nb", "c"]),
        ("> ```\n> x\n\nb", ["> ```\n> x", "b"]),
        ("```\n# a\n- b", ["```\n# a\n- b"]),
    ],
    ids=[
        *("after-text", "after-blank-lines", "first-in-section", "after-a-break", "after-a-row"),
        *("in-an-item", "after-an-item", "item-goes-on", "fence-opens-item", "indented"),
        *("indented-first", "indented-in-an-item", "ends-with-its-quotation", "never-closed"),
    ],
)
def test_a_code_block_belongs_to_the_rule_before_it(text: str, rules: list[str]) -> None:
    assert texts(text) == rules


@pytest.mark.parametrize(
    ("text", "normal"),
    [
        ("  **a**\n b\t _c_  ", "a b c"),
        ("e\u0301", "é"),
        ("a\n- b\n* c\n+ - d", "a b c d"),
        ("a\n1. b\n2. c\n\n10) d", "a b c d"),
        ("released in\n2024. Next", "released in 2024. Next"),
        ("a\n1. released in\n2024. Next\n2. b", "a released in 2024. Next b"),
        ("a\n1. b\n\nreleased in\n2024. Next", "a b released in 2024. Next"),
        ("a\n1. b\n- released in\n2024. Next", "a b released in 2024. Next"),
        ("a\n1. b\n- c\n2. d\n1. e\n2. f\n3. g", "a b c d e f g"),
        ("a\n\n4) b\n5) c\n5) d", "a b c d"),
        ("a\n- 1. b\n2. c", "a b c"),
        ("- | - | a", "- | - | a"),
        ("1. | a", "1. | a"),
        ("a\n- | b | c |", "a | b | c |"),
        ("*a\n- b* c", "*a b* c"),
        ("a\n```\n- **b**  c\n```\n- d", "a ``` - **b** c ``` d"),
        ("a\n\n    - **b**\n\n**c**", "a - **b** c"),
        ("a\n      ```\n  - **b**\n      ```\n**c**", "a ``` - **b** ``` c"),
        ("> ```\n> **b**\n> ```\n**c**", "> ``` > **b** > ``` c"),
        ("Do NOT run `a_b  **c**`; see [x](Y.md)!", "Do NOT run `a_b **c**`; see [x](Y.md)!"),
    ],
    ids=[
        "emphasis",
        "nfc",
        "bullets",
        "numbers",
        "wrapped-number",
        "wrapped-in-a-list",
        "wrapped-after-a-list",
        "wrapped-in-a-bullet",
        "outer-list-goes-on",
        "any-start-and-repeated",
        "number-behind-a-bullet",
        "dash-cell",
        "number-cell",
        "table-in-an-item",
        "per-item",
        "fence",
        "indented-code",
        "deep-fence",
        "quoted-fence",
        "kept",
    ],
)
def test_normalise(text: str, normal: str) -> None:
    assert normalise(text) == normal


@pytest.mark.parametrize(
    "text",
    [
        "- R4 No files the user didn't ask for; every test lives under `tests/`.",
        f"* {R4}",
        f"7. {R4}",
        f"# Another heading\n\n{R4}",
        f"- {R4}".replace("files the", "files\n  the").replace("under `", "under\n`"),
        f"- {R4}".replace("every", "_every_"),
    ],
    ids=["emphasis", "marker", "number", "heading", "wrapping", "more-emphasis"],
)
def test_the_identifier_survives_a_change_of_form(text: str) -> None:
    assert identifier(text) == "CLAUDE.md#af818af190"


def test_a_dash_in_the_first_cell_is_part_of_the_identifier() -> None:
    dash, empty = (split("a.md", f"|a|b|\n|-|-|\n| {cell} | x |") for cell in ("-", ""))
    assert dash[0].text == "- | x"
    assert dash[0].id != empty[0].id


def test_the_marker_before_a_fence_is_no_part_of_the_identifier() -> None:
    text = "- a\n  - ```sh\n    x\n    ```"
    assert identifier(text) == identifier(text.replace("  - ```", "  * ```"))


@pytest.mark.parametrize(
    ("old", "new"), [("Run", "run"), (".", "!"), ("`a`", "`b`"), ("`a`", "a"), ("x.md", "y.md")]
)
def test_the_identifier_changes_with_the_content(old: str, new: str) -> None:
    text = "- Run `a`, see [it](x.md)."
    assert identifier(text) != identifier(text.replace(old, new))


def test_identical_rules_are_numbered_in_order() -> None:
    rules = split("CLAUDE.md", f"- {R4}\n- a\n\n# h\n{R4}\n\n1. {R4}")
    same = "CLAUDE.md#af818af190"
    assert [rule.id for rule in rules if rule.text == R4] == [same, f"{same}-2", f"{same}-3"]
    assert split("a/b.md", R4)[0].id == "a/b.md#af818af190"


@given(MARKDOWN | st.text())
def test_any_text_splits_into_ordered_unique_rules(text: str) -> None:
    rules = split("a.md", text)
    lines = [rule.line for rule in rules]
    assert lines == sorted(set(lines))
    assert all(1 <= line <= text.count("\n") + 1 for line in lines)
    assert len({rule.id for rule in rules}) == len(rules)
    assert all(re.fullmatch(r"a\.md#[0-9a-f]{10}(-[0-9]+)?", rule.id) for rule in rules)
    assert all(rule.text.strip() for rule in rules)


@given(
    st.lists(st.tuples(st.sampled_from(["- ", "1. ", ""]), WORDS), min_size=1, max_size=6),
    st.data(),
)
def test_editing_one_rule_leaves_the_others_alone(
    blocks: list[tuple[str, str]], data: st.DataObject
) -> None:
    # The number keeps the rules apart: identical ones are renumbered by design.
    before = [f"{marker}{n} {words.strip()}" for n, (marker, words) in enumerate(blocks)]
    edited = data.draw(st.integers(0, len(blocks) - 1))
    after = before.copy()
    after[edited] += " edited"
    old, new = (split("a.md", "\n\n".join(lines)) for lines in (before, after))
    assert len(old) == len(new) == len(blocks)
    changed = [n for n, (one, two) in enumerate(zip(old, new, strict=True)) if one.id != two.id]
    assert changed == [edited]


@pytest.mark.parametrize(
    "unit",
    [
        *("a", "- ", "1. ", "|", "| ", "-", "- |", "*", "`", "[", "\t", " x", "#", "> ", "<!--"),
        *("a\n", "- a\n", "  - a\n", "-\n", "\n", "a\n\n", "|a|\n|-|\n", "```\n", "a|\n", "=\n"),
        *("- a\n\n  b\n\n", "a\n\n    b\n\n", "2. a\n", "- same rule\n"),
        *("<b>", "<b ", '<b "', "@a ", "@", "  - <!--\n", "<!-- -->", "[a]: b\n", "[a]: b '\n"),
        *("[a", "(", "[a]:\n", "\\|", "  1. a\n"),
        *("@a\\ <b> ", "@a\\ <!--> ", "<!--> ", "<b\n>\n  ", "- <!--\n  --> @a\n"),
    ],
)
def test_a_hostile_file_takes_linear_time(check_linear: Callable[..., None], unit: str) -> None:
    def text(size: int) -> str:
        # The end keeps it from being markup alone, after all of it was read as such.
        return "- " + unit * (size // len(unit)) + "x"

    check_linear(partial(split, "a.md"), text, 200_000)


@pytest.mark.parametrize(
    ("text", "sections"),
    [
        ("", [("", 0, 0, [])]),
        ("a\nb\n\n# h\n- c\n\n  d\n- e", [("", 0, 0, [(1, 2)]), ("h", 4, 4, [(5, 7), (8, 8)])]),
        (
            "# h\na\n# h\n## i ##\nb",
            [("", 0, 0, []), ("h", 1, 1, [(2, 2)]), ("h", 3, 3, []), ("i", 4, 4, [(5, 5)])],
        ),
        ("a\n\nb\nc\n===\nd", [("", 0, 0, [(1, 1)]), ("b c", 3, 5, [(6, 6)])]),
        ("|a|\n|-|\n|1|\n|2|", [("", 0, 0, [(3, 3), (4, 4)])]),
        ("a\n\n```\nx\n\n```\n\nb", [("", 0, 0, [(1, 6), (8, 8)])]),
        ("- a\n  <!-- x -->\n  b\n<!-- y -->", [("", 0, 0, [(1, 3)])]),
        ("---\nx: y\n---\n@a.md\n\nb", [("", 0, 0, [(6, 6)])]),
    ],
    ids=[
        *("empty", "item", "equal-headings", "underlined", "table", "code", "comments"),
        "not-rules",
    ],
)
def test_the_outline_knows_the_lines_of_headings_and_rules(
    text: str, sections: list[tuple[str, int, int, list[tuple[int, int]]]]
) -> None:
    assert [
        (s.heading, s.first, s.last, [(placed.rule.line, placed.last) for placed in s.rules])
        for s in outline("a.md", text)
    ] == sections


@given(MARKDOWN | st.text())
def test_headings_and_rules_take_lines_of_their_own_in_order(text: str) -> None:
    lines = text.split("\n")
    preamble, *sections = outline("a.md", text)
    assert (preamble.heading, preamble.first, preamble.last) == ("", 0, 0)
    spans = []
    for section in (preamble, *sections):
        if section is not preamble:
            spans.append((section.first, section.last))
        for placed in section.rules:
            spans.append((placed.rule.line, placed.last))
            assert placed.rule.heading == section.heading
            assert placed.rule.text.split("\n")[-1].strip() in lines[placed.last - 1]
    numbers = [number for first, last in spans for number in (first, last + 1)]
    assert numbers == sorted(numbers)
    assert all(1 <= first <= last <= len(lines) for first, last in spans)
