"""Discovery: the walk, the kinds, AGENTS.md, imports, links, and reading a file."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import TYPE_CHECKING

import pytest

from black_temple import _errors
from black_temple._setup import discovery
from black_temple._setup.discovery import SetupFile

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it


def write(root: Path, files: dict[str, str]) -> None:
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")


def loaded(root: Path) -> dict[str, bool]:
    return {file.path: file.loaded for file in discovery.discover(root)}


def split(root: Path) -> list[str]:
    return [file.path for file in discovery.split_files(root, discovery.discover(root))]


def test_every_kind_is_found_and_nothing_else(root: Path) -> None:
    kinds = {
        ".claude/CLAUDE.md": "instructions",
        ".claude/agents/a/b.md": "agent",
        ".claude/commands/c.MD": "command",
        ".claude/output-styles/o.md": "output-style",
        ".claude/rules/AGENTS.md": "rules",
        ".claude/rules/deep/r.md": "rules",
        ".claude/settings.json": "settings",
        ".claude/skills/s/SKILL.md": "skill",
        ".claude/skills/s/references/r.md": "skill",
        ".mcp.json": "connectors",
        "CLAUDE.md": "instructions",
        "packages/p/.claude/rules/r.md": "rules",
        "packages/p/CLAUDE.md": "instructions",
        "tools/h.sh": "hook",
    }
    others = [
        *(".claude/notes.md", ".claude/rules/r.txt", ".claude/settings.local.json"),
        *(".claude/skills/README.md", ".claude/skills/s/run.py", "CLAUDE.local.md", "README.md"),
        *("packages/p/.claude/settings.json", "packages/p/.mcp.json", "rules/r.md"),
    ]
    write(root, dict.fromkeys([*kinds, *others], ""))
    command = {"type": "command", "command": "bash tools/h.sh && tools/absent.sh"}
    write(root, {".claude/settings.json": json.dumps({"statusLine": command})})
    assert discovery.discover(root) == [
        SetupFile(path, kind, loaded=True) for path, kind in sorted(kinds.items())
    ]
    assert split(root) == [p for p in sorted(kinds) if p.lower().endswith(".md")]


def test_a_script_the_command_tests_for_is_listed(root: Path) -> None:
    command = "[ -f x/a.sh ] && x/a.sh; [ -f x/b.sh ] && x/b.sh"
    write(root, {".claude/settings.json": json.dumps({"statusLine": {"command": command}})})
    write(root, {"x/a.sh": ""})
    assert SetupFile("x/a.sh", "hook", loaded=True) in discovery.discover(root)
    assert "x/b.sh" not in loaded(root)


def test_the_walk_skips_what_is_not_the_repositorys_own(root: Path) -> None:
    kept = ["a.md", "b/c/d.md", "é/f.md"]
    skipped = [
        *(".git/x.md", "b/node_modules/x.md", "env/pyvenv.cfg", "env/x.md"),
        *("module/.git", "module/x.md", "clone/.git/HEAD", "clone/x.md"),
    ]
    write(root, dict.fromkeys([*kept, *skipped], ""))
    assert discovery.walk(root) == kept


def test_the_marks_of_a_foreign_directory_do_not_apply_to_the_root(root: Path) -> None:
    write(root, dict.fromkeys(["pyvenv.cfg", ".git", "CLAUDE.md"], ""))
    assert discovery.walk(root) == [".git", "CLAUDE.md", "pyvenv.cfg"]


def test_the_walk_follows_no_link_out_of_the_root_or_to_a_directory(
    root: Path, link: Callable[[str, str], None]
) -> None:
    write(root, {"docs/a.md": "", "../outside/b.md": ""})
    link("inside.md", "docs/a.md")
    link("folder", "docs")
    link("circle/again", "..")
    link("outside.md", "../outside/b.md")
    link("outside", "../outside")
    link("dangling.md", "absent.md")
    link("loop.md", "loop.md")
    assert discovery.walk(root) == ["docs/a.md", "inside.md"]


def test_a_directory_that_cannot_be_read_is_skipped(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(root, dict.fromkeys(["a.md", "locked/b.md"], ""))
    scandir = os.scandir

    # Not by file mode: the superuser reads a locked directory all the same.
    def refuse(path: Path) -> object:
        if path.name == "locked":
            raise PermissionError(13, "Permission denied")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", refuse)
    assert discovery.walk(root) == ["a.md"]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has junctions")
def test_a_junction_is_not_followed(root: Path) -> None:
    write(root, {"../outside/b.md": ""})
    outside = root.parent / "outside"
    subprocess.run(["cmd", "/c", "mklink", "/J", root / "folder", outside], check=True)
    assert discovery.walk(root) == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no named pipes in directories")
def test_a_pipe_is_no_file(root: Path) -> None:
    os.mkfifo(root / "CLAUDE.md")
    assert discovery.walk(root) == []


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"AGENTS.md": ""}, {"AGENTS.md": True}),
        ({"AGENTS.md": "", "CLAUDE.md": ""}, {"AGENTS.md": False, "CLAUDE.md": True}),
        (
            {"AGENTS.md": "", ".claude/CLAUDE.md": ""},
            {".claude/CLAUDE.md": True, "AGENTS.md": False},
        ),
        ({".claude/AGENTS.md": ""}, {".claude/AGENTS.md": True}),
        (
            {".claude/AGENTS.md": "", "CLAUDE.md": ""},
            {".claude/AGENTS.md": False, "CLAUDE.md": True},
        ),
        ({"a/b/AGENTS.md": "", "CLAUDE.md": ""}, {"CLAUDE.md": True, "a/b/AGENTS.md": False}),
        ({"a/b/AGENTS.md": "", "a/CLAUDE.md": ""}, {"a/CLAUDE.md": True, "a/b/AGENTS.md": True}),
        ({"a/AGENTS.md": "", "a/CLAUDE.md": ""}, {"a/AGENTS.md": False, "a/CLAUDE.md": True}),
        (
            {"a/AGENTS.md": "", "AGENTS.md": "", "b/CLAUDE.md": ""},
            {"AGENTS.md": True, "a/AGENTS.md": True, "b/CLAUDE.md": True},
        ),
        ({"AGENTS.md": "", "CLAUDE.md": "@AGENTS.md"}, {"AGENTS.md": True, "CLAUDE.md": True}),
        (
            {"a/AGENTS.md": "", "AGENTS.md": "@a/AGENTS.md", "CLAUDE.md": ""},
            {"AGENTS.md": False, "CLAUDE.md": True, "a/AGENTS.md": False},
        ),
    ],
    ids=[
        *("alone", "beside", "beside-in-.claude", "in-.claude-alone", "in-.claude", "at-the-root"),
        *("in-between", "beside-below-the-root", "elsewhere"),
        *("imported", "imported-by-one-not-loaded"),
    ],
)
def test_agents_md_is_loaded_only_without_claude_md(
    root: Path, files: dict[str, str], expected: dict[str, bool]
) -> None:
    write(root, files)
    assert loaded(root) == expected
    assert split(root) == [path for path, is_loaded in expected.items() if is_loaded]


@pytest.mark.parametrize(
    ("alias", "file"), [("CLAUDE.md", "AGENTS.md"), ("AGENTS.md", "CLAUDE.md")]
)
def test_a_link_between_the_two_loads_both_and_splits_the_file(
    root: Path, link: Callable[[str, str], None], alias: str, file: str
) -> None:
    write(root, {file: "@more.md", "more.md": ""})
    link(alias, file)
    assert loaded(root) == {"AGENTS.md": True, "CLAUDE.md": True, "more.md": True}
    assert split(root) == [file, "more.md"]


def test_a_linked_file_is_split_once(root: Path, link: Callable[[str, str], None]) -> None:
    write(root, {"docs/a.md": "@b.md", "docs/b.md": "", ".claude/settings.json": "{}"})
    link(".claude/rules/z.md", "../../docs/a.md")
    link(".claude/rules/y.md", "../../docs/a.md")
    link(".claude/rules/settings.md", "../settings.json")
    link("CLAUDE.md", "docs/a.md")
    # The import in the linked file is relative to where the file really is.
    assert loaded(root).keys() >= {"CLAUDE.md", "docs/b.md"}
    assert split(root) == [".claude/rules/y.md", "docs/b.md"]


def test_imports_are_followed_for_four_hops(root: Path) -> None:
    write(root, {f"{n}.md": f"@{n + 1}.md" for n in range(1, 7)})
    write(root, {"CLAUDE.md": "@1.md"})
    assert list(loaded(root)) == ["1.md", "2.md", "3.md", "4.md", "CLAUDE.md"]


def test_the_shortest_way_to_an_import_counts(root: Path) -> None:
    write(root, {f"{n}.md": f"@{n + 1}.md" for n in range(1, 7)})
    write(root, {"CLAUDE.md": "@1.md @3.md"})
    assert "6.md" in loaded(root)
    assert "7.md" not in loaded(root)


def test_an_import_cycle_ends(root: Path) -> None:
    write(root, {"CLAUDE.md": "@a.md @CLAUDE.md", "a.md": "@b.md", "b.md": "@a.md @CLAUDE.md"})
    assert list(loaded(root)) == ["CLAUDE.md", "a.md", "b.md"]


def test_an_import_never_leaves_the_root(root: Path, link: Callable[[str, str], None]) -> None:
    write(root, {"../outside/b.md": "@../root/c.md", "c.md": ""})
    outside = (root.parent / "outside" / "b.md").as_posix()
    link("linked.md", "../outside/b.md")
    link("folder", "../outside")
    targets = [
        "../outside/b.md",
        "linked.md",
        "folder/b.md",
        outside,
        "~/b.md",
        "docs",
        "a\0b",
        "a" * 300,
    ]
    write(root, {"docs/x.txt": "", "CLAUDE.md": " ".join(f"@{target}" for target in targets)})
    assert list(loaded(root)) == ["CLAUDE.md"]


def test_what_an_import_brings_in(root: Path) -> None:
    write(
        root,
        {
            "CLAUDE.md": "@docs/a.md @package.json @node_modules/p/n.md @.claude/rules/r.md @me",
            "docs/a.md": "@b.md",
            "docs/b.md": "",
            "package.json": "@docs/c.md",
            "docs/c.md": "",
            "node_modules/p/n.md": "",
            ".claude/rules/r.md": "",
        },
    )
    assert {file.path: file.kind for file in discovery.discover(root)} == {
        ".claude/rules/r.md": "rules",
        "CLAUDE.md": "instructions",
        "docs/a.md": "instructions",
        "docs/b.md": "instructions",
        "node_modules/p/n.md": "instructions",
        "package.json": "instructions",
    }
    assert "package.json" not in split(root)


def test_an_import_in_another_case_is_one_file(root: Path) -> None:
    write(root, {"CLAUDE.md": "@DOCS/A.md", "docs/a.md": ""})
    ignores_case = (root / "DOCS").exists()
    assert list(loaded(root)) == ["CLAUDE.md", *(["docs/a.md"] if ignores_case else [])]


def test_many_imports_and_many_files_take_linear_time(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = 1_000  # none of them is listed, so each is looked up in every spelling
    write(root, {f"node_modules/{n}.md": "" for n in range(count)})
    write(root, {"CLAUDE.md": " ".join(f"@node_modules/{n}.md" for n in range(count))})
    listed = ["CLAUDE.md", *(f"docs/{n}.txt" for n in range(300_000))]
    monkeypatch.setattr(discovery, "walk", lambda _: listed)
    start = time.process_time()
    assert len(discovery.discover(root)) == count + 1
    # Going through all files for each import takes a minute.
    assert time.process_time() - start < 10


def test_text_is_read_without_mark_and_carriage_returns(root: Path) -> None:
    (root / "a.md").write_bytes(b"\xef\xbb\xbfa\r\n\xc3\xa9\n")
    assert discovery.read_text(root, "a.md") == "a\né\n"


def test_a_file_that_cannot_be_read_is_named_without_its_content(root: Path) -> None:
    (root / "CLAUDE.md").write_bytes(SECRET.encode() + b"\xff")
    with pytest.raises(
        _errors.SetupError, match=r"CLAUDE\.md cannot be read: it is not UTF-8"
    ) as caught:
        discovery.discover(root)
    assert SECRET not in str(caught.value)
    assert caught.value.__suppress_context__
    with pytest.raises(_errors.SetupError, match=r"^absent\.md cannot be read: "):
        discovery.read_text(root, "absent.md")


def test_a_secret_in_invalid_settings_is_not_shown(root: Path) -> None:
    write(root, {".claude/settings.json": f'{{"env": {{"KEY": "{SECRET}"}},}}'})
    with pytest.raises(_errors.SetupError, match=r"settings\.json:1 is not valid") as caught:
        discovery.discover(root)
    assert SECRET not in str(caught.value)


def test_discovery_changes_nothing(root: Path) -> None:
    settings = {"env": {"KEY": SECRET}, "statusLine": {"command": "bash x/a.sh"}}
    write(root, {"CLAUDE.md": "@b.md", "b.md": "", "AGENTS.md": "", "x/a.sh": "touch c.md"})
    write(root, {".claude/settings.json": json.dumps(settings)})

    def content() -> dict[str, bytes | None]:
        return {str(p): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}

    before = content()
    files = discovery.discover(root)
    discovery.split_files(root, files)
    assert content() == before
    assert SECRET not in repr(files)
