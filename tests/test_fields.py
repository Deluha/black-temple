"""Reading a table: every key is known and typed, and a message names the key, never the value."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from black_temple._errors import ExperimentError
from black_temple._fields import Table

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.mark.parametrize(
    ("value", "read", "expected"),
    [
        ("a b", lambda t: t.text("k"), "a b"),
        ("", lambda t: t.any_text("k"), ""),
        ("a\0", lambda t: t.any_text("k", nul=True), "a\0"),
        ("a", lambda t: t.optional_text("k"), "a"),
        ("b", lambda t: t.choice("k", ("a", "b")), "b"),
        ("./a//b/", lambda t: t.path("k"), "a/b"),
        ("a..b/.c", lambda t: t.path("k"), "a..b/.c"),
        (3, lambda t: t.whole("k"), 3),
        (3, lambda t: t.number("k"), 3.0),
        (0.5, lambda t: t.optional_number("k"), 0.5),
        (["a", "b"], lambda t: t.texts("k"), ("a", "b")),
        ({"a": 1}, lambda t: t.values("k"), {"a": 1}),
        (0, lambda t: t.whole("k", least=0), 0),
        (False, lambda t: t.flag("k"), False),
        ([1, "a\0"], lambda t: t.entries("k"), [1, "a\0"]),
        ([], lambda t: t.tables("k", least=0), []),
        (None, lambda t: t.is_null("k"), True),
        (0, lambda t: t.is_null("k"), False),
    ],
)
def test_a_value_is_read(value: object, read: Callable[[Table], object], expected: object) -> None:
    table = Table({"k": value})
    assert "k" in table
    assert read(table) == expected
    table.done()


@pytest.mark.parametrize(
    ("read", "expected"),
    [
        (lambda t: t.text("k", "d"), "d"),
        (lambda t: t.any_text("k"), ""),
        (lambda t: t.optional_text("k"), None),
        (lambda t: t.choice("k", ("a", "b"), "a"), "a"),
        (lambda t: t.whole("k", 2), 2),
        (lambda t: t.number("k", 2), 2.0),
        (lambda t: t.optional_number("k"), None),
        (lambda t: t.texts("k"), ()),
        (lambda t: t.values("k"), {}),
        (lambda t: "x" in t.table("k"), False),
    ],
)
def test_a_missing_key_has_a_default(read: Callable[[Table], object], expected: object) -> None:
    assert read(Table({})) == expected


@pytest.mark.parametrize(
    "read",
    [
        lambda t: t.text("k"),
        lambda t: t.choice("k", ("a",)),
        lambda t: t.path("k"),
        lambda t: t.whole("k"),
        lambda t: t.number("k"),
        lambda t: t.table("k", required=True),
        lambda t: t.tables("k"),
        lambda t: t.tables("k", least=0),
        lambda t: t.entries("k"),
        lambda t: t.flag("k"),
    ],
)
def test_a_missing_key_without_a_default_is_an_error(read: Callable[[Table], object]) -> None:
    with pytest.raises(ExperimentError, match=r"^task\[2\]\.k is missing"):
        read(Table({}, "task[2]"))


@pytest.mark.parametrize(
    ("value", "read"),
    [
        (" ", lambda t: t.text("k")),
        (4711, lambda t: t.text("k")),
        (4711, lambda t: t.any_text("k")),
        ("hunter2\0", lambda t: t.text("k")),
        ("hunter2\0", lambda t: t.any_text("k")),
        ("", lambda t: t.optional_text("k")),
        ("hunter2", lambda t: t.choice("k", ("a", "b"))),
        (["a"], lambda t: t.choice("k", ("a", "b"))),
        ("hunter2", lambda t: t.whole("k")),
        (True, lambda t: t.whole("k")),
        (0, lambda t: t.whole("k")),
        (4711.5, lambda t: t.whole("k")),
        ("hunter2", lambda t: t.number("k")),
        (True, lambda t: t.number("k")),
        (0, lambda t: t.number("k")),
        (-4711, lambda t: t.optional_number("k")),
        (float("inf"), lambda t: t.number("k")),
        (float("nan"), lambda t: t.number("k")),
        (4711 * 10**400, lambda t: t.number("k")),
        ("hunter2", lambda t: t.texts("k")),
        (["hunter2", 1], lambda t: t.texts("k")),
        ([""], lambda t: t.texts("k")),
        ("hunter2", lambda t: t.values("k")),
        ([{}], lambda t: t.table("k")),
        ({"hunter2": 1}, lambda t: t.tables("k")),
        ([], lambda t: t.tables("k")),
        ([{}, "hunter2"], lambda t: t.tables("k")),
        (-4711, lambda t: t.whole("k", least=0)),
        ("hunter2", lambda t: t.entries("k")),
        (4711, lambda t: t.flag("k")),
    ],
)
def test_a_wrong_value_is_named_by_its_key_only(
    value: object, read: Callable[[Table], object]
) -> None:
    with pytest.raises(ExperimentError, match=r"^budget\.k") as caught:
        read(Table({"k": value}, "budget"))
    assert "hunter2" not in str(caught.value)
    assert "4711" not in str(caught.value)


@pytest.mark.parametrize(
    "path", ["..", "a/../b", "../a", "/a", "~/a", "~", "C:/a", "c:a", "a\\b", ".", "./", "//a"]
)
def test_a_path_stays_inside_its_folder(path: str) -> None:
    with pytest.raises(ExperimentError, match="inside its folder"):
        Table({"k": path}).path("k")


def test_the_place_of_a_nested_table_is_told() -> None:
    table = Table({"task": [{}, {"judges": [{"kind": 1}]}]})
    judge = table.tables("task")[1].tables("judges")[0]
    with pytest.raises(ExperimentError, match=r"^task\[2\]\.judges\[1\]\.kind must"):
        judge.text("kind")


def test_an_unknown_key_is_refused() -> None:
    table = Table({"path": "a", "pth": "hunter2"}, "setup")
    table.text("path")
    with pytest.raises(ExperimentError, match=r"^setup\.pth is not a known key.*path") as caught:
        table.done()
    assert "hunter2" not in str(caught.value)
