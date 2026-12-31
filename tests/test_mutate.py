"""The mutation operators: each changes its target, and nothing else."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from black_temple._mutate.contract import Target
from black_temple._mutate.registry import OPERATORS
from black_temple._setup.markdown import imports
from black_temple._setup.rules import normalise, outline, split

REMOVE_RULE = OPERATORS["remove-rule"]
REFERENCE = Path(__file__).parents[1] / "docs" / "reference" / "operators.md"
LINES = (
    *("", "", "a", "b *c*", "- a", "  - b", "  c", "-", "1. a", "2. b", "    d", "# h", "==="),
    *("---", "***", "a | b", "|--|--|", "| 1 | 2 |", "```", "  ```", "- ```", "> q", "<!-- x"),
    *("-->", "<pre>", "</pre>", "<div>", "@a.md", "x: y", "\t- e", "\0", "\u2028"),
)
MARKDOWN = st.lists(
    st.sampled_from(LINES) | st.text(alphabet="ab -*_`~#|<>!:1.\té", max_size=8), max_size=14
).map("\n".join)


def without_rule(text: str, number: int) -> str | None:
    """Remove the rule with this place in the file, counted from 0."""
    return REMOVE_RULE.apply(text, REMOVE_RULE.targets("a.md", text)[number])


def test_the_registry_is_sorted_and_names_each_operator() -> None:
    assert list(OPERATORS) == sorted(OPERATORS)
    assert all(operator.name == name for name, operator in OPERATORS.items())


def test_the_reference_describes_every_operator() -> None:
    documented = re.findall(
        r"^## `([a-z-]+)`$", REFERENCE.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert documented == list(OPERATORS)


def test_the_sample_of_the_reference_is_what_the_operator_does() -> None:
    before, after = re.findall(
        r"^```markdown\n(.*?)^```$", REFERENCE.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL
    )
    assert without_rule(before, 1) == after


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
    assert without_rule("<pre>\na\n\n@b.md\n</pre>\n", 0) is None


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
        either = ("\n".join([*above, *below]), "\n".join([*above, "", *below]))
        result = REMOVE_RULE.apply(text, target)
        if result is not None:
            assert result in either
            assert [name for _, name in imports(result)] == [
                name for line, name in imports(text) if not placed.rule.line <= line <= placed.last
            ]
