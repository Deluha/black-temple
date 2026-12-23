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

T, C, M, F = Region.TEXT, Region.CODE, Region.COMMENT, Region.FRONT_MATTER
MARKDOWN = st.text(alphabet="ab -*_`~#[]()<>!@\\|1.\n\0é\u2028", max_size=60)


@pytest.mark.parametrize(
    ("text", "regions"),
    [
        ("", [T]),
        ("---\na: 1\n---\nb", [F, F, F, T]),
        ("---\nnever closed", [T, T]),
        ("a\n---\nb\n---", [T, T, T, T]),
        ("```py\na\n```\nb", [C, C, C, T]),
        ("    ~~~\na\n```\n~~\n~~~~\nb", [C, C, C, C, C, T]),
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
    ],
)
def test_imports(text: str, imports: list[tuple[int, str]]) -> None:
    assert markdown.imports(text) == imports


@pytest.mark.parametrize(
    ("text", "anchors"),
    [
        ("# Hard rules", {"hard-rules"}),
        ("## `verify.py`: *what* it does! ##", {"verifypy-what-it-does"}),
        ("# snake_case and __init__", {"snake_case-and-init"}),
        ("# `__init__` - a_b", {"__init__---a_b"}),
        ("# [The plan](ROADMAP.md) & [ref][x]", {"the-plan--ref"}),
        ("# a\n# a\n# a\n# a-1", {"a", "a-1", "a-2", "a-1-1"}),
        ("One\nTwo\n===\n\nThree\n---", {"one-two", "three"}),
        ("- # Item\n> ## Quote", {"item", "quote"}),
        ("<h2 align='x'>Html</h2>", {"html"}),
        ("<a id=\"One\"></a> <a name='two'> <a id=three>", {"one", "two", "three"}),
        ("# Übersicht 概要 हिन्दी", {"übersicht-概要-हिन्दी"}),
        ("```\n# a\n```\n<!-- # b -->\n---\n#c", set()),
    ],
)
def test_anchors(text: str, anchors: set[str]) -> None:
    assert markdown.anchors(text) == anchors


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
    ],
)
def test_a_hostile_line_takes_linear_time(read: Callable[[str], object], unit: str) -> None:
    text = "# " + unit * (200_000 // len(unit))
    start = time.perf_counter()
    read(text)
    # Quadratic work on 200 kB takes minutes; the wide margin is for a slow, busy machine.
    assert time.perf_counter() - start < 10
