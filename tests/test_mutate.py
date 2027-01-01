"""The mutation operators: each changes its target, and nothing else."""

from __future__ import annotations

import re
from collections import Counter
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from black_temple._mutate.contract import Operator, Target
from black_temple._mutate.registry import DEFAULT_OPERATOR, OPERATORS
from black_temple._setup.markdown import (
    emphasis_pairs,
    imports,
    link_definitions,
    strip_emphasis,
    tags,
)
from black_temple._setup.rules import normalise, outline, split

if TYPE_CHECKING:
    from collections.abc import Callable

MOVE_RULE = OPERATORS["move-rule"]
REMOVE_RULE = OPERATORS["remove-rule"]
REMOVE_SECTION = OPERATORS["remove-section"]
WEAKEN_RULE = OPERATORS["weaken-rule"]
REFERENCE = Path(__file__).parents[1] / "docs" / "reference" / "operators.md"
LINES = (
    *("", "", "a", "b *c*", "- a", "  - b", "  c", "-", "1. a", "2. b", "    d", "# h", "==="),
    *("---", "***", "a | b", "|--|--|", "| 1 | 2 |", "```", "  ```", "- ```", "> q", "<!-- x"),
    *(
        "-->",
        "<pre>",
        "</pre>",
        "<div>",
        "</div>",
        "- a <b>",
        "[a]: b",
        "@a.md",
        "x: y",
        "\t- e",
        "\0",
        "\u2028",
    ),
    *("NEVER *a*", "- **DO NOT** b. ONLY c", "`NOT` [MUST](x_NOT_y) _DO_", "*a*/_b_.md **c**"),
)
MARKDOWN = st.lists(
    st.sampled_from(LINES) | st.text(alphabet="ab -*_`~#|<>!:1.\té", max_size=8), max_size=14
).map("\n".join)

# Emphasis around and inside words that weaken-rule takes for code, such as "Pre*Post-".
STARRED = st.lists(
    st.sampled_from(("*", "**", "_", " ", "Pre", "Post-", "必须", "。")), min_size=3, max_size=12
).map(lambda parts: "NEVER " + "".join(parts))

# A line that may stay when the lines around it go or move.
MAY_STAY = re.compile(r"[ \t>]*(?:</?\w+>|\[a\]: b)[ \t]*")
TAGGED = "<important>\n\n- a\n- b\n</important>\n\n# Other\n\n- c\n"


def variant(operator: Operator, text: str, number: int) -> str | None:
    """Return the text with one target changed, by its place among the targets from 0."""
    return operator.apply(text, operator.targets("a.md", text)[number])


def without_rule(text: str, number: int) -> str | None:
    """Return the text without the rule that has this place in the file, counted from 0."""
    return variant(REMOVE_RULE, text, number)


def told(text: str) -> list[tuple[str, str]]:
    """Return the heading and the text of each rule."""
    return [(rule.heading, rule.text) for rule in split("a.md", text)]


def test_the_registry_is_sorted_and_names_each_operator() -> None:
    assert list(OPERATORS) == sorted(OPERATORS)
    assert all(operator.name == name for name, operator in OPERATORS.items())


def test_the_reference_describes_every_operator() -> None:
    documented = re.findall(
        r"^## `([a-z-]+)`$", REFERENCE.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert documented == list(OPERATORS)


def test_the_registry_names_operators_that_it_has() -> None:
    assert DEFAULT_OPERATOR == "remove-section"
    assert {name: operator.rule_by_rule for name, operator in OPERATORS.items()} == {
        "move-rule": "",
        "remove-rule": "",
        "remove-section": "remove-rule",
        "weaken-rule": "",
    }


@pytest.mark.parametrize("name", OPERATORS)
def test_the_sample_of_the_reference_is_what_the_operator_does(name: str) -> None:
    _, section = REFERENCE.read_text(encoding="utf-8").split(f"\n## `{name}`\n")
    before, after = re.findall(
        r"^```markdown\n(.*?)^```$", section.split("\n## `")[0], re.MULTILINE | re.DOTALL
    )
    assert variant(OPERATORS[name], before, 1) == after


@pytest.mark.parametrize("operator", OPERATORS.values(), ids=OPERATORS)
@given(text=MARKDOWN | st.text(), other=MARKDOWN)
def test_an_operator_is_repeatable_and_never_raises(
    operator: Operator, text: str, other: str
) -> None:
    targets = operator.targets("a.md", text)
    assert operator.targets("a.md", text) == targets
    for target in targets:
        assert operator.apply(text, target) == operator.apply(text, target)
        operator.apply(other, target)
    for stranger in REMOVE_RULE.targets("a.md", text) + REMOVE_SECTION.targets("a.md", text):
        operator.apply(text, stranger)


@pytest.mark.parametrize("operator", OPERATORS.values(), ids=OPERATORS)
# Without <pre>: one that is never closed makes the code block of a moved rule text, tags and all.
@given(
    text=st.lists(st.sampled_from([line for line in LINES if line != "<pre>"]), max_size=14).map(
        "\n".join
    )
)
def test_no_operator_parts_a_tag_from_its_partner_or_takes_a_definition(
    operator: Operator, text: str
) -> None:
    def shared(text: str) -> tuple[Counter[str], int]:
        open_tags: Counter[str] = Counter()
        for tag in tags(text):
            open_tags[tag.name] += -1 if tag.is_closing else 1
        return open_tags, len(link_definitions(text))

    for target in operator.targets("a.md", text):
        result = operator.apply(text, target)
        if result is not None:
            (before, definitions), (after, left) = shared(text), shared(result)
            assert before == after  # which takes a name that is missing for 0
            assert definitions == left


@pytest.mark.parametrize(
    ("name", "text", "number", "result"),
    [
        ("move-rule", TAGGED, 0, "<important>\n\n- b\n</important>\n\n# Other\n\n- c\n\n- a\n"),
        (
            *("move-rule", TAGGED, 1),
            "<important>\n\n- a\n\n</important>\n\n# Other\n\n- c\n\n- b\n",
        ),
        ("move-rule", "- ```\n\na", 0, "a\n\n- ```\n"),
        ("move-rule", "<x>\na\n\nb\n</x>\n\nc\n", 0, "<x>\n\nb\n</x>\n\nc\n\na\n"),
        ("move-rule", "<x>\na\n</x>\n\nb\n", 0, "\nb\n\n<x>\na\n</x>\n"),
        ("move-rule", "- a\n- b\n[g]: x.md\n\n- c\n", 1, "- a\n\n[g]: x.md\n\n- c\n\n- b\n"),
        (
            "move-rule",
            "-\n  a\n  <x>\n\n  b\n\n</x>\nc\n",
            0,
            "  <x>\n\n</x>\nc\n\n-\n  a\n\n  b\n",
        ),
        ("remove-rule", TAGGED, 1, "<important>\n\n- a\n\n</important>\n\n# Other\n\n- c\n"),
        ("remove-rule", "<x>\na\n</x>\n\nb\n", 0, "\nb\n"),
        ("remove-rule", "<x>\na\n<x>\n</x>\n\nb\n</x>\n", 0, "<x>\n\nb\n</x>\n"),
        ("remove-rule", "<X>\na <br> <i/>\n</x>\n\nb\n", 0, "\nb\n"),
        ("remove-rule", "a\n</x> <!-- c -->\n\nb\n", 0, "</x> <!-- c -->\n\nb\n"),
        ("remove-rule", "<a_b>\na\n\nb\n</a_b>\n", 0, None),
        ("remove-rule", "- a <x> b\n- c\n\n</x>\n", 0, None),
        ("remove-rule", "- a <x>b</x>\n- c\n", 0, "- c\n"),
        ("remove-rule", "- a `<x>` \\<x>\n- c\n", 0, "- c\n"),
        ("remove-rule", "- a\n  ```\n  <x>\n  [g]: x.md\n  ```\n- c\n", 0, "- c\n"),
        ("remove-rule", "a\n\n    <x>\n\nb\n", 0, "\nb\n"),
        ("remove-section", TAGGED, 0, "<important>\n\n</important>\n\n# Other\n\n- c\n"),
        ("remove-section", "# h\n\n<x>\n\na\n\n# i\n\n</x>\n", 0, "<x>\n# i\n\n</x>\n"),
        ("remove-section", "# h\n\n<x>\n\na\n\n</x>\n\n# i\n", 0, "# i\n"),
        ("remove-section", "# h\n\na <x>\n\n# i\n\n</x>\n", 0, None),
        ("remove-section", "# h\n<y>\na\n</y><x>\n# i\nb\n</x>\n", 0, None),
        ("remove-rule", "<x.y>\na\n\nb\n</x.y>\n", 0, None),
        (
            *("remove-section", "# h\n\na\n\n[g]: x.md\n\n# i\n\n[g]\n", 0),
            "[g]: x.md\n# i\n\n[g]\n",
        ),
        (
            *("remove-section", "# h\n\na\n\n[g]: x.md\n\ni\n===\nb\n", 0),
            "\n[g]: x.md\n\ni\n===\nb\n",
        ),
        ("remove-section", "# h\na\n\n<!--\n<x>\n[g]: x.md\n-->\n\n# i\n", 0, "# i\n"),
    ],
    ids=[
        *("move-beside-tag", "move-before-tag", "move-open-code", "move-behind-tag", "move-pair"),
        "move-definition",
        *(
            "move-around-tag",
            "before-tag",
            "pair",
            "nested",
            "void-tags",
            "tag-and-comment",
            "tag-that-reads-as-text",
        ),
        *("tag-in-text", "pair-in-text", "inline-code", "fenced-code", "indented-code"),
        *("section", "section-opens-tag", "section-with-pair", "section-with-tag-in-text"),
        *("section-with-shared-line", "name-with-a-dot"),
        *("section-with-definition", "definition-above-underlined", "section-with-comment"),
    ],
)
def test_a_tag_without_its_partner_and_a_link_definition_stay(
    name: str, text: str, number: int, result: str | None
) -> None:
    assert variant(OPERATORS[name], text, number) == result


def test_every_rule_is_a_target_of_remove_rule() -> None:
    text = "a\n\n# h\n\n- b\n- a\n"
    (first, second, third) = split("a.md", text)
    assert REMOVE_RULE.targets("a.md", text) == [
        Target("a.md", 1, "", (first.id,)),
        Target("a.md", 5, "h", (second.id,)),
        Target("a.md", 6, "h", (f"{first.id}-2",)),
    ]
    assert third.id == f"{first.id}-2"


@pytest.mark.parametrize(
    ("text", "number", "result"),
    [
        ("a\n\nb\nb\n\nc\n", 1, "a\n\n\nc\n"),
        ("- a\n- b\n- c\n", 0, "- b\n- c\n"),
        ("- a\n- b\n  b\n\n  b\n- c\n", 1, "- a\n- c\n"),
        ("- a\n- b\n- c\n", 2, "- a\n- b\n"),
        ("- a\n  - b\n- c\n", 0, "- c\n"),
        ("| h |\n|---|\n| 1 |\n| 2 |\n", 0, "| h |\n|---|\n| 2 |\n"),
        ("a\n\nb\n\n```\nx\n\ny\n```\n\nc\n", 1, "a\n\n\nc\n"),
        ("- a\n- b\n  ```\n  x\n  ```\n- c\n", 1, "- a\n- c\n"),
        ("# h\n\na\n\n# i\n\nb\n", 0, "# h\n\n\n# i\n\nb\n"),
        ("- a\n- b\n- a\n- a\n", 2, "- a\n- b\n- a\n"),
        ("h\ni\n===\na\n\nb\n---\n", 0, "h\ni\n===\n\nb\n---\n"),
        ("---\nname: x\n---\na\n\nb\n", 0, "---\nname: x\n---\n\nb\n"),
        ("a", 0, ""),
        ("@b.md\n\n- See @c.md\n  and @b.md\n- d @e.md\n", 0, "@b.md\n\n- d @e.md\n"),
    ],
    ids=[
        *("paragraph", "first-item", "middle-item", "last-item", "item-with-nested-items", "row"),
        *("fenced-code", "code-in-an-item", "only-rule-of-a-section", "repeated", "underlined"),
        *("front-matter", "only-rule", "with-its-imports"),
    ],
)
def test_a_rule_goes_with_its_lines(text: str, number: int, result: str) -> None:
    assert without_rule(text, number) == result


@pytest.mark.parametrize(
    ("text", "number", "result"),
    [
        ("a\n- b\n---\n", 1, "a\n\n---\n"),
        ("a\n1. b\n2. c\n", 1, "a\n\n2. c\n"),
        ("- a\n---\nname: x\n---\nb\n", 0, "\n---\nname: x\n---\nb\n"),
        ("- a\n---\n@b.md\n\n---\n", 0, "\n---\n@b.md\n\n---\n"),
    ],
    ids=["would-underline", "would-merge", "would-be-front-matter", "would-hide-an-import"],
)
def test_a_blank_line_stays_where_the_rule_kept_its_neighbours_apart(
    text: str, number: int, result: str
) -> None:
    assert without_rule(text, number) == result


def test_a_rule_that_alone_ends_an_open_block_is_not_removed() -> None:
    assert without_rule("- ```\n- a\n\nb\n", 1) is None


def test_a_rule_that_keeps_an_import_from_being_read_is_not_removed() -> None:
    assert without_rule("<pre\na\n\n@b.md\n</pre>\n", 0) is None


@pytest.mark.parametrize("numbers", [(), (0, 1)], ids=["no-rule", "two-rules"])
def test_a_target_of_another_kind_is_not_removed(numbers: tuple[int, ...]) -> None:
    text = "- a\n- b\n"
    rules = split("a.md", text)
    target = Target("a.md", 1, "", tuple(rules[number].id for number in numbers))
    assert REMOVE_RULE.apply(text, target) is None


def test_a_rule_that_is_not_in_the_text_is_not_removed() -> None:
    (target,) = REMOVE_RULE.targets("a.md", "a")
    assert REMOVE_RULE.apply("b", target) is None
    assert REMOVE_RULE.apply("", target) is None


@given(MARKDOWN | st.text())
def test_removing_any_rule_leaves_every_other_one_alone(text: str) -> None:
    rules = split("a.md", text)
    for number, target in enumerate(REMOVE_RULE.targets("a.md", text)):
        result = REMOVE_RULE.apply(text, target)
        assert REMOVE_RULE.apply(text, target) == result
        if result is None:
            continue
        removed, others = rules[number], rules[:number] + rules[number + 1 :]
        left = split("a.md", result)
        assert [(r.heading, r.text) for r in left] == [(r.heading, r.text) for r in others]
        # Identical rules are numbered in order, so only those like the removed one may change.
        assert all(
            new.id == old.id
            for new, old in zip(left, others, strict=True)
            if normalise(old.text) != normalise(removed.text)
        )


@given(MARKDOWN)
def test_removing_a_rule_takes_only_its_lines_and_their_imports(text: str) -> None:
    places = [placed for section in outline("a.md", text) for placed in section.rules]
    lines = text.split("\n")
    for target, placed in zip(REMOVE_RULE.targets("a.md", text), places, strict=True):
        above, below = lines[: placed.rule.line - 1], lines[placed.last :]
        result = REMOVE_RULE.apply(text, target)
        if result is not None:
            left = result.split("\n")
            end = max(len(left) - len(below), len(above))
            assert left[: len(above)] == above
            assert left[end:] == below
            assert all(not line or MAY_STAY.fullmatch(line) for line in left[len(above) : end])
            assert [name for _, name in imports(result)] == [
                name for line, name in imports(text) if not placed.rule.line <= line <= placed.last
            ]


def test_every_section_with_rules_is_a_target_of_remove_section() -> None:
    text = "---\nx: y\n---\n\na\n\n# h\n\n## i\n\n- b\n- a\n\nj\n===\nc\n"
    a, b, again, c = (rule.id for rule in split("a.md", text))
    assert REMOVE_SECTION.targets("a.md", text) == [
        Target("a.md", 5, "", (a,)),
        Target("a.md", 9, "i", (b, again)),
        Target("a.md", 14, "j", (c,)),
    ]


@pytest.mark.parametrize(
    ("text", "number", "result"),
    [
        ("# h\n\n- a\n- b\n  - c\n\n# i\n\nd\n", 0, "# i\n\nd\n"),
        ("# h\n\na\n\n## i\n\nb\n\n# j\n", 0, "## i\n\nb\n\n# j\n"),
        ("# h\na\n# i\nb\n", 1, "# h\na\n"),
        ("# h\na\n# i\nb", 1, "# h\na"),
        ("# h\n\na\n", 0, ""),
        ("a\n\nb\n", 0, ""),
        ("---\nx: y\n---\n<!-- c -->\na\n\nb\n\n# h\n", 0, "---\nx: y\n---\n<!-- c -->\n\n# h\n"),
        ("# h\n\n| a |\n|---|\n| 1 |\n\n# i\n", 0, "# i\n"),
        ("# h\n\na\n\n```\n# x\n```\n# i\n", 0, "# i\n"),
        ("# h\n@a.md\n\nb @b.md\n<!-- c -->\n# i\n@c.md\n", 0, "# i\n@c.md\n"),
        ("# h\na\n# h\na\n# h\na\n", 1, "# h\na\n# h\na\n"),
        ("- a\n---\nx: y\n---\n", 0, "\n---\nx: y\n---\n"),
        ("# g\na\n# h\nb\n\ni\n===\n", 1, "# g\na\n\ni\n===\n"),
    ],
    ids=[
        *("nested-items", "subsection-stays", "last", "no-newline-at-the-end", "only-section"),
        *("no-heading", "front-matter", "table", "fenced-code", "imports", "repeated"),
        *("would-be-front-matter", "would-underline"),
    ],
)
def test_a_section_goes_with_its_heading(text: str, number: int, result: str) -> None:
    assert variant(REMOVE_SECTION, text, number) == result


def test_a_section_that_keeps_an_import_from_being_read_is_not_removed() -> None:
    assert variant(REMOVE_SECTION, "# h\na\n<pre\n# i\nb\n\n@c.md\n</pre>\n", 0) is None


@given(MARKDOWN | st.text())
def test_removing_any_section_leaves_every_other_one_alone(text: str) -> None:
    sections = outline("a.md", text)
    lines = text.split("\n")
    for target in REMOVE_SECTION.targets("a.md", text):
        result = REMOVE_SECTION.apply(text, target)
        if result is None:
            continue
        (gone,) = (s for s in sections if tuple(p.rule.id for p in s.rules) == target.rules)
        below = [s.first for s in sections if s.first > gone.first]
        last = min(below, default=len(lines) + 1) - 1 if gone.first else gone.rules[-1].last
        assert told(result) == [
            (s.heading, p.rule.text) for s in sections if s is not gone for p in s.rules
        ]
        assert [s.heading for s in outline("a.md", result)] == [
            s.heading for s in sections if s is not gone or not s.first
        ]
        assert [name for _, name in imports(result)] == [
            name for line, name in imports(text) if not target.line <= line <= last
        ]


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("You MUST *always* test.", "You must always test."),
        ("NEVER push. DO NOT merge; ALWAYS ask.\n", "Never push. Do not merge; always ask.\n"),
        ("**DON'T** push (ONLY the owner may)\n", "Don't push (only the owner may)\n"),
        (
            "- a\n- **IMPORTANT:** b\n  - ALWAYS c\n- d\n",
            "- a\n- Important: b\n  - Always c\n- d\n",
        ),
        ("* _a_\n\n  __b c__\n", "* a\n\n  b c\n"),
        ("| h |\n|---|\n| **a** | NEVER b |\n", "| h |\n|---|\n| a | Never b |\n"),
        ("*a*\n\n```\n*b* MUST\n```\n", "a\n\n```\n*b* MUST\n```\n"),
        ("---\nx: *y* MUST\n---\n*a*\n", "---\nx: *y* MUST\n---\na\n"),
        ("# *H* MUST\n\n*a*\n", "# *H* MUST\n\na\n"),
        ("**a `*b* MUST` c**\n", "a `*b* MUST` c\n"),
        ("**See [_a_ MUST](x/_b_/MUST.md)**\n", "See [a must](x/_b_/MUST.md)\n"),
        ("*Read* docs/_b_/c, __init__.py, @_a_.md\n", "Read docs/_b_/c, __init__.py, @_a_.md\n"),
        ("**docs/_a_/b.md:** MUST stay\n", "docs/_a_/b.md: must stay\n"),
        ("> [!WARNING]\n> ONLY read\n", "> [!WARNING]\n> only read\n"),
        ("<IMPORTANT>*a* READ-ONLY API</IMPORTANT>\n", "<IMPORTANT>a READ-ONLY API</IMPORTANT>\n"),
        ("*a*\n**b**\n\n*c*\n", "a\nb\n\n*c*\n"),
        ("- *a*\n- *a*\n", "- a\n- *a*\n"),
        ("NEVER edit *.lock or generated_* files.", "Never edit *.lock or generated_* files."),
        ("**Only** *.lock, *-a, b-*, **/c and d/**", "Only *.lock, *-a, b-*, **/c and d/**"),
        ("*Only* src/*, lib/*, a_*, b_*.", "Only src/*, lib/*, a_*, b_*."),
        ("**Only** Bash(a:*), Bash(b:*)", "Only Bash(a:*), Bash(b:*)"),
        ("**Only src/**, (**.env**)", "Only src/, (.env)"),
        ("*Wait* 60*60*24 or 2**10 or 2**11 s", "Wait 60*60*24 or 2**10 or 2**11 s"),
        ("*a* <!-- MUST *b* --> c", "a <!-- MUST *b* --> c"),
        ("- <!-- MUST\n  *b* -->\n  *a*\n", "- <!-- MUST\n  *b* -->\n  a\n"),
        ("**Set** R=ALWAYS, R='ALWAYS *a*'", "Set R=ALWAYS, R='ALWAYS *a*'"),
        ("NEVER edit *.{ts,tsx} or b_* files.", "Never edit *.{ts,tsx} or b_* files."),
        ("NEVER edit *.[oa], *_test.go or b_*", "Never edit *.[oa], *_test.go or b_*"),
        ("ONLY a__*__b and a__*__c, a-*-b or a-*-c", "Only a__*__b and a__*__c, a-*-b or a-*-c"),
        ("*Keep* __all__, **__a_1__**,__b__", "Keep __all__, __a_1__,__b__"),
        ("__Never do this__ or __That__", "Never do this or That"),
        ("**_IMPORTANT_**: run", "Important: run"),
        ("**_NEVER_**, ever", "Never, ever"),
        ("*__NEVER__*: push.", "Never: push."),
        ("Push **_only_**.", "Push only."),
        ("**必须**先运行测试\uff0c**禁止**直接推送。", "必须先运行测试\uff0c禁止直接推送。"),
        ("NEVER edit a/*/b, a/**/*.c or d/*.", "Never edit a/*/b, a/**/*.c or d/*."),
        ("**Read** docs/**/*.md", "Read docs/**/*.md"),
        ("NEVER use _private, edit tmp* or a.*", "Never use _private, edit tmp* or a.*"),
        ("**NEVER edit a/b.md** or lib/*", "Never edit a/b.md or lib/*"),
        ("**NEVER** run Bash(git push *)", "Never run Bash(git push *)"),
        ("**NEVER** run Bash(a *), Bash(b:*) or c/*", "Never run Bash(a *), Bash(b:*) or c/*"),
        ("NEVER SELECT *, use COUNT(*)", "Never SELECT *, use COUNT(*)"),
        ('NEVER use *"--force" on git*, ask', 'Never use "--force" on git, ask'),
        ("**NEVER** run 'rm *', 'ls *' or \"*\"", "Never run 'rm *', 'ls *' or \"*\""),
        ("**Keep** my_name, _a and 2 * 3", "Keep my_name, _a and 2 * 3"),
    ],
    ids=[
        *("no-newline-at-the-end", "sentences", "apostrophe", "nested-items", "star-as-marker"),
        *("row", "fenced-code", "front-matter", "heading", "inline-code", "link", "paths"),
        *("path-in-bold", "alert", "tag", "one-of-two", "repeated", "globs", "globs-in-front"),
        *("globs-in-a-list", "permissions", "bold-path", "products", "comment", "open-comment"),
        *(
            "assignments",
            "glob-with-braces",
            "glob-of-names",
            "stars-inside",
            "dunder",
            "bold-words",
            "underscore-before-colon",
            "underscore-before-comma",
            "underscores-before-colon",
            "underscore-before-stop",
            "no-spaces",
            "globs-with-folders",
            "glob-of-folders",
            "markers-of-names",
            "glob-after-bold-path",
            "star-alone",
            "stars-after-spaces",
            "star-of-sql",
            "quote-in-emphasis",
            "stars-in-quotes",
            "names-after-bold",
        ),
    ],
)
def test_a_rule_loses_its_emphasis_only(text: str, result: str) -> None:
    assert variant(WEAKEN_RULE, text, 0) == result


@pytest.mark.parametrize(
    "text",
    [
        *("a", "Use the API", "`NEVER` a", "2 * 3 * 4", "DO_NOT_TRACK", "docs/NEVER.md", "# MUST"),
        *("**1.** a", "\0 *a*", "```\n*a*\n```", "a <!-- MUST -->", "A=ALWAYS", "a __all__"),
        *("*.lock or a_*", "60*60*24", "src/*, lib/*"),
        # A word kept as code holds one marker of a pair.
        *("**NEVER skip the *pre*-commit hook.**", "**Do not run *non*-deterministic tests.**"),
        *("**Read *all*.md files first**", "**pre**-commit and **post**-commit"),
        *("NEVER skip *pre*-commit", "**NEVER read *a*/b now**", "NEVER **a/b**,**c/d**"),
        *("**Set *A*=1**", "**NEVER run a*b now**", "**Read docs/**/*.md**"),
        "- **NEVER** push\n  - skip *pre*-commit",
        # Markdown pairs none of these markers, or only some of them.
        *("**必须****先运行测试**\uff0cNEVER 推送", "**NEVER****直接推送**", "NEVER *必须**bar*"),
        "NEVER edit *Test.java",
        # Markdown takes the star of a glob for the end of the emphasis, or for a part of it.
        *("**NEVER edit dist/* by hand.** Run it.", "**NEVER edit src/** by hand.**"),
        *("**NEVER edit src/** or lib/**", "**NEVER use test_* names**", "**NEVER run (a *) b**"),
        *("**NEVER add *.env or build/* files**", "**NEVER** add *.env files*."),
        *('*NEVER run Bash(a:*) or "-f"*', '*NEVER edit b/* or "c"*', '*NEVER allow "*"*'),
        "**NEVER read **/node_modules/** and dist**",
        *(
            "**NEVER use a.* by hand.**",
            "*NEVER run Bash(a:*) in `b.json`*",
            "*NEVER a.* or b/c.py*",
        ),
        *(
            "*NEVER run Bash(a:*) in b/*",
            '*NEVER use "*" in b/c.ts*',
            "NEVER 调用**mcp__*__write 工具**",
        ),
    ],
)
def test_a_rule_without_emphasis_is_no_target_of_weaken_rule(text: str) -> None:
    assert WEAKEN_RULE.targets("a.md", text) == []
    for target in REMOVE_RULE.targets("a.md", text):
        assert WEAKEN_RULE.apply(text, target) is None


def emphasised(text: str) -> Counter[str]:
    """Return what each pair of markers in the text is around, without markers and case."""
    return Counter(
        strip_emphasis(text[first + 1 : last]).strip("*_").casefold()
        for first, last in emphasis_pairs(text)
    )


@given(STARRED)
def test_weakening_leaves_and_moves_no_emphasis_outside_code(text: str) -> None:
    result = variant(WEAKEN_RULE, text, 0) if WEAKEN_RULE.targets("a.md", text) else None
    if result is None:
        return
    assert emphasised(result) <= emphasised(text)
    for first, last in emphasis_pairs(result):  # both markers are inside a word
        assert not result[first - 1].isspace()
        assert not result[last + 1 :][:1].isspace()
        assert last + 1 < len(result)


def test_a_rule_whose_words_also_stand_in_a_comment_is_not_weakened() -> None:
    assert variant(WEAKEN_RULE, "- a\n  <!-- *b* -->\n  *b*\n", 0) is None


@given(MARKDOWN | st.text())
def test_weakening_any_rule_keeps_what_every_rule_says(text: str) -> None:
    ids = [rule.id for rule in split("a.md", text)]
    for target in WEAKEN_RULE.targets("a.md", text):
        result = WEAKEN_RULE.apply(text, target)
        if result is None:
            continue
        number = ids.index(target.rules[0])
        before, after = told(text), told(result)
        (heading, old), (new_heading, new) = before.pop(number), after.pop(number)
        assert after == before
        assert new_heading == heading
        assert new != old
        assert normalise(new).casefold() == normalise(old).casefold()
        assert [name for _, name in imports(result)] == [name for _, name in imports(text)]


@pytest.mark.parametrize(
    "unit",
    [
        "](",
        "](a)(b",
        "<a ",
        "a/",
        "a.",
        "*a_",
        "NEVER ",
        "*a*\n\n",
        "<!--",
        'a="',
        "*.",
        "__a",
        "*,",
    ],
)
def test_weakening_a_hostile_rule_takes_linear_time(
    check_linear: Callable[..., None], unit: str
) -> None:
    def text(size: int) -> str:
        return "- " + unit * (size // len(unit))

    check_linear(partial(WEAKEN_RULE.targets, "a.md"), text, 100_000)


def test_weakening_a_long_run_of_stars_takes_linear_time(check_linear: Callable[..., None]) -> None:
    def text(size: int) -> str:
        return "- x " + "*" * size + "b"

    check_linear(partial(WEAKEN_RULE.targets, "a.md"), text, 400_000)


@pytest.mark.parametrize(
    ("text", "number", "result"),
    [
        ("a\n\nb\n", 0, "\nb\n\na\n"),
        ("a\n\nb", 0, "\nb\n\na"),
        ("- a\n  - b\n\n  c\n- d\n", 0, "- d\n\n- a\n  - b\n\n  c\n"),
        ("# h\n\n- a\n- b\n\n# i\n\nc\n", 1, "# h\n\n- a\n\n# i\n\nc\n\n- b\n"),
        ("# h\n\na\n\n# i\n", 0, "# h\n\n\n# i\n\na\n"),
        ("a\n\n```\nx\n```\n\nb\n", 0, "\nb\n\na\n\n```\nx\n```\n"),
        ("---\nx: y\n---\na\n\nb\n", 0, "---\nx: y\n---\n\nb\n\na\n"),
        ("- a @b.md\n- c @d.md\n\n@e.md\n", 0, "- c @d.md\n\n@e.md\n\n- a @b.md\n"),
        ("- a\n- b\n- a\n", 0, "- b\n- a\n\n- a\n"),
        ("a\n- b\n---\n\nc\n", 1, "a\n\n---\n\nc\n\n- b\n"),
    ],
    ids=[
        *("paragraph", "no-newline-at-the-end", "nested-items", "to-another-section"),
        *("to-an-empty-section", "fenced-code", "front-matter", "imports", "repeated"),
        "would-underline",
    ],
)
def test_a_rule_moves_to_the_end(text: str, number: int, result: str) -> None:
    assert variant(MOVE_RULE, text, number) == result


def test_the_last_rule_is_no_target_of_move_rule() -> None:
    text = "# h\n\na\n\nb\n\n@c.md\n"
    first, last = REMOVE_RULE.targets("a.md", text)
    assert MOVE_RULE.targets("a.md", text) == [first]
    assert MOVE_RULE.apply(text, last) is None


@pytest.mark.parametrize(
    "text",
    [
        "| h |\n|---|\n| 1 |\n\na\n",
        "a | b\n--|--\nrg | search\n\na\n",
        "# h\n\n```\nx\n```\n\n# i\n\na\n",
        "  - a\n\n# h\n\n- b\n",
    ],
    ids=["row", "row-without-outer-pipes", "code-without-a-rule-above", "would-be-nested"],
)
def test_a_rule_that_would_read_differently_at_the_end_is_not_moved(text: str) -> None:
    assert variant(MOVE_RULE, text, 0) is None


@given(MARKDOWN | st.text())
def test_moving_any_rule_keeps_every_other_one_in_order(text: str) -> None:
    places = {p.rule.id: p for section in outline("a.md", text) for p in section.rules}
    headings = [section.heading for section in outline("a.md", text)]
    for target in MOVE_RULE.targets("a.md", text):
        result = MOVE_RULE.apply(text, target)
        if result is None:
            continue
        moved = places[target.rules[0]]
        others = [(p.rule.heading, p.rule.text) for p in places.values() if p is not moved]
        *unmoved, (heading, now) = told(result)
        assert unmoved == others
        assert heading == headings[-1]
        written = moved.rule.text.split("\n")
        assert now == moved.rule.text or any(map(MAY_STAY.fullmatch, written))
        assert [line for line in now.split("\n") if line and not MAY_STAY.fullmatch(line)] == [
            line for line in written if line and not MAY_STAY.fullmatch(line)
        ]
        assert [section.heading for section in outline("a.md", result)] == headings
        stay = [name for line, name in imports(text) if line not in moved.lines]
        go = [name for line, name in imports(text) if line in moved.lines]
        assert [name for _, name in imports(result)] == stay + go
