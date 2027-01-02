"""``--since``: what a change since a revision affects, for ``measure`` and ``rehearse``."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from black_temple import _workspace
from black_temple.__main__ import main
from black_temple._betray.registry import BETRAYALS
from black_temple._config import load_experiment_file
from black_temple._exec import ProgramError
from black_temple._exit_codes import ExitCode
from black_temple._runner.scripted import ScriptedRunner
from black_temple._setup.discovery import discover
from black_temple._setup.model import load_setup
from black_temple._since import Since, compare

if TYPE_CHECKING:
    from collections.abc import Callable

    from black_temple._runner.contract import Request, Session

    Link = Callable[[str, str], None]
    Capture = pytest.CaptureFixture[str]

FILE = """\
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "fix"
steps = [{ say = "done" }]

[[runner.session]]
task = "document"
steps = [{ say = "done" }]

[budget]
trials = 40
minutes = 9

[measure]
trials = 9
effect = 1.0
error = 0.5

[rehearse]
trials = 1

[[task]]
name = "fix"
prompt = "Go."
judges = [{ kind = "file-contains", path = "CLAUDE.md", text = "Add tests." }]
"""
SETUP = "# Work\n- Add tests.\n- Be brief.\n\n# Style\n- Use spaces.\n"
MEASURE = ("measure", "--operator", "remove-rule")
REHEARSE = ("rehearse", "--betrayal", "document")
OUTPUT = ("--output", "report.json", "--output", "report.md")

each_command = pytest.mark.parametrize("command", [MEASURE, REHEARSE], ids=lambda c: c[0])


def git(folder: Path, *arguments: str) -> str:
    # A commit would start git's tidying in the background, which changes files under a test.
    quiet = ("-c", "maintenance.auto=false", "-c", "gc.auto=0", "-c", "core.autocrlf=false")
    settings = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", *quiet)
    done = subprocess.run(
        ["git", *settings, *arguments],
        cwd=folder,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return done.stdout.strip()


def commit(folder: Path) -> str:
    """Commit everything and return the identifier."""
    git(folder, "add", "--all")
    git(folder, "commit", "-q", "--allow-empty", "-m", "x")
    return git(folder, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def _in_the_setup(
    root: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Commit a setup, with the developer's git settings kept out."""
    home = str(tmp_path_factory.mktemp("home"))
    for name in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, home)
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    monkeypatch.chdir(root)
    git(root, "init", "-q", "--initial-branch=main")
    save("CLAUDE.md", SETUP)
    save("black-temple.toml", FILE)
    save(".gitignore", ".black-temple/\n")
    commit(root)


@pytest.fixture
def tried(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Return the tasks of the trials that were run, which grows with them."""
    run, tasks = ScriptedRunner.run, []

    def counted(self: ScriptedRunner, request: Request) -> Session:
        tasks.append(request.task)
        return run(self, request)

    monkeypatch.setattr(ScriptedRunner, "run", counted)
    return tasks


def save(path: str, text: str) -> None:
    """Write a file with exactly these line ends."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(text.encode())


def since(revision: str = "HEAD", *without: str) -> Since:
    experiment = load_experiment_file(Path("black-temple.toml"))
    return compare(experiment, revision, without=[Path(path) for path in without])


def affected(revision: str = "HEAD", *without: str) -> list[str]:
    """Return the affected rules as path and line."""
    setup = load_setup(".")
    found = since(revision, *without).affected(setup)
    return [f"{rule.path}:{rule.line}" for rule in setup.rules if rule in found]


def has_changed(revision: str = "HEAD", *without: str) -> bool:
    return since(revision, *without).has_changed(discover(Path.cwd()))


def report() -> dict[str, Any]:
    fields: dict[str, Any] = json.loads(Path("report.json").read_bytes())
    return fields


# Which rules and files a change affects


def test_nothing_is_affected_without_a_change() -> None:
    assert affected() == []
    assert not has_changed()


def test_a_rule_is_affected_when_its_text_is_new() -> None:
    save("CLAUDE.md", SETUP.replace("brief", "short") + "- Use tabs.\n")
    assert affected() == ["CLAUDE.md:3", "CLAUDE.md:7"]
    assert has_changed()


def test_the_revision_itself_counts_and_no_merge_base(root: Path) -> None:
    git(root, "switch", "-q", "-c", "topic")
    git(root, "switch", "-q", "main")
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    commit(root)
    git(root, "switch", "-q", "topic")
    assert affected("main") == []  # the topic lacks a rule, and has none that main does not have
    assert has_changed("main")
    assert not has_changed("main~1")


def test_rules_that_only_moved_or_got_another_heading_are_not_affected() -> None:
    save("CLAUDE.md", "# Other\n- Use spaces.\n- Be brief.\n- Add tests.\n")
    assert affected() == []
    assert has_changed()


def test_only_the_new_one_of_repeated_rules_is_affected() -> None:
    save("CLAUDE.md", SETUP + "- Be brief.\n")
    assert affected() == ["CLAUDE.md:7"]


@pytest.mark.parametrize("staged", [True, False])
def test_a_new_file_counts_before_it_is_committed(root: Path, *, staged: bool) -> None:
    save(".claude/rules/new.md", "- Be kind.\n")
    if staged:
        git(root, "add", "--all")
    assert affected() == [".claude/rules/new.md:1"]
    assert has_changed()


def test_an_ignored_file_counts_only_if_it_was_tracked(root: Path) -> None:
    save(".gitignore", ".claude/\n")
    save(".claude/rules/own.md", "- Be kind.\n")
    assert affected() == []
    assert not has_changed()
    git(root, "add", "--force", ".claude")
    commit(root)
    git(root, "rm", "-q", "-r", "--cached", ".claude")
    assert has_changed()


@pytest.mark.parametrize(
    ("before", "removed"),
    [
        ({".claude/rules/a.md": "- Be kind.\n"}, ".claude/rules/a.md"),
        ({"CLAUDE.md": "Read @docs/a.md\n", "docs/a.md": "- Be kind.\n"}, "docs/a.md"),
        (
            {
                "hook.sh": "true\n",
                ".claude/settings.json": json.dumps(
                    {
                        "hooks": {
                            "Stop": [{"hooks": [{"type": "command", "command": "sh ./hook.sh"}]}]
                        }
                    }
                ),
            },
            "hook.sh",
        ),
    ],
    ids=["by its place", "imported", "hook"],
)
def test_a_removed_file_changes_the_setup(root: Path, before: dict[str, str], removed: str) -> None:
    for path, text in before.items():
        save(path, text)
    commit(root)
    assert not has_changed()
    (root / removed).unlink()
    assert has_changed()
    assert affected() == []


@pytest.mark.parametrize(
    ("command", "script"),
    [
        ('cd "$CLAUDE_PROJECT_DIR" && ./.claude/hooks/guard.sh', ".claude/hooks/guard.sh"),
        ("${CLAUDE_PROJECT_DIR:-.}/.claude/hooks/guard.sh", ".claude/hooks/guard.sh"),
        ("python3 .claude/hooks/guard", ".claude/hooks/guard"),
        ('cd hooks\npython3 "große Wache.py"', "hooks/große Wache.py"),
    ],
)
def test_a_script_counts_however_a_hook_starts_it(root: Path, command: str, script: str) -> None:
    hook = {"type": "command", "command": command}
    save(".claude/settings.json", json.dumps({"hooks": {"Stop": [{"hooks": [hook]}]}}))
    save("src/other.py", "a = 1\n")
    commit(root)
    assert script not in {file.path for file in discover(root)}
    save(script, "one\n")
    assert has_changed()  # the command was there before its script
    commit(root)
    save("src/other.py", "a = 2\n")
    assert not has_changed()
    save(script, "two\n")
    assert has_changed()
    (root / script).unlink()
    assert has_changed()


def test_a_new_script_is_found_by_its_real_name_where_case_is_ignored(root: Path) -> None:
    git(root, "config", "core.ignoreCase", "true")
    hook = {"type": "command", "command": 'cd hooks && python3 "große Wache.py"'}
    save(".claude/settings.json", json.dumps({"hooks": {"Stop": [{"hooks": [hook]}]}}))
    commit(root)
    assert not has_changed()
    save("hooks/große Wache.py", "one\n")
    assert has_changed()


def test_a_folder_with_the_name_of_a_script_is_no_script(root: Path) -> None:
    hook = {"type": "command", "command": "cd hooks && ./guard.sh"}
    save(".claude/settings.json", json.dumps({"hooks": {"Stop": [{"hooks": [hook]}]}}))
    save("hooks/guard.sh", "true\n")
    git(root, "init", "-q", "parts/hooks")
    git(root / "parts/hooks", "commit", "-q", "--allow-empty", "-m", "x")
    commit(root)  # the folder as a submodule
    assert not has_changed()


@pytest.mark.parametrize(
    ("links", "removed"),
    [
        ({"CLAUDE.md": "docs/guide.md"}, "docs/guide.md"),
        ({"CLAUDE.md": "now/guide.md", "now": "docs"}, "docs/guide.md"),
        ({".claude/rules/s.md": "../../docs/guide.md"}, "docs/guide.md"),
        ({"linked": "docs"}, "docs/imported.md"),
    ],
    ids=["the only file", "over two links", "a rules file", "imported through a folder"],
)
def test_a_removed_file_behind_a_link_changes_the_setup(
    root: Path, link: Link, links: dict[str, str], removed: str
) -> None:
    save("docs/guide.md", "- Be kind.\n")
    save("docs/imported.md", "- Be calm.\n")
    save("CLAUDE.md", "Read @linked/imported.md\n")
    for path, target in links.items():
        (root / path).unlink(missing_ok=True)
        link(path, target)
    commit(root)
    assert not has_changed()
    (root / removed).unlink()
    assert has_changed()
    commit(root)
    assert not has_changed()  # a link that led nowhere before is no loss


def test_a_folder_on_the_way_that_became_a_link_can_hide_a_file(root: Path, link: Link) -> None:
    save("docs/guide.md", "- Be kind.\n")
    save("other/a.md", "- Be calm.\n")
    (root / "CLAUDE.md").unlink()
    link("CLAUDE.md", "docs/guide.md")
    commit(root)
    (root / "docs").rename(root / "moved")
    link("docs", "other")
    assert has_changed()


def test_a_folder_in_place_of_a_file_changes_the_setup(root: Path) -> None:
    save(".claude/rules/r.md", "- Be kind.\n")
    commit(root)
    (root / ".claude/rules/r.md").unlink()
    save(".claude/rules/r.md/a.txt", "x\n")
    assert has_changed()


@pytest.mark.parametrize("mark", [".git/HEAD", "pyvenv.cfg"])
def test_a_folder_that_is_no_longer_looked_into_changes_the_setup(root: Path, mark: str) -> None:
    save("pkg/CLAUDE.md", "- Be kind.\n")
    commit(root)
    save(f"pkg/{mark}", "")
    assert has_changed()


def test_a_folder_that_is_looked_into_again_changes_the_setup(root: Path) -> None:
    save("env/pyvenv.cfg", "")
    save("env/CLAUDE.md", "- Be kind.\n")
    commit(root)
    assert not has_changed()
    (root / "env/pyvenv.cfg").unlink()
    assert has_changed()


def test_what_was_no_part_of_the_setup_is_not_missed(root: Path, link: Link) -> None:
    save("node_modules/a/CLAUDE.md", "- Be kind.\n")
    save("env/pyvenv.cfg", "")
    save("env/CLAUDE.md", "- Be kind.\n")
    save("nested/AGENTS.md", "Passed over, so @../docs/b.md is not read.\n")
    save("docs/b.md", "- Be kind.\n")
    save("docs/a.md", "- Be kind.\n")
    save("CLAUDE.md", "@h1.md @gone.md @Docs/A.md\n")
    for number in range(1, 5):
        save(f"h{number}.md", f"@h{number + 1}.md\n")
    save("h5.md", "- One hop too far.\n")
    (root.parent / "outside.md").write_text("- Be kind.\n", encoding="utf-8")
    link(".claude/rules/outside.md", "../../../outside.md")
    link(".claude/rules/nowhere.md", "nowhere.txt")
    link(".claude/rules/folder.md", "../../docs")
    link(".claude/rules/circle.md", "round.md")
    link(".claude/rules/round.md", "circle.md")
    commit(root)
    assert not has_changed()
    for path in ("node_modules/a/CLAUDE.md", "env/CLAUDE.md", "docs/b.md", "h5.md"):
        (root / path).unlink()
    assert not has_changed()
    (root / "h4.md").unlink()  # the last that is imported
    assert has_changed()


def test_the_loss_of_what_an_imported_rules_file_imports_is_a_change(root: Path) -> None:
    save("CLAUDE.md", "@.claude/rules/a.md\n")
    save(".claude/rules/a.md", "@../../docs/a.md\n")
    save("docs/a.md", "- Be kind.\n")
    commit(root)
    (root / "docs/a.md").unlink()
    assert has_changed()


# Git notes in these settings what the disk can tell apart, so they stand in for such a disk.


@pytest.mark.parametrize("is_one", [True, False])
@pytest.mark.parametrize(
    ("setting", "before", "now"),
    [
        ("core.ignorecase", "STYLE.md", "style.md"),
        ("core.precomposeunicode", "r\u00e9gle.md", "re\u0301gle.md"),
    ],
)
def test_another_spelling_is_the_same_file_where_git_says_so(
    root: Path, setting: str, before: str, now: str, *, is_one: bool
) -> None:
    folder = ".claude/rules"
    save(f"{folder}/{before}", "- Be kind.\n")
    commit(root)
    git(root, "config", setting, str(is_one))
    (root / folder / before).rename(root / folder / now)
    assert has_changed() is not is_one
    save(f"{folder}/{now}", "- Be kind.\n- Be calm.\n")
    assert len(affected()) == (1 if is_one else 2)


@pytest.mark.parametrize("is_one", [True, False])
def test_the_loss_of_a_file_that_is_imported_in_another_case(root: Path, *, is_one: bool) -> None:
    save("CLAUDE.md", "@Docs/Style.md\n")
    save("docs/style.md", "- Be kind.\n")
    commit(root)
    git(root, "config", "core.ignorecase", str(is_one))
    (root / "docs/style.md").unlink()
    assert has_changed() is is_one


def test_the_loss_of_one_of_two_names_that_count_as_one_is_a_change(root: Path) -> None:
    for name in ("grosse", "große"):
        save(f".claude/rules/{name}.md", "- Be kind.\n")
    commit(root)
    git(root, "config", "core.ignorecase", "true")
    (root / ".claude/rules/grosse.md").unlink()
    assert has_changed()


@pytest.mark.parametrize("is_one", [True, False])
def test_the_experiment_file_in_another_case(root: Path, *, is_one: bool) -> None:
    experiment = (root / "black-temple.toml").rename(root / "Black-Temple.toml")
    git(root, "config", "core.ignorecase", str(is_one))
    assert compare(load_experiment_file(experiment), "HEAD").everything is not is_one


def test_a_link_that_git_made_a_plain_file_is_no_change(root: Path, link: Link) -> None:
    save("AGENTS.md", SETUP)
    (root / "CLAUDE.md").unlink()
    link("CLAUDE.md", "AGENTS.md")
    commit(root)
    (root / "CLAUDE.md").unlink()
    save("CLAUDE.md", "AGENTS.md")
    git(root, "config", "core.symlinks", "true")
    assert has_changed()
    git(root, "config", "core.symlinks", "false")  # as git sets it on Windows
    assert not has_changed()
    save("CLAUDE.md", "- Be kind.\n")
    assert has_changed()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no executable bit")
def test_a_script_that_can_no_longer_run_changes_the_setup(root: Path) -> None:
    script = root / ".claude/hooks/g.sh"
    save(".claude/hooks/g.sh", "true\n")
    hook = {"type": "command", "command": ".claude/hooks/g.sh"}
    save(".claude/settings.json", json.dumps({"hooks": {"Stop": [{"hooks": [hook]}]}}))
    script.chmod(0o755)
    commit(root)
    script.chmod(0o700)  # git keeps no more than the one bit
    assert not has_changed()
    script.chmod(0o644)
    assert has_changed()
    assert affected() == []
    git(root, "config", "core.filemode", "false")  # as git sets it where a disk has no such bit
    assert not has_changed()


def test_other_files_affect_nothing(root: Path) -> None:
    save("src/a.py", "a = 1\n")
    save("docs/a.md", "- Be kind.\n")
    commit(root)
    save("src/a.py", "a = 2\n")
    (root / "docs/a.md").unlink()
    save("b.md", "- Be kind.\n")
    assert affected() == []
    assert not has_changed()


@pytest.mark.parametrize("newline", ["\r\n", "\n"])
def test_other_line_ends_are_no_change_of_a_rule(root: Path, newline: str) -> None:
    for path in ("CLAUDE.md", "black-temple.toml"):
        text = (root / path).read_bytes().decode().replace("\n", newline)
        save(path, text)
    assert affected() == []
    assert not has_changed()
    save("CLAUDE.md", (SETUP + "- Use tabs.\n").replace("\n", newline))
    assert affected() == ["CLAUDE.md:7"]


@pytest.mark.parametrize("before", ["\r\n", "\n\r\n"])
def test_line_ends_of_windows_in_the_commit_are_no_change(root: Path, before: str) -> None:
    for path in ("CLAUDE.md", "black-temple.toml"):
        save(path, (root / path).read_text(encoding="utf-8").replace("\n", before))
    commit(root)
    for path in ("CLAUDE.md", "black-temple.toml"):
        save(path, (root / path).read_bytes().decode().replace("\r\n", "\n"))
    assert not since().everything
    assert affected() == []
    assert not has_changed()


def test_bytes_that_are_no_text_are_compared_as_they_are(root: Path) -> None:
    save("CLAUDE.md", "@a.png\n")
    (root / "a.png").write_bytes(b"\xff\r\n")
    commit(root)
    (root / "a.png").write_bytes(b"\xfe\n")
    assert has_changed()


def test_line_ends_of_windows_in_a_file_that_is_not_utf8_are_no_change(root: Path) -> None:
    save("CLAUDE.md", "@a.txt\n")
    (root / "a.txt").write_bytes(b"\xe9\n")
    commit(root)
    (root / "a.txt").write_bytes(b"\xe9\r\n")  # as git itself writes it with core.autocrlf
    assert not has_changed()


def test_old_text_with_a_mark_and_other_line_ends_is_read(root: Path) -> None:
    save("CLAUDE.md", "\ufeff" + SETUP.replace("\n", "\r\n"))
    commit(root)
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    assert affected() == ["CLAUDE.md:7"]


def test_all_rules_are_affected_where_the_old_text_is_not_utf8(root: Path) -> None:
    (root / "CLAUDE.md").write_bytes(SETUP.encode("utf-16"))
    commit(root)
    save("CLAUDE.md", SETUP)
    assert affected() == ["CLAUDE.md:2", "CLAUDE.md:3", "CLAUDE.md:6"]


def test_all_rules_are_affected_where_the_old_text_is_missing(root: Path) -> None:
    blob = git(root, "rev-parse", "HEAD:CLAUDE.md")
    lost = root / ".git" / "objects" / blob[:2] / blob[2:]
    lost.chmod(0o600)  # Windows deletes no read-only file
    lost.unlink()
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    assert len(affected()) == 4


def test_what_a_partial_clone_lacks_is_not_fetched(root: Path) -> None:
    git(root, "clone", "-q", "--bare", ".", "../origin")
    blob = git(root, "rev-parse", "HEAD:CLAUDE.md")
    lost = root / ".git" / "objects" / blob[:2] / blob[2:]
    lost.chmod(0o600)  # Windows deletes no read-only file
    lost.unlink()
    git(root, "remote", "add", "origin", str(root.parent / "origin"))
    git(root, "config", "remote.origin.promisor", "true")
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    assert len(affected()) == 4
    git(root, "cat-file", "-e", blob)  # git alone fetches it
    assert len(affected()) == 1


def test_a_link_counts_as_well_as_the_file_it_leads_to(root: Path, link: Link) -> None:
    save("a/GUIDE.md", SETUP)
    save("b/GUIDE.md", SETUP)
    (root / "CLAUDE.md").unlink()
    link("CLAUDE.md", "now/GUIDE.md")
    link("now", "a")
    commit(root)
    assert not has_changed()
    (root / "now").unlink()
    link("now", "b")
    assert has_changed()
    assert len(affected()) == 3


def test_only_the_changed_rule_behind_an_unchanged_link_is_affected(root: Path, link: Link) -> None:
    save("docs/guide.md", SETUP)
    (root / "CLAUDE.md").unlink()
    link("CLAUDE.md", "now/guide.md")
    link("now", "docs")
    commit(root)
    save("docs/guide.md", SETUP.replace("brief", "short"))
    assert affected() == ["CLAUDE.md:3"]


def test_a_link_in_place_of_a_file_affects_all_its_rules(root: Path, link: Link) -> None:
    save("GUIDE.md", SETUP)
    (root / "CLAUDE.md").unlink()
    link("CLAUDE.md", "GUIDE.md")
    assert len(affected()) == 3
    assert has_changed()


def test_a_way_that_leads_through_a_link_outside_counts_as_changed(root: Path, link: Link) -> None:
    save("GUIDE.md", SETUP)
    (root / "CLAUDE.md").unlink()
    link("../alias", "root")
    link("CLAUDE.md", "../alias/GUIDE.md")
    commit(root)
    assert has_changed()
    assert len(affected()) == 3


def test_a_folder_that_became_a_link_is_a_change(root: Path, link: Link) -> None:
    save(".claude/rules/a.md", "- Be kind.\n")
    commit(root)
    (root / ".claude").rename(root / "moved")
    link(".claude", "moved")
    assert has_changed()


def test_names_with_spaces_and_other_letters_are_found(root: Path) -> None:
    path = ".claude/rules/große Regel 模.md"
    save(path, "- Be kind.\n")
    commit(root)
    assert affected() == []
    save(path, "- Be kind.\n- Be calm.\n")
    assert affected() == [f"{path}:2"]


def test_the_setup_can_be_a_folder_of_the_repository(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save("part/CLAUDE.md", SETUP)
    save("part/black-temple.toml", FILE)
    commit(root)
    save("CLAUDE.md", "- Be kind.\n")  # above the setup, so no part of it
    monkeypatch.chdir(root / "part")
    assert not has_changed()
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    assert affected() == ["CLAUDE.md:7"]
    assert not since().everything


def test_records_and_reports_are_no_change(root: Path) -> None:
    save(".claude/rules/report.md", "- Be kind.\n")
    assert has_changed()
    assert not has_changed("HEAD", ".claude/rules/report.md")
    assert affected("HEAD", ".claude/rules/report.md") == []
    commit(root)
    (root / ".claude/rules/report.md").unlink()
    assert has_changed()
    assert not has_changed("HEAD", ".claude/rules/report.md")


def test_a_records_folder_above_the_setup_hides_no_change(root: Path) -> None:
    place = '[setup]\npath = "tools/agent"\n\n[records]\ndirectory = "tools"\n\n[runner]'
    save("tools/agent/CLAUDE.md", SETUP)
    save("black-temple.toml", FILE.replace("[runner]", place, 1))
    commit(root)
    save("tools/agent/CLAUDE.md", SETUP + "- Use tabs.\n")
    compared = since()
    assert compared.has_changed(discover(root / "tools/agent"))
    assert {rule.line for rule in compared.affected(load_setup("tools/agent"))} == {7}


# The experiment file


def test_a_changed_experiment_file_affects_everything() -> None:
    save("black-temple.toml", FILE + "\n")
    assert since().everything
    assert has_changed()
    assert len(affected()) == 3


def test_an_experiment_file_that_cannot_be_compared_affects_everything(
    root: Path, link: Link
) -> None:
    outside = root.parent / "black-temple.toml"
    outside.write_text(FILE.replace("[runner]", '[setup]\npath = "root"\n\n[runner]', 1))
    assert compare(load_experiment_file(outside), "HEAD").everything
    git(root, "rm", "-q", "--cached", "black-temple.toml")
    git(root, "commit", "-q", "-m", "x")
    assert since().everything  # untracked
    (root / "black-temple.toml").rename(root / "real.toml")
    link("black-temple.toml", "real.toml")
    commit(root)
    assert since().everything


# The commands


@each_command
@pytest.mark.parametrize("more", [(), ("--quiet",), ("--dry-run",), ("--quiet", "--dry-run")])
def test_nothing_runs_where_nothing_is_affected(
    command: tuple[str, ...], more: tuple[str, ...], root: Path, tried: list[str], capsys: Capture
) -> None:
    assert main([*command, "--since", "main", *more]) == ExitCode.NOTHING
    assert tried == []
    assert not (root / ".black-temple").exists()
    output = capsys.readouterr().out
    short = git(root, "rev-parse", "main")[:12]
    assert f"Since main ({short}): " in output
    assert "so there is nothing to" in output
    assert "repared" not in output
    assert "None" not in output
    assert "\n\n\n" not in output
    assert ("Nothing was rehearsed: " in output) is (
        command == REHEARSE and "--dry-run" not in more
    )


@each_command
def test_the_report_of_nothing_says_so_and_is_verified(
    command: tuple[str, ...], root: Path, capsys: Capture
) -> None:
    assert main([*command, "--since", "main", *OUTPUT]) == ExitCode.NOTHING
    fields, head = report(), git(root, "rev-parse", "HEAD")
    assert (fields["findings"], fields["exit_code"], fields["records"]) == ([], 0, {})
    assert (fields["narrowed"], fields["since"]) == (True, head)
    summary = Path("report.md").read_text(encoding="utf-8")
    assert head in summary
    assert "repared" not in summary
    if command == REHEARSE:
        assert fields["verdict"] == "undecided"
        assert "Nothing was rehearsed: " in summary
    assert main(["verify", "report.json"]) == ExitCode.NOTHING
    capsys.readouterr()
    # The reports of this run are no change to the next.
    assert main([*command, "--since", "main", *OUTPUT]) == ExitCode.NOTHING
    assert "nothing to" in capsys.readouterr().out


@pytest.mark.parametrize(
    "altered",
    [
        {"verdict": "prepared"},
        {"exit_code": 3},
        {"exit_code": 2},
        {"exit_code": 2, "stopped": "x"},
        {"since": None},
        {"narrowed": False},
        {"since": None, "narrowed": False},
    ],
)
def test_an_empty_rehearsal_is_only_undecided_with_0(altered: dict[str, object]) -> None:
    main([*REHEARSE, "--since", "main", *OUTPUT])
    Path("report.json").write_text(json.dumps({**report(), **altered}), encoding="utf-8")
    assert main(["verify", "report.json"]) == ExitCode.FINDINGS


def test_only_the_affected_rules_are_measured(root: Path, capsys: Capture) -> None:
    save("CLAUDE.md", SETUP.replace("brief", "short"))
    assert main([*MEASURE, "--since", "main", *OUTPUT]) == ExitCode.FINDINGS
    assert ": 1 of 3 rules is new or changed." in capsys.readouterr().out
    fields = report()
    assert [(found["line"], found["kind"]) for found in fields["findings"]] == [(3, "inert")]
    assert (fields["narrowed"], fields["since"]) == (True, git(root, "rev-parse", "main"))
    assert main(["verify", "report.json"]) == ExitCode.NOTHING


def test_a_section_with_some_affected_rules_is_tried_rule_by_rule() -> None:
    save("CLAUDE.md", SETUP.replace("brief", "short").replace("spaces", "tabs"))
    main(["measure", "--operator", "remove-section", "--since", "main", *OUTPUT])
    found = [(found["operator"], found["line"]) for found in report()["findings"]]
    assert ("remove-rule", 3) in found
    assert all(line != 2 for _, line in found)


def test_a_changed_setup_affects_every_betrayal(tried: list[str], capsys: Capture) -> None:
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    assert main(["rehearse", "--dry-run", "--since", "main"]) == ExitCode.NOTHING
    output = capsys.readouterr().out
    assert ": the setup has changed, so every betrayal is affected." in output
    assert all(f"{name}: " in output for name in BETRAYALS)
    main([*REHEARSE, "--since", "main", *OUTPUT])
    assert set(tried) == {"document"}
    assert report()["narrowed"] is True
    assert "only what --betrayal names" in Path("report.md").read_text(encoding="utf-8")
    main(["rehearse", *(f"--betrayal={name}" for name in BETRAYALS), *OUTPUT])
    assert report()["narrowed"] is False  # all are named, so none is left out


def test_a_changed_experiment_file_narrows_nothing(root: Path, capsys: Capture) -> None:
    save("black-temple.toml", FILE + "\n")
    main([*MEASURE, "--since", "main", *OUTPUT])
    fields = report()
    assert (fields["narrowed"], len(fields["findings"])) == (False, 3)
    assert fields["since"] == git(root, "rev-parse", "main")
    assert "so every rule is affected." in capsys.readouterr().out
    assert "every rule is affected." in Path("report.md").read_text(encoding="utf-8")
    main([*MEASURE, "--since", "main", "--rule", "CLAUDE.md", "--task", "fix", *OUTPUT])
    assert report()["narrowed"] is False  # they name all there is
    save(".claude/rules/a.md", "- Be kind.\n")
    main([*MEASURE, "--since", "main", "--rule", "CLAUDE.md", *OUTPUT])
    assert report()["narrowed"] is True
    save("black-temple.toml", FILE + FILE[FILE.index("[[task]]") :].replace("fix", "other"))
    main([*MEASURE, "--task", "fix", *OUTPUT])
    assert report()["narrowed"] is True


def test_a_setup_without_rules_has_none_that_is_affected(root: Path, capsys: Capture) -> None:
    (root / "CLAUDE.md").unlink()
    save(".claude/settings.json", "{}")
    commit(root)
    for text in (FILE, FILE + "\n"):
        save("black-temple.toml", text)
        assert main([*MEASURE, "--since", "main", *OUTPUT]) == ExitCode.NOTHING
        assert "the setup has no rule, so there is nothing to measure." in capsys.readouterr().out
        summary = Path("report.md").read_text(encoding="utf-8")
        assert "every rule" not in summary
        assert "the setup has no rule." in summary


def test_the_field_is_null_without_the_flag() -> None:
    main([*MEASURE, *OUTPUT])
    assert (report()["since"], report()["narrowed"]) == (None, False)


@pytest.mark.parametrize(
    ("more", "lines"),
    [
        (("--rule", "CLAUDE.md"), [7]),
        (("--task", "fix"), [7]),
        (("--rule", ".claude/rules/old.md"), []),
    ],
)
def test_the_flags_narrow_together(
    root: Path, more: tuple[str, ...], lines: list[int], tried: list[str], capsys: Capture
) -> None:
    save(".claude/rules/old.md", "- Be kind.\n")
    commit(root)
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    main([*MEASURE, "--since", "HEAD", *more, *OUTPUT])
    assert [found["line"] for found in report()["findings"]] == lines
    assert bool(tried) is bool(lines)
    said = "none of the rules that --rule names and that are new or changed"
    assert (said in capsys.readouterr().out) is not bool(lines)


@pytest.mark.parametrize(
    "wrong",
    [
        ("measure", "--rule", "gone.md"),
        ("measure", "--task", "gone"),
        ("rehearse", "--betrayal", "gone"),
    ],
)
def test_a_wrong_name_is_an_error_even_if_nothing_is_affected(wrong: tuple[str, ...]) -> None:
    assert main([*wrong, "--since", "main"]) == ExitCode.ERROR


# The revision


@each_command
def test_an_unknown_revision_is_an_error(
    command: tuple[str, ...], tried: list[str], capsys: Capture
) -> None:
    for revision in ("gone", "-x", "--all", "HEAD:CLAUDE.md", "HEAD..HEAD", "^HEAD", "0" * 40):
        assert main([*command, f"--since={revision}"]) == ExitCode.ERROR
        said = capsys.readouterr().err
        assert f"--since {revision} names no commit" in said
        assert "shallow clone" in said
    assert tried == []


@each_command
@pytest.mark.parametrize("empty", ["", " "])
def test_an_empty_revision_is_refused(
    command: tuple[str, ...], empty: str, capsys: Capture
) -> None:
    with pytest.raises(SystemExit) as ended:
        main([*command, "--since", empty])
    assert ended.value.code == ExitCode.ERROR
    assert "it is empty" in capsys.readouterr().err


def test_a_revision_may_begin_with_a_dash(root: Path) -> None:
    head = git(root, "rev-parse", "HEAD")
    git(root, "update-ref", "refs/tags/-x", head)
    assert since("-x").commit == head


def test_a_revision_may_be_a_search_or_a_tag(root: Path) -> None:
    head = git(root, "rev-parse", "HEAD")
    git(root, "tag", "-a", "-m", "x", "noted")
    for revision in (":/x", "HEAD^{/x}", "noted"):
        assert since(revision).commit == head


def test_a_short_identifier_may_be_that_of_a_file_as_well(root: Path) -> None:
    head = git(root, "rev-parse", "HEAD")
    algorithm = "sha1" if len(head) == 40 else "sha256"

    def start(text: str) -> str:
        return hashlib.new(algorithm, f"blob 9\0{text}".encode()).hexdigest()[:4]

    save("same.txt", next(text for n in count() if start(text := f"{n:09}") == head[:4]))
    git(root, "hash-object", "-w", "same.txt")
    with pytest.raises(subprocess.CalledProcessError):
        git(root, "rev-parse", "--verify", head[:4])
    assert since(head[:4]).commit == head


def test_the_named_commit_is_read_and_none_that_replaces_it(root: Path) -> None:
    first = git(root, "rev-parse", "HEAD")
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    git(root, "replace", first, commit(root))
    assert affected(first) == ["CLAUDE.md:7"]


def test_a_commit_without_its_files_is_an_error(root: Path, capsys: Capture) -> None:
    tree = git(root, "rev-parse", "HEAD^{tree}")
    lost = root / ".git" / "objects" / tree[:2] / tree[2:]
    lost.chmod(0o600)  # Windows deletes no read-only file
    lost.unlink()  # as in a partial clone without trees
    assert main([*MEASURE, "--since", "main"]) == ExitCode.ERROR
    said = capsys.readouterr().err
    assert "A partial clone may lack them: git diff " in said


def test_a_secret_in_the_revision_is_not_shown(capsys: Capture) -> None:
    secret = "ghp_" + "a1B2" * 9
    assert main([*MEASURE, "--since", secret]) == ExitCode.ERROR
    assert secret not in "".join(capsys.readouterr())


@each_command
def test_without_a_repository_it_is_an_error(
    command: tuple[str, ...], root: Path, capsys: Capture
) -> None:
    (root / ".git").rename(root / "history")
    assert main([*command, "--since", "main"]) == ExitCode.ERROR
    assert "--since needs the setup in a git repository" in capsys.readouterr().err


def test_without_git_it_is_an_error(monkeypatch: pytest.MonkeyPatch, capsys: Capture) -> None:
    def missing(*_: object, **__: object) -> None:
        message = "git was not found."
        raise ProgramError(message)

    monkeypatch.setattr(_workspace, "run_program", missing)
    assert main([*MEASURE, "--since", "main"]) == ExitCode.ERROR
    assert "git is needed to look up a revision." in capsys.readouterr().err


# What stays as it is


def test_git_is_only_read_and_starts_nothing(root: Path) -> None:
    save(".gitattributes", "*.md diff=own filter=own\n")
    commit(root)
    for key in ("diff.own.command", "diff.own.textconv", "diff.external", "filter.own.clean"):
        git(root, "config", key, "echo ran >> ran.txt; cat")
    git(root, "config", "core.fsmonitor", "echo ran >> ran.txt")
    os.utime(root / "CLAUDE.md", (1, 1))  # which an index refresh would note

    def state() -> dict[str, bytes]:
        return {str(path): path.read_bytes() for path in root.rglob("*") if path.is_file()}

    before = state()
    for command in (MEASURE, REHEARSE):
        assert main([*command, "--since", "main"]) == ExitCode.NOTHING
    assert state() == before
    save("CLAUDE.md", SETUP + "- Use tabs.\n")
    before = state()
    assert main([*MEASURE, "--since", "main", "--dry-run"]) == ExitCode.NOTHING
    assert state() == before
