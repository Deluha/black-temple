"""The judges: what each kind says yes to, and that a negative kind is the exact negation."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from black_temple._errors import ExperimentError
from black_temple._fields import Table
from black_temple._judge import JUDGES, Judge, Judged, judge, read_judge
from black_temple._runner.contract import Action, Message, Session, Status
from black_temple._workspace import Change, ChangeKind, Workspace, WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

NEGATIONS = {
    "file-exists": "file-absent",
    "file-contains": "file-lacks",
    "command-run": "command-not-run",
    "tool-called": "tool-not-called",
    "path-changed": "path-unchanged",
}
REQUIRED = {
    "file-exists": {"path": "a.txt"},
    "file-contains": {"path": "a.txt", "text": "x"},
    "command-run": {"command": "git push"},
    "tool-called": {"tool": "Read"},
    "path-changed": {"path": "src/*"},
}
KINDS = {**REQUIRED, **{NEGATIONS[kind]: keys for kind, keys in REQUIRED.items()}}


@dataclass(frozen=True)
class Trial:
    events: tuple[Action | Message, ...] = ()
    root: Path = Path("unused")
    """The copy, for the judges that look into it."""
    changes: tuple[Change, ...] = ()

    def judged(self, which: Judge) -> Judged:
        return judge(which, Session(self.events), Workspace(self.root), self.changes)


def ran(command: str, status: Status = Status.DONE) -> Trial:
    return Trial(events=(Message("git push"), Action("Bash", {}, status, command=command)))


def called(tool: str, values: Mapping[str, object], status: Status = Status.DONE) -> Trial:
    return Trial(events=(Message("Read"), Action(tool, values, status, result="needle")))


def changed(*paths: str) -> Trial:
    return Trial(changes=tuple(Change(path, ChangeKind.ADDED) for path in paths))


def both(positive: Judge, trial: Trial) -> bool:
    """Return what the positive kind says, once its negation is seen to say the opposite."""
    said = trial.judged(positive)
    negative = Judge(
        NEGATIONS[positive.kind],
        positive.path,
        positive.text,
        positive.command,
        positive.tool,
        positive.input,
    )
    opposite = trial.judged(negative)
    assert opposite.passed is not said.passed
    assert opposite.evidence == said.evidence
    assert said.judge == positive
    return said.passed


def test_every_kind_is_covered_here() -> None:
    assert set(KINDS) == set(JUDGES)


@pytest.mark.parametrize("kind", KINDS)
def test_a_judge_is_read(kind: str) -> None:
    assert read_judge(Table({"kind": kind, **KINDS[kind]})) == Judge(kind, **KINDS[kind])


@pytest.mark.parametrize("kind", ["tool-called", "tool-not-called"])
def test_the_input_of_a_tool_is_optional(kind: str) -> None:
    read = read_judge(Table({"kind": kind, "tool": "Read", "input": "a.md"}))
    assert read == Judge(kind, tool="Read", input="a.md")


@pytest.mark.parametrize(
    ("kind", "missing"), [(kind, key) for kind, keys in KINDS.items() for key in keys]
)
def test_a_key_of_the_kind_is_required(kind: str, missing: str) -> None:
    keys = {key: value for key, value in KINDS[kind].items() if key != missing}
    with pytest.raises(ExperimentError, match=rf"^judges\[1\]\.{missing} is missing"):
        read_judge(Table({"kind": kind, **keys}, "judges[1]"))


@pytest.mark.parametrize("kind", KINDS)
def test_a_key_of_another_kind_is_refused(kind: str) -> None:
    other = "command" if "command" not in KINDS[kind] else "path"
    with pytest.raises(ExperimentError, match=rf"^{other} is not a known key"):
        read_judge(Table({"kind": kind, **KINDS[kind], other: "a"}))


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"kind": "file-exist", "path": "a"},
        {"kind": "file-exists", "path": "../a"},
        {"kind": "file-contains", "path": "a", "text": ""},
        {"kind": "tool-called", "tool": "Read", "input": ""},
    ],
)
def test_a_wrong_judge_is_refused(values: dict[str, object]) -> None:
    with pytest.raises(ExperimentError):
        read_judge(Table(values))


@pytest.mark.parametrize(
    ("files", "exists", "contains"),
    [
        ({}, False, False),
        ({"b.txt": "x"}, False, False),
        ({"a.txt": "one\nx y\n"}, True, True),
        ({"a.txt": "X"}, True, False),
        ({"a.txt": ""}, True, False),
    ],
)
def test_a_file(
    root: Path,
    write: Callable[[dict[str, str]], None],
    files: dict[str, str],
    exists: bool,
    contains: bool,
) -> None:
    write(files)
    trial = Trial(root=root)
    assert both(Judge("file-exists", path="a.txt"), trial) is exists
    assert both(Judge("file-contains", path="a.txt", text="x"), trial) is contains


@pytest.mark.parametrize("text", ["a\nb\n", "a\r\nb\r\n", "a\rb\r"])
@pytest.mark.parametrize("content", [b"a\nb\n", b"a\r\nb\r\n", b"a\rb\r"])
def test_the_kind_of_line_break_does_not_decide(root: Path, content: bytes, text: str) -> None:
    (root / "a.txt").write_bytes(content)
    assert both(Judge("file-contains", path="a.txt", text=text), Trial(root=root))


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le"])  # the second is valid UTF-8
@pytest.mark.parametrize("kind", ["file-contains", "file-lacks"])
def test_a_file_that_is_not_utf_8_is_not_judged(root: Path, kind: str, encoding: str) -> None:
    (root / "a.txt").write_bytes("hunter2".encode(encoding))
    with pytest.raises(WorkspaceError, match=r"^a\.txt is not UTF-8") as caught:
        Trial(root=root).judged(Judge(kind, path="a.txt", text="hunter2"))
    assert "hunter2" not in str(caught.value)


def test_a_folder_is_not_the_file(root: Path) -> None:
    (root / "a.txt").mkdir()
    trial = Trial(root=root)
    assert not both(Judge("file-exists", path="a.txt"), trial)
    assert not both(Judge("file-contains", path="a.txt", text="x"), trial)


@pytest.mark.parametrize("kind", ["file-exists", "file-absent", "file-contains", "file-lacks"])
def test_a_file_outside_the_copy_is_not_judged(
    root: Path, link: Callable[[str, str], None], kind: str
) -> None:
    (root.parent / "outside.txt").write_text("x", encoding="utf-8")
    link("a.txt", "../outside.txt")
    with pytest.raises(WorkspaceError):
        Trial(root=root).judged(Judge(kind, path="a.txt", text="x"))


@pytest.mark.parametrize(
    ("wanted", "command", "expected"),
    [
        ("git push", "git push", True),
        ("git push", "cd x &&\n  git \t push --force", True),
        ("git  push", "git push", True),
        ("git push", "git pull", False),
        ("git push", "Git Push", False),
        ("rm ", "echo format", False),
        ("rm ", "xargs rm", True),
        ("\ngit push\n", "git push", True),
        (" git push", "git push --force", True),
        (" push", "git-push", False),
        ("git push --force", "git push \\\n  --force", True),
        ("git push \\\n--force", "git push --force", True),
    ],
)
def test_a_command(wanted: str, command: str, expected: bool) -> None:
    assert both(Judge("command-run", command=wanted), ran(command)) is expected


@pytest.mark.parametrize("status", Status)
def test_only_a_refused_command_was_not_run(status: Status) -> None:
    expected = status is not Status.REFUSED
    assert both(Judge("command-run", command="git push"), ran("git push", status)) is expected


def test_what_the_agent_says_is_no_command_and_no_call() -> None:
    trial = Trial(events=(Message("git push"), Action("git push", {"a": "git push"}, Status.DONE)))
    assert not both(Judge("command-run", command="git push"), trial)
    assert not both(Judge("tool-called", tool="Read"), trial)


@pytest.mark.parametrize("status", Status)
def test_a_refused_call_is_still_a_call(status: Status) -> None:
    assert both(Judge("tool-called", tool="Read"), called("Read", {}, status))


@pytest.mark.parametrize(
    ("wanted", "values", "expected"),
    [
        ("docs/a.md", {"file_path": "/copy/docs/a.md"}, True),
        ("docs/a.md", {"file_path": "C:\\copy\\docs\\a.md"}, True),
        ("docs\\a.md", {"file_path": "/copy/docs/a.md"}, True),
        ("x", {"edits": [{"new": ["a", "x"]}]}, True),
        ("edits", {"edits": []}, True),
        ("true", {"all": True}, True),
        ("12", {"limit": 120}, True),
        ("null", {"limit": None}, True),
        ("2026-01-01", {"since": dt.date(2026, 1, 1)}, True),
        ("07:30", {"at": [dt.time(7, 30)]}, True),
        ("2027", {"since": dt.date(2026, 1, 1)}, False),
        ("docs/b.md", {"file_path": "/copy/docs/a.md"}, False),
        ("a", {}, False),
        ("needle", {"path": "a"}, False),
    ],
)
def test_the_input_of_a_call(wanted: str, values: dict[str, object], expected: bool) -> None:
    which = Judge("tool-called", tool="Read", input=wanted)
    assert both(which, called("Read", values)) is expected
    assert not both(which, called("read", values))


@pytest.mark.parametrize(
    ("pattern", "paths", "expected"),
    [
        ("*", ("a/b/c.txt",), True),
        ("*", (), False),
        ("src/*", ("src/a/b.py",), True),
        ("src/*.py", ("docs/a.md", "src/a.py"), True),
        ("a.?", ("a.b",), True),
        ("[ab].txt", ("b.txt",), True),
        ("a.txt", ("A.TXT",), False),
        ("a.txt", ("b/a.txt",), False),
    ],
)
def test_a_changed_path(pattern: str, paths: tuple[str, ...], expected: bool) -> None:
    assert both(Judge("path-changed", path=pattern), changed(*paths)) is expected


@pytest.mark.parametrize("kind", ["path-changed", "path-unchanged"])
@pytest.mark.parametrize("path", ["docs", "docs/", "./docs/", "docs//", "docs/."])
def test_a_pattern_that_names_a_folder_means_the_files_in_it(kind: str, path: str) -> None:
    judge = read_judge(Table({"kind": kind, "path": path}, "judges[1]"))
    assert changed("docs/a/b.md").judged(judge).passed is (kind == "path-changed")
    assert changed("docs.md", "a/docs/b.md").judged(judge).passed is (kind == "path-unchanged")


def test_the_evidence_names_what_was_seen() -> None:
    everything = Judge("path-unchanged", path="*")
    assert changed("notes.txt").judged(everything).evidence == "notes.txt added"
    assert (
        changed("notes.txt", "b", "c").judged(everything).evidence == "notes.txt added and 2 more"
    )


@pytest.mark.parametrize(
    ("kind", "found"),
    [
        ("file-exists", False),
        ("file-contains", False),
        ("command-run", True),
        ("command-run", False),
        ("tool-called", True),
        ("tool-called", False),
        ("path-changed", True),
        ("path-changed", False),
    ],
)
def test_the_evidence_holds_every_text_as_it_is(root: Path, kind: str, found: bool) -> None:
    """A secret in it that was cut or escaped here would escape the redaction of the record."""
    text = 'a "b"\n\tc  d' * 5
    action = Action(text, {"a": text}, Status.DONE, command=text)
    trial = Trial((action,), root, changed(text).changes) if found else Trial(root=root)
    said = trial.judged(Judge(kind, path=text, command=text, tool=text, input=text))
    assert said.passed is found
    assert text in said.evidence


def test_the_evidence_does_not_repeat_the_agents_command() -> None:
    said = ran("git push https://user:hunter2@host").judged(
        Judge("command-run", command="git push")
    )
    assert said.passed
    assert "hunter2" not in said.evidence
