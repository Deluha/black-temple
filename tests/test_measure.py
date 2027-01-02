"""The measurement: what is tried, in which order, and what the trials come to."""

from __future__ import annotations

import sys
import tempfile
from collections import Counter
from contextlib import closing
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from black_temple import _measure
from black_temple._config import load_experiment_file
from black_temple._errors import ExperimentError
from black_temple._exit_codes import ExitCode
from black_temple._measure import KINDS, Measurement, plan
from black_temple._mutate.registry import DEFAULT_OPERATOR, OPERATORS
from black_temple._runner.contract import Failure, Reason, Session
from black_temple._runner.registry import create_runner
from black_temple._setup.rules import split
from black_temple._stats import Verdict

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from pathlib import Path

    from black_temple._measure import Attempt, Item
    from black_temple._mutate.contract import Operator, Target
    from black_temple._runner.contract import Request, Runner

    Write = Callable[[dict[str, str]], None]
    Prepare = Callable[..., Measurement]

SETUP = """\
# Style
- Be brief.
- Be kind.

# Work
- Add tests.
- Never push.
"""
BRIEF, KIND, TESTS, PUSH = (rule.id for rule in split("CLAUDE.md", SETUP))
STYLE, WORK = "1 remove-section", "5 remove-section"
SECTIONS = OPERATORS[DEFAULT_OPERATOR]
LOOSE = "effect = 1.0\nerror = 0.5"  # settles a comparison within a few trials
SAY = 'steps = [{ say = "done" }]\n'


def session(name: str, *, when: str = "", keys: str = "") -> str:
    condition = f'when = {{ path = "CLAUDE.md", text = "{when}" }}\n' if when else ""
    return f'[[runner.session]]\ntask = "{name}"\n{SAY}{condition}{keys}\n'


def task(name: str, needs: str, *sessions: str, rules: Sequence[str] = ()) -> str:
    """Return a task that a trial passes when the copy's guidance has a text, and its sessions.

    By default that is one in which the agent only says something.
    """
    judges = f'[{{ kind = "file-contains", path = "CLAUDE.md", text = "{needs}" }}]'
    scope = f"rules = {list(rules)}\n" if rules else ""
    table = f'[[task]]\nname = "{name}"\nprompt = "Go."\njudges = {judges}\n{scope}'
    return "\n".join([table, *(sessions or [session(name)])])


@pytest.fixture
def prepare(
    write: Write,
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Prepare:
    """Return the measurement of an experiment file beside the setup."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    write({"CLAUDE.md": SETUP})

    def make(
        *parts: str,
        cap: int = 30,
        budget: int = 200,
        limit: str = "",
        measure: str = LOOSE,
        only: Sequence[str] = (),
        rules: Sequence[str] | None = None,
        operator: Operator = SECTIONS,
    ) -> Measurement:
        file = tmp_path / "black-temple.toml"
        head = f'version = 1\n[setup]\npath = "root"\n[budget]\ntrials = {budget}\nminutes = 9\n'
        head += limit
        settings = f'[measure]\ntrials = {cap}\n{measure}\n[runner]\nname = "scripted"\n'
        file.write_text(head + settings + "\n".join(parts), encoding="utf-8")
        experiment = load_experiment_file(file)
        tasks = tuple(task for task in experiment.tasks if not only or task.name in only)
        planned = plan(experiment, tasks, rules, operator)
        return Measurement(experiment, create_runner(experiment), planned.cap, planned)

    return make


def shown(items: Sequence[Item]) -> list[str]:
    """Return each item as its line, operator and tasks."""
    return [
        f"{item.target.line} {item.operator.name} {'+'.join(task.name for task in item.tasks)}"
        for item in items
    ]


def finish(measurement: Measurement, *, fresh: bool = False) -> list[str]:
    """Run to the end, and return each new trial: ``a U1`` for the first unchanged one."""
    with closing(measurement.start(fresh=fresh)) as trials:
        return [
            f"{ended.trial.task.name} "
            + (
                f"{comparison.target.line} {comparison.operator.name}"
                if ended.trial.variant
                else "U"
            )
            + str(ended.trial.number)
            for comparison, ended in trials
        ]


def verdicts(measurement: Measurement) -> dict[str, Verdict]:
    return {name_of(attempt): attempt.verdict for attempt in measurement.judged()}


def name_of(attempt: Attempt) -> str:
    return f"{attempt.item.target.line} {attempt.item.operator.name}"


def sparing(rule: str) -> Operator:
    """Return the operator for single rules, but unable to change one of them."""
    real = OPERATORS["remove-rule"]

    def apply(text: str, target: Target) -> str | None:
        return None if target.rules == (rule,) else real.apply(text, target)

    return replace(real, apply=apply)


class Reports:
    """Another runner that says which model answered."""

    name = "reports"
    calls_model = False
    secrets = ()

    def __init__(self, runner: Runner, models: Iterator[str]) -> None:
        self.settings: dict[str, str] = {}
        self._runner = runner
        self._models = models

    def run(self, request: Request) -> Session:
        return replace(self._runner.run(request), model=next(self._models), version="1")


class Fails:
    """Another runner, whose sessions with these numbers end for a reason."""

    name = "fails"
    calls_model = False
    secrets = ()

    def __init__(self, runner: Runner, reasons: dict[int, Reason]) -> None:
        self.settings: dict[str, str] = {}
        self._runner = runner
        self._reasons = reasons
        self._ran = 0

    def run(self, request: Request) -> Session:
        self._ran += 1
        if reason := self._reasons.get(self._ran):
            return Session(failure=Failure(reason, "It ended."))
        return self._runner.run(request)


def always(model: str) -> Iterator[str]:
    while True:
        yield model


# The plan


def test_the_kinds_in_the_order_of_a_report() -> None:
    assert KINDS == ("inert", "load-bearing", "undecided", "unexercised")


def test_a_section_is_an_item_with_each_of_its_rules_as_a_part(prepare: Prepare) -> None:
    planned = prepare(task("a", "x"), task("b", "x"), cap=10).plan
    assert shown(planned.items) == ["1 remove-section a+b", "5 remove-section a+b"]
    assert [shown(item.parts) for item in planned.items] == [
        ["2 remove-rule a+b", "3 remove-rule a+b"],
        ["6 remove-rule a+b", "7 remove-rule a+b"],
    ]
    assert [planned.comparisons(task) for task in planned.tasks] == [(2, 4), (2, 4)]
    # Two tasks, each with its unchanged trials and six comparisons, ten trials of each.
    assert (planned.total, planned.most) == (140, 140)
    assert (planned.idle, planned.unexercised, planned.unsuited) == ({}, {}, {})


def test_the_budget_limits_the_most_trials(prepare: Prepare) -> None:
    planned = prepare(task("a", "x"), cap=10, budget=3).plan
    assert (planned.total, planned.most) == (70, 3)


def test_a_section_with_one_rule_has_no_parts(prepare: Prepare, write: Write) -> None:
    write({"CLAUDE.md": "# Style\n- Be brief.\n"})
    (item,) = prepare(task("a", "x")).plan.items
    assert (shown([item]), item.parts) == (["1 remove-section a"], ())


def test_a_section_that_a_task_exercises_in_part_is_tried_rule_by_rule(prepare: Prepare) -> None:
    planned = prepare(task("a", "x"), task("b", "x", rules=[BRIEF])).plan
    assert shown(planned.items) == ["2 remove-rule a+b", "3 remove-rule a", "5 remove-section a"]
    assert [planned.comparisons(task) for task in planned.tasks] == [(3, 2), (1, 0)]


def test_a_task_left_out_neither_splits_a_section_nor_leaves_rules_unexercised(
    prepare: Prepare, write: Write
) -> None:
    write({"docs/CLAUDE.md": "- One.\n- Two.\n", "lib/CLAUDE.md": "- Three.\n"})
    parts = (task("a", "x"), task("b", "x", rules=[BRIEF, "docs/CLAUDE.md"]))
    planned = prepare(*parts, only=["a"]).plan
    assert shown(planned.items) == ["1 remove-section a", "5 remove-section a"]
    assert planned.unexercised == {"lib/CLAUDE.md": 1}


def test_given_rules_narrow_what_is_tried_and_what_is_unexercised(
    prepare: Prepare, write: Write
) -> None:
    write({"docs/CLAUDE.md": "- One.\n- Two.\n", "lib/CLAUDE.md": "- Three.\n"})
    planned = prepare(task("a", "x"), rules=[KIND, TESTS, PUSH, "docs/"]).plan
    assert shown(planned.items) == ["3 remove-rule a", "5 remove-section a"]
    assert planned.unexercised == {"docs/CLAUDE.md": 2}


def test_no_entry_names_no_rule_and_not_all(prepare: Prepare) -> None:
    planned = prepare(task("a", "x"), rules=[]).plan
    assert (planned.items, planned.total, planned.unexercised) == ((), 0, {})
    assert prepare(task("a", "x")).plan.items


def test_a_given_rule_that_is_not_there_is_an_error(prepare: Prepare) -> None:
    with pytest.raises(ExperimentError, match=r"^--rule docs/ matches no rule .* Name a file"):
        prepare(task("a", "x"), rules=["CLAUDE.md", "docs/"])


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"rules": [BRIEF]}, "--rule"),
        ({"operator": OPERATORS["weaken-rule"]}, "weaken-rule has nothing"),
    ],
)
def test_a_task_with_nothing_to_measure_says_why(
    prepare: Prepare, options: dict[str, object], reason: str
) -> None:
    measurement = prepare(task("a", "x", rules=[PUSH]), **options)
    assert reason in measurement.plan.idle["a"]
    assert (measurement.plan.items, measurement.plan.total) == ((), 0)
    assert finish(measurement) == []
    assert (measurement.folder, measurement.exit_code) == (None, ExitCode.NOTHING)


def test_a_setup_that_no_session_loads_leaves_a_task_without_rules(
    prepare: Prepare, write: Write, root: Path
) -> None:
    (root / "CLAUDE.md").unlink()
    write({"docs/CLAUDE.md": "- One.\n"})
    planned = prepare(task("a", "x")).plan
    assert "names none in rules" in planned.idle["a"]
    assert planned.unexercised == {"docs/CLAUDE.md": 1}


def test_rules_the_operator_has_nothing_to_change_in_are_counted(
    prepare: Prepare, write: Write
) -> None:
    write({"CLAUDE.md": "- You MUST be brief.\n- Be kind.\n- Add tests.\n"})
    planned = prepare(task("a", "x"), operator=OPERATORS["weaken-rule"]).plan
    assert shown(planned.items) == ["1 weaken-rule a"]
    assert planned.unsuited == {"CLAUDE.md": 2}


# What is tried


def test_the_sections_come_first_and_then_the_rules_of_a_load_bearing_one(
    prepare: Prepare, root: Path
) -> None:
    measurement = prepare(task("a", "Add tests."))
    order = [name.rstrip("0123456789") for name in finish(measurement) if " U" not in name]
    assert list(dict.fromkeys(order)) == [
        "a 1 remove-section",
        "a 5 remove-section",
        "a 6 remove-rule",
        "a 7 remove-rule",
    ]
    assert order == sorted(order)
    assert verdicts(measurement) == {
        STYLE: Verdict.INERT,
        WORK: Verdict.LOAD_BEARING,
        "6 remove-rule": Verdict.LOAD_BEARING,
        "7 remove-rule": Verdict.INERT,
    }
    assert len(measurement.comparisons) == 6  # those of an inert section count as well
    assert not any(attempt.is_redundant for attempt in measurement.attempts)
    assert measurement.exit_code is ExitCode.FINDINGS
    assert (root / "CLAUDE.md").read_text(encoding="utf-8") == SETUP


def test_rules_that_back_each_other_up_are_inert_alone(prepare: Prepare, write: Write) -> None:
    write({"CLAUDE.md": "# Sign\n- Sign it now.\n- Sign it later.\n"})
    measurement = prepare(task("a", "Sign it"))
    finish(measurement)
    assert list(verdicts(measurement).values()) == [
        Verdict.LOAD_BEARING,
        Verdict.INERT,
        Verdict.INERT,
    ]
    assert measurement.attempts[0].is_redundant


def test_load_bearing_rules_alone_are_nothing_to_act_on(prepare: Prepare) -> None:
    measurement = prepare(task("a", "Add tests."), rules=[TESTS])
    finish(measurement)
    assert verdicts(measurement) == {"6 remove-rule": Verdict.LOAD_BEARING}
    assert measurement.exit_code is ExitCode.NOTHING


@pytest.mark.parametrize(("first", "ran"), [("a", {"a"}), ("b", {"a", "b"})])
def test_one_load_bearing_task_settles_an_item(prepare: Prepare, first: str, ran: set[str]) -> None:
    tasks = {"a": task("a", "Add tests."), "b": task("b", "Be brief.")}
    parts = [tasks.pop(first), *tasks.values()]
    measurement = prepare(*parts, rules=[TESTS])
    assert {name[0] for name in finish(measurement)} == ran
    assert verdicts(measurement) == {"6 remove-rule": Verdict.LOAD_BEARING}


def test_inert_takes_every_task(prepare: Prepare) -> None:
    # The unchanged setup never passes b, which can therefore show nothing.
    parts = [task("a", "Add tests."), task("b", "x")]
    measurement = prepare(*parts, cap=8, rules=[PUSH])
    finish(measurement)
    (attempt,) = measurement.attempts
    assert [c.verdict for c in attempt.comparisons] == [Verdict.INERT, Verdict.UNDECIDED]
    assert (attempt.verdict, measurement.exit_code) == (Verdict.UNDECIDED, ExitCode.BUDGET)


def test_a_task_after_an_undecided_one_can_still_settle_an_item(prepare: Prepare) -> None:
    parts = [task("a", "x"), task("b", "Add tests.")]
    measurement = prepare(*parts, cap=8, rules=[TESTS])
    finish(measurement)
    assert verdicts(measurement) == {"6 remove-rule": Verdict.LOAD_BEARING}
    assert measurement.exit_code is ExitCode.NOTHING


def test_a_section_that_cannot_be_changed_is_tried_rule_by_rule_at_once(prepare: Prepare) -> None:
    stuck = replace(SECTIONS, apply=lambda _text, _target: None)
    measurement = prepare(task("a", "x"), cap=1, operator=stuck)
    finish(measurement)
    assert [name_of(attempt) for attempt in measurement.attempts] == [
        f"{line} remove-rule" for line in (2, 3, 6, 7)
    ]
    assert measurement.refused == {}


@pytest.mark.parametrize(
    ("needs", "alone"), [("Add tests.", {"CLAUDE.md": 1}), ("Be brief.", {}), ("x", {})]
)
def test_a_rule_that_cannot_be_changed_alone_counts_only_in_a_load_bearing_section(
    prepare: Prepare, monkeypatch: pytest.MonkeyPatch, needs: str, alone: dict[str, int]
) -> None:
    monkeypatch.setattr(_measure, "OPERATORS", {"remove-rule": sparing(PUSH)})
    measurement = prepare(task("a", needs), cap=8)
    finish(measurement)
    assert (measurement.refused, measurement.refused_alone) == ({}, alone)


def test_a_rule_that_can_be_changed_neither_way_was_not_tried(
    prepare: Prepare, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_measure, "OPERATORS", {"remove-rule": sparing(PUSH)})
    stuck = replace(SECTIONS, apply=lambda _text, _target: None)
    measurement = prepare(task("a", "Add tests."), operator=stuck)
    finish(measurement)
    assert (measurement.refused, measurement.refused_alone) == ({"CLAUDE.md": 1}, {})


def test_a_rule_that_cannot_be_changed_is_only_counted(prepare: Prepare) -> None:
    stuck = replace(OPERATORS["remove-rule"], apply=lambda _text, _target: None)
    measurement = prepare(task("a", "x"), operator=stuck)
    assert finish(measurement) == []
    assert (measurement.attempts, measurement.refused) == ((), Counter({"CLAUDE.md": 4}))
    assert measurement.exit_code is ExitCode.NOTHING


@pytest.mark.skipif(sys.platform == "win32", reason="making a link needs a privilege")
def test_a_file_that_no_copy_has_is_only_counted(
    prepare: Prepare, write: Write, root: Path
) -> None:
    write({"shared.md": "- One.\n- Two.\n", "sub/a.txt": ""})
    (root / "sub" / "CLAUDE.md").symlink_to(root / "shared.md")  # absolute, so never copied
    measurement = prepare(task("a", "x", rules=["sub/"]), rules=["sub/"])
    assert len(measurement.plan.items) == 1
    assert finish(measurement) == []
    assert measurement.refused == {"sub/CLAUDE.md": 2}


# The trials of earlier runs


def test_a_finished_measurement_counts_again_without_a_trial(prepare: Prepare) -> None:
    part = task("a", "Add tests.")
    first = prepare(part)
    ran = finish(first)
    again = prepare(part)
    assert (finish(again), again.replayed) == ([], len(ran))
    assert (verdicts(again), again.exit_code) == (verdicts(first), first.exit_code)
    fresh = prepare(part)
    assert (finish(fresh, fresh=True), fresh.replayed) == (ran, 0)


def test_the_next_run_goes_on_where_the_budget_ended_the_first(prepare: Prepare) -> None:
    part = task("a", "Add tests.")
    first = prepare(part, budget=3, rules=[TESTS, PUSH])
    assert len(finish(first)) == 3
    assert first.exit_code is ExitCode.BUDGET
    second = prepare(part, rules=[TESTS, PUSH])
    whole = len(finish(second)) + 3
    assert second.replayed == 3
    assert whole == len(finish(prepare(part, rules=[TESTS, PUSH]), fresh=True))


def test_outdated_trials_start_everything_again_once(prepare: Prepare) -> None:
    part = task("a", "Add tests.")
    first = prepare(part, rules=["CLAUDE.md"])
    first.runner = Reports(first.runner, always("old"))
    finish(first)
    second = prepare(part)
    second.runner = Reports(second.runner, always("new"))
    records = second.experiment.records
    for record in records.glob("*/a_6-*.json"):
        record.unlink()
    # It goes back to the first item, and no number of a forgotten trial comes twice.
    again = [name.rstrip("0123456789") for name in finish(second)]
    assert again[:3] == ["a 7 remove-rule", "a U", "a 1 remove-section"]
    assert (second.outdated, second.replayed) == (True, 0)
    assert verdicts(second) == verdicts(first)
    for attempt in second.judged():
        (comparison,) = attempt.comparisons
        own = [
            trial
            for trial in second.trials
            if trial.variant and trial.setup_hash == comparison.setup_hash
        ]
        assert len(comparison.changed) == len(own)


# When it ends


def test_a_budget_that_ends_it_leaves_the_rest_undecided(prepare: Prepare) -> None:
    measurement = prepare(task("a", "x"), budget=3)
    assert len(finish(measurement)) == 3
    assert set(verdicts(measurement).values()) == {Verdict.UNDECIDED}
    reached = [measurement.was_reached(attempt) for attempt in measurement.attempts]
    assert (reached, measurement.stopped_by_errors) == ([True, False], False)
    assert measurement.exit_code is ExitCode.BUDGET


def test_a_part_that_was_not_reached_keeps_the_measurement_open(prepare: Prepare) -> None:
    part = task("a", "Add tests.")
    rules = {"rules": [TESTS, PUSH]}
    whole = finish(prepare(part, **rules))
    section = sum("5 remove-section" in name or "U" in name for name in whole)
    measurement = prepare(part, **rules, budget=section)
    finish(measurement, fresh=True)
    assert verdicts(measurement) == {
        WORK: Verdict.LOAD_BEARING,
        "6 remove-rule": Verdict.UNDECIDED,
        "7 remove-rule": Verdict.UNDECIDED,
    }
    assert measurement.exit_code is ExitCode.BUDGET


def test_an_inert_finding_comes_before_the_budget(prepare: Prepare) -> None:
    part = task("a", "Add tests.")
    settled = len(finish(prepare(part, rules=[BRIEF, KIND])))
    # Six comparisons share the error here and three there, so a few trials more are allowed.
    measurement = prepare(part, budget=settled + 4)
    finish(measurement, fresh=True)
    assert verdicts(measurement)[STYLE] is Verdict.INERT
    assert Verdict.UNDECIDED in verdicts(measurement).values()
    assert measurement.exit_code is ExitCode.FINDINGS


def test_the_cap_leaves_a_comparison_undecided(prepare: Prepare) -> None:
    measurement = prepare(task("a", "Add tests."), cap=1, measure="", rules=[PUSH])
    assert finish(measurement) == ["a U1", "a 7 remove-rule1"]
    assert (measurement.stopped, measurement.exit_code) == (None, ExitCode.BUDGET)


def test_a_side_that_cannot_be_judged_is_an_error(prepare: Prepare) -> None:
    broken = session("a", when="# Work\\n- Never push.", keys='error = "It broke."')
    part = task("a", "Be brief.", session("a", when="Add tests."), broken)
    measurement = prepare(part, cap=2, rules=[TESTS])
    finish(measurement)
    assert (measurement.stopped, measurement.stopped_by_errors) == (None, False)
    assert measurement.exit_code is ExitCode.ERROR


def test_errors_that_repeat_stop_it_with_an_error(prepare: Prepare) -> None:
    measurement = prepare(task("a", "x", session("a", keys='error = "It broke."')))
    assert len(finish(measurement)) == 3
    assert measurement.stopped_by_errors
    assert measurement.exit_code is ExitCode.ERROR


@pytest.mark.parametrize("budget", [1, 2])
def test_an_error_before_the_budget_ends_is_no_stop_by_errors(
    prepare: Prepare, budget: int
) -> None:
    measurement = prepare(task("a", "x", session("a", keys='error = "It broke."')), budget=budget)
    finish(measurement)
    assert measurement.stopped
    assert not measurement.stopped_by_errors
    assert measurement.exit_code is ExitCode.BUDGET


def test_an_error_of_unknown_cost_under_a_limit_stops_it_with_an_error(prepare: Prepare) -> None:
    part = task("a", "x", session("a", keys='error = "It broke."'))
    measurement = prepare(part, limit="cost = 5.0\n")
    assert len(finish(measurement)) == 1
    assert measurement.stopped_by_errors
    assert measurement.exit_code is ExitCode.ERROR


def test_a_judged_trial_of_unknown_cost_under_a_limit_is_a_matter_of_the_budget(
    prepare: Prepare,
) -> None:
    measurement = prepare(task("a", "x"), limit="cost = 5.0\n")
    assert len(finish(measurement)) == 1
    assert measurement.stopped_by_unknown_cost
    assert measurement.exit_code is ExitCode.BUDGET


@pytest.mark.parametrize(("good", "code"), [(1, ExitCode.ERROR), (2, ExitCode.BUDGET)])
def test_errors_that_use_up_half_of_the_cap_are_an_error(
    prepare: Prepare, good: int, code: ExitCode
) -> None:
    sessions = [*[session("a")] * good, session("a", keys='error = "It broke."')]
    measurement = prepare(
        task("a", "Be brief.", *sessions), cap=good + 1, measure="", rules=[TESTS]
    )
    assert len(finish(measurement)) == 2 * (good + 1)  # none the less, all trials are run
    assert (measurement.stopped, measurement.exit_code) == (None, code)


@pytest.mark.parametrize(
    ("cap", "reasons", "code"),
    [
        # In the order U C, and U C C U.
        (1, {1: Reason.BUDGET}, ExitCode.BUDGET),
        (1, {2: Reason.BUDGET}, ExitCode.BUDGET),
        (2, {3: Reason.BUDGET}, ExitCode.BUDGET),
        (2, {4: Reason.BUDGET}, ExitCode.BUDGET),
        (1, {2: Reason.TIMEOUT}, ExitCode.ERROR),
        (2, {4: Reason.TIMEOUT}, ExitCode.ERROR),
        (2, {2: Reason.TIMEOUT, 4: Reason.BUDGET}, ExitCode.ERROR),
    ],
)
def test_a_trial_that_the_budget_cut_short_is_a_matter_of_the_budget(
    prepare: Prepare, cap: int, reasons: dict[int, Reason], code: ExitCode
) -> None:
    measurement = prepare(task("a", "Add tests."), cap=cap, measure="", rules=[PUSH])
    measurement.runner = Fails(measurement.runner, reasons)
    assert len(finish(measurement)) == (2 * cap if code is ExitCode.ERROR else max(reasons))
    assert not measurement.stopped_by_errors
    assert measurement.exit_code is code


def test_an_inert_finding_comes_before_a_trial_that_the_budget_cut_short(prepare: Prepare) -> None:
    part = task("a", "Add tests.")
    settled = len(finish(prepare(part, rules=[BRIEF, KIND])))
    measurement = prepare(part)
    measurement.runner = Fails(measurement.runner, {settled + 4: Reason.BUDGET})
    assert len(finish(measurement, fresh=True)) == settled + 4
    assert verdicts(measurement)[STYLE] is Verdict.INERT
    assert measurement.exit_code is ExitCode.FINDINGS
