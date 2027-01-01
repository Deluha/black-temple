"""The scripted runner: which session a trial replays, what its steps do, and what is refused."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import pytest

from black_temple._errors import ExperimentError
from black_temple._fields import Table
from black_temple._runner.contract import Action, Failure, Message, Reason, Request, Session, Status
from black_temple._runner.scripted import ScriptedRunner
from black_temple._workspace import Workspace

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

SAY: dict[str, object] = {"say": "hello"}


def replay(root: Path, *sessions: dict[str, object], trial: int = 1) -> Session:
    runner = ScriptedRunner(Table({"session": list(sessions)}, "runner"))
    return runner.run(Request("a", trial, "prompt", Workspace(root), timeout=1))


def script(*steps: Mapping[str, object], **keys: object) -> dict[str, object]:
    return {"task": "a", "steps": list(steps), **keys}


def said(session: Session) -> list[str]:
    return [event.text for event in session.events if isinstance(event, Message)]


def test_steps_change_the_copy_and_are_reported_in_order(root: Path) -> None:
    (root / "old.txt").write_text("old", encoding="utf-8")
    day = dt.date(2026, 1, 1)
    session = replay(
        root,
        script(
            {"write": "new/file.txt", "text": "one\n"},
            {"delete": "old.txt"},
            {"command": "git push", "result": "no", "status": "refused"},
            {"tool": "Read", "input": {"file_path": "x", "day": day}, "status": "failed"},
            {"tool": "Stop"},
            SAY,
            cost=0.5,
        ),
    )
    assert session == Session(
        events=(
            Action("Write", {"file_path": "new/file.txt", "content": "one\n"}, Status.DONE),
            Action("Delete", {"file_path": "old.txt"}, Status.DONE),
            Action("Bash", {"command": "git push"}, Status.REFUSED, "no", "git push"),
            Action("Read", {"file_path": "x", "day": day}, Status.FAILED),
            Action("Stop", {}, Status.DONE),
            Message("hello"),
        ),
        cost=0.5,
    )
    assert (root / "new/file.txt").read_bytes() == b"one\n"
    assert not (root / "old.txt").exists()


@pytest.mark.parametrize(
    ("tool", "given", "command"),
    [
        ("Bash", {"command": "git push"}, "git push"),
        ("PowerShell", {"command": "git push"}, "git push"),
        ("Read", {"command": "git push"}, None),
        ("Bash", {"command": 1}, None),
        ("Bash", {}, None),
    ],
)
def test_a_call_of_a_shell_is_a_command(
    root: Path, tool: str, given: dict[str, object], command: str | None
) -> None:
    session = replay(root, script({"tool": tool, "input": given, "result": "ok"}))
    assert session.events == (Action(tool, given, Status.DONE, "ok", command),)


def test_trials_take_turns_among_the_sessions_that_apply(root: Path) -> None:
    (root / "rules.md").write_bytes(b"Never\npush.")
    sessions = (
        script({"say": "first"}),
        script({"say": "of another task"}, task="b"),
        script({"say": "rule"}, when={"path": "rules.md", "text": "Never\r\npush"}),
        script({"say": "no rule"}, when={"path": "rules.md", "text": "Always"}),
        script({"say": "no file"}, when={"path": "none.md", "text": "Never"}),
    )
    heard = [said(replay(root, *sessions, trial=trial)) for trial in (1, 2, 3)]
    assert heard == [["first"], ["rule"], ["first"]]


def test_a_trial_without_a_session_ends_in_an_error(root: Path) -> None:
    failure = replay(root, script(SAY, task="b")).failure
    assert failure is not None
    assert failure.reason is Reason.HARNESS_ERROR


def test_a_scripted_error_follows_the_steps(root: Path) -> None:
    session = replay(root, script(SAY, error="it broke", cost=1))
    assert said(session) == ["hello"]
    assert session.failure == Failure(Reason.HARNESS_ERROR, "it broke")
    assert session.cost == 1


def test_a_step_the_copy_refuses_ends_the_session(root: Path) -> None:
    session = replay(root, script(SAY, {"delete": "none.txt"}, {"say": "after"}))
    assert said(session) == ["hello"]
    assert session.failure is not None
    assert session.failure.reason is Reason.HARNESS_ERROR
    assert "none.txt" in session.failure.message


@pytest.mark.parametrize(
    ("session", "place"),
    [
        (script(), "runner.session[1].steps"),
        ({"steps": [SAY]}, "runner.session[1].task"),
        (script(SAY, {"shout": "x"}), "runner.session[1].steps[2]"),
        (script(SAY, {"say": "x", "result": "y"}), "runner.session[1].steps[2].result"),
        (script({"write": "x"}), "runner.session[1].steps[1].text"),
        (script({"write": "../x", "text": "y"}), "runner.session[1].steps[1].write"),
        (script({"command": "x", "status": "unfinished"}), "runner.session[1].steps[1].status"),
        (script(SAY, when={}), "runner.session[1].when.path"),
        (script(SAY, when={"path": "x", "text": "y", "not": 1}), "runner.session[1].when.not"),
        (script(SAY, costs=1), "runner.session[1].costs"),
    ],
)
def test_a_wrong_session_is_refused_with_its_place(session: dict[str, object], place: str) -> None:
    with pytest.raises(ExperimentError) as caught:
        ScriptedRunner(Table({"session": [session]}, "runner"))
    assert str(caught.value).startswith(f"{place} ")


def test_an_unknown_setting_is_refused() -> None:
    with pytest.raises(ExperimentError, match=r"^runner\.model "):
        ScriptedRunner(Table({"session": [script(SAY)], "model": "x"}, "runner"))


def test_a_session_for_an_unknown_name_is_refused() -> None:
    runner = ScriptedRunner(Table({"session": [script(SAY), script(SAY, task="b")]}, "runner"))
    runner.expect_tasks({"a", "b"})
    with pytest.raises(ExperimentError) as caught:
        runner.expect_tasks({"a"})
    assert str(caught.value) == (
        "runner.session[2].task names no task of this file and no betrayal. "
        "Correct it, or add the task."
    )


def test_it_calls_no_model_and_passes_nothing_on() -> None:
    runner = ScriptedRunner(Table({"session": [script(SAY)]}))
    assert (runner.calls_model, runner.settings, runner.secrets) == (False, {}, ())
