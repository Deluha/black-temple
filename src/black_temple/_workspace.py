"""The disposable copy: the only code that creates, changes and removes a working copy.

A ``Snapshot`` freezes the setup under test once per run. Each trial gets a ``Workspace`` made from
it: a fresh copy with a git history of one commit and no remote. The copy keeps a trial's work apart
from the setup; it is not a sandbox.
"""

from __future__ import annotations

import codecs
import contextlib
import enum
import hashlib
import os
import posixpath
import re
import shutil
import stat
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._errors import BlackTempleError, reason
from black_temple._exec import Finished, ProgramError, minimal_environment, run_program
from black_temple._setup.discovery import FOREIGN_MARKS, SKIPPED_DIRECTORIES, is_junction
from black_temple._text import newlines

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping

WHY_OMITTED = (
    "Nested repositories, virtual environments, folders that tools fill, and links that are "
    "absolute, lead out of the setup or cannot be made here are no part of a trial. If a task "
    "needs them, put the files into the setup."
)
"""What to say of the paths that a ``Snapshot`` names as ``omitted``."""

_PREFIX = "black-temple-"
_CACHE = "__pycache__"
_NUL = "\0"
_LINE_END = re.compile(r"\r\n|\r|\n")
_GENERATED_DIRECTORIES = SKIPPED_DIRECTORIES | {_CACHE}
_ENVIRONMENT_MARKS = FOREIGN_MARKS - SKIPPED_DIRECTORIES  # of a virtual environment
_GIT_TIMEOUT = 120.0
_REMOVAL_ATTEMPTS = 10
_REMOVAL_PAUSE = 0.2  # seconds; a process that is just ending may still hold or write a file
_DEFAULT_BRANCH = "main"
_COPY_GIT = {
    # The user's settings stay out: they could sign the commit, run hooks or rewrite line ends.
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_ATTR_NOSYSTEM": "1",
    # Fixed, so that every trial of a setup starts from the same commit.
    "GIT_AUTHOR_NAME": "Black Temple",
    "GIT_AUTHOR_EMAIL": "black-temple@example.invalid",
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+00:00",
    "GIT_COMMITTER_NAME": "Black Temple",
    "GIT_COMMITTER_EMAIL": "black-temple@example.invalid",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+00:00",
}


class WorkspaceError(BlackTempleError):
    """The working copy cannot be made, read, changed or removed."""


class ChangeKind(enum.StrEnum):
    """What happened to a file."""

    ADDED = "added"
    CHANGED = "changed"
    DELETED = "deleted"


@dataclass(frozen=True, order=True)
class Change:
    """One file that differs from the start of the trial."""

    path: str
    """With a slash at the end it is a new virtual environment, which counts as one."""
    kind: ChangeKind


@dataclass(frozen=True)
class Workspace:
    """One disposable copy. Paths are relative to its root, with forward slashes."""

    root: Path
    """The real path of the copy, links resolved."""
    baseline: Mapping[str, str] = field(default_factory=dict, repr=False)
    """The hashes of the files at the start, by path."""

    def read(self, path: str) -> str | None:
        """Return the text of a file, or None where there is no such file.

        Every line break is a newline.

        Raises:
            WorkspaceError: The path leads out of the copy, or the file cannot be read or is no
                text in UTF-8: a judge that looked for a text in it would find none.
        """
        place = self._place(path)
        found = _status(place, path)
        if found is None or not stat.S_ISREG(found.st_mode):  # opening a named pipe would hang
            return None
        try:
            text = place.read_text(encoding="utf-8")
        except OSError as err:
            raise _failed(path, "read", err) from err
        except UnicodeDecodeError:
            text = _NUL  # not chained below, because the original error carries the content
        if _NUL in text:  # as in UTF-16, of which much is valid UTF-8
            message = (
                f"{path} is not UTF-8 text, so it cannot be searched. Save it as UTF-8, or judge "
                "only whether it is there or has changed."
            )
            raise WorkspaceError(message)
        return text

    def exists(self, path: str) -> bool:
        """Return whether there is a file or folder at the path.

        Raises:
            WorkspaceError: The path leads out of the copy, or cannot be looked at.
        """
        return _status(self._place(path), path) is not None

    def write(self, path: str, text: str) -> None:
        """Write a file as UTF-8, with the folders it needs.

        Raises:
            WorkspaceError: The path leads out of the copy, or the file cannot be written.
        """
        place = self._place(path)
        try:
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_text(text, encoding="utf-8", newline="\n")
        except OSError as err:
            raise _failed(path, "written", err) from err

    def rewrite(self, path: str, change: Callable[[str], str]) -> None:
        """Change the text of a file as ``rewritten`` does; its mode stays.

        Where the path is a link, the file it leads to is changed and the link stays.

        Raises:
            WorkspaceError: The path leads out of the copy, or the file cannot be read or written
                or is not UTF-8.
        """
        place = self._place(path)
        try:
            place.write_bytes(rewritten(path, place.read_bytes(), change))
        except OSError as err:
            raise _failed(path, "rewritten", err) from err

    def delete(self, path: str) -> None:
        """Delete a file, or a link but not what it leads to.

        Raises:
            WorkspaceError: The path leads out of the copy, or there is no file to delete.
        """
        place = self._place(path)
        try:
            place.unlink()
        except OSError as err:
            raise _failed(path, "deleted", err) from err

    def changes(self) -> tuple[Change, ...]:
        """Return what was added, changed or deleted since the start, sorted by path.

        Folders that tools fill are not looked into. A repository the trial made is, but for its
        ``.git``. Of a virtual environment it made only the folder is added, as ``env/``.

        Raises:
            WorkspaceError: A file or folder cannot be read.
        """
        # A trial can turn a folder of the setup into an environment; its files still count.
        now = _hashes(self.root, _scan(self.root, _folders(self.baseline)))
        found = [Change(path, ChangeKind.ADDED) for path in now.keys() - self.baseline.keys()]
        found += [Change(path, ChangeKind.DELETED) for path in self.baseline.keys() - now.keys()]
        found += [
            Change(path, ChangeKind.CHANGED)
            for path in now.keys() & self.baseline.keys()
            if now[path] != self.baseline[path]
        ]
        return tuple(sorted(found))

    def _place(self, path: str) -> Path:
        place = self.root / path
        # No path can hold a zero character; not every system says so when it is resolved.
        if "\0" in path or not _real(place).is_relative_to(self.root):
            message = f"{path!r} leads out of the working copy. Name a path inside it."
            raise WorkspaceError(message)
        return place


@dataclass(frozen=True)
class Snapshot:
    """The setup as it was when the run began, so that an edit during the run changes nothing."""

    root: Path
    """The frozen copy, not the setup itself."""
    files: Mapping[str, str]
    """The SHA-256 of every file's content by path; for a link, of ``link:`` and its target."""
    branch: str
    omitted: tuple[str, ...]
    """What belongs to the setup but not into a copy, sorted; of a whole folder only its path."""

    @property
    def digest(self) -> str:
        """The SHA-256 of all paths and hashes, which names this state of the setup."""
        lines = (b"%s\0%s\n" % (os.fsencode(p), h.encode()) for p, h in sorted(self.files.items()))
        return hashlib.sha256(b"".join(lines)).hexdigest()

    @classmethod
    @contextlib.contextmanager
    def take(cls, root: Path, *, without: Collection[Path] = ()) -> Iterator[Snapshot]:
        """Copy the setup at ``root`` to a temporary folder, which is removed at the end.

        In a git repository these are the files git tracks or would track, elsewhere all of them.
        Left out and named in ``omitted``: nested repositories, virtual environments, links that are
        absolute, lead out of the setup or cannot be made here, and in git ``node_modules``. Left
        out without a word: ``.git``, ``__pycache__``, outside git ``node_modules``, and the files
        and folders ``without``, under whatever name or link they are found.

        Raises:
            WorkspaceError: A file cannot be copied, git is missing or fails, or the temporary
                folder is inside the setup.
        """
        root = _real(root)
        _expect_outside(root)
        in_git = any((place / ".git").exists() for place in (root, *root.parents))
        listed = tracked(root) if in_git else _scan(root, closed=FOREIGN_MARKS)
        branch = _branch(root) if in_git else _DEFAULT_BRANCH
        with _temporary_folder() as copy:
            own, omitted = _own(root, listed, without)
            copied = _copy(root, copy, own)
            omitted.update(set(own).difference(copied))
            yield cls(copy, _hashes(copy, copied), branch, tuple(sorted(omitted)))

    @contextlib.contextmanager
    def workspace(self, change: Callable[[Workspace], None] | None = None) -> Iterator[Workspace]:
        """Make a fresh copy for one trial, which is removed at the end.

        ``change`` prepares it before its one commit is made, so git and ``changes`` take what it
        did as given.

        Raises:
            WorkspaceError: The copy cannot be made or removed, or git is missing or fails.
        """
        with _temporary_folder() as root:
            _copy(self.root, root, self.files)
            if change is not None:
                change(Workspace(root))
            _commit(root, self.branch)
            yield Workspace(root, _hashes(root, _scan(root, _folders(self.files))))


def _real(path: Path) -> Path:
    # Not Path.resolve, which raises on a loop of links before Python 3.13.
    return Path(os.path.realpath(path))


def _failed(path: str, action: str, err: OSError) -> WorkspaceError:
    return WorkspaceError(f"{path or 'The folder'} cannot be {action}: {reason(err)}.")


_INVALID_NAME = 123
"""The error of Windows for a name that no file can have there, so there is none."""


def _status(place: Path, path: str) -> os.stat_result | None:
    try:
        return place.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as err:
        if getattr(err, "winerror", None) == _INVALID_NAME:
            return None
        raise _failed(path, "read", err) from err


# The text of a file


def rewritten(path: str, raw: bytes, change: Callable[[str], str]) -> bytes:
    """Return the content of a file with its text changed, but not its byte order mark or line ends.

    With mixed line ends, a line that is still there keeps its own, and a new one gets the most
    frequent.

    Args:
        path: What an error calls the file.
        raw: Its content.
        change: Gets the text without the mark and with every line break as a newline, as the
            rules are read from it, and returns the new text in the same form.

    Raises:
        WorkspaceError: The content is not UTF-8.
    """
    mark = codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b""
    try:
        text = raw.removeprefix(mark).decode("utf-8")
    except UnicodeDecodeError:
        message = f"{path} cannot be rewritten: it is not UTF-8. Save it as UTF-8 and run again."
        raise WorkspaceError(message) from None  # the original error carries the whole content
    return mark + _with_line_ends(change(newlines(text)), text).encode("utf-8")


def _with_line_ends(text: str, original: str) -> str:
    """Return the text, whose line breaks are newlines, with the line ends of the original."""
    ends: list[str] = _LINE_END.findall(original)
    usual = Counter(ends or ["\n"]).most_common(1)[0][0]
    if len(set(ends)) > 1:
        ends.append(usual)  # for the last line, which has none but may be followed by another now
        lines = text.split("\n")
        chosen = [usual] * len(lines)
        matcher = SequenceMatcher(None, newlines(original).split("\n"), lines, autojunk=False)
        for old, new, size in matcher.get_matching_blocks():
            chosen[new : new + size] = ends[old : old + size]
        chosen[-1] = ""
        mixed = "".join(line + end for line, end in zip(lines, chosen, strict=True))
        # A lone "\r" that now stands before an empty line would make one line end of two.
        if newlines(mixed) == text:
            return mixed
    return text.replace("\n", usual)


# Which files there are


def tracked(root: Path) -> list[str]:
    """Return the files git tracks below the root, and the new ones it does not ignore.

    One that was deleted but is still tracked is among them. A nested repository ends in a slash.

    Raises:
        WorkspaceError: Git is missing or fails, there is no such file, or a name is not UTF-8.
    """
    # With the user's own settings, which may name more files to ignore. A monitor of the file
    # system is the one program that listing could start, and the repository chooses it.
    options = ("-z", "--cached", "--others", "--exclude-standard")
    done = run_git(root, "-c", "core.fsmonitor=false", "ls-files", *options)
    _expect_success(done, "list the files of the setup")
    paths = [path for path in done.stdout.split("\0") if path]
    if not paths:  # as in a folder that the repository around it ignores
        message = f"git tracks no file in {root}, so there is nothing to try. Add the setup to git."
        raise WorkspaceError(message)
    for path in paths:
        if "\ufffd" in path and not os.path.lexists(root / path):
            message = f"The file name {path!r} is not UTF-8. Rename the file and run again."
            raise WorkspaceError(message)
    return paths


def _own(root: Path, paths: Iterable[str], without: Collection[Path]) -> tuple[list[str], set[str]]:
    """Return those of the paths that belong into a copy, sorted, and what is there but does not.

    Not among the latter: what is ``without``, and caches.
    """
    paths = {path.rstrip("/") for path in paths}  # a nested repository is listed with a slash
    # Not by path alone: another spelling, on some disks, or a hard link is the same file.
    excluded = {_identity(place) for place in without} - {None}
    # A link may lead to records that are not there yet, and the hash must not change with them.
    targets = {_real(place) for place in without}

    def is_excluded(place: Path) -> bool:
        return _identity(place) in excluded or (place.is_symlink() and _real(place) in targets)

    own = {""}
    foreign: dict[str, str] = {}  # each folder left out, with the topmost one it is in
    for folder in sorted(_folders(paths) - own):  # a folder comes after the one it is in
        place, parent = root / folder, posixpath.dirname(folder)
        if parent in foreign:
            foreign[folder] = foreign[parent]
        elif parent not in own or is_excluded(place):
            continue
        elif _is_own(root, folder):
            own.add(folder)
        # What git lists below a link was deleted: the link has taken the place of the folder.
        elif posixpath.basename(folder) != _CACHE and not place.is_symlink():
            foreign[folder] = folder
    wanted, omitted = [], set()
    for path in sorted(paths):
        place, folder = root / path, posixpath.dirname(path)
        if folder in foreign:
            if foreign[folder] not in omitted and os.path.lexists(place):
                omitted.add(foreign[folder])
        elif folder not in own or is_excluded(place):
            continue
        elif _is_wanted(root, path):
            wanted.append(path)
        elif os.path.lexists(place) and not (place.is_dir() and _is_own(root, path)):
            omitted.add(path)  # an own folder has only taken the place of a deleted file
    return wanted, omitted


def _identity(place: Path) -> tuple[int, int] | None:
    """Return what tells a file or folder from every other, or None. Links are followed."""
    try:
        found = place.stat()
    except OSError:
        return None
    return found.st_dev, found.st_ino


def _is_own(root: Path, folder: str) -> bool:
    """Return whether a folder is one of the setup's own: no link, repository or tool's folder."""
    place = root / folder
    try:
        return (
            posixpath.basename(folder) not in _GENERATED_DIRECTORIES
            and place.is_dir()
            and not place.is_symlink()
            and not is_junction(place)
            and not any((place / mark).exists() for mark in FOREIGN_MARKS)
        )
    except OSError as err:
        raise _failed(folder, "read", err) from err


def _is_wanted(root: Path, path: str) -> bool:
    """Return whether there is a file, or a link that stays inside the root."""
    place = root / path
    try:
        mode = place.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return False  # git still lists a file that was deleted but not committed
    except OSError as err:
        raise _failed(path, "read", err) from err
    return _stays_inside(root, place) if stat.S_ISLNK(mode) else stat.S_ISREG(mode)


def _stays_inside(root: Path, link: Path) -> bool:
    return not link.readlink().is_absolute() and _real(link).is_relative_to(root)


def _folders(paths: Iterable[str]) -> set[str]:
    """Return every folder the paths are in, the root as an empty text.

    A path that ends in a slash is a folder that is not looked into, and so not one of them.
    """
    found = {""}
    for path in paths:
        folder = posixpath.dirname(path.rstrip("/"))
        while folder not in found:
            found.add(folder)
            folder = posixpath.dirname(folder)
    return found


def _scan(
    root: Path,
    known: Collection[str] = frozenset(),
    *,
    closed: Collection[str] = _ENVIRONMENT_MARKS,
) -> Iterator[str]:
    """Yield every file and link below the root, whether or not a link leads anywhere.

    Left out: every ``.git``, and folders that tools fill. A folder that holds one of the ``closed``
    names and is not ``known`` is not looked into: its own path is yielded, with a slash at the end.
    """
    pending = [""]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(root / folder) as entries:
                listing = list(entries)
            if folder and folder not in known and any(entry.name in closed for entry in listing):
                yield f"{folder}/"
                continue
            for entry in listing:
                if entry.name == ".git":  # a file in a worktree or a submodule
                    continue
                path = posixpath.join(folder, entry.name)
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in _GENERATED_DIRECTORIES and not is_junction(root / path):
                        pending.append(path)
                elif entry.is_symlink() or entry.is_file(follow_symlinks=False):
                    yield path
        except OSError as err:  # also from an entry: it is gone, or the folder may only be listed
            raise _failed(folder, "read", err) from err


def _hashes(root: Path, paths: Iterable[str]) -> dict[str, str]:
    return {path: _hash(root, path) for path in paths}


def _hash(root: Path, path: str) -> str:
    if path.endswith("/"):
        return hashlib.sha256(b"folder").hexdigest()  # the same always: nobody looked into it
    place = root / path
    try:
        if place.is_symlink():
            target = place.readlink().as_posix()
            return hashlib.sha256(os.fsencode(f"link:{target}")).hexdigest()
        with place.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as err:
        raise _failed(path, "read", err) from err


# Making and removing a copy


def _copy(source: Path, target: Path, paths: Iterable[str]) -> list[str]:
    """Copy the files, and return the paths that are there now."""
    paths = list(paths)
    # Links last: Windows has to see whether one leads to a folder when it makes it.
    links = {path for path in paths if (source / path).is_symlink()}
    copied = []
    for path in sorted(paths, key=lambda path: path in links):
        copy = target / path
        try:
            copy.parent.mkdir(parents=True, exist_ok=True)
            if path not in links:
                _copy_file(source / path, copy)
            elif not _copy_link(source / path, copy):
                continue
        except OSError as err:
            raise _failed(path, "copied", err) from err
        copied.append(path)
    # A link such as ../setup/file stays inside the setup, but not inside a copy of another name.
    astray = {
        p for p in links if (target / p).is_symlink() and not _stays_inside(target, target / p)
    }
    for path in astray:
        (target / path).unlink()
    return [path for path in copied if path not in astray]


def _copy_file(source: Path, target: Path) -> None:
    shutil.copyfile(source, target)
    if executable := source.stat().st_mode & 0o111:
        target.chmod(target.stat().st_mode | executable)


def _copy_link(source: Path, target: Path) -> bool:
    """Make the same link; where the system makes none, copy the file it leads to, if it is one."""
    try:
        target.symlink_to(source.readlink())
    except (OSError, NotImplementedError):
        if not source.is_file():
            return False
        _copy_file(source, target)
    return True


def _expect_outside(root: Path) -> None:
    """Refuse a temporary folder inside the setup.

    The copies would change the setup, and a harness in a copy would also read the original's
    guidance, from the folders above it.
    """
    try:
        place = _real(Path(tempfile.gettempdir()))
    except OSError as err:
        raise _no_temporary_folder(err) from err
    if place.is_relative_to(root):
        message = (
            f"The temporary folder {place} is inside the setup, which must stay as it is. "
            "Set TMPDIR to a folder outside it and run again."
        )
        raise WorkspaceError(message)


def _no_temporary_folder(err: OSError) -> WorkspaceError:
    message = f"A temporary folder cannot be made: {err.strerror}. Check TMPDIR and the disk."
    return WorkspaceError(message)


@contextlib.contextmanager
def _temporary_folder() -> Iterator[Path]:
    try:
        folder = _real(Path(tempfile.mkdtemp(prefix=_PREFIX)))
    except OSError as err:
        raise _no_temporary_folder(err) from err
    try:
        yield folder
    except BaseException as err:
        try:
            _remove(folder)
        except WorkspaceError as left:
            if isinstance(err, GeneratorExit):  # which nobody sees
                raise
            err.add_note(str(left))  # what went wrong first matters more
        raise
    _remove(folder)


def _remove(folder: Path) -> None:
    """Remove a folder and all in it, read-only or not, but nothing a link leads to.

    An interrupt waits until the folder is gone; a second one does not.
    """
    cause = None
    interrupt: KeyboardInterrupt | None = None
    for attempt in range(_REMOVAL_ATTEMPTS):
        try:
            if not attempt:
                shutil.rmtree(folder)
            else:
                time.sleep(_REMOVAL_PAUSE)
                # Deepest first, so that rmtree never has to descend: before Python 3.13 it
                # recurses, and a trial can nest folders deeper than Python allows.
                for place in reversed(_unlock(folder)):
                    shutil.rmtree(place)
        except (OSError, RecursionError) as err:
            cause = reason(err)
        except KeyboardInterrupt as err:
            if interrupt:
                raise
            interrupt = err
        if not os.path.lexists(folder):
            break
    else:
        # The name apart from its place: together they are the path that a redactor takes out.
        message = (
            f"The working copy {folder.name} in {folder.parent} cannot be removed: {cause}. "
            "Delete it by hand."
        )
        if interrupt is None:
            raise WorkspaceError(message)
        interrupt.add_note(message)
    if interrupt:
        raise interrupt


def _unlock(folder: Path) -> list[Path]:
    """Make everything in a folder deletable, without following a link.

    Returns the folder and all folders below it, each after the one it is in.
    """
    if folder.is_symlink():
        return []
    found = []
    pending = [folder]
    while pending:
        place = pending.pop()
        found.append(place)
        place.chmod(stat.S_IRWXU)
        with os.scandir(place) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    if not is_junction(Path(entry)):
                        pending.append(Path(entry))
                elif sys.platform == "win32" and entry.is_file(follow_symlinks=False):
                    # Only Windows refuses to delete a read-only file. Elsewhere this would do harm:
                    # a hard link, as package managers make them, shares its mode with the original.
                    Path(entry).chmod(stat.S_IRUSR | stat.S_IWUSR)
    return found


# git


def _commit(root: Path, branch: str) -> None:
    """Give the copy a history of one commit, with no hooks and no remote."""
    steps = (
        ("init", "--quiet", "--template=", f"--initial-branch={branch}"),
        # Uncompressed, because the copy does not live long enough for its size to matter. The
        # user's attributes are no setting, so they have to be kept out by name.
        (
            *("-c", "core.looseCompression=0", "-c", f"core.attributesFile={os.devnull}"),
            *("add", "--all", "--force"),
        ),
        # Without the tidying that git would leave running in the background; the second setting
        # is for a git that does not know the first.
        (
            *("-c", "maintenance.auto=false", "-c", "gc.auto=0"),
            *("commit", "--quiet", "--allow-empty", "--message=Initial commit"),
        ),
    )
    for step in steps:
        _expect_success(run_git(root, *step, settings=_COPY_GIT), "prepare the working copy")


def _branch(root: Path) -> str:
    """Return the name of the current branch, or a usual one where no branch is checked out."""
    # Not --short, which gives heads/x where a tag has the name x as well.
    done = run_git(root, "symbolic-ref", "--quiet", "HEAD")
    return done.stdout.strip().removeprefix("refs/heads/") or _DEFAULT_BRANCH


def run_git(
    root: Path,
    *arguments: str,
    purpose: str = "make the working copy",
    settings: Mapping[str, str] | None = None,
) -> Finished:
    """Run git in a folder and return how it ended, which may be a failure.

    Args:
        root: The folder.
        arguments: What follows ``git``.
        purpose: What git is needed for, as an error says it.
        settings: More variables of its environment.

    Raises:
        WorkspaceError: Git cannot be started, took too long or printed too much.
    """
    env = {**minimal_environment(), "GIT_TERMINAL_PROMPT": "0", **(settings or {})}
    try:
        done = run_program(["git", *arguments], cwd=root, env=env, timeout=_GIT_TIMEOUT)
    except ProgramError as err:
        message = f"git is needed to {purpose}. {err}"
        raise WorkspaceError(message) from err
    if done.timed_out or done.truncated:
        message = "git took too long or printed too much. Is the setup the folder you meant?"
        raise WorkspaceError(message)
    return done


def _expect_success(done: Finished, task: str) -> None:
    if done.code != 0:
        cause = next(iter(done.stderr.strip().splitlines()), f"it ended with code {done.code}")
        message = f"git could not {task}: {cause}"
        raise WorkspaceError(message)
