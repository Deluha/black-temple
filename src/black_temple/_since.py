"""What a change affects: the setup as it is, compared with one revision in its git repository.

Git is only read, and no blob is compared by git itself: its diff may start programs that the
repository chooses, and refreshes the index. The object identifiers say which files are the same.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import unicodedata
from collections import deque
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

from black_temple._errors import ExperimentError
from black_temple._findings import shorten
from black_temple._redact import Secrets
from black_temple._setup.discovery import (
    FOREIGN_MARKS,
    SKIPPED_DIRECTORIES,
    kind_of,
    missing,
    read_text,
)
from black_temple._setup.hooks import SETTINGS, started_commands
from black_temple._setup.rules import split
from black_temple._text import newlines, printable
from black_temple._workspace import WorkspaceError, run_git, tracked

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterator, Mapping

    from black_temple._config import ExperimentFile
    from black_temple._exec import Finished
    from black_temple._setup.discovery import SetupFile
    from black_temple._setup.model import Setup
    from black_temple._setup.rules import Rule

COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
"""The full identifier of a commit, in either format of a repository."""

_SHORT = 12  # characters of a commit that are shown
_LINK = "120000"  # the mode of a symbolic link in a tree
_PLAIN = "100644"
_EXECUTABLE = "100755"
_MAX_LINKS = 40  # Linux follows no more on the way to one file
_SHA1 = 40  # characters of an identifier; of the other format it has 64
_ON_THE_DISK = r"^core\.(filemode|symlinks|ignorecase|precomposeunicode)$"
_READ_ONLY = {
    # A partial clone would fetch what it lacks. A git that does not know the first has no
    # transport to do it with.
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_ALLOW_PROTOCOL": "none",
    # Else another commit could stand in for the one that is named.
    "GIT_NO_REPLACE_OBJECTS": "1",
}


class _Old(NamedTuple):
    """One file of the revision."""

    path: str
    mode: str
    blob: str

    @property
    def executable(self) -> bool:
        return self.mode == _EXECUTABLE


class _Disk(NamedTuple):
    """What the disk of the working tree can tell apart, as git noted it in its settings."""

    has_modes: bool
    """Whether the executable bit of a file means anything to git."""
    has_links: bool
    """Whether git makes symbolic links, or else plain files that hold where they lead."""
    has_cases: bool
    has_forms: bool
    """Whether names that differ only in how Unicode composes their letters are two."""

    def key(self, path: str) -> str:
        """Return what all spellings of a path that lead to one file have in common."""
        path = path if self.has_forms else unicodedata.normalize("NFC", path)
        return path if self.has_cases else path.casefold()


@dataclass(frozen=True)
class Since:
    """The state of a setup at a revision, and what differs from it now."""

    revision: str
    """As it was given."""
    commit: str
    """The full identifier of the commit it names."""
    everything: bool
    """Whether the experiment file changed or cannot be compared, which affects everything."""
    root: Path
    disk: _Disk
    old: Mapping[str, _Old]
    """The files of the revision below the root, by the key of their path."""
    listed: Mapping[str, str]
    """The files that git tracks or would track now, by the key of their path."""
    without: tuple[Path, ...]
    """Files and folders that are no part of the setup, links resolved."""

    @property
    def name(self) -> str:
        """The revision as it was given, fit to be shown, with the start of its commit."""
        return f"{_shown(self.revision)} ({self.commit[:_SHORT]})"

    def has_changed(self, files: Collection[SetupFile]) -> bool:
        """Return whether any of the setup's files is new, changed or gone.

        Raises:
            SetupError: A file of the setup cannot be read.
        """
        if self.everything or any(self._differs(file.path) for file in files):
            return True
        if any(file.path == SETTINGS for file in files) and self._has_changed_script():
            return True
        # A file is part of the setup by its place, or because another names it, which still does.
        present = {self.disk.key(file.path) for file in files}
        lost = [old.path for key, old in self.old.items() if key not in present]
        gone = {path for path in lost if kind_of(path) and self._was_open(path)}
        # Without its mark a folder is looked into, and what it holds may be new to the setup.
        gone |= {
            path
            for path in lost
            if PurePosixPath(path).name in FOREIGN_MARKS and not os.path.lexists(self.root / path)
        }
        gone |= missing(self.root, files)
        return any(self._was_file(path) and not self._is_left_out(path) for path in gone)

    def _has_changed_script(self) -> bool:
        """Return whether a file differs whose name is in a command of the settings.

        Discovery passes over a command whose shape is not clear. Here the script counts all the
        same: a trial too many is acceptable, a change that goes unseen is not.
        """
        commands = self.disk.key("\n".join(started_commands(read_text(self.root, SETTINGS))))
        new = (p for k, p in self.listed.items() if k not in self.old and (self.root / p).is_file())
        return any(
            self.disk.key(PurePosixPath(path).name) in commands and self._differs(path)
            for path in (*(old.path for old in self.old.values()), *new)
        )

    def affected(self, setup: Setup) -> frozenset[Rule]:
        """Return the rules whose identifiers the same file did not have at the revision."""
        if self.everything:
            return frozenset(setup.rules)
        before: set[str] = set()
        changed = {path for path in {r.path for r in setup.rules} if self._differs(path)}
        for path in changed:
            before |= self._rules_before(path)
        return frozenset(r for r in setup.rules if r.path in changed and r.id not in before)

    def _rules_before(self, path: str) -> set[str]:
        """Return the identifiers of a file's old rules; none where its old text cannot be read."""
        *links, file = _way(self.root, path)
        old = self._old(file)
        if old is None or any(map(self._is_other, links)):
            return set()
        text = _text(self.root, old)
        if text is None:
            return set()
        return {rule.id for rule in split(path, newlines(text.removeprefix("\ufeff")))}

    def _differs(self, path: str) -> bool:
        """Return whether a file, or a link on the way to it, is not as it was."""
        return not self._is_left_out(path) and any(
            self._is_other(place) for place in _way(self.root, path)
        )

    def _is_other(self, place: Path) -> bool:
        if not place.is_relative_to(self.root):
            return True
        old = self._old(place)
        if self._key(place) not in self.listed:  # git ignores it, so it counts as not there
            return old is not None
        if old is None or not _is_same(place, old, self.root):
            return True
        has_mode = self.disk.has_modes and not place.is_symlink()
        return has_mode and _is_executable(place) != old.executable

    def _old(self, place: Path) -> _Old | None:
        return self.old.get(self._key(place)) if place.is_relative_to(self.root) else None

    def _key(self, place: Path) -> str:
        return self.disk.key(place.relative_to(self.root).as_posix())

    def _was_open(self, path: str) -> bool:
        """Return whether discovery would have looked into the folders of a file, as it was."""
        folders = PurePosixPath(path).parents[:-1]  # without the root
        return not any(
            folder.name in SKIPPED_DIRECTORIES
            or any(self.disk.key(f"{folder}/{mark}") in self.old for mark in FOREIGN_MARKS)
            for folder in folders
        )

    def _was_file(self, path: str) -> bool:
        """Return whether a path led to a file below the root, over links as they were."""
        *_, last = _way(self.root, path, self._old_target)
        return self._old(last) is not None

    def _old_target(self, place: Path) -> Path | None:
        old = self._old(place)
        # One that cannot be read counts as a file, so that its loss is a change.
        text = _text(self.root, old) if old and old.mode == _LINK else None
        return None if text is None else Path(text)

    def _is_left_out(self, path: str) -> bool:
        real = Path(os.path.realpath(self.root / path))
        return any(real.is_relative_to(place) for place in self.without)


def compare(experiment: ExperimentFile, revision: str, *, without: Collection[Path] = ()) -> Since:
    """Look up what the setup of an experiment file was at a revision. Nothing is changed.

    Args:
        experiment: The experiment file.
        revision: What names a commit, in any way git knows.
        without: Files that are no part of the setup, such as the reports to write. Neither are
            the records.

    Raises:
        ExperimentError: The setup is in no git repository, or the revision is not known there.
        WorkspaceError: Git is missing or fails.
    """
    root = experiment.root
    commit = _resolve(root, revision)
    disk = _disk(root)
    old = _tree(root, commit, disk, "-r")
    if old is None:
        message = (
            f"git could not list the files of {_shown(revision)}. A partial clone may lack them: "
            f"git diff {commit[:_SHORT]} fetches them. In any other, run git fsck."
        )
        raise ExperimentError(message)
    left_out = [Path(os.path.realpath(place)) for place in (experiment.records, *without)]
    return Since(
        revision=revision,
        commit=commit,
        everything=_is_other_experiment(experiment.path, commit, disk),
        root=root,
        disk=disk,
        old=old,
        listed={disk.key(path): path for path in (p.rstrip("/") for p in tracked(root))},
        # A records folder above the setup holds the setup as well, which does not leave it out.
        without=tuple(place for place in left_out if not root.is_relative_to(place)),
    )


def _resolve(root: Path, revision: str) -> str:
    """Return the full identifier of the commit that a revision names."""
    done = _git(root, "rev-parse", "--is-inside-work-tree")
    if done.code != 0 or done.stdout.strip() != "true":
        cause = next(iter(done.stderr.splitlines()), "it is no working tree")
        message = (
            f"--since needs the setup in a git repository, and git finds none at {root}: {cause}. "
            "Run without --since to try everything."
        )
        raise ExperimentError(message)
    # The revision may begin with "-", and only by itself may it be a search such as ":/text". From
    # here on only the commit is used.
    found = _identifier(root, revision)
    commit = found and _identifier(root, f"{found}^{{commit}}")
    if not commit:
        message = (
            f"--since {_shown(revision)} names no commit of this repository. Check the name; a "
            "shallow clone may not have the commit, so fetch it first."
        )
        raise ExperimentError(message)
    return commit


def _identifier(root: Path, name: str) -> str | None:
    """Return the full identifier of the one object that a name stands for."""
    # A short identifier may be that of a file as well, which is not meant.
    settings = ("-c", "core.disambiguate=committish")
    done = _git(root, *settings, "rev-parse", "--verify", "--quiet", "--end-of-options", name)
    found = done.stdout.strip()
    return found if done.code == 0 and COMMIT.fullmatch(found) else None


def _disk(root: Path) -> _Disk:
    done = _git(root, "config", "--type=bool", "--get-regexp", _ON_THE_DISK)
    noted = dict(line.split() for line in done.stdout.splitlines())  # the last one counts
    return _Disk(
        has_modes=os.name != "nt" and noted.get("core.filemode") != "false",
        has_links=noted.get("core.symlinks") != "false",
        has_cases=noted.get("core.ignorecase") != "true",
        has_forms=noted.get("core.precomposeunicode") != "true",
    )


def _tree(folder: Path, commit: str, disk: _Disk, *arguments: str) -> dict[str, _Old] | None:
    """Return files of a commit by the key of their path in the folder, or None if git fails."""
    done = _git(folder, "ls-tree", "-z", commit, *arguments)
    if done.code != 0:
        return None
    files: dict[str, _Old] = {}
    for line in filter(None, done.stdout.split("\0")):
        entry, _, path = line.partition("\t")
        mode, kind, blob = entry.split()
        if kind != "blob":  # a submodule, or a folder
            continue
        if mode == _LINK and not disk.has_links:
            mode = _PLAIN
        key = disk.key(path)
        # The disk holds only one of two files with one key. Without a blob it counts as changed.
        files[key] = _Old(path, mode, "" if key in files else blob)
    return files


def _is_other_experiment(path: Path, commit: str, disk: _Disk) -> bool:
    """Return whether the experiment file is not as it was, or cannot be compared."""
    if path.is_symlink():
        return True
    # In its own folder, which may be outside the setup, and then even in no repository.
    folder = Path(os.path.realpath(path.parent))
    old = (_tree(folder, commit, disk) or {}).get(disk.key(path.name))
    return old is None or not _is_same(path, old, folder)


def _is_same(place: Path, old: _Old, folder: Path) -> bool:
    """Return whether a file or link has the content it had, line ends aside.

    Args:
        place: The file or link.
        old: What it was.
        folder: One in the repository.
    """
    try:
        if place.is_symlink():
            target = os.readlink(place).replace(os.sep, "/")  # noqa: PTH115  # a Path drops "./"
            return old.mode == _LINK and old.blob == _blob(os.fsencode(target), old)
        content = place.read_bytes()
    except OSError:
        return False
    if old.mode == _LINK:
        return False
    # Git may have put the line ends of Windows into the working tree, but not into the commit.
    as_committed = content.replace(b"\r\n", b"\n")
    if old.blob in {_blob(content, old), _blob(as_committed, old)}:
        return True
    # The commit itself may have them. Its text holds no mark of a wrong byte, so none is equal.
    text = _text(folder, old)
    return text is not None and newlines(text) == newlines(content.decode("utf-8", "replace"))


def _is_executable(file: Path) -> bool:
    return bool(file.stat().st_mode & stat.S_IXUSR)  # the one bit that git looks at


def _text(folder: Path, old: _Old) -> str | None:
    """Return the content of an old file or link, or None where it cannot be read as text."""
    try:
        done = _git(folder, "cat-file", "blob", old.blob)
    except WorkspaceError:  # too large
        return None
    # Not there, as in a partial clone, or not UTF-8.
    return None if done.code != 0 or "\ufffd" in done.stdout else done.stdout


def _blob(content: bytes, like: _Old) -> str:
    """Return the identifier git gives a content, in the format of another."""
    algorithm = "sha1" if len(like.blob) == _SHA1 else "sha256"
    header = b"blob %d\0" % len(content)
    return hashlib.new(algorithm, header + content, usedforsecurity=False).hexdigest()


def _target(place: Path) -> Path | None:
    return place.readlink() if place.is_symlink() else None


def _way(
    root: Path, path: str, target_of: Callable[[Path], Path | None] = _target
) -> Iterator[Path]:
    """Yield each link that is followed on the way to a file, and last the file itself.

    Args:
        root: Where the path begins.
        path: The path of the file, which need not exist.
        target_of: Returns where a link leads, or None for what is no link.
    """
    place, rest, links = root, deque(Path(path).parts), 0
    while rest:
        name = rest.popleft()
        place = place.parent if name == ".." else place / name
        if (target := target_of(place)) is not None:
            yield place
            links += 1
            if links > _MAX_LINKS:  # they lead in a circle, so to no file
                yield root
                return
            rest.extendleft(reversed(target.parts))  # an absolute one begins with its root
            place = place.parent
    yield place


def _shown(revision: str) -> str:
    # Hidden first: a secret that was cut or escaped would no longer be recognised.
    return shorten(printable(Secrets().hide(revision)))


def _git(folder: Path, *arguments: str) -> Finished:
    return run_git(folder, *arguments, purpose="look up a revision", settings=_READ_ONLY)
