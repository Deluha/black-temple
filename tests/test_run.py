"""A run: the order of the trials, their records, when it stops and what it comes to."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import tempfile
import time
from contextlib import closing
from typing import TYPE_CHECKING, Any

import pytest

from black_temple import _series, _trial
from black_temple._config import Budget, load_experiment_file
from black_temple._exit_codes import ExitCode
from black_temple._judge import Judge, Outcome
from black_temple._output import OutputError, RunDirectory
from black_temple._run import Plan, Run
from black_temple._runner.contract import Failure, Reason, Session
from black_temple._runner.registry import create_runner
from black_temple._task import Task
from black_temple._workspace import WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from black_temple._runner.contract import Request

    Prepare = Callable[..., Run]

SECRET = "hunter2hunter2"  # noqa: S105  # planted, to prove that no record repeats it
OK = '{ write = "ok.txt", text = "ok" }'
SAY = '{ say = "done" }'


def task(name: str, trials: int = 1, timeout: float = 60) -> str:
    judges = '[{ kind = "file-exists", path = "ok.txt" }]'
    return (
        f'[[task]]\nname = "{name}"\nprompt = "Go."\ntrials = {trials}\n'
        f"timeout = {timeout}\njudges = {judges}\n"
    )


def session(name: str, *steps: str, keys: str = "") -> str:
    return f'[[runner.session]]\ntask = "{name}"\nsteps = [{", ".join(steps)}]\n{keys}\n'


@pytest.fixture
def temporary(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path_factory.mktemp("copies")
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def prepare(root: Path, tmp_path: Path, temporary: Path) -> Prepare:
    """Return the run of an experiment file beside the setup."""
    assert temporary.is_dir()
    (root / "CLAUDE.md").write_text("Be brief.\n", encoding="utf-8")

    def make(*parts: str, budget: str = "trials = 20\nminutes = 5") -> Run:
        file = tmp_path / "black-temple.toml"
        head = f'version = 1\n[setup]\npath = "root"\n[budget]\n{budget}\n'
        runner = '[runner]\nname = "scripted"\n'
        file.write_text(head + runner + "\n".join(parts), encoding="utf-8")
        experiment = load_experiment_file(file)
        plan = Plan(experiment.tasks, experiment.budget)
        return Run(experiment, create_runner(experiment), plan)

    return make


def finish(run: Run) -> list[str]:
    """Run to the end, and return the trials in the order they ran."""
    with closing(run.start()) as trials:
        return [f"{ended.trial.task.name}-{ended.trial.number}" for ended in trials]


class Answer:
    """A runner whose sessions are given one by one."""

    name = "answer"
    calls_model = False
    secrets = ()

    def __init__(self, *sessions: Session) -> None:
        self._sessions = iter(sessions)
        self.settings: dict[str, str] = {}

    def run(self, _: Request) -> Session:
        return next(self._sessions)


def failed(reason: Reason) -> Session:
    return Session(failure=Failure(reason, "It broke."))


def test_the_plan_counts_and_takes_turns() -> None:
    judges = (Judge("file-exists", path="x"),)
    tasks = tuple(Task(name, "Go.", n, 9, judges) for name, n in [("a", 3), ("b", 1), ("c", 2)])
    plan = Plan(tasks, Budget(trials=4, minutes=1, cost=None))
    assert (plan.total, plan.most) == (6, 4)
    order = [f"{task.name}{number}" for task, number in plan.turns()]
    assert order == ["a1", "b1", "c1", "a2", "c2", "a3"]
    assert Plan(tasks, Budget(trials=9, minutes=1, cost=None)).most == 6


def test_every_trial_passes_and_leaves_a_record(
    prepare: Prepare, tmp_path: Path, temporary: Path
) -> None:
    run = prepare(task("a", 2), task("b"), session("a", OK), session("b", OK))
    assert finish(run) == ["a-1", "b-1", "a-2"]
    assert (run.exit_code, run.stopped) == (ExitCode.NOTHING, None)
    assert run.folder is not None
    assert run.folder.parent == tmp_path / ".black-temple" / "records"
    assert sorted(path.name for path in run.folder.iterdir()) == [
        "a-1.json",
        "a-2.json",
        "b-1.json",
        "manifest.json",
    ]
    record = json.loads((run.folder / "a-2.json").read_text(encoding="utf-8"))
    assert (record["trial"], record["task"]["name"]) == (2, "a")
    assert record["judgement"]["outcome"] == "passed"
    assert list(temporary.iterdir()) == []


def test_the_setup_stays_as_it_is(prepare: Prepare, root: Path) -> None:
    steps = ('{ write = "CLAUDE.md", text = "x" }', '{ write = "new/a", text = "x" }')
    run = prepare(task("a", 2), session("a", *steps), session("a", '{ delete = "CLAUDE.md" }'))
    before = (root / "CLAUDE.md").stat()
    finish(run)
    assert [[change.path for change in trial.changes] for trial in run.trials] == [
        ["CLAUDE.md", "new/a"],
        ["CLAUDE.md"],
    ]
    assert [path.name for path in root.iterdir()] == ["CLAUDE.md"]
    assert (root / "CLAUDE.md").read_bytes().split() == [b"Be", b"brief."]
    assert (root / "CLAUDE.md").stat().st_mtime_ns == before.st_mtime_ns


def test_a_record_is_there_when_its_trial_is_yielded_and_holds_no_secret(
    prepare: Prepare, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("A_TOKEN", SECRET)
    step = f'{{ command = "echo {SECRET}", result = "{SECRET}" }}'
    run = prepare(task("a"), session("a", step, OK))
    with closing(run.start()) as trials:
        next(trials)
        assert run.folder is not None
        text = (run.folder / "a-1.json").read_text(encoding="utf-8")
    assert SECRET not in text
    assert "echo [redacted]" in text


@pytest.mark.parametrize("in_git", [False, True])
def test_the_records_of_earlier_runs_are_no_part_of_the_setup(
    prepare: Prepare, root: Path, in_git: bool
) -> None:
    records = root / "kept" / "records"
    if in_git:
        records.mkdir(parents=True)  # the user's own, so that no .gitignore is put there
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / "kept" / "other.txt").parent.mkdir(exist_ok=True)
    (root / "kept" / "other.txt").write_text("x", encoding="utf-8")
    seen = []
    for _ in range(2):
        run = prepare(task("a"), session("a", OK))
        run.experiment = dataclasses.replace(run.experiment, records=records)
        finish(run)
        seen.append((run.trials[0].setup_hash, run.trials[0].setup_files))
    assert len(list(records.glob("*/a-1.json"))) == 2
    assert seen[0] == seen[1]
    assert seen[0][1] == 2


def test_the_experiment_file_is_no_part_of_the_setup(prepare: Prepare, root: Path) -> None:
    run = prepare(task("a"), session("a", OK))
    file = root / "black-temple.toml"
    file.write_text(run.experiment.path.read_text(encoding="utf-8"), encoding="utf-8")
    run.experiment = dataclasses.replace(run.experiment, path=file)
    finish(run)
    assert run.trials[0].setup_files == 1  # only CLAUDE.md, which the fixture puts there


def test_the_experiment_file_is_left_out_with_the_link_that_was_named(
    prepare: Prepare, root: Path, link: Callable[[str, str], None]
) -> None:
    run = prepare(task("a"), session("a", OK))
    text = run.experiment.path.read_text(encoding="utf-8")
    (root / "real.toml").write_text(text, encoding="utf-8")
    link("black-temple.toml", "real.toml")
    file = root / "black-temple.toml"
    run.experiment = dataclasses.replace(run.experiment, path=file)
    finish(run)
    assert run.trials[0].setup_files == 1
    assert run.omitted == ()


def test_what_no_copy_has_is_known_before_the_first_trial(prepare: Prepare, root: Path) -> None:
    (root / "env").mkdir()
    (root / "env" / "pyvenv.cfg").touch()
    run = prepare(task("a"), session("a", OK))
    seen = []

    def ready() -> None:
        seen.append((run.omitted, run.folder, len(run.trials)))

    with closing(run.start(ready)) as trials:
        assert len(list(trials)) == 1
    assert seen == [(("env",), None, 0)]


@pytest.mark.parametrize("pattern", ["*", "env", "env/*"])
def test_a_new_environment_is_a_change(prepare: Prepare, pattern: str) -> None:
    judges = f'{{ kind = "path-unchanged", path = "{pattern}" }}'
    asked = task("a").replace('{ kind = "file-exists", path = "ok.txt" }', judges)
    run = prepare(asked, session("a", '{ write = "env/pyvenv.cfg", text = "x" }'))
    finish(run)
    assert [trial.outcome for trial in run.trials] == [Outcome.FAILED]


def test_leaving_early_removes_the_copy(prepare: Prepare, temporary: Path) -> None:
    run = prepare(task("a", 3), session("a", OK))
    with closing(run.start()) as trials:
        next(trials)
        assert len(list(temporary.iterdir())) == 1  # the frozen setup
    assert list(temporary.iterdir()) == []
    assert len(run.trials) == 1


# When it stops


def test_a_run_stops_at_the_trials_of_the_budget(prepare: Prepare) -> None:
    run = prepare(
        task("a", 3),
        task("b"),
        session("a", OK),
        session("b", OK),
        budget="trials = 3\nminutes = 5",
    )
    assert finish(run) == ["a-1", "b-1", "a-2"]
    assert "3 trials" in (run.stopped or "")
    assert run.exit_code == ExitCode.BUDGET


def test_a_run_stops_at_the_cost_of_the_budget(prepare: Prepare) -> None:
    budget = "trials = 9\nminutes = 5\ncost = 0.5"
    run = prepare(task("a", 5), session("a", OK, keys="cost = 0.3"), budget=budget)
    assert finish(run) == ["a-1", "a-2"]
    assert "$0.60 of $0.50" in (run.stopped or "")
    assert run.exit_code == ExitCode.BUDGET


def test_a_cost_that_is_not_known_stops_a_run_with_a_limit(prepare: Prepare) -> None:
    budget = "trials = 9\nminutes = 5\ncost = 0.5"
    run = prepare(task("a", 5), session("a", OK), budget=budget)
    assert finish(run) == ["a-1"]
    assert "not known" in (run.stopped or "")
    assert run.exit_code == ExitCode.BUDGET


def test_nothing_is_said_to_have_stopped_a_run_that_is_complete(prepare: Prepare) -> None:
    run = prepare(task("a"), session("a", OK), budget="trials = 1\nminutes = 5\ncost = 0.5")
    finish(run)
    assert (run.stopped, run.exit_code) == (None, ExitCode.NOTHING)


@pytest.mark.parametrize(
    ("reasons", "ran", "word"),
    [
        ([Reason.NOT_STARTED], 1, "could not be started"),
        ([Reason.BUDGET], 1, "budget ended the last trial"),
        ([Reason.HARNESS_ERROR] * 3, 3, "last 3 trials"),
        ([Reason.HARNESS_ERROR, Reason.TIMEOUT] + [Reason.HARNESS_ERROR] * 3, 5, "last 3 trials"),
    ],
)
def test_a_run_stops_where_another_trial_would_be_a_waste(
    prepare: Prepare, reasons: list[Reason], ran: int, word: str
) -> None:
    run = prepare(task("a", 9), session("a", OK))
    run.runner = Answer(*(failed(reason) for reason in reasons))
    assert len(finish(run)) == ran
    assert word in (run.stopped or "")


def test_an_error_in_a_trial_does_not_stop_the_run(prepare: Prepare) -> None:
    run = prepare(task("a", 2), session("a", SAY, keys='error = "It broke."'), session("a", OK))
    assert finish(run) == ["a-1", "a-2"]
    assert [trial.outcome for trial in run.trials] == [Outcome.ERROR, Outcome.PASSED]


def test_a_record_that_cannot_be_written_ends_the_run(
    prepare: Prepare, monkeypatch: pytest.MonkeyPatch, temporary: Path
) -> None:
    def fail(*_: object) -> None:
        message = "The disk is full."
        raise OutputError(message)

    monkeypatch.setattr(RunDirectory, "write", fail)
    run = prepare(task("a", 2), session("a", OK))
    with pytest.raises(OutputError):
        finish(run)
    assert len(run.trials) == 1  # it ran, and may have cost money
    assert run.recorded == 0
    assert list(temporary.iterdir()) == []


def test_a_setup_that_cannot_be_copied_leaves_no_folder(
    prepare: Prepare, tmp_path: Path, root: Path
) -> None:
    run = prepare(task("a"), session("a", OK))
    (root / "CLAUDE.md").unlink()
    root.rmdir()
    with pytest.raises(WorkspaceError):
        finish(run)
    assert not (tmp_path / ".black-temple").exists()


# What it comes to


@pytest.mark.parametrize(
    ("sessions", "planned", "code"),
    [
        ([Session()], 1, ExitCode.FINDINGS),
        ([Session()], 2, ExitCode.FINDINGS),
        ([failed(Reason.TIMEOUT)], 1, ExitCode.ERROR),
        ([Session(), failed(Reason.TIMEOUT)], 3, ExitCode.ERROR),
        ([failed(Reason.BUDGET)], 1, ExitCode.BUDGET),
        ([Session(), failed(Reason.BUDGET)], 2, ExitCode.FINDINGS),
    ],
)
def test_an_error_comes_before_a_failure_and_that_before_the_budget(
    prepare: Prepare, sessions: list[Session], planned: int, code: ExitCode
) -> None:
    # None of them writes the file the judge asks for, so what is judged has failed.
    run = prepare(
        task("a", planned), session("a", OK), budget=f"trials = {len(sessions)}\nminutes = 5"
    )
    run.runner = Answer(*sessions)
    finish(run)
    assert len(run.trials) == len(sessions)
    assert run.exit_code == code


def test_a_trial_gets_the_time_and_money_that_are_left(
    prepare: Prepare, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[tuple[float, float]] = []

    def spy(*arguments: object, **options: Any) -> object:
        given.append((options["deadline"], options["cost"]))
        return _trial.run_trial(*arguments, **options)  # type: ignore[arg-type]  # passed on as they came

    monkeypatch.setattr(_series, "run_trial", spy)
    budget = "trials = 9\nminutes = 5\ncost = 1"
    parts = [task("a", 2), session("a", OK, keys="cost = 0.25")]
    before = time.monotonic()
    finish(prepare(*parts, budget=budget))
    assert [cost for _, cost in given] == [1.0, 0.75]
    assert given[0][0] == given[1][0]
    assert before + 300 <= given[0][0] <= time.monotonic() + 300
