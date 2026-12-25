"""What every check of the survey looks at: the guidance texts, and the files on the disk."""

from __future__ import annotations

import os
import posixpath
from bisect import bisect_left
from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._errors import SetupError
from black_temple._setup.discovery import (
    is_file_inside,
    read_text,
    real_path,
    split_files,
    walk,
)
from black_temple._setup.markdown import target_path

if TYPE_CHECKING:
    from pathlib import Path

    from black_temple._setup.model import Setup

# Linux opens no longer path, and following links in one takes quadratic time.
_MAX_PATH = 4096
# Kept out of version control by design, so a fresh checkout lacks them.
_PERSONAL = frozenset(("CLAUDE.local.md", "settings.local.json"))


@dataclass(frozen=True)
class Guide:
    """A guidance file: one whose text is split into rules."""

    path: str
    base: str
    """Where the file really is: what its links and names are relative to."""
    kind: str
    text: str


class Disk:
    """The files below the root. Every path it is given has to be relative and inside the root."""

    def __init__(self, root: Path) -> None:
        """List the files once."""
        self.paths = walk(root)
        self._root = root
        # Reversed and sorted, the paths with one ending stand together.
        self._reversed = sorted(f"/{path}"[::-1] for path in self.paths)
        self._texts: dict[str, str] = {}

    def is_missing(self, path: str) -> bool:
        """Return whether there is certainly nothing at ``path``; a refusal proves nothing."""
        if len(path) > _MAX_PATH or posixpath.basename(path) in _PERSONAL:
            return False
        file = self._root / path
        try:
            # A link in the setup may lead out of it, and what is there is not the setup's to tell:
            # relative_to raises a ValueError.
            real = file.resolve().relative_to(self._root)
        except (OSError, RuntimeError, ValueError):  # not allowed, too long, a loop, a NUL
            return False
        try:
            file.stat()
        except (FileNotFoundError, NotADirectoryError):
            return not self._is_in_empty_directory(real)
        except (OSError, ValueError):
            return False
        return False

    def _is_in_empty_directory(self, real: Path) -> bool:
        """Return whether the deepest directory that exists on the way to ``real`` is empty.

        Git does not store empty directories, so that is a submodule nobody has checked out. The
        root does not count.
        """
        folders = real.parts[:-1]
        try:
            # Bisected, because a path may have thousands of parts.
            depth = bisect_left(
                range(1, len(folders) + 1),
                x=True,
                key=lambda parts: not (self._root / "/".join(folders[:parts])).is_dir(),
            )
            with os.scandir(self._root / "/".join(folders[:depth])) as entries:
                return depth > 0 and next(entries, None) is None
        except OSError:  # not allowed to look: it may be
            return True

    def names_a_file(self, base: str, name: str) -> bool:
        """Return whether ``name``, written in the file ``base``, may mean an existing file.

        It may be relative to that file or to the root, or be the end of any path. A name that
        points out of the root counts as well, because nothing is looked up there.
        """
        places = {target_path(base, name), target_path("", name)} - {None}
        ending = f"/{posixpath.normpath(name)}"[::-1]
        index = bisect_left(self._reversed, ending)
        return (
            not places
            or any(path.startswith(ending) for path in self._reversed[index : index + 1])
            or not all(self.is_missing(place) for place in places if place)
        )

    def read(self, path: str) -> str:
        """Return the text of a file, read only once.

        Raises:
            SetupError: The file cannot be read or is not UTF-8.
        """
        if path not in self._texts:
            self._texts[path] = read_text(self._root, path)
        return self._texts[path]

    def read_if_possible(self, path: str) -> str | None:
        """Return the text of a file; None if it is not a readable UTF-8 file inside the root."""
        if not is_file_inside(self._root, path):
            return None
        try:
            return self.read(path)
        except SetupError:
            return None


class Context:
    """One survey: the setup, its guidance files and the disk."""

    def __init__(self, setup: Setup) -> None:
        """Read every guidance file."""
        self.setup = setup
        self.disk = Disk(setup.root)
        self.guides = []
        for file in split_files(setup.root, setup.files):
            base = real_path(setup.root, file.path)
            self.guides.append(Guide(file.path, base, file.kind, self.disk.read(base)))
