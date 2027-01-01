"""Discovery: which files make up a setup, and which of them Claude Code loads.

The root is always a resolved path; every other path is relative to it, with forward slashes.
"""

from __future__ import annotations

import os
import posixpath
from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._errors import SetupError
from black_temple._setup.hooks import SETTINGS, started_scripts
from black_temple._setup.markdown import imports, is_for_paths, target_path

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator, Mapping
    from pathlib import Path

INSTRUCTIONS = "instructions"
SKILL = "skill"

_CONNECTORS = ".mcp.json"
_CLAUDE = "CLAUDE.md"
_AGENTS = "AGENTS.md"
_RULES = "rules"
_DIRECTORY_KINDS = {
    "rules": _RULES,
    "skills": SKILL,
    "agents": "agent",
    "commands": "command",
    "output-styles": "output-style",
}
_MARKDOWN_KINDS = frozenset((INSTRUCTIONS, *_DIRECTORY_KINDS.values()))
SKIPPED_DIRECTORIES = frozenset((".git", "node_modules"))
FOREIGN_MARKS = frozenset((".git", "pyvenv.cfg"))  # another repository, a virtual environment
_JUNCTION = 0xA0000003  # stat.IO_REPARSE_TAG_MOUNT_POINT, which only Windows defines
_AT_START = frozenset(
    f"{folder}{name}" for folder in ("", ".claude/") for name in (_CLAUDE, _AGENTS)
)
_MAX_HOPS = 4  # Claude Code follows imports no further


@dataclass(frozen=True)
class SetupFile:
    """One file of a setup."""

    path: str
    """The path relative to the root, with forward slashes."""

    kind: str
    """One of ``instructions``, ``rules``, ``skill``, ``agent``, ``command``, ``output-style``,
    ``settings``, ``hook`` and ``connectors``."""

    loaded: bool
    """Whether Claude Code reads the file; False only for an ``AGENTS.md`` it passes over."""


def discover(root: Path) -> list[SetupFile]:
    """Return the files that make up the setup, sorted by path.

    Raises:
        SetupError: A file that has to be read cannot be, or the settings are not JSON.
    """
    paths = walk(root)
    kinds = {path: kind for path in paths if (kind := kind_of(path))}
    present = _by_spelling(paths)
    if SETTINGS in kinds:
        for script in started_scripts(read_text(root, SETTINGS)):
            if path := _find(root, script.path, present):
                kinds.setdefault(path, "hook")
    instructions = {path for path, kind in kinds.items() if kind == INSTRUCTIONS}
    passed_over = {path for path in instructions if _is_passed_over(path, kinds)}
    read = _with_imports(root, instructions - passed_over, present)
    # A CLAUDE.md that is a link to an AGENTS.md loads it, so compare what the paths lead to.
    contents = {real_path(root, path) for path in read}
    passed_over = {path for path in passed_over if real_path(root, path) not in contents}
    for path in read:
        kinds.setdefault(path, INSTRUCTIONS)
    return [SetupFile(path, kinds[path], path not in passed_over) for path in sorted(kinds)]


def split_files(root: Path, files: Iterable[SetupFile]) -> list[SetupFile]:
    """Return the files whose text is split into rules, sorted by path.

    These are the loaded Markdown files, each only once.
    """
    once = set(owners(root, files).values())
    return sorted(
        (f for f in once if f.kind in _MARKDOWN_KINDS and _is_markdown(f.path)),
        key=lambda file: file.path,
    )


def owners(root: Path, files: Iterable[SetupFile]) -> dict[str, SetupFile]:
    """Return, for the path of each loaded file, the file that stands for it.

    Of several paths that lead to one file only one counts, the file itself before a link to it, so
    that nothing is reported twice.
    """
    loaded = [(real_path(root, file.path), file) for file in files if file.loaded]
    loaded.sort(key=lambda item: (item[0] != item[1].path, item[1].path))
    first: dict[str, SetupFile] = {}
    return {file.path: first.setdefault(real, file) for real, file in loaded}


def loaded_at_start(root: Path, files: Iterable[SetupFile]) -> set[str]:
    """Return the paths of the setup's files whose text every session has from its start.

    These are the instructions at the top and in ``.claude/`` with what they import, and the files
    in ``.claude/rules/`` that do not wait for certain paths. Skills, agents and the like are left
    out: a session starts with their descriptions at most.

    Raises:
        SetupError: A file that has to be read cannot be.
    """
    kinds = {file.path: file.kind for file in files}
    instructions = {path for path in _AT_START & kinds.keys() if not _is_passed_over(path, kinds)}
    rules = {
        path
        for path, kind in kinds.items()
        if kind == _RULES
        and path.startswith(".claude/rules/")
        and not is_for_paths(read_text(root, path))
    }
    # What discovery found is enough to look in: it followed the same imports.
    return _with_imports(root, instructions, _by_spelling(kinds)) | rules


def read_text(root: Path, path: str) -> str:
    """Return the text of a setup file, with every line break as a newline.

    Raises:
        SetupError: The file cannot be read or is not UTF-8. The message holds no content.
    """
    try:
        return (root / path).read_text(encoding="utf-8-sig")
    except OSError as err:
        message = f"{path} cannot be read: {err.strerror}."
        raise SetupError(message) from err
    except UnicodeDecodeError:
        message = f"{path} cannot be read: it is not UTF-8. Save it as UTF-8 and run again."
        raise SetupError(message) from None  # the original error carries the whole content


def walk(root: Path) -> list[str]:
    """Return every file below the root, sorted.

    Left out: directories that cannot be read, links to directories, ``.git``, ``node_modules``,
    virtual environments, nested repositories, and a link to a file outside the root.
    """
    found = []
    pending = [""]  # not os.walk: before Python 3.12 it recurses, as deep as the setup likes
    while pending:
        folder = pending.pop()
        try:
            if folder and is_junction(root / folder):
                continue
            with os.scandir(root / folder) as entries:
                listing = list(entries)
        except OSError:
            continue
        if folder and not FOREIGN_MARKS.isdisjoint(entry.name for entry in listing):
            continue
        for entry in listing:
            path = folder + entry.name
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in SKIPPED_DIRECTORIES:
                    pending.append(f"{path}/")
            elif entry.is_file(follow_symlinks=False) or is_file_inside(root, path):
                found.append(path)
    return sorted(found)


def is_junction(folder: Path) -> bool:
    """Return whether a directory is a Windows junction, which leads elsewhere but is no link."""
    # Path.is_junction needs Python 3.12; resolving every directory is slow in a deep tree.
    return getattr(folder.lstat(), "st_reparse_tag", 0) == _JUNCTION


def missing(root: Path, files: Iterable[SetupFile]) -> set[str]:
    """Return the paths that the setup's files import or start as a hook, but where no file is.

    Raises:
        SetupError: A file that has to be read cannot be, or the settings are not JSON.
    """
    paths = {file.path for file in files}
    present = _by_spelling(paths)
    start = {p for p in paths if kind_of(p) == INSTRUCTIONS and not _is_passed_over(p, paths)}
    # What the files of the last hop import is not looked for.
    read = _with_imports(root, start, present, _MAX_HOPS - 1)
    found = {target for path in read for target in _targets(root, path)}
    if SETTINGS in paths:
        found.update(script.path for script in started_scripts(read_text(root, SETTINGS)))
    return {path for path in found if _find(root, path, present) is None}


def kind_of(path: str) -> str | None:
    """Return the kind of setup file that a file is by its path alone, or None."""
    if path == SETTINGS:
        return "settings"
    if path == _CONNECTORS:
        return "connectors"
    *folders, name = path.split("/")
    if ".claude" in folders and _is_markdown(name):
        inside = folders[folders.index(".claude") + 1 :]
        # A skill is a directory of its own; a file directly under skills/ belongs to none.
        if inside and inside[0] in _DIRECTORY_KINDS and inside != ["skills"]:
            return _DIRECTORY_KINDS[inside[0]]
    return INSTRUCTIONS if name in {_CLAUDE, _AGENTS} else None


def _is_markdown(path: str) -> bool:
    return path.lower().endswith(".md")


def _is_passed_over(path: str, kinds: Collection[str]) -> bool:
    """Return whether ``path`` is an ``AGENTS.md`` with a ``CLAUDE.md`` beside it or at the root.

    One in a directory in between does not count: Claude Code looks only at these two.
    """
    folder, name = posixpath.split(path)
    if name != _AGENTS:
        return False
    if posixpath.basename(folder) == ".claude":
        folder = posixpath.dirname(folder)
    return any(
        posixpath.join(place, own) in kinds
        for place in (folder, "")
        for own in (_CLAUDE, f".claude/{_CLAUDE}")
    )


def _by_spelling(paths: Iterable[str]) -> dict[str, list[str]]:
    """Return the paths by their spelling without case."""
    present: dict[str, list[str]] = {}
    for path in paths:
        present.setdefault(path.casefold(), []).append(path)
    return present


def _with_imports(
    root: Path, start: Iterable[str], present: Mapping[str, list[str]], hops: int = _MAX_HOPS
) -> set[str]:
    """Return ``start`` and every file it imports, directly or through other imports."""
    found = set(start)
    latest = found
    for _ in range(hops):
        latest = {target for path in latest for target in _imported(root, path, present)} - found
        found = found | latest
    return found


def _imported(root: Path, path: str, present: Mapping[str, list[str]]) -> Iterator[str]:
    for target in _targets(root, path):
        if found := _find(root, target, present):
            yield found


def _targets(root: Path, path: str) -> Iterator[str]:
    """Yield the paths that a file imports, whether or not they are there."""
    if not _is_markdown(path):  # an image or data file can be imported, but imports nothing
        return
    real = real_path(root, path)  # an import in a linked file is relative to the file itself
    for _, target in imports(read_text(root, path)):
        if imported := target_path(real, target):
            yield imported


def _find(root: Path, path: str, present: Mapping[str, list[str]]) -> str | None:
    """Return ``path`` as the disk spells it, or None if it is no file inside the root."""
    alike = present.get(path.casefold(), ())
    if path in alike:
        return path
    if not is_file_inside(root, path):
        return None
    # A file system that ignores case finds a file under spellings the walk did not list.
    return next((known for known in alike if (root / known).samefile(root / path)), path)


def is_file_inside(root: Path, path: str) -> bool:
    """Return whether ``path`` is a regular file that, links followed, is inside the root."""
    file = root / path
    try:
        return file.is_file() and file.resolve().is_relative_to(root)
    except OSError:  # no permission, or a name too long for the file system
        return False


def real_path(root: Path, path: str) -> str:
    """Return where ``path`` leads once links are followed, relative to the root when inside it."""
    real = (root / path).resolve()
    return real.relative_to(root).as_posix() if real.is_relative_to(root) else str(real)
