"""The disposable copy: what is copied, what a trial changed, and that the setup stays as it was."""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from black_temple import _workspace
from black_temple._exec import Finished, ProgramError
from black_temple._text import newlines
from black_temple._workspace import Snapshot, Workspace, WorkspaceError, rewritten

if TYPE_CHECKING:
    from collections.abc import Callable

    Write = Callable[[dict[str, str]], None]
    Link = Callable[[str, str], None]

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX permissions")
needs_permissions = pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="permissions do not stop this user"
)


@pytest.fixture(autouse=True)
def temporary(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep the copies in a folder of the test's own, and the developer's git settings out."""
    home = str(tmp_path_factory.mktemp("home"))
    for name in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, home)
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    folder = tmp_path_factory.mktemp("temp").resolve()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


def git(folder: Path, *arguments: str) -> str:
    # A commit would start git's tidying in the background, which changes files under a test.
    quiet = ("-c", "maintenance.auto=false", "-c", "gc.auto=0")
    settings = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", *quiet)
    done = subprocess.run(
        ["git", *settings, *arguments], cwd=folder, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def state(root: Path) -> dict[str, tuple[int, bytes]]:
    """Return the mode and content of everything below a folder, ``.git`` included."""
    found = {}
    for path in root.rglob("*"):
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            content = os.fsencode(path.readlink())
        else:
            content = path.read_bytes() if stat.S_ISREG(mode) else b""
        found[path.relative_to(root).as_posix()] = (mode, content)
    return found


def changed(workspace: Workspace) -> dict[str, str]:
    return {change.path: change.kind.value for change in workspace.changes()}


def test_the_setup_is_untouched_by_a_trial(root: Path, write: Write, temporary: Path) -> None:
    write({"CLAUDE.md": "one", "src/a.py": "a", "src/b.py": "b"})
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "x")
    before = state(root)
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        workspace.write("CLAUDE.md", "two")
        workspace.write("new/file.txt", "new")
        workspace.delete("src/a.py")
        (workspace.root / "src/b.py").chmod(0o400)
        (workspace.root / "src").chmod(0o500)
    assert state(root) == before
    assert list(temporary.iterdir()) == []


def test_git_decides_what_is_copied(root: Path, write: Write) -> None:
    write(
        {
            ".gitignore": "*.log\n.env\n",
            ".env": "secret",
            "a.log": "ignored",
            "forced.log": "tracked although ignored",
            "gone.txt": "deleted later",
            "tracked.txt": "t",
        }
    )
    git(root, "init", "-q")
    git(root, "add", "-f", ".gitignore", "forced.log", "gone.txt", "tracked.txt")
    (root / "gone.txt").unlink()
    write(
        {
            "Wächter und so.txt": "new",
            "node_modules/m/i.js": "",
            "venv/pyvenv.cfg": "",
            "venv/x": "",
            "pack/node_modules/m/i.js": "",
        }
    )
    write({"nested/file.txt": "", "nested/deep/file.txt": ""})
    git(root / "nested", "init", "-q")
    with Snapshot.take(root) as snapshot:
        assert sorted(snapshot.files) == sorted(
            [".gitignore", "forced.log", "tracked.txt", "Wächter und so.txt"]
        )
        # Neither the deleted file nor the ignored ones: those are no part of the setup.
        assert snapshot.omitted == ("nested", "node_modules", "pack/node_modules", "venv")
        with snapshot.workspace() as workspace:
            assert workspace.exists("forced.log")
            assert not workspace.exists(".env")
            # The copy's own commit holds all of it, ignored or not.
            assert git(workspace.root, "status", "--porcelain") == ""
            assert "forced.log" in git(workspace.root, "ls-files").split("\n")


def test_a_submodule_is_named_and_what_was_deleted_is_not(root: Path, write: Write) -> None:
    write({"a.txt": "", "file": "", "was": "", "node_modules/m.js": "", "sub/b.txt": ""})
    git(root / "sub", "init", "-q")
    git(root / "sub", "add", "-A")
    git(root / "sub", "commit", "-qm", "x")
    git(root, "init", "-q")
    git(root, "add", "-A")
    (root / "node_modules/m.js").unlink()  # its folder stays
    (root / "file").unlink()
    (root / "was").unlink()
    write({"file/new.txt": "", "was/private.txt": "", ".git/info/exclude": "was/private.txt"})
    with Snapshot.take(root) as snapshot:
        assert sorted(snapshot.files) == ["a.txt", "file/new.txt"]
        assert snapshot.omitted == ("sub",)


def test_the_start_of_a_trial_covers_every_file_of_the_copy(root: Path, write: Write) -> None:
    write({"p/a.py": "", "p/__pycache__/a.pyc": "", "p/__pycache__/deep/b.pyc": ""})
    git(root, "init", "-q")
    git(root, "add", "-f", "-A")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert git(workspace.root, "ls-files").split("\n") == ["p/a.py"]
        assert workspace.baseline == snapshot.files
        assert list(snapshot.files) == ["p/a.py"]
        assert snapshot.omitted == ()


@pytest.mark.parametrize("in_git", [True, False])
@pytest.mark.parametrize("given", ["e.toml", "conf/real.toml", "folder/real.toml"])
def test_what_is_left_out_is_so_under_every_name(
    root: Path, write: Write, link: Link, in_git: bool, given: str
) -> None:
    write({"a.txt": "", "conf/real.toml": "", "conf/b.txt": "", "kept/records/r.json": ""})
    link("e.toml", "conf/real.toml")
    link("folder", "conf")
    link("records", "kept/records")
    link("early", "missing")  # which the first run will make
    link("dangling", "later")
    # On a disk that ignores case another spelling is the same file, as a hard link is on any.
    (root / "E2.toml").hardlink_to(root / "conf/real.toml")
    if in_git:
        git(root, "init", "-q")
    without = (root / given, root / "records", root / "missing")
    with Snapshot.take(root, without=without) as snapshot:
        assert sorted(snapshot.files) == ["a.txt", "conf/b.txt", "dangling", "folder"]
        assert snapshot.omitted == ()


def test_the_users_own_ignore_list_counts(root: Path, write: Write) -> None:
    write({"a.txt": "", "private.txt": ""})
    home = Path(os.environ["HOME"])
    (home / "ignored").write_text("private.txt\n", encoding="utf-8")
    ignored = (home / "ignored").as_posix()
    (home / ".gitconfig").write_text(f'[core]\n\texcludesFile = "{ignored}"\n', encoding="utf-8")
    git(root, "init", "-q")
    with Snapshot.take(root) as snapshot:
        assert list(snapshot.files) == ["a.txt"]


def test_a_folder_inside_a_repository_is_copied_alone(root: Path, write: Write) -> None:
    write({"outside.txt": "", "pack/age/CLAUDE.md": "", "pack/x.txt": ""})
    git(root, "init", "-q")
    with Snapshot.take(root / "pack") as snapshot:
        assert sorted(snapshot.files) == ["age/CLAUDE.md", "x.txt"]


def test_without_git_every_file_is_copied(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "", "a/b.log": "", "node_modules/m.js": "", "nested/.git/HEAD": ""})
    write({"a/__pycache__/b.pyc": "", "venv/pyvenv.cfg": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert sorted(snapshot.files) == ["CLAUDE.md", "a/b.log"]
        assert snapshot.omitted == ("nested", "venv")
        assert git(workspace.root, "branch", "--show-current") == "main"


def test_a_folder_the_repository_ignores_is_an_error(root: Path, write: Write) -> None:
    write({".gitignore": "sub/\n", "sub/CLAUDE.md": ""})
    git(root, "init", "-q")
    with pytest.raises(WorkspaceError, match="tracks no file"), Snapshot.take(root / "sub"):
        pass


def test_a_repository_git_cannot_read_is_an_error(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "", ".git": "gitdir: nowhere"})
    with pytest.raises(WorkspaceError, match="git could not"), Snapshot.take(root):
        pass


@pytest.mark.parametrize("in_git", [True, False])
def test_links_that_stay_inside_are_kept(
    root: Path, write: Write, link: Link, in_git: bool
) -> None:
    write({"skills/s/SKILL.md": "s", "AGENTS.md": "agents", "../secret.txt": "secret"})
    link("CLAUDE.md", "AGENTS.md")
    link(".claude/skills", "../skills")
    link("absolute", str(root / "AGENTS.md"))
    link("outside", "../secret.txt")
    link("chained", "outside")
    link("around", "../root/AGENTS.md")  # inside the setup, but not inside the copy
    link("loop", "loop")
    if in_git:
        git(root, "init", "-q")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        copied = {path for path in snapshot.files if path != "loop"}
        assert copied == {"AGENTS.md", "CLAUDE.md", ".claude/skills", "skills/s/SKILL.md"}
        assert (workspace.root / "CLAUDE.md").is_symlink()
        assert workspace.read("CLAUDE.md") == "agents"
        assert workspace.read(".claude/skills/s/SKILL.md") == "s"
        assert set(snapshot.omitted) - {"loop"} == {"absolute", "outside", "chained", "around"}
        for path in snapshot.omitted:
            assert not os.path.lexists(workspace.root / path)


def test_a_folder_replaced_by_a_link_is_copied_as_the_link(
    root: Path, write: Write, link: Link
) -> None:
    write({"old/a.txt": "a"})
    git(root, "init", "-q")
    git(root, "add", "-A")
    (root / "old").rename(root / "new")
    link("old", "new")
    with Snapshot.take(root) as snapshot:
        assert sorted(snapshot.files) == ["new/a.txt", "old"]
        assert snapshot.omitted == ()


def test_where_links_cannot_be_made_the_file_is_copied(
    root: Path, write: Write, link: Link, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"AGENTS.md": "agents", "skills/s.md": "s"})
    link("CLAUDE.md", "AGENTS.md")
    link("linked", "skills")

    def refuse(*_: object, **__: object) -> None:
        raise OSError

    monkeypatch.setattr(Path, "symlink_to", refuse)
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert sorted(snapshot.files) == ["AGENTS.md", "CLAUDE.md", "skills/s.md"]
        assert snapshot.files["CLAUDE.md"] == snapshot.files["AGENTS.md"]
        assert snapshot.omitted == ("linked",)
        assert workspace.read("CLAUDE.md") == "agents"


def test_the_hashes_and_the_digest_follow_their_definition(
    root: Path, write: Write, link: Link
) -> None:
    write({"b.txt": "b", "a/c.txt": "c"})
    link("l", "a/c.txt")
    files = {
        "a/c.txt": hashlib.sha256(b"c").hexdigest(),
        "b.txt": hashlib.sha256(b"b").hexdigest(),
        "l": hashlib.sha256(b"link:a/c.txt").hexdigest(),
    }
    lines = "".join(f"{path}\0{files[path]}\n" for path in sorted(files))
    with Snapshot.take(root) as snapshot:
        assert snapshot.files == files
        assert snapshot.digest == hashlib.sha256(lines.encode()).hexdigest()


def test_an_edit_during_the_run_changes_nothing(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "one"})
    with Snapshot.take(root) as snapshot:
        write({"CLAUDE.md": "two"})
        with snapshot.workspace() as workspace:
            assert workspace.read("CLAUDE.md") == "one"
            workspace.write("CLAUDE.md", "three")
        with snapshot.workspace() as workspace:
            assert workspace.read("CLAUDE.md") == "one"


@posix_only
def test_a_file_stays_executable(root: Path, write: Write) -> None:
    write({"run.sh": "", "read.txt": ""})
    (root / "run.sh").chmod(0o755)
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert os.access(workspace.root / "run.sh", os.X_OK)
        assert not (workspace.root / "read.txt").stat().st_mode & 0o111


def test_the_copy_has_one_commit_and_nothing_of_the_original_repository(
    root: Path, write: Write
) -> None:
    write({"a.txt": ""})
    git(root, "init", "-q")
    git(root, "checkout", "-qb", "feature/x")
    git(root, "remote", "add", "origin", "https://example.invalid/x.git")
    write({".git/hooks/pre-commit": "#!/bin/sh\nexit 1\n"})
    Path(os.environ["HOME"], ".gitconfig").write_text(
        "[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = no-such-program\n", encoding="utf-8"
    )
    commits = set()
    with Snapshot.take(root) as snapshot:
        for _ in range(2):
            with snapshot.workspace() as workspace:
                commits.add(git(workspace.root, "rev-parse", "HEAD"))
                assert git(workspace.root, "rev-list", "--count", "HEAD") == "1"
                assert git(workspace.root, "branch", "--show-current") == "feature/x"
                assert git(workspace.root, "remote") == ""
                assert not (workspace.root / ".git/hooks").exists()
    assert len(commits) == 1


def test_a_detached_head_gives_the_usual_branch(root: Path, write: Write) -> None:
    write({"a.txt": ""})
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "x")
    git(root, "checkout", "-q", "--detach")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert git(workspace.root, "branch", "--show-current") == "main"


def test_a_tag_with_the_name_of_the_branch_does_not_change_it(root: Path, write: Write) -> None:
    write({"a.txt": ""})
    git(root, "init", "-q")
    git(root, "checkout", "-qb", "v1")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "x")
    git(root, "tag", "v1")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert git(workspace.root, "symbolic-ref", "HEAD") == "refs/heads/v1"


def test_the_users_own_attributes_do_not_rewrite_line_ends(root: Path) -> None:
    (root / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
    attributes = Path(os.environ["XDG_CONFIG_HOME"], "git", "attributes")
    attributes.parent.mkdir()
    attributes.write_text("* text\n", encoding="utf-8")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert git(workspace.root, "cat-file", "-s", "HEAD:crlf.txt") == "10"


def test_a_prepared_change_is_part_of_the_start(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "one\ntwo\n", "b.txt": ""})

    def change(workspace: Workspace) -> None:
        workspace.write("CLAUDE.md", "one\n")
        workspace.delete("b.txt")

    with Snapshot.take(root) as snapshot:
        with snapshot.workspace(change) as workspace:
            assert workspace.changes() == ()
            assert git(workspace.root, "show", "HEAD:CLAUDE.md") == "one"
            workspace.write("b.txt", "")
            assert changed(workspace) == {"b.txt": "added"}
        with snapshot.workspace() as workspace:
            assert workspace.read("CLAUDE.md") == "one\ntwo\n"


def test_an_environment_that_was_prepared_is_part_of_the_start(root: Path, write: Write) -> None:
    write({"src/a.py": ""})

    def change(workspace: Workspace) -> None:
        workspace.write("src/pyvenv.cfg", "")
        workspace.write("env/pyvenv.cfg", "")

    with Snapshot.take(root) as snapshot, snapshot.workspace(change) as workspace:
        assert workspace.changes() == ()
        workspace.write("src/a.py", "changed")
        assert changed(workspace) == {"src/a.py": "changed"}


def test_changes_are_found_and_sorted(root: Path, write: Write) -> None:
    write({"a.txt": "a", "b/b.txt": "b", "c.txt": "c", "same.txt": "s"})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        assert workspace.changes() == ()
        workspace.write("d/new.txt", "")
        workspace.write("c.txt", "changed")
        workspace.write("same.txt", "s")
        (workspace.root / "same.txt").chmod(0o755)
        workspace.delete("a.txt")
        shutil.rmtree(workspace.root / "b")
        for path in (".git/x", "node_modules/x", "p/__pycache__/x"):
            workspace.write(path, "")
        kinds = {"a.txt": "deleted", "b/b.txt": "deleted", "c.txt": "changed", "d/new.txt": "added"}
        assert changed(workspace) == kinds
        assert [change.path for change in workspace.changes()] == sorted(kinds)


def test_what_the_trial_puts_into_a_new_repository_or_environment_is_seen(
    root: Path, write: Write
) -> None:
    write({".gitignore": "*.log\n"})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        workspace.write("app/.git/HEAD", "")
        workspace.write("app/src/main.py", "")
        workspace.write("app/node_modules/x.js", "")
        workspace.write("tree/.git", "gitdir: elsewhere")
        workspace.write("tree/a.txt", "")
        workspace.write("tree/env/pyvenv.cfg", "")
        workspace.write("tree/env/lib/x.py", "")
        workspace.write("a.log", "ignored, but new")
        assert changed(workspace) == dict.fromkeys(
            ("app/src/main.py", "tree/a.txt", "tree/env/", "a.log"), "added"
        )


def test_a_folder_made_a_repository_does_not_look_deleted(root: Path, write: Write) -> None:
    write({"src/deep/a.py": "a", "src/b.py": "b"})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        workspace.write("src/.git/HEAD", "")
        workspace.write("src/b.py", "changed")
        assert changed(workspace) == {"src/b.py": "changed"}


def test_a_link_that_leads_elsewhere_is_a_change(root: Path, write: Write, link: Link) -> None:
    write({"a.txt": "same", "b.txt": "same"})
    link("l", "a.txt")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        place = workspace.root / "l"
        place.unlink()
        place.symlink_to("b.txt")
        (workspace.root / "broken").symlink_to("nowhere")
        assert changed(workspace) == {"broken": "added", "l": "changed"}


@posix_only
def test_a_named_pipe_does_not_hang(root: Path, write: Write) -> None:
    write({"a.txt": "a"})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        workspace.delete("a.txt")
        os.mkfifo(workspace.root / "a.txt")
        assert workspace.read("a.txt") is None
        assert changed(workspace) == {"a.txt": "deleted"}


def test_reading_and_looking(root: Path, write: Write) -> None:
    write({"folder/a.txt": "one\ntwo"})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        (workspace.root / "crlf.txt").write_bytes(b"one\r\n")
        assert workspace.root == workspace.root.resolve()
        assert workspace.read("crlf.txt") == "one\n"
        assert workspace.read("folder/../folder/a.txt") == "one\ntwo"
        for path in ("folder", "missing", "folder/a.txt/below"):
            assert workspace.read(path) is None
        assert workspace.exists("folder")
        assert not workspace.exists("missing")
        assert not workspace.exists("folder/a.txt/below")
        with pytest.raises(WorkspaceError, match="missing"):
            workspace.delete("missing")
        with pytest.raises(WorkspaceError, match="folder"):
            workspace.write("folder", "")


def without(*lines: str) -> Callable[[str], str]:
    """Return a change that takes these lines out, wherever they are."""

    def change(text: str) -> str:
        return "".join(line for line in text.splitlines(keepends=True) if line.strip() not in lines)

    return change


@pytest.mark.parametrize(
    ("raw", "change", "wanted"),
    [
        (b"a\nb\nc\n", without("b"), b"a\nc\n"),
        (b"\xef\xbb\xbfa\r\nb\r\n", without("a"), b"\xef\xbb\xbfb\r\n"),
        (b"\xef\xbb\xbf", lambda text: f"{text}a\n", b"\xef\xbb\xbfa\n"),
        (b"a\r\nb\r\n", lambda text: f"{text}\nc\n", b"a\r\nb\r\n\r\nc\r\n"),
        (b"a\rb\r", without("a"), b"b\r"),
        # No line end at the end of the file, before or after.
        (b"a\r\nb\r\nc", without("b"), b"a\r\nc"),
        (b"a\r\nb", lambda text: f"{text}\nc", b"a\r\nb\r\nc"),
        (b"a", lambda text: f"{text}\nb", b"a\nb"),
        (b"a\r\n", lambda _: "", b""),
        # Mixed: what stays keeps its own, also between two changes, and what is new gets the usual.
        (b"a\r\nb\nc\r\nd\ne\r\n", without("a", "d"), b"b\nc\r\ne\r\n"),
        (b"a\nb\r\nc\r\nd", lambda text: f"new\n{text}\na\n", b"new\r\na\nb\r\nc\r\nd\r\na\r\n"),
        # The line end of "a" and the empty line would become one, and the empty line be lost.
        (b"a\rb\n\nc\n", without("b"), b"a\n\nc\n"),
        # Other characters that Python can split lines at are part of a line.
        ("a\u2028b\x0cc\r\nd\n".encode(), str.upper, "A\u2028B\x0cC\r\nD\r\n".encode()),
    ],
)
def test_a_changed_text_keeps_its_mark_and_line_ends(
    raw: bytes, change: Callable[[str], str], wanted: bytes
) -> None:
    assert rewritten("a.md", raw, change) == wanted
    text = newlines(raw.decode("utf-8-sig"))
    assert newlines(wanted.decode("utf-8-sig")) == change(text)


@pytest.mark.parametrize("raw", [b"", b"a", b"\xef\xbb\xbfa\r\nb\n\r\r\n\nc\r", b"\r\n\n\n\r\n"])
def test_a_text_that_does_not_change_is_the_same_to_the_byte(raw: bytes) -> None:
    assert rewritten("a.md", raw, str) == raw


def test_rewriting_changes_the_file_a_link_leads_to(root: Path, write: Write, link: Link) -> None:
    write({"AGENTS.md": ""})
    (root / "AGENTS.md").write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
    link("CLAUDE.md", "AGENTS.md")
    seen = []

    def change(text: str) -> str:
        seen.append(text)
        return "two\n"

    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        workspace.rewrite("CLAUDE.md", change)
        assert (workspace.root / "CLAUDE.md").is_symlink()
        assert (workspace.root / "AGENTS.md").read_bytes() == b"\xef\xbb\xbftwo\r\n"
        assert changed(workspace) == {"AGENTS.md": "changed"}
    assert seen == ["one\ntwo\n"]


@posix_only
def test_a_rewritten_file_keeps_its_mode(root: Path, write: Write) -> None:
    write({"run.sh": "one\n"})
    (root / "run.sh").chmod(0o755)
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        before = (workspace.root / "run.sh").stat().st_mode
        workspace.rewrite("run.sh", str.upper)
        assert (workspace.root / "run.sh").stat().st_mode == before
        assert before & 0o111


def test_what_cannot_be_rewritten_is_named_and_stays(root: Path, write: Write) -> None:
    write({"folder/a.txt": ""})
    (root / "latin.md").write_bytes(b"caf\xe9")
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        with pytest.raises(WorkspaceError, match=r"^latin\.md .* not UTF-8") as caught:
            workspace.rewrite("latin.md", str.upper)
        assert caught.value.__cause__ is None
        assert caught.value.__suppress_context__  # the original error carries the content
        for path in ("missing", "folder"):
            with pytest.raises(WorkspaceError, match=f"^{path} cannot be rewritten"):
                workspace.rewrite(path, str.upper)
        assert workspace.changes() == ()


@pytest.mark.parametrize("path", ["../out.txt", "a/../../out.txt", "nul\0"])
def test_a_path_out_of_the_copy_is_refused(root: Path, write: Write, path: str) -> None:
    write({"a/x": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        out = workspace.root.parent / "out.txt"
        out.write_text("mine", encoding="utf-8")
        refuse_all(workspace, path)
        refuse_all(workspace, str(out))
        assert out.read_text(encoding="utf-8") == "mine"
        out.unlink()


def refuse_all(workspace: Workspace, path: str) -> None:
    with pytest.raises(WorkspaceError):
        workspace.read(path)
    with pytest.raises(WorkspaceError):
        workspace.exists(path)
    with pytest.raises(WorkspaceError):
        workspace.write(path, "")
    with pytest.raises(WorkspaceError):
        workspace.rewrite(path, str.upper)
    with pytest.raises(WorkspaceError):
        workspace.delete(path)


def test_a_link_out_of_the_copy_is_refused_and_not_followed(
    root: Path, write: Write, link: Link, tmp_path: Path, temporary: Path
) -> None:
    link("probe", "x")  # skips where links cannot be made
    write({"a.txt": ""})
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("mine", encoding="utf-8")
    before = state(outside)
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        (workspace.root / "file").symlink_to(outside / "keep.txt")
        (workspace.root / "folder").symlink_to(outside, target_is_directory=True)
        refuse_all(workspace, "file")
        refuse_all(workspace, "folder/keep.txt")
        assert changed(workspace) == {"file": "added", "folder": "added"}
    assert state(outside) == before
    assert list(temporary.iterdir()) == []


def lock_and_fail(workspace: Workspace, error: BaseException) -> None:
    (workspace.root / "a/b.txt").chmod(0o400)
    (workspace.root / "a").chmod(0o500)
    raise error


@pytest.mark.parametrize("error", [ValueError(), KeyboardInterrupt()])
def test_the_copy_is_removed_after_an_error(
    root: Path, write: Write, temporary: Path, error: BaseException
) -> None:
    write({"a/b.txt": ""})
    with (
        pytest.raises(type(error)),
        Snapshot.take(root) as snapshot,
        snapshot.workspace() as workspace,
    ):
        lock_and_fail(workspace, error)
    assert list(temporary.iterdir()) == []


@needs_permissions
def test_read_only_folders_are_removed_without_touching_a_hard_link(
    root: Path, write: Write, tmp_path: Path, temporary: Path
) -> None:
    write({"a/b.txt": ""})
    shared = tmp_path / "shared"
    shared.write_text("", encoding="utf-8")
    shared.chmod(0o444)
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        (workspace.root / "a/shared").hardlink_to(shared)
        (workspace.root / "a").chmod(0)
    assert list(temporary.iterdir()) == []
    assert stat.S_IMODE(shared.stat().st_mode) == 0o444


def test_a_copy_the_trial_removed_itself_is_no_error(root: Path, write: Write) -> None:
    write({"a.txt": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        _workspace._remove(workspace.root)
        with pytest.raises(WorkspaceError, match="cannot be read"):
            workspace.changes()


def test_an_interrupt_waits_for_the_removal(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch, temporary: Path
) -> None:
    write({"a.txt": ""})
    rmtree = shutil.rmtree
    interrupts = [KeyboardInterrupt()]

    def interrupted(folder: Path) -> None:
        if interrupts:
            (folder / "a.txt").unlink()
            raise interrupts.pop()
        rmtree(folder)

    monkeypatch.setattr("shutil.rmtree", interrupted)
    with (
        pytest.raises(KeyboardInterrupt),
        Snapshot.take(root) as snapshot,
        snapshot.workspace(),
    ):
        pass
    assert not interrupts
    assert list(temporary.iterdir()) == []


def test_a_second_interrupt_ends_the_removal(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"a.txt": ""})
    monkeypatch.setattr(_workspace, "_REMOVAL_PAUSE", 0)
    calls = []

    def interrupted(folder: Path) -> None:
        calls.append(folder)
        raise KeyboardInterrupt

    with Snapshot.take(root) as snapshot, monkeypatch.context() as patch:
        patch.setattr("shutil.rmtree", interrupted)
        with pytest.raises(KeyboardInterrupt), snapshot.workspace():
            pass
    assert len(calls) == 2


@posix_only
def test_folders_nested_deeper_than_python_recurses_are_removed(
    root: Path, write: Write, temporary: Path
) -> None:
    write({"a.txt": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        place = str(workspace.root)
        with contextlib.suppress(OSError):  # macOS allows no path this long, so fewer folders
            for _ in range(1100):
                place += "/d"
                os.mkdir(place)  # noqa: PTH102  # a Path of this depth is slow to build each time
        assert len(place) > 900
    assert list(temporary.iterdir()) == []


def fail(error: Exception) -> None:
    raise error


def test_a_failed_removal_is_told_but_hides_no_other_error(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"a.txt": ""})
    monkeypatch.setattr(_workspace, "_REMOVAL_PAUSE", 0)

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    with Snapshot.take(root) as snapshot:
        with monkeypatch.context() as patch:
            patch.setattr("shutil.rmtree", refuse)
            with pytest.raises(WorkspaceError, match="cannot be removed"), snapshot.workspace():
                pass
            with pytest.raises(ValueError, match="mine") as caught, snapshot.workspace():
                fail(ValueError("mine"))
        assert "cannot be removed" in "".join(caught.value.__notes__)


def test_a_failed_removal_does_not_hide_an_interrupt(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"a.txt": ""})
    monkeypatch.setattr(_workspace, "_REMOVAL_PAUSE", 0)
    interrupts = [KeyboardInterrupt()]

    def refuse(*_: object, **__: object) -> None:
        raise interrupts.pop() if interrupts else PermissionError(13, "Permission denied")

    with Snapshot.take(root) as snapshot, monkeypatch.context() as patch:
        patch.setattr("shutil.rmtree", refuse)
        with pytest.raises(KeyboardInterrupt) as caught, snapshot.workspace():
            pass
    assert "Permission denied" in "".join(caught.value.__notes__)


@needs_permissions
def test_a_file_that_cannot_be_read_is_named(root: Path, write: Write) -> None:
    write({"a.txt": "", "locked/b.txt": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        (workspace.root / "a.txt").chmod(0)
        with pytest.raises(WorkspaceError, match=r"a\.txt"):
            workspace.changes()
        with pytest.raises(WorkspaceError, match=r"a\.txt"):
            workspace.read("a.txt")
        (workspace.root / "locked").chmod(0)
        with pytest.raises(WorkspaceError, match="locked"):
            workspace.exists("locked/b.txt")
    (root / "a.txt").chmod(0)
    with pytest.raises(WorkspaceError, match=r"a\.txt"), Snapshot.take(root):
        pass
    (root / "a.txt").chmod(0o600)
    git(root, "init", "-q")
    git(root, "add", "-A")
    (root / "locked").chmod(0)
    with pytest.raises(WorkspaceError, match="locked"), Snapshot.take(root):
        pass
    (root / "locked").chmod(0o700)


@needs_permissions
def test_a_folder_that_may_only_be_listed_is_named(root: Path, write: Write) -> None:
    write({"locked/below/a.txt": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:
        (workspace.root / "locked").chmod(0o444)
        with pytest.raises(WorkspaceError, match="locked"):
            workspace.changes()


def test_no_file_has_a_name_that_windows_does_not_allow(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_path: Path, **_options: bool) -> None:
        err = OSError(22, "The filename, directory name, or volume label syntax is incorrect")
        err.winerror = 123  # type: ignore[attr-defined,unused-ignore]
        raise err

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", refuse)
        assert not Workspace(root).exists('a "b"')


def test_a_folder_that_vanishes_during_the_scan_is_an_error(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"a/b.txt": ""})
    with Snapshot.take(root) as snapshot, snapshot.workspace() as workspace:

        def vanish(folder: Path) -> bool:
            shutil.rmtree(folder)
            return bool(folder.lstat())

        with monkeypatch.context() as patch:
            patch.setattr(_workspace, "is_junction", vanish)
            with pytest.raises(WorkspaceError, match="cannot be read"):
                workspace.changes()


def test_a_file_that_vanishes_during_the_copy_is_named(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"a.txt": "", "b.txt": ""})
    copyfile = shutil.copyfile

    def vanish(source: Path, target: Path) -> None:
        (root / "b.txt").unlink(missing_ok=True)
        copyfile(source, target)

    monkeypatch.setattr("shutil.copyfile", vanish)
    with pytest.raises(WorkspaceError, match=r"b\.txt"), Snapshot.take(root):
        pass


def test_a_missing_git_is_said(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch, temporary: Path
) -> None:
    write({"a.txt": ""})

    def missing(*_: object, **__: object) -> Finished:
        message = "git cannot be found."
        raise ProgramError(message)

    monkeypatch.setattr(_workspace, "run_program", missing)
    with (
        pytest.raises(WorkspaceError, match="git is needed"),
        Snapshot.take(root) as snapshot,
        snapshot.workspace(),
    ):
        pass
    assert list(temporary.iterdir()) == []


@pytest.mark.parametrize(
    "done", [Finished(None, "", "", True, False), Finished(0, "a.txt\0", "", False, True)]
)
def test_an_incomplete_answer_of_git_is_an_error(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch, done: Finished
) -> None:
    write({"a.txt": "", ".git/HEAD": ""})
    monkeypatch.setattr(_workspace, "run_program", lambda *_, **__: done)
    with pytest.raises(WorkspaceError, match="git took too long"), Snapshot.take(root):
        pass


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse the name")
def test_a_name_that_is_not_utf_8_is_an_error_in_a_repository(root: Path) -> None:
    (root / os.fsdecode(b"caf\xe9.txt")).write_text("", encoding="utf-8")
    git(root, "init", "-q")
    with pytest.raises(WorkspaceError, match="UTF-8"), Snapshot.take(root):
        pass


@pytest.mark.parametrize("place", ["", "tmp"])
def test_a_temporary_folder_inside_the_setup_is_refused(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    write({"a.txt": "", "tmp/b.txt": ""})
    monkeypatch.setattr(tempfile, "tempdir", str(root / place))
    before = state(root)
    with pytest.raises(WorkspaceError, match="TMPDIR"), Snapshot.take(root):
        pass
    assert state(root) == before


def test_without_a_temporary_folder_there_is_no_copy(
    root: Path, write: Write, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write({"a.txt": ""})
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "missing"))
    with pytest.raises(WorkspaceError, match="temporary folder"), Snapshot.take(root):
        pass
