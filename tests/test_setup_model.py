"""The setup model: what is loaded, and what is refused."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

import pytest

from black_temple import _errors
from black_temple._setup.discovery import SetupFile
from black_temple._setup.model import load_setup

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    Write = Callable[[dict[str, str]], None]
    Link = Callable[[str, str], None]


def test_a_setup_holds_its_files_and_rules_in_order(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "- b\n- a", ".mcp.json": "{}", ".claude/rules/r.md": "# H\n\nc"})
    setup = load_setup(root)
    assert setup.root == root
    assert setup.files == (
        SetupFile(".claude/rules/r.md", "rules", loaded=True),
        SetupFile(".mcp.json", "connectors", loaded=True),
        SetupFile("CLAUDE.md", "instructions", loaded=True),
    )
    assert [(rule.path, rule.line, rule.heading, rule.text) for rule in setup.rules] == [
        (".claude/rules/r.md", 3, "H", "c"),
        ("CLAUDE.md", 1, "", "b"),
        ("CLAUDE.md", 2, "", "a"),
    ]


def test_the_root_may_be_a_string_a_link_or_left_out(
    root: Path, write: Write, link: Link, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"CLAUDE.md": "a"})
    link("../alias", "root")
    monkeypatch.chdir(root)
    expected = load_setup(root)
    assert load_setup() == expected
    assert load_setup("../root") == expected
    assert load_setup(root.parent / "alias") == expected


def test_a_file_that_is_not_loaded_has_no_rules(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "a", "AGENTS.md": "b"})
    setup = load_setup(root)
    assert SetupFile("AGENTS.md", "instructions", loaded=False) in setup.files
    assert [rule.text for rule in setup.rules] == ["a"]


def test_a_setup_cannot_be_changed(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "a"})
    with pytest.raises(dataclasses.FrozenInstanceError):
        load_setup(root).files = ()  # type: ignore[misc]  # the point of the test


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("absent", "does not exist or cannot be opened. Give the directory of the setup."),
        ("nul\0", "does not exist or cannot be opened. Give the directory of the setup."),
        ("README.md", "is not a directory. Give the directory of the setup."),
        ("", "holds no setup: no CLAUDE.md, AGENTS.md, .mcp.json or setup file in .claude/."),
    ],
)
def test_a_root_without_a_setup_is_refused(
    root: Path, write: Write, path: str, reason: str
) -> None:
    write({"README.md": "", ".claude/notes.txt": ""})
    with pytest.raises(_errors.SetupError) as caught:
        load_setup(root / path)
    assert str(caught.value).startswith(f"{root / path} {reason}")


def test_a_loop_of_links_is_refused(root: Path, link: Link) -> None:
    link("a", "b")
    link("b", "a")
    with pytest.raises(_errors.SetupError, match="cannot be opened"):
        load_setup(root / "a")
