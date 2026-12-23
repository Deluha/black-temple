"""The Markdown reader: regions, code, links, imports, anchors, emphasis, hostile input."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from black_temple._setup import markdown
from black_temple._setup.markdown import Region

if TYPE_CHECKING:
    from collections.abc import Callable

T, C, H, M, F = Region.TEXT, Region.CODE, Region.HTML, Region.COMMENT, Region.FRONT_MATTER
MARKDOWN = st.text(alphabet="ab -*_`~#[]()<>!@\\|1.\n\0é\u2028", max_size=60)


@pytest.mark.parametrize(
    ("text", "regions"),
    [
        ("", [T]),
        ("---\na: 1\n---\nb", [F, F, F, T]),
        ("---\nnever closed", [T, T]),
        ("a\n---\nb\n---", [T, T, T, T]),
        ("```py\na\n```\nb", [C, C, C, T]),
        ("   ~~~\na\n```\n~~\n~~~~\nb", [C, C, C, C, C, T]),
        ("    ~~~\na\n    ~~~\nb", [C, T, T, T]),
        ("```\n    ```\n```\nb", [C, C, C, T]),
        ("````\n```\n```` x\n````\nb", [C, C, C, C, T]),
        ("```a`b\nc", [T, T]),
        ("~~~a`b\nc", [C, C]),
        ("- ```bash\n  a\n  ```\nb", [T, C, C, T]),
        ("> ```\n> a\n> ```\nb", [C, C, C, T]),
        ("```\n> ```\n```\nb", [C, C, C, T]),
        ("<!-- a -->\nb", [M, T]),
        ("  <!-- a\n```\n--> b\nc", [M, M, M, T]),
        ("a <!-- b\nc", [T, T]),
        ("```\n<!--\n```\nb", [C, C, C, T]),
        ("a\n    b\n\n    c\n\n\td", [T, T, T, C, T, C]),
        ("- a\n\n    b\n\n      c", [T, T, T, T, C]),
        ("- a\n  - b\n    - c\n\n      d\n\n          e", [T, T, T, T, T, T, C]),
        ("10. a\n\n    b\n\n        c", [T, T, T, T, C]),
        ("-     a\n\n      b", [T, T, C]),
        (">     a\n> b", [C, T]),
        ("> ```\n> a\nb", [C, C, T]),
        ("- ```\n  a\n\n  b\nc", [T, C, C, C, T]),
        ("- > ```\n  > a\n  b", [T, C, T]),
        ("- <!-- a\n  b\nc", [T, M, T]),
        ("- <!-- a -->\n  b", [T, T]),
        ("<b>\na\n\nb", [H, H, T, T]),
        ("a\n<b>\n<div>\nb", [T, T, H, H]),
        ("<details>\n<summary>a</summary>\n\n- b\n</details>\nc", [H, H, T, T, H, H]),
        ("<PRE>\na\n\nb </pre> c\nd", [H, H, H, H, T]),
        ("- <style>\n  a\nb", [T, H, T]),
        ("<b> a\n<https://x.org>", [T, T]),
        ("<example>\n```\n\n# a\n```\nb", [H, C, C, C, C, H]),
        ("* * *\n- - -\n    a", [T, T, C]),
        ("a\n\n    <div>\nb", [T, T, C, T]),
    ],
)
def test_every_line_has_a_region(text: str, regions: list[Region]) -> None:
    lines = text.split("\n")
    expected = list(zip(range(1, len(lines) + 1), lines, regions, strict=True))
    assert list(markdown.classify(text)) == expected


def test_masking_blanks_everything_but_text() -> None:
    text = "---\nx\n---\na `b`\n```\nc\n```\n<!-- d -->\ne"
    assert markdown.masked(text, code_spans=False).split() == ["a", "`b`", "e"]
    assert markdown.masked(text, code_spans=True).split() == ["a", "e"]


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("a <!-- b --> c", ["a", "c"]),
        ("a <!-- b\nc --> d", ["a", "d"]),
        ("a <!-- b\n\nc --> d", ["a", "<!--", "b", "c", "-->", "d"]),
        ("a <!--> b <!-- c", ["a", "b", "<!--", "c"]),
        (r"\<!-- a -->", [r"\<!--", "a", "-->"]),
        ("<!-- ` --> a `b`", []),
        ("a <!-- ` --> b `c`", ["a", "b", "`c`"]),
        ("a `<!--` b `-->`", ["a", "`<!--`", "b", "`-->`"]),
    ],
)
def test_an_inline_comment_is_blanked(text: str, kept: list[str]) -> None:
    assert markdown.masked(text, code_spans=False).split() == kept


def test_html_is_kept_only_on_request() -> None:
    text = "<div>\na\n</div>\n\nb"
    assert markdown.masked(text, code_spans=False).split() == ["b"]
    assert markdown.masked(text, code_spans=False, html=True) == text


@given(MARKDOWN, st.booleans())
def test_masking_keeps_every_position(text: str, code_spans: bool) -> None:
    masked = markdown.masked(text, code_spans=code_spans)
    assert len(masked) == len(text)
    assert all(
        new in (old, " ") and (old != "\n" or new == old)
        for old, new in zip(text, masked, strict=True)
    )


@pytest.mark.parametrize(
    ("text", "spans"),
    [
        ("a `b` c\n`` d`e ``", [(1, "b"), (2, "d`e")]),
        ("`a\nb`", [(1, "a b")]),
        ("a ` stray\n\n`b`", [(3, "b")]),
        ("- a ` stray\n- `b`", [(2, "b")]),
        (r"\`a `b`", [(1, "b")]),
        (r"\\`a`", [(1, "a")]),
        ("```\n`a`\n```\n<!-- `b` -->\n`c`", [(5, "c")]),
    ],
)
def test_code_spans(text: str, spans: list[tuple[int, str]]) -> None:
    assert markdown.code_spans(text) == spans


def test_code_lines_leave_out_the_fences() -> None:
    text = "a\n```sh\nmake x\n\n```\n- ~~~\n  npm run y\n  ~~~\nb"
    assert markdown.code_lines(text) == [(3, "make x"), (4, ""), (7, "  npm run y")]


@pytest.mark.parametrize(
    ("text", "links"),
    [
        ("a [b](c.md) [d](e.md#f)", [(1, "c.md"), (1, "e.md#f")]),
        ("[a](b.md \"t\") [a](c.md 't') [a](d.md (t))", [(1, "b.md"), (1, "c.md"), (1, "d.md")]),
        ("[a](<b c.md>) [a](<>)", [(1, "b c.md"), (1, "")]),
        ("[`a.md`](a.md)", [(1, "a.md")]),
        ("x\n[a\nb](c.md)\n[d](e.md)", [(2, "c.md"), (4, "e.md")]),
        ("[a\nb\nc](d.md)", []),
        ("![a](b.png)", []),
        ("[![a](b.png)](c.md)", [(1, "c.md")]),
        (r"[a\]](b.md) \[c](d.md)", [(1, "b.md")]),
        ("[a](b_(c).md)", [(1, "b_(c).md")]),
        (r"[a](b\_c.md)", [(1, "b_c.md")]),
        ("`[a](b.md)`\n```\n[a](b.md)\n```\n<!-- [a](b.md) -->", []),
        ("[a]: b.md\n[a][b] [a] (c.md)", []),
        ("Example:\n\n    [a](b.md)\n\n[c](d.md)", [(5, "d.md")]),
        ("- a\n\n      [a](b.md)\n\n  [c](d.md)\n\n    [e](f.md)", [(5, "d.md"), (7, "f.md")]),
        ("- a\n    - b\n        - [c](d.md)\n\n          [e](f.md)", [(3, "d.md"), (5, "f.md")]),
        ("```\n- a\n    ```\n    b\n    ```\n```\n[c](d.md)\n```\n[a](b.md)\n```", [(7, "d.md")]),
        ("<pre>\n[a](b.md)\n\n[a](b.md)\n</pre>\n[c](d.md)", [(6, "d.md")]),
        ("<example>\n[a](b.md)\n</example>\n\n[c](d.md)", [(5, "d.md")]),
        ("<details>\n[a](b.md)\n\n[c](d.md)\n</details>", [(4, "d.md")]),
        ("- <!-- [a](b.md) -->\n- [c](d.md)", [(2, "d.md")]),
        ("- ~~~ [a](b.md)\n  ~~~\n- [c](d.md)", [(3, "d.md")]),
        ("- <!-- [a](b.md)\n  -->\n- [c](d.md)", [(3, "d.md")]),
        ("- <div> [a](b.md)\n- [c](d.md)", [(2, "d.md")]),
        ("| a ` |\n|---|\n| [c](d.md) |\n| ` |", [(3, "d.md")]),
        ("a <!-- [a](b.md) --> [c](d.md)", [(1, "d.md")]),
        ("a <!--\n[a](b.md)\n--> [c](d.md)", [(3, "d.md")]),
        ("[a](b&amp;c.md) [a](b&#x26;c.md) [a](b&c.md)", [(1, "b&c.md")] * 3),
        (r"[a](b\&amp;c.md)", [(1, "b&amp;c.md")]),
        ("[a](b&#" + "9" * 5000 + ";) [c](d.md)", [(1, "b&#" + "9" * 5000 + ";"), (1, "d.md")]),
        ("[a [b](c.md) d](e.md) [f](g.md)", [(1, "c.md"), (1, "g.md")]),
        ("[a ![b [c](d.md)](e.png) f](g.md)", [(1, "d.md")]),
    ],
)
def test_links(text: str, links: list[tuple[int, str]]) -> None:
    assert markdown.links(text) == links


@pytest.mark.parametrize(
    ("text", "imports"),
    [
        ("@a.md\nsee @b/c.md, and (@d.md)", [(1, "a.md"), (2, "b/c.md")]),
        ("me@example.org `@a.md` `pkg`@latest", []),
        ("```\n@a.md\n```\n<!-- @b.md -->\n@c.md.", [(5, "c.md")]),
        (r"@my\ notes.md", [(1, "my notes.md")]),
        ("@ @... @~/a.md", [(1, "~/a.md")]),
        ("a\n\n    @a.md\n\n@b.md", [(5, "b.md")]),
        ("a <!-- @a.md --> @b.md", [(1, "b.md")]),
        ("<example>\n@a.md\n</example>\n\n@b.md", [(5, "b.md")]),
    ],
)
def test_imports(text: str, imports: list[tuple[int, str]]) -> None:
    assert markdown.imports(text) == imports


@pytest.mark.parametrize(
    ("text", "anchors"),
    [
        ("# Hard rules", {"hardrules"}),
        ("## `verify.py`: *what* it does! ##", {"verifypywhatitdoes"}),
        ("# snake_case and __init__", {"snakecaseandinit"}),
        ("# `__init__` - a_b", {"initab"}),
        ("# [The plan](ROADMAP.md) & [ref][x]", {"theplanref", "theplanroadmapmdrefx"}),
        ("# a\n# a\n# a\n# a-1", {"a", "a1", "a2", "a11"}),
        ("# a {#b}\n# a {#b}", {"ab", "a", "ab1", "a1", "b"}),
        ("# \u2705\n# \u2705", {"1", "2"}),
        ("One\nTwo\n===\n\nThree\n---", {"onetwo", "three"}),
        ("- # Item\n> ## Quote", {"item", "quote"}),
        ("<h2 align='x'>Html</h2>", {"html"}),
        ("<a id=\"One\"></a> <a name='two-2'> <a id=three> <a id=->", {"one", "two2", "three"}),
        ("# Übersicht 概要 हिन्दी", {"übersicht概要हिन्दी", "ubersicht"}),
        ("# 概要", {"概要"}),
        ("```\n# a\n```\n<!-- # b -->\n---\n#c", set()),
    ],
)
def test_anchors(text: str, anchors: set[str]) -> None:
    assert markdown.anchors(text) == anchors


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("## Title {#my-id}", "my-id"),
        ("## Title {#my-id}", "title"),
        ("## Title {: .wide #my-id }", "my-id"),
        ("(my-id)=\n## Title", "my-id"),
        ("<h2><b>Set</b>up</h2>", "setup"),
        ('<h1 align="center"><img src="a.png"> Setup</h1>', "setup"),
        ('<h1 align="center">\n  Set\n  up\n</h1>', "set-up"),
        ("## A & B", "a--b"),
        ("## A & B", "a-b"),
        ("---\n\n# Setup\n\n<a id=own>\n\n---\n", "setup"),
        ("---\n\n# Setup\n\n<a id=own>\n\n---\n", "own"),
        ("## \u2460 Setup", "-setup"),
        ("## \u2460 Setup", "\u2460-setup"),
        ("## CO\u2082 budget", "co-budget"),
        ("## CO\u2082 budget", "co\u2082-budget"),
        ("## \u26a0\ufe0f Warning", "\ufe0f-warning"),
        ("## \u26a0\ufe0f Warning", "-warning"),
        ("## A\u00a0b", "ab"),
        ("## A\u00a0b", "a-b"),
        ("> Title\n> ===", "title"),
        ("- Title\n  ---", "title"),
        ("## See <https://x.org>", "see-httpsxorg"),
        ("## [Title](https://x.org/A_(b))", "title"),
        ("## A <!-- note --> `<b>`", "a-b"),
        ("## A &amp; b", "a--b"),
        ("## v1.0", "v10"),
        ("## v1.0", "v1-0"),
        ("## \u2705 Done", "\u2705-done"),
        ("## \u2705 Done", "-done"),
        ("## \u2705 Done", "done"),
        ("## 1\ufe0f\u20e3 Setup", "1\ufe0f\u20e3-setup"),
        ("## 1\ufe0f\u20e3 Setup", "1-setup"),
        ("## U\u0308ber", "\u00fcber"),
        ("## \u00dcber", "u\u0308ber"),
        ("## J\u030c", "\u01f0"),
        ("## `__init__` - a_b", "__init__---a_b"),
        ("## `__init__` - a_b", "__init__-a_b"),
        ("## [The plan](ROADMAP.md) & [ref][x]", "the-plan--ref"),
        ("One\nTwo\n===", "one-two"),
        ("One\nTwo\n===", "onetwo"),
        ("# &#" + "9" * 5000 + ";", "9" * 5000),
        ("> ```\n> code\n\n## After", "after"),
        ("- ```\n  code\n\n## After", "after"),
        ("a\n\n    ```\n\n## After", "after"),
        ("```\n- a\n    ```\n    b\n    ```\n```\n\n## After", "after"),
        ("<important>\n## Inside\n</important>", "inside"),
        ("<div>\n<a id=own></a>\n</div>", "own"),
        ("<!-- note --><a id=own></a>", "own"),
        ("<!-- a\nb --> <h2>Beside</h2>", "beside"),
        ("# ![Logo](a.png) Title", "title"),
        ("## The <skill_name> folder", "the-skill_name-folder"),
        ("## Edit <path/to/file>", "edit-pathtofile"),
        ("## [Edit](a.md) <path/to/file>", "edit-pathtofile"),
        (r"## Vec\<T\> layout", "vect-layout"),
        (r"## The \<important\> tag", "the-important-tag"),
        ('## <a id="x"></a>Setup', "setup"),
        ("## The <b>big</b> one", "the-big-one"),
        (r"# foo\[bar\](baz)", "foobarbaz"),
        ("# [foo [bar]](x.md)", "foo-bar"),
        ("# [foo [bar](y)](x)", "foo-barx"),
        ("## Setup {.unnumbered}", "setup"),
        ("## Setup {.unnumbered}", "setup-unnumbered"),
        ("## Setup {: .wide }", "setup"),
        ("## Setup { lang=en }", "setup"),
        ("## Setup {.wide}\n## Setup {.wide}", "setup-1"),
        ("# Café rules", "cafe-rules"),
        ("# Café rules", "café-rules"),
        ("# Café\n# Café", "cafe_1"),
        ("## CO\u2082 budget", "co2-budget"),
    ],
)
def test_an_anchor_that_some_host_gives_is_known(text: str, anchor: str) -> None:
    assert markdown.anchor_key(anchor) in markdown.anchors(text)


def test_repeated_headings_are_numbered_for_every_host() -> None:
    known = markdown.anchors("# A & b\n# A & b\n# A b")
    spellings = ("a--b", "a--b-1", "a-b", "a-b-1", "a-b-2", "a-b_1", "a-b_2")
    assert {markdown.anchor_key(spelling) for spelling in spellings} <= known
    assert "ab3" not in known


@pytest.mark.parametrize("anchor", ["install", "installations", "installation-1", "2-installation"])
def test_an_anchor_with_other_letters_or_digits_is_unknown(anchor: str) -> None:
    assert markdown.anchor_key(anchor) not in markdown.anchors("# Installation")


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("## The <skill_name> folder", "the-skill_name"),
        ("## The <skill_name> folder", "skill_name"),
        (r"# foo\[bar\](baz)", "foo-baz"),
        ("# [foo [bar]](x.md)", "bar"),
        ("## Setup {.wide}", "wide"),
        ("## Setup {.wide}\n## Setup {.wide}", "setup-2"),
        ("## Use {name}", "use"),
        ("# Café rules", "caf-rules"),
        ("# Café", "cafe-1"),
    ],
)
def test_the_spellings_of_a_heading_hide_no_dead_anchor(text: str, anchor: str) -> None:
    assert markdown.anchor_key(anchor) not in markdown.anchors(text)


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("**a** *b* __c__ _d_ ***e***", "a b c d e"),
        ("**R4** `tests/**` and `*.py`", "R4 `tests/**` and `*.py`"),
        ("**run `a_b` now**", "run `a_b` now"),
        ("snake_case_name and __init__.py", "snake_case_name and init.py"),
        ("a * b, 2*3, tests/**, **/*.py", "a * b, 2*3, tests/**, **/*.py"),
        (r"\*a\* **b", r"\*a\* **b"),
        ("*a **b** c*", "a b c"),
        ("***a* b**", "a b"),
        ("*a _b* c_", "a _b c_"),
        ("a\0`b`", "a\ufffd`b`"),
    ],
)
def test_emphasis_is_stripped_outside_code(text: str, plain: str) -> None:
    assert markdown.strip_emphasis(text) == plain


@given(MARKDOWN)
def test_stripping_emphasis_removes_only_markers(text: str) -> None:
    kept = iter(text.replace("\0", "\ufffd"))
    stripped = markdown.strip_emphasis(text)
    assert all(char in kept for char in stripped)
    assert len(text) - len(stripped) <= text.count("*") + text.count("_")


@pytest.mark.parametrize(
    ("source", "target", "path"),
    [
        ("CLAUDE.md", "docs/a.md", "docs/a.md"),
        ("docs/a.md", "../b/./c.md", "b/c.md"),
        ("docs/a.md", "../../b.md", None),
        ("a.md", "..", None),
        ("a.md", "..b.md", "..b.md"),
        ("a.md", "/etc/passwd", None),
        ("a.md", "~/b.md", None),
        ("a.md", "C:/b.md", None),
        ("a.md", r"..\b.md", None),
    ],
)
def test_a_target_becomes_a_path_inside_the_root(
    source: str, target: str, path: str | None
) -> None:
    assert markdown.target_path(source, target) == path


@pytest.mark.parametrize(
    "read",
    [
        lambda text: markdown.masked(text, code_spans=True),
        markdown.code_spans,
        markdown.code_lines,
        markdown.links,
        markdown.imports,
        markdown.anchors,
        markdown.strip_emphasis,
    ],
    ids=["masked", "code_spans", "code_lines", "links", "imports", "anchors", "strip_emphasis"],
)
@pytest.mark.parametrize(
    "unit",
    [
        *("[", "`", "*", "_", "<!--", "[](", '[](a "', "[](<", "`` ` ", "**a ", "*a_", " ", "\\"),
        *("<h1", "<a ", "id ", "![", "- ", "1. ", ">", "#", "@", "@\\ ", "a\n", "# a\n", "- ```\n"),
        *("- + ", "- > ", "-->", "<!-- `", "<h1>", "<h1><b>", "{#", "{#a ", "(", "&", "&#9", "<b "),
        *("[a](", "[a](b) ", "[[a](b)", "![[a](b)", "<b>\n", "<div>\n\n", "---\n", "    a\n\n"),
        *("> > > a\n\n", "> ```\n\n", "<!--\n", "\\<!--"),
        *("[[a]", "[a[b]", "[[a]](", "[a][", "<a_", "{.", "{:", "{a=", "\u0301", "\u0301\u0316"),
    ],
)
def test_a_hostile_line_takes_linear_time(read: Callable[[str], object], unit: str) -> None:
    text = "# " + unit * (200_000 // len(unit))
    start = time.perf_counter()
    read(text)
    # Quadratic work on 200 kB takes minutes; the wide margin is for a slow, busy machine.
    assert time.perf_counter() - start < 10


@pytest.mark.parametrize("opening", ["> " * 30_000, "- " * 30_000, "- > " * 15_000, "1. " * 30_000])
@pytest.mark.parametrize("line", ["\n", "a\n", " a\n", ">\n", "- a\n", "> a\n", "\n    a\n"])
def test_many_lines_below_a_deep_nesting_take_linear_time(opening: str, line: str) -> None:
    text = f"{opening}a\n" + line * 30_000
    start = time.perf_counter()
    markdown.links(text)
    assert time.perf_counter() - start < 10
