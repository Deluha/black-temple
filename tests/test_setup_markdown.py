"""The Markdown reader: regions, code, links, imports, anchors, emphasis, hostile input."""

from __future__ import annotations

import time
import unicodedata
from typing import TYPE_CHECKING, Literal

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
        ("<!-- a --!>\nb\n--> c\nd", [M, M, M, T]),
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
        ("<!-- a --!>\n[a](b.md)\n-->\n[c](d.md)", [(4, "d.md")]),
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
        ("# [The plan](ROADMAP.md) & [ref]", {"theplanref", "theplanroadmapmdref"}),
        ("# a\n# a\n# a\n# a-1", {"a", "a1", "a2", "a11"}),
        ("# a {#b}\n# a {#b}", {"ab", "a", "ab1", "a1", "b"}),
        ("# \u2705\n# \u2705", {"1", "2"}),
        ("One\nTwo\n===\n\nThree\n---", {"onetwo", "three"}),
        ("- # Item\n> ## Quote", {"item", "quote"}),
        ("<h2 align='x'>Html</h2>", {"html"}),
        ("<a id=\"One\"></a> <a name='two-2'> <a id=three> <a id=->", {"one", "two2", "three"}),
        ("# Übersicht 概要 हिन्दी", {"ubersicht概要हनद", "ubersicht"}),
        ("# Café\n# Café", {"cafe", "cafe1"}),
        ("# 概要", {"概要"}),
        ("```\n# a\n```\n<!-- # b -->\n---\n#c", {"c"}),
    ],
)
def test_anchors(text: str, anchors: set[str]) -> None:
    assert markdown.anchors(text) == anchors


def known(text: str) -> set[str]:
    found = markdown.anchors(text)
    assert found is not None
    return found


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
        ("## [The plan](ROADMAP.md) & [ref]", "the-plan--ref"),
        ('## [The plan](a_(b).md "Title") now', "the-plan-now"),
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
        ('## <a id="x"></a>Setup', "setup"),
        ("## The <b>big</b> one", "the-big-one"),
        ("## Vec<T> layout", "vec-layout"),
        ("## Vec<T> layout", "vect-layout"),
        ("## The <b>big</b> one {#x}", "the-big-one"),
        ("## The <b>big</b> one {#x}", "the-big-one-x"),
        ("## The <b>big</b> one {#x}", "the-bbigb-one"),
        ("## The <b>big</b> one {#x}", "the-bbigb-one-x"),
        ("# Café rules", "cafe-rules"),
        ("# Café rules", "café-rules"),
        ("# Café\n# Café", "cafe_1"),
        ("# हिन्दी", "हिन्दी"),
        ("# हिन्दी", "हनद"),
        ("## CO\u2082 budget", "co2-budget"),
        ("## 1. Setup", "setup"),
        ("## 1. Setup", "1-setup"),
        ("## 1.2 Install it", "install-it"),
        ("## 2024 roadmap", "roadmap"),
        ("## 1. Setup\n## 2. Setup", "setup-1"),
        ("## 1. Setup\n## 2. Setup", "2-setup"),
        ("## \u0661\u0662 \u0639\u0631\u0628\u064a", "\u0639\u0631\u0628\u064a"),
        ("##Setup", "setup"),
        ("a\n##Setup#", "setup"),
        ("####### Seven", "seven"),
        ("#!/bin/sh", "binsh"),
        ("## \u039f\u0394\u039f\u03a3", "\u03bf\u03b4\u03bf\u03c2"),
        ("## \u039f\u0394\u039f\u03a3", "\u03bf\u03b4\u03bf\u03c3"),
        ("## \u0141\u00f3d\u017a", "lodz"),
        ("## \u0141\u00f3d\u017a", "odz"),
        ("## \u0141\u00f3d\u017a", "\u0142\u00f3d\u017a"),
        ("## Stra\u00dfe", "strasze"),
        ("## Stra\u00dfe", "stra\u00dfe"),
        ("## \u00c6r\u00f8 \u0152uvre", "aero-oeuvre"),
        ("## \u0110ak \u0126al I\u015f\u0131k \u0166\u01e5", "dak-hal-isik-tg"),
        ("# Step_1\n# Step\n# Step", "step_2"),
    ],
)
def test_an_anchor_that_some_host_gives_is_known(text: str, anchor: str) -> None:
    assert markdown.anchor_key(anchor) in known(text)


@pytest.mark.parametrize(
    "title",
    [
        *("Setup {.unnumbered}", "Setup {: .wide }", "Setup { lang=en }", "A {#b} c"),
        *("Use {name}", "Use {wide}", "A {", "A }", "A {#b `c`}", "A {`c` #b}", "A {#b &amp;}"),
        *("![Logo](a.png) Title", "Guide [![Build][ci]][l]", "![Build] x", r"\![a](b) c"),
        *("Title[^1]", "Title [^1](a)", "[The plan](a.md) & [ref][x]", "[ref] [x]"),
        *("[r][s](b)", "[a](x(y(z))) w", "[a](`b`) c", "[a](b 'c') d", "[a](b c) d"),
        *("[foo [bar]](x.md)", "[foo [bar](y)](x)", "[foo [bar]", "Use a[i][j] &amp; b"),
        *(r"[a\]b](x) d", r"foo\[bar\](baz)", r"\[a [b] c](d) &amp; e", r"\[a](b) [c](d)"),
        *(r"a\[ b", r"a\] b", r"a\( b", r"a\) b", r"a\< b", r"a\> b", r"a\! b", r"a\` b"),
        *(r"a\\ b", r"a\&amp; b", r"\<b> <i>c</i>", r"Vec\<T\> layout"),
        *("The <skill_name> folder", "Edit <path/to/file>", "The <b>big</b> <skill_name>"),
        *("A </b_> c", "A <!b> c", "A <?b?> c", "A <%b%> c", "A <b"),
        *('<b title="`a`">b</b> c', '<b title="<i>">b</b> c', "<b title='>'>b</b> c"),
        *(
            '<a title="b &amp; c">d</a>',
            "<a title='[b](c)'>d</a>",
            "<a b='{.c}'>d</a>",
            "<a b=&amp;>c</a>",
        ),
        *("[Edit](a.md) <b>x</b>", "[a [b]](c) <b>x</b>", "<b>A</b> &amp; b"),
        *("[Edit](a.md) <!-- x -->", "<b>A</b> <!-- x -->", "A &amp; b <!-- x -->"),
        *("$a$ and b", "$`a`$ and b", ":bug: Fix", ":+1: Fix", ":a_b-1: Fix"),
        *("See <host:port>", "Run <image:tag>", "Use <std::vector>", "Mail <mailto:a@b.org>"),
        "See <https://x.org/`a`>",
        *("Title^[a note]", "Title^[a](b)", '[a](b "`c`") d', "<a b={c}>d</a>"),
    ],
)
def test_a_heading_that_hosts_read_differently_is_doubtful(title: str) -> None:
    assert markdown.anchors(f"# {title}") is None


@pytest.mark.parametrize(
    "text",
    [
        "Use {name}\n===",
        "Use\n<path/to/file>\n---",
        "<h2>Use {name}</h2>",
        "- ## Use {name}",
        "# Clear\n\n## Use {name}\n\n## Clear",
        "---\n\n# Use {name}\n\n---\n\n# Clear",
        "---\nname: a\n---\n# Use {name}",
        "---\nhttps://x.org\n# Use <skill_name>\n---\n# Clear",
        "##Use {name}",
        "#Use {name}",
        "#1. Use {name}",
        "# Step_1\n# Step_1",
        "# **Step_1** \u2705\n# **Step_1** \u2705",
        "# Step_1 概要\n# Step_1 概要",
        "# Step\n# Step\n# Step_1",
    ],
)
def test_one_doubtful_heading_leaves_the_file_unjudged(text: str) -> None:
    assert markdown.anchors(text) is None


@pytest.mark.parametrize(
    "line",
    [
        *("```{include} a.md", "``` {include} a.md", ":::{include} a.md", "~~~{INCLUDE} a.md"),
        *("```{eval-rst}", "```{automodule} pkg", ".. include:: a.md", ".. autoclass:: pkg.Class"),
        *('--8<-- "a.md"', "--8<--", '-8<- "a.md"', "{!a.md!}", "{! docs/a.md !lines=1-3 5}"),
        *("::: pkg.mod", ":::pkg.mod.Class  ", "## ::: pkg.mod"),
        *("::: demo", ":::demo  ", "## ::: demo", "::: demo\n    options:\n      members: false"),
        *("::: pkg.mod\n\n::: tip\ntext\n:::", "::: demo\n\n::: 1.2", "::: demo\n\n::: tip Title"),
        '=== "API"\n\n    ::: demo',
        *("{% include a.md %}", '{%- include "a.md" %}', '{%include-markdown "a.md"%}'),
        *('{{< include "a.md" >}}', '{{% include "a.md" %}}', '{{< readfile file="a.md" >}}'),
        *('{{ include("a.md") }}', "{{include_file('a.md')}}", '{{\n  include("a.md")\n}}'),
        *("{%\ninclude a.md %}", '{%\n    include-markdown "../a.md"\n    heading-offset=1\n%}'),
        *('{{<\n  include "a.md"\n>}}', '{{%\n  include "a.md"\n%}}'),
        *("{{#include ../../a.md}}", "{{#rustdoc_include a.rs}}", "{{#include a.md:2:10}}"),
        *("::include{file=a.md}", "[!INCLUDE [a](a.md)]", "[!include[a](a.md)]"),
        *("<!--@include: ./a.md-->", "<!-- @include: ./a.md -->"),
        *("import A from './_a.md'", 'import A from "./_a.mdx";'),
        "```\n{% include a.md %}\n```",
    ],
)
def test_a_file_that_shows_another_one_is_unjudged(line: str) -> None:
    assert markdown.anchors(f"# Setup\n\n{line}\n\ntext") is None


@pytest.mark.parametrize(
    "line",
    [
        *("::: tip\ntext\n:::", ":::note\ntext\n:::", ":::tip\ntext\n  ::::  "),
        *("::::tip\ntext\n::::", "```mermaid\nA --> B:::store\n```", "[*] --> B:::store"),
        *("::: warning Title", "::: tip See a.b", ":::note[a.b]", ":::"),
        *(":::{note}", "```{note}", "```{.python}", "::: 1.2", "::: Node.js tips"),
        *("Files include: a.md", "Use {include} or include::", "[!NOTE]", "[include](a.md)"),
        *("{% if a %}", '{{ include "a" . }}', "{{ included }}", "{!a && !b}", "{!a}{!b}"),
        *("{{#included}}", "{{#if include}}"),
        *("<!-- include a.md -->", "important: 'a.md'", "import a from './a.js'", "8< --"),
        *("::: pkg.\nmod", "```\n{include}\n```", "#[a](b) {c}"),
        *("#92](https://x.org) {a}", "#{name}", "#![allow(a)] <b_c>", "#!/bin/{sh}"),
    ],
)
def test_a_line_that_only_looks_special_leaves_the_file_judged(line: str) -> None:
    found = known(f"# Setup\n\n{line}\n\ntext")
    assert "setup" in found
    assert "gone" not in found


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("## [1.2.0] - 2024-01-01", "120---2024-01-01"),
        ("## [1.2.0](https://x.org) (2024-01-01)", "120-2024-01-01"),
        ("## [1.2.0] (2024-01-01)", "120-2024-01-01"),
        ("## Use `{name}` and `a[i][j]`", "use-name-and-aij"),
        ("## Use `<a_b>`, `![a](b)`, `$a$` and `:bug:`", "use-a_b-ab-a-and-bug"),
        ("## Price: $5", "price-5"),
        ("## A &amp; b", "a--b"),
        ("## [A](x.md) &amp; b", "a--b"),
        ("## &lt;A&gt; &#123;b&#125;", "a-b"),
        ("## The <b>big</b> one", "the-big-one"),
        ("## [x] Done", "x-done"),
        ("## Title {#my-id}", "title"),
        ("## C# and F#", "c-and-f"),
        (r"## C:\dir and a\_b", "cdir-and-a_b"),
        ("## 1 < 2 > 0", "1--2--0"),
        ("Use {name}\n\n# Clear", "clear"),
        ("---\nname: a\ndescription: Use <skill_name>\n---\n# Clear", "clear"),
        ("---\nallowed-tools: a\n# Use <skill_name>\n---\n# Clear", "clear"),
        ("---\n\nname: a\n# Use <skill_name>\n---\n# Clear", "clear"),
        ("## See <HTTP://x.org> or <ftp://x.org>", "see-httpxorg-or-ftpxorg"),
        ("## Ask <a@b.org>", "ask-aborg"),
        ("Title {#my-id}  \n===", "title"),
        ("<h2>A &amp; b {#my-id} </h2>", "a--b"),
        ("## 1. Setup", "setup"),
        ("##Setup", "setup"),
        ("## \u0141\u00f3d\u017a", "lodz"),
        ("## \u039f\u0394\u039f\u03a3", "\u03bf\u03b4\u03bf\u03c3"),
        ("# Step 1\n# Step 1", "step-1_1"),
    ],
)
def test_a_clear_heading_has_only_its_own_anchors(text: str, anchor: str) -> None:
    assert markdown.anchor_key(anchor) in known(text)
    assert markdown.anchor_key(f"{anchor}-gone") not in known(text)


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("```{figure} a.png\n:name: my-fig\n```", "my-fig"),
        ("```{math}\n:label: euler\n```", "euler"),
        ("```{math}\n:label: euler\n```", "equation-euler"),
        ("```{figure} a.png\n---\nname: my-fig\n---\n```", "my-fig"),
        ("```{math}\n---\nlabel: 'euler'  # why\n---\n```", "equation-euler"),
        ("> :::{note}\n> :name: my-note\n> :::", "my-note"),
        ("- ```{note}\n  :name: my-note\n  ```", "my-note"),
    ],
)
def test_the_name_of_a_directive_is_an_anchor(text: str, anchor: str) -> None:
    found = known(f"# Setup\n\n{text}")
    assert markdown.anchor_key(anchor) in found
    assert markdown.anchor_key(f"{anchor}-gone") not in found


def test_repeated_headings_are_numbered_for_every_host() -> None:
    found = known("# A & b\n# A & b\n# A b")
    spellings = ("a--b", "a--b-1", "a-b", "a-b-1", "a-b-2", "a-b_1", "a-b_2")
    assert {markdown.anchor_key(spelling) for spelling in spellings} <= found
    assert "ab3" not in found


@pytest.mark.parametrize("anchor", ["install", "installations", "installation-1", "2-installation"])
def test_an_anchor_with_other_letters_or_digits_is_unknown(anchor: str) -> None:
    assert markdown.anchor_key(anchor) not in known("# Installation")


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("## Vec<T> layout", "t-layout"),
        ("## [foo](bar) baz", "foo-bar"),
        ("## [foo](bar) baz", "bar-baz"),
        ("## Setup {#wide}", "setup-1"),
        ("## Setup {#wide}\n## Setup {#wide}", "setup-2"),
        ("## Use `{.name}`", "use"),
        ("# Café rules", "caf-rules"),
        ("# Café", "cafe-1"),
        ("## 1. Setup", "setup-1"),
        ("## 1. Setup", "2-setup"),
        ("## 1. Setup\n## 2. Setup", "setup-2"),
        ("## Phase 2 setup", "setup"),
        ("## 2024", "2025"),
        ("##Setup", "setup-1"),
        ("## Stra\u00dfe", "strasse"),
        ("# Step 1\n# Step 1", "step-2"),
        ("# Step_1", "step_2"),
    ],
)
def test_the_spellings_of_a_heading_hide_no_dead_anchor(text: str, anchor: str) -> None:
    assert markdown.anchor_key(anchor) not in known(text)


def test_only_single_characters_are_normalised(monkeypatch: pytest.MonkeyPatch) -> None:
    normalize = unicodedata.normalize
    lengths = set()

    def watched(form: Literal["NFD", "NFKD"], text: str) -> str:
        lengths.add(len(text))
        return normalize(form, text)

    # A long run takes quadratic time in some Python releases only, so the timing tests may miss it.
    monkeypatch.setattr("unicodedata.normalize", watched)
    assert known("# Cafe\u0301\u0316 rules") == {"caferules"}
    assert lengths == {1}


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
        lambda text: markdown.anchors(f'<a id="{text[2:]}">'),
        markdown.anchor_key,
        markdown.strip_emphasis,
        markdown.tags,
        markdown.link_definitions,
    ],
    ids=[
        *("masked", "code_spans", "code_lines", "links", "imports", "anchors", "anchors_of_an_id"),
        *("anchor_key", "strip_emphasis", "tags", "link_definitions"),
    ],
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
        *('[a](b "', "[a](b(c)", "[a](b ", "{#a} ", "$", ":a", "[a] ", '<a "', "<a '\"", "\\["),
        *(
            "_1",
            "_1 ",
            "1",
            "^[",
            "::: a",
            ":::a.",
            ".a",
            "{!",
            "{!a",
            "{%",
            "{% ",
            "{{<",
            "{{ include",
        ),
        *("```{auto", ".. auto", "[!include", "<!-- @", "import '", "\nimport ", "\n#[", "\n##a_1"),
        *("{%\n", "<a\n", "\n[a", "\n[a]: b (", "\n[a]:", "\n</a>"),
    ],
)
def test_a_hostile_line_takes_linear_time(read: Callable[[str], object], unit: str) -> None:
    def seconds(size: int) -> float:
        text = "# " + unit * (size // len(unit))
        start = time.process_time()
        read(text)
        return time.process_time() - start

    # A slow machine, or a run that measures coverage, may need longer than the limit. Then the
    # growth decides: from a quarter of the text, linear work takes 4 times as long, quadratic 16.
    whole = seconds(200_000)
    assert whole < 10 or whole < 9 * seconds(50_000)


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("<a>\nb </A>", [(1, "a", False, True), (2, "a", True, False)]),
        ("> <a>\n\n<a_b c='d'> <!-- e -->", [(1, "a", False, False), (3, "a_b", False, True)]),
        ("<a\nb>\n\n<a\n\nb>", [(1, "a", False, False)]),
        ("<br> <a/> <https://a.b> <a/b> 1 <2> \\<a>", []),
        ("`<a>`\n\n```\n<a>\n```\n\n    <a>", []),
        ("<!-- <a> -->\n<!--\n<a>\n--> <b>", [(4, "b", False, False)]),
        ("- <!-- <a>\n<!-- <b>\n<c> --> </c>", [(3, "c", True, False)]),
    ],
    ids=["case", "beside", "two-lines", "no-tag", "code", "comments", "two-open-comments"],
)
def test_tags_are_found_outside_code_and_comments(
    text: str, found: list[tuple[int, str, bool, bool]]
) -> None:
    assert markdown.tags(text) == found


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("[a]: b\n\n> [c d]: <e f> 'g'\n- [h]:\n  i\n", {1, 3, 4, 5}),
        ("[a]: b c\n[^1]: d\n[a](b): c\n", set()),
        ("```\n[a]: b\n```\n<!--\n[a]: b\n-->\n", set()),
    ],
    ids=["definitions", "text", "code-and-comment"],
)
def test_the_lines_of_link_definitions_are_found(text: str, lines: set[int]) -> None:
    assert markdown.link_definitions(text) == lines


@given(MARKDOWN)
def test_looking_for_tags_and_definitions_never_raises(text: str) -> None:
    count = text.count("\n") + 1
    assert all(1 <= tag.line <= count for tag in markdown.tags(text))
    assert all(1 <= line <= count for line in markdown.link_definitions(text))


def test_many_names_before_the_end_of_a_box_take_linear_time() -> None:
    start = time.process_time()
    markdown.anchors("::: a\n" * 33_000 + ":::")
    assert time.process_time() - start < 10


@pytest.mark.parametrize("unit", ["_", "1", "_1", "_1 "])
def test_a_long_heading_that_comes_twice_takes_linear_time(unit: str) -> None:
    title = f"# _1{unit * 60_000}a\n"
    start = time.process_time()
    markdown.anchors(title * 2)
    assert time.process_time() - start < 10


@pytest.mark.parametrize("unit", [" ", "> ", "a ", " #", ":name: "])
def test_a_long_option_takes_linear_time(unit: str) -> None:
    line = unit * 60_000
    start = time.process_time()
    markdown.anchors(f"{line}\n:name: {line}")
    assert time.process_time() - start < 10


@pytest.mark.parametrize("opening", ["> " * 30_000, "- " * 30_000, "- > " * 15_000, "1. " * 30_000])
@pytest.mark.parametrize("line", ["\n", "a\n", " a\n", ">\n", "- a\n", "> a\n", "\n    a\n"])
def test_many_lines_below_a_deep_nesting_take_linear_time(opening: str, line: str) -> None:
    text = f"{opening}a\n" + line * 30_000
    start = time.process_time()
    markdown.links(text)
    assert time.process_time() - start < 10
