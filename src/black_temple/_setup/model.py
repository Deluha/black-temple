"""The setup under survey: its files and the rules they hold."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._errors import SetupError
from black_temple._setup.discovery import SetupFile, discover, read_text, split_files
from black_temple._setup.rules import Rule, split

if TYPE_CHECKING:
    import os


@dataclass(frozen=True)
class Setup:
    """The files and rules that steer a coding agent in one directory."""

    root: Path
    """The directory, as an absolute path with symbolic links followed."""

    files: tuple[SetupFile, ...]
    """The files that make up the setup, sorted by path."""

    rules: tuple[Rule, ...]
    """The rules in those files, sorted by path and line."""


def load_setup(root: str | os.PathLike[str] = ".") -> Setup:
    """Read the setup in a directory. Nothing is changed or run.

    Args:
        root: The directory that holds the setup, usually the root of a repository.

    Returns:
        The files that make up the setup, and their rules.

    Raises:
        SetupError: ``root`` is not a directory or holds no setup, or one of its files cannot be
            read.
    """
    try:
        folder = Path(root).resolve(strict=True)
        is_directory = folder.is_dir()
    except (OSError, RuntimeError, ValueError) as err:  # RuntimeError: a loop of links, in 3.11
        message = f"{root} does not exist or cannot be opened. Give the directory of the setup."
        raise SetupError(message) from err
    if not is_directory:
        message = f"{root} is not a directory. Give the directory of the setup."
        raise SetupError(message)
    files = discover(folder)
    if not files:
        message = (
            f"{root} holds no setup: no CLAUDE.md, AGENTS.md, .mcp.json or setup file in .claude/."
            " Check the path."
        )
        raise SetupError(message)
    rules = (
        rule
        for f in split_files(folder, files)
        for rule in split(f.path, read_text(folder, f.path))
    )
    return Setup(folder, tuple(files), tuple(rules))
