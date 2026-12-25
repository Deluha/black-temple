"""The installed package: version, typing marker, and the public API as a program uses it."""

from __future__ import annotations

import dataclasses
import subprocess
import sys
from importlib.metadata import version
from importlib.resources import files
from typing import TYPE_CHECKING

import pytest

import black_temple

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def test_version_comes_from_the_distribution_metadata() -> None:
    assert black_temple.__version__ == version("black-temple")


def test_package_ships_the_typing_marker() -> None:
    assert files("black_temple").joinpath("py.typed").is_file()


def test_the_public_names_are_the_documented_ones() -> None:
    assert black_temple.__all__ == [
        "BlackTempleError",
        "Finding",
        "Rule",
        "Setup",
        "SetupError",
        "SetupFile",
        "__version__",
        "load_setup",
        "survey",
    ]
    for name in black_temple.__all__:
        assert hasattr(black_temple, name)


@pytest.mark.parametrize(
    ("public", "fields"),
    [
        (black_temple.Setup, ["root", "files", "rules"]),
        (black_temple.SetupFile, ["path", "kind", "loaded"]),
        (black_temple.Rule, ["id", "path", "line", "heading", "text"]),
        (black_temple.Finding, ["kind", "severity", "path", "line", "message"]),
    ],
)
def test_the_types_have_the_documented_fields(public: type, fields: list[str]) -> None:
    assert [field.name for field in dataclasses.fields(public)] == fields


def test_a_program_can_survey_a_setup(root: Path, write: Callable[[dict[str, str]], None]) -> None:
    write({"CLAUDE.md": "# Rules\n\n- Read [the guide](guide.md)."})
    setup = black_temple.load_setup(root)
    assert setup.root == root
    assert setup.files == (black_temple.SetupFile("CLAUDE.md", "instructions", loaded=True),)
    (rule,) = setup.rules
    assert rule.id.startswith("CLAUDE.md#")
    assert (rule.path, rule.line, rule.heading) == ("CLAUDE.md", 3, "Rules")
    assert rule.text == "Read [the guide](guide.md)."
    message = "the link to guide.md leads nowhere; fix the path or remove the link"
    assert black_temple.survey(setup) == (
        black_temple.Finding("dead-link", "error", "CLAUDE.md", 3, message),
    )


def test_one_exception_type_catches_every_failure(root: Path) -> None:
    with pytest.raises(black_temple.BlackTempleError) as caught:
        black_temple.load_setup(root / "absent")
    assert isinstance(caught.value, black_temple.SetupError)


def test_the_import_leaves_the_command_line_out() -> None:
    code = (
        "import sys, black_temple;"
        "print(sorted({'argparse', 'black_temple._cli', 'black_temple._console'} & {*sys.modules}))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout == "[]\n"
