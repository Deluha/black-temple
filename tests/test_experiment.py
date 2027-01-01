"""The experiment: whose turn it is, what comparisons share, and when one ends."""

from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from black_temple._attest import MANIFEST
from black_temple._config import load_experiment_file
from black_temple._errors import BlackTempleError
from black_temple._experiment import Comparison, Experiment, Turn, next_turn
from black_temple._judge import Outcome
from black_temple._mutate.contract import Target
from black_temple._mutate.remove import REMOVE_RULE
from black_temple._record import Filed
from black_temple._runner.contract import Failure, Reason, Session
from black_temple._runner.registry import create_runner
from black_temple._setup.discovery import read_text
from black_temple._stats import Decision, Side, Verdict

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from black_temple._runner.contract import Request, Runner

    Prepare = Callable[..., Experiment]

RULES = b"- Be brief.\n- Add ok.txt.\n- Be kind.\n"
OK = '{ write = "ok.txt", text = "ok" }'
SAY = '{ say = "done" }'
# Only without the second rule do the other two stand together.
WITH, WITHOUT = "Add ok.txt.", "Be brief.\\n- Be kind."
USUAL = Decision(effect=0.5, error=0.05, comparisons=1)
NEVER = Decision(effect=0.5, error=1e-12, comparisons=1)  # for what a verdict would cut short


def task(name: str) -> str:
    judges = '[{ kind = "file-exists", path = "ok.txt" }]'
    return f'[[task]]\nname = "{name}"\nprompt = "Go."\njudges = {judges}\n'


def session(name: str, step: str, *, when: str = "", keys: str = "") -> str:
    condition = f'when = {{ path = "CLAUDE.md", text = "{when}" }}\n' if when else ""
    return f'[[runner.session]]\ntask = "{name}"\nsteps = [{step}]\n{condition}{keys}\n'


@pytest.fixture
def prepare(
    root: Path,
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Prepare:
    """Return the experiment of an experiment file beside the setup."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    (root / "CLAUDE.md").write_bytes(RULES)

    def make(*parts: str, cap: int, trials: int = 50) -> Experiment:
        file = tmp_path / "black-temple.toml"
        head = f'version = 1\n[setup]\npath = "root"\n[budget]\ntrials = {trials}\nminutes = 9\n'
        file.write_text(head + '[runner]\nname = "scripted"\n' + "\n".join(parts), encoding="utf-8")
        experiment = load_experiment_file(file)
        return Experiment(experiment, create_runner(experiment), cap)

    return make


def compare(experiment: Experiment, line: int, *, of: int = 0) -> Comparison:
    """Prepare the removal of the rule on a line, on the task with that index."""
    text = read_text(experiment.snapshot.root, "CLAUDE.md")
    targets = REMOVE_RULE.targets("CLAUDE.md", text)
    (target,) = (target for target in targets if target.line == line)
    comparison = experiment.prepare(experiment.experiment.tasks[of], REMOVE_RULE, target)
    assert comparison is not None
    return comparison


def finish(experiment: Experiment, comparison: Comparison, decision: Decision = NEVER) -> list[str]:
    """Run a comparison to its end, and return its trials: U1 for the first unchanged one."""
    ended = [ended.trial for ended in experiment.run(comparison, decision)]
    return [f"{'C' if trial.variant else 'U'}{trial.number}" for trial in ended]


def until_settled(decision: Decision, *, passes: bool, pool: int = 0) -> list[str]:
    """Return the trials that settle a comparison on a task the unchanged setup always passes.

    Args:
        decision: What settles it.
        passes: Whether the changed setup always passes as well, or never.
        pool: How many unchanged trials there are beforehand.
    """
    unchanged, changed = Side(pool, pool), Side(0, 0)
    order = []
    while decision.verdict(unchanged, changed) is Verdict.UNDECIDED:
        if next_turn(unchanged.trials, changed.trials, 99) is Turn.UNCHANGED:
            unchanged += Side(1, 1)
            order.append(f"U{unchanged.trials}")
        else:
            changed += Side(int(passes), 1)
            order.append(f"C{changed.trials}")
    return order


def record_names(experiment: Experiment) -> list[str]:
    """Return the names of the records of a run, which has a manifest if it has any."""
    assert experiment.folder is not None
    names = sorted(path.name for path in experiment.folder.iterdir())
    assert (MANIFEST in names) == (len(names) > 1)
    return [name for name in names if name != MANIFEST]


class TimesOut:
    """Another runner, but out of time where the guidance has a text."""

    name = "times-out"
    calls_model = False
    secrets = ()

    def __init__(self, runner: Runner, text: str) -> None:
        self.settings: dict[str, str] = {}
        self._runner = runner
        self._text = text.replace("\\n", "\n")  # as TOML reads it

    def run(self, request: Request) -> Session:
        if self._text in (request.workspace.read("CLAUDE.md") or ""):
            return Session(failure=Failure(Reason.TIMEOUT, "Too slow."))
        return self._runner.run(request)


class CutShort:
    """Another runner, whose session with this number the budget ends."""

    name = "cut-short"
    calls_model = False
    secrets = ()

    def __init__(self, runner: Runner, number: int) -> None:
        self.settings: dict[str, str] = {}
        self._runner = runner
        self._left = number

    def run(self, request: Request) -> Session:
        self._left -= 1
        if self._left == 0:
            return Session(failure=Failure(Reason.BUDGET, "Too dear."))
        return self._runner.run(request)


class Reports:
    """Another runner that says which model answered; for an error only what it is told to."""

    name = "reports"
    calls_model = False
    secrets = ()

    def __init__(
        self, runner: Runner, model: str, mode: str = "", *, on_error: Session | None = None
    ) -> None:
        self.settings = {"mode": mode}
        self._on_error = on_error or Session()
        self._runner = runner
        self._model = model

    def run(self, request: Request) -> Session:
        session = self._runner.run(request)
        if session.failure:
            known = self._on_error
            return replace(session, model=known.model, version=known.version)
        return replace(session, model=self._model, version="1")


# Whose turn it is


@pytest.mark.parametrize("cap", range(1, 7))
def test_the_setup_with_fewer_trials_is_next_until_both_have_all(cap: int) -> None:
    for unchanged in range(cap + 1):
        for changed in range(cap + 1):
            turn = next_turn(unchanged, changed, cap)
            if unchanged == changed == cap:
                assert turn is None
            elif unchanged == changed:
                assert turn is (Turn.CHANGED if changed in {1, 3, 5} else Turn.UNCHANGED)
            else:
                assert turn is (Turn.UNCHANGED if unchanged < changed else Turn.CHANGED)


@pytest.mark.parametrize(
    ("pool", "order"), [(0, "UCCUUCCU"), (1, "CCUUCCU"), (3, "CCCCU"), (4, "CCCC")]
)
def test_a_pool_is_caught_up_with_before_it_grows(pool: int, order: str) -> None:
    counts = {Turn.UNCHANGED: pool, Turn.CHANGED: 0}
    seen = ""
    while turn := next_turn(counts[Turn.UNCHANGED], counts[Turn.CHANGED], 4):
        counts[turn] += 1
        seen += turn.name[0]
    assert seen == order


# What a comparison does


def test_a_rule_that_matters_shows_in_the_counts_and_the_setup_stays(
    prepare: Prepare, root: Path
) -> None:
    experiment = prepare(
        task("a"), session("a", OK, when=WITH), session("a", SAY, when=WITHOUT), cap=3
    )
    before = (root / "CLAUDE.md").stat().st_mtime_ns
    with experiment.opened():
        comparison = compare(experiment, line=2)
        assert comparison.sides == (Side(0, 0), Side(0, 0))
        assert finish(experiment, comparison) == ["U1", "C1", "C2", "U2", "U3", "C3"]
    assert comparison.sides == (Side(3, 3), Side(0, 3))
    changed = {trial.setup_hash for trial in experiment.trials if trial.variant}
    unchanged = {trial.setup_hash for trial in experiment.trials if not trial.variant}
    assert changed == {comparison.setup_hash}
    assert unchanged.isdisjoint(changed)
    assert (experiment.stopped, len(experiment.trials)) == (None, 6)
    assert [path.name for path in root.iterdir()] == ["CLAUDE.md"]
    assert (root / "CLAUDE.md").read_bytes() == RULES
    assert (root / "CLAUDE.md").stat().st_mtime_ns == before


def test_both_setups_get_the_same_session_for_the_same_number(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), session("a", SAY), cap=3)
    with experiment.opened():
        comparison = compare(experiment, line=2)
        finish(experiment, comparison)
    expected = [Outcome.PASSED, Outcome.FAILED, Outcome.PASSED]
    assert ends(experiment) == [(comparison.verdict, expected, expected)]


def test_comparisons_share_the_unchanged_trials_of_their_task_only(prepare: Prepare) -> None:
    experiment = prepare(task("a"), task("b"), session("a", OK), session("b", OK), cap=2)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        other = compare(experiment, line=2, of=1)
        assert finish(experiment, first) == ["U1", "C1", "C2", "U2"]
        assert finish(experiment, second) == ["C1", "C2"]
        assert finish(experiment, other) == ["U1", "C1", "C2", "U2"]
    assert second.unchanged == first.unchanged
    assert [trial.task.name for trial in experiment.trials] == ["a"] * 6 + ["b"] * 4
    assert [comparison.number for comparison in experiment.comparisons] == [1, 2, 3]


def test_a_comparison_goes_on_from_the_unchanged_trials_that_are_there(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=3)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        trials = experiment.run(first, NEVER)
        assert [bool(next(trials).trial.variant) for _ in range(4)] == [False, True, True, False]
        trials.close()
        assert finish(experiment, second) == ["C1", "C2", "U3", "C3"]
    # What ran after a comparison is no part of it.
    assert (len(first.unchanged), len(second.unchanged)) == (2, 3)


# When it ends


def test_an_error_counts_for_neither_side_but_takes_its_turn(prepare: Prepare) -> None:
    broken = session("a", SAY, when=WITHOUT, keys='error = "It broke."')
    experiment = prepare(
        task("a"),
        session("a", OK, when=WITH),
        broken,
        session("a", OK, when=WITHOUT),
        cap=3,
    )
    with experiment.opened():
        comparison = compare(experiment, line=2)
        assert finish(experiment, comparison) == ["U1", "C1", "C2", "U2", "U3", "C3"]
    assert comparison.sides == (Side(3, 3), Side(1, 1))
    assert (len(comparison.changed), comparison.verdict) == (3, Verdict.UNDECIDED)
    assert experiment.stopped is None


@pytest.mark.parametrize(
    ("broken", "ran", "sides"),
    [
        # In the order U C C U U C C U the changed setup has its four first, the unchanged one last.
        (WITHOUT, ["U1", "C1", "C2", "U2", "U3", "C3", "C4"], (Side(3, 3), Side(0, 0))),
        (WITH, ["U1", "C1", "C2", "U2", "U3", "C3", "C4", "U4"], (Side(0, 0), Side(4, 4))),
        ("Be brief.", ["U1", "C1", "C2", "U2", "U3", "C3", "C4"], (Side(0, 0), Side(0, 0))),
    ],
    ids=["changed", "unchanged", "both"],
)
def test_a_comparison_ends_where_a_setup_cannot_be_judged(
    prepare: Prepare, broken: str, ran: list[str], sides: tuple[Side, Side]
) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=4)
    experiment.runner = TimesOut(experiment.runner, broken)
    with experiment.opened():
        comparison = compare(experiment, line=2)
        assert finish(experiment, comparison, USUAL) == ran
    assert (comparison.sides, comparison.verdict) == (sides, Verdict.UNDECIDED)
    assert experiment.stopped is None


def ended(outcomes: str) -> list[Filed]:
    """Return trials that ended so: P for passed and E for an error."""
    of = {"P": Outcome.PASSED, "E": Outcome.ERROR}
    return [Filed(of[outcome], "r/a-1.json", "") for outcome in outcomes]


@pytest.mark.parametrize(
    ("unchanged", "changed", "expected"),
    [
        ("PPPP", "PPPP", False),
        ("PPPP", "PPPE", False),
        ("PPPE", "PPPE", False),
        ("PPPP", "PPEE", True),
        ("PEPE", "PPPP", True),
        ("PPPP", "PEE", False),  # the next trials may still settle it
        ("EEEE", "PPP", True),
        ("EEE", "EEE", False),
    ],
)
def test_half_of_the_trials_of_a_setup_in_errors_leave_a_comparison_open(
    prepare: Prepare, unchanged: str, changed: str, expected: bool
) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=4)
    with experiment.opened():
        comparison = compare(experiment, line=2)
    comparison.unchanged[:], comparison.changed[:] = ended(unchanged), ended(changed)
    assert comparison.left_open_by_errors(4) is expected
    comparison.verdict = Verdict.INERT
    assert not comparison.left_open_by_errors(4)


@pytest.mark.parametrize(
    ("unchanged", "changed", "cut", "cannot", "left_open"),
    [
        ("P", "E", Turn.CHANGED, False, False),
        ("PE", "PP", Turn.UNCHANGED, False, False),
        ("PPPE", "PPEP", Turn.UNCHANGED, False, False),
        ("PPPP", "PPEE", Turn.CHANGED, False, False),
        # Here errors are to blame whatever the trial that was cut short had come to.
        ("EE", "PP", Turn.UNCHANGED, False, True),
        ("PE", "EP", Turn.UNCHANGED, False, True),
        ("PE", "EE", Turn.UNCHANGED, True, True),
    ],
)
def test_a_trial_that_the_budget_cut_short_is_no_error_of_a_setup(
    prepare: Prepare, unchanged: str, changed: str, cut: Turn, cannot: bool, left_open: bool
) -> None:
    cap = len(unchanged)
    experiment = prepare(task("a"), session("a", OK), cap=cap)
    with experiment.opened():
        comparison = compare(experiment, line=2)
    comparison.unchanged[:], comparison.changed[:] = ended(unchanged), ended(changed)
    comparison.cut = cut
    assert comparison.cannot_be_judged(cap) is cannot
    assert comparison.left_open_by_errors(cap) is left_open


def test_a_shared_trial_that_the_budget_cut_short_stops_the_next_comparison(
    prepare: Prepare,
) -> None:
    experiment = prepare(task("a"), task("b"), session("a", OK), session("b", OK), cap=2)
    experiment.runner = CutShort(experiment.runner, 4)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        other = compare(experiment, line=2, of=1)
        assert finish(experiment, first) == ["U1", "C1", "C2", "U2"]
        assert finish(experiment, second) == []
        assert "budget ended the last trial" in (experiment.stopped or "")
        assert finish(experiment, other) == []
    assert (first.cut, second.cut, other.cut) == (Turn.UNCHANGED, Turn.UNCHANGED, None)
    assert first.sides == (Side(1, 1), Side(2, 2))


def test_a_pool_that_cannot_be_judged_costs_no_further_trial(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=2)
    experiment.runner = TimesOut(experiment.runner, WITH)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        assert finish(experiment, first) == ["U1", "C1", "C2", "U2"]
        assert finish(experiment, second) == []
    assert (len(second.unchanged), second.verdict) == (2, Verdict.UNDECIDED)


@pytest.mark.parametrize(
    ("step", "passes", "verdict"),
    [(SAY, False, Verdict.LOAD_BEARING), (OK, True, Verdict.INERT)],
    ids=["load-bearing", "inert"],
)
def test_a_comparison_ends_with_the_trial_that_settles_it(
    prepare: Prepare, step: str, passes: bool, verdict: Verdict
) -> None:
    order = until_settled(USUAL, passes=passes)
    # The budget allows no trial more, but nobody asks it: the comparison is settled.
    experiment = prepare(
        task("a"),
        session("a", OK, when=WITH),
        session("a", step, when=WITHOUT),
        cap=30,
        trials=len(order),
    )
    with experiment.opened():
        comparison = compare(experiment, line=2)
        assert finish(experiment, comparison, USUAL) == order
    assert (comparison.verdict, experiment.stopped) == (verdict, None)


def test_the_last_trial_under_the_cap_can_settle_a_comparison(prepare: Prepare) -> None:
    # A cap that both setups reach needs an even number of trials; the error rate sets that.
    decisions = (Decision(0.5, error / 100, comparisons=1) for error in range(1, 20))
    decision = next(d for d in decisions if len(until_settled(d, passes=False)) % 2 == 0)
    order = until_settled(decision, passes=False)
    experiment = prepare(
        task("a"),
        session("a", OK, when=WITH),
        session("a", SAY, when=WITHOUT),
        cap=len(order) // 2,
    )
    with experiment.opened():
        comparison = compare(experiment, line=2)
        assert finish(experiment, comparison, decision) == order
    assert len(comparison.unchanged) == len(comparison.changed) == experiment.cap
    assert comparison.verdict is Verdict.LOAD_BEARING


def test_the_shared_trials_settle_a_later_comparison_sooner(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=30)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        alone = finish(experiment, first, USUAL)
        shared = finish(experiment, second, USUAL)
    assert shared == until_settled(USUAL, passes=True, pool=len(first.unchanged))
    assert len(shared) < len(alone)
    assert first.verdict is second.verdict is Verdict.INERT


def test_a_comparison_the_cap_ends_is_undecided(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=2)
    with experiment.opened():
        comparison = compare(experiment, line=2)
        assert finish(experiment, comparison, USUAL) == ["U1", "C1", "C2", "U2"]
    assert (comparison.verdict, experiment.stopped) == (Verdict.UNDECIDED, None)


def test_the_budget_stops_a_comparison_midway(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=3, trials=3)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        assert finish(experiment, first, USUAL) == ["U1", "C1", "C2"]
        assert "3 trials" in (experiment.stopped or "")
        assert finish(experiment, second) == []
    assert (first.sides, first.verdict) == ((Side(1, 1), Side(2, 2)), Verdict.UNDECIDED)
    assert second.sides == (Side(1, 1), Side(0, 0))


def test_a_budget_that_is_just_enough_stops_nothing(prepare: Prepare) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=1, trials=2)
    with experiment.opened():
        assert finish(experiment, compare(experiment, line=2)) == ["U1", "C1"]
    assert experiment.stopped is None


# What is known beforehand


@pytest.mark.parametrize("path", ["CLAUDE.md", "gone.md"])
def test_what_does_not_apply_costs_nothing(prepare: Prepare, path: str) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=1)
    (only,) = experiment.experiment.tasks
    target = Target(path, 1, "", (f"{path}#0000000000",))
    with experiment.opened():
        assert experiment.prepare(only, REMOVE_RULE, target) is None
        assert (experiment.comparisons, experiment.trials) == ([], [])
        assert record_names(experiment) == []
        assert compare(experiment, line=1).number == 1


def test_a_file_that_is_not_utf_8_is_refused_before_any_trial(prepare: Prepare, root: Path) -> None:
    experiment = prepare(task("a"), session("a", OK), cap=1)
    (root / "CLAUDE.md").write_bytes(b"caf\xe9\n")
    (only,) = experiment.experiment.tasks
    target = Target("CLAUDE.md", 1, "", ("CLAUDE.md#0000000000",))
    with experiment.opened(), pytest.raises(BlackTempleError, match="not UTF-8"):
        experiment.prepare(only, REMOVE_RULE, target)
    assert experiment.trials == []


@pytest.mark.parametrize("linked", [False, True])
def test_the_hash_of_a_variant_is_that_of_its_trials(
    prepare: Prepare, root: Path, link: Callable[[str, str], None], linked: bool
) -> None:
    experiment = prepare(
        task("a"), session("a", OK, when=WITH), session("a", SAY, when=WITHOUT), cap=1
    )
    raw = b"\xef\xbb\xbf" + RULES.replace(b"\n", b"\r\n")
    (root / "CLAUDE.md").write_bytes(raw)
    if linked:
        (root / "CLAUDE.md").rename(root / "AGENTS.md")
        link("CLAUDE.md", "AGENTS.md")
    with experiment.opened():
        comparison = compare(experiment, line=2)
        expected = comparison.setup_hash
        finish(experiment, comparison)
        unchanged, changed = experiment.trials
        assert experiment.snapshot.digest == unchanged.setup_hash != expected
    assert changed.setup_hash == expected
    assert comparison.sides == (Side(1, 1), Side(0, 1))
    assert (root / "CLAUDE.md").is_symlink() == linked
    assert (root / "CLAUDE.md").read_bytes() == raw


# Its records


def test_every_trial_has_a_record_of_its_own_whatever_the_tasks_are_called(
    prepare: Prepare,
) -> None:
    names = ("a", "a-1", "a-1-1", "con")
    parts = [part for name in names for part in (task(name), session(name, OK))]
    experiment = prepare(*parts, cap=2)
    with experiment.opened():
        for index in range(len(names)):
            finish(experiment, compare(experiment, line=2, of=index))
    assert len(record_names(experiment)) == len(experiment.trials) == experiment.recorded == 16
    assert {"a-1.json", "a_1-1.json", "a-1-1.json", "a-1_2-1.json"} < set(record_names(experiment))
    assert experiment.folder is not None
    changed = json.loads((experiment.folder / "a_1-2.json").read_text(encoding="utf-8"))
    unchanged = json.loads((experiment.folder / "a-2.json").read_text(encoding="utf-8"))
    rules = list(experiment.comparisons[0].target.rules)
    assert changed["variant"] == {"operator": "remove-rule", "rules": rules}
    assert (changed["trial"], unchanged["trial"]) == (2, 2)
    assert "variant" not in unchanged


# The trials of earlier runs

MATTERS = (task("a"), session("a", OK, when=WITH), session("a", SAY, when=WITHOUT))


def measure(
    experiment: Experiment, *lines: int, decision: Decision = USUAL, fresh: bool = False
) -> list[str]:
    """Run the comparisons of the rules on these lines, and return the trials that were new."""
    with experiment.opened():
        comparisons = [compare(experiment, line) for line in lines]
        if not fresh:
            experiment.use_earlier_trials()
        return [name for each in comparisons for name in finish(experiment, each, decision)]


def results(experiment: Experiment) -> list[tuple[object, ...]]:
    return [(c.verdict, c.unchanged, c.changed) for c in experiment.comparisons]


def ends(experiment: Experiment) -> list[tuple[object, ...]]:
    """Return the results without the records they are from."""
    return [
        (c.verdict, [t.outcome for t in c.unchanged], [t.outcome for t in c.changed])
        for c in experiment.comparisons
    ]


def test_a_finished_run_is_replayed_without_a_trial(prepare: Prepare) -> None:
    # The sessions take turns, so that the order of the trials matters.
    parts = (*MATTERS, session("a", SAY, when=WITH), session("a", OK))
    first = prepare(*parts, cap=9)
    ran = measure(first, 2, 3)
    second = prepare(*parts, cap=9, trials=1)
    assert measure(second, 2, 3) == []
    assert results(second) == results(first)
    assert (second.replayed, second.skipped, second.trials) == (len(ran), 0, [])
    assert (second.stopped, second.outdated, record_names(second)) == (None, False, [])


def test_each_of_two_equal_variants_gets_its_own_trials_back(prepare: Prepare, root: Path) -> None:
    (root / "CLAUDE.md").write_bytes(b"- Be brief.\n- Be brief.\n")
    parts = (task("a"), session("a", OK))
    first = prepare(*parts, cap=3)
    assert measure(first, 1, 2, decision=NEVER)[-3:] == ["C1", "C2", "C3"]
    assert len({comparison.setup_hash for comparison in first.comparisons}) == 1
    second = prepare(*parts, cap=3)
    assert measure(second, 1, 2, decision=NEVER) == []
    assert (ends(second), second.replayed) == (ends(first), 9)


def test_a_run_that_the_budget_ended_is_gone_on_with(prepare: Prepare) -> None:
    whole = prepare(*MATTERS, cap=9)
    order = measure(whole, 2, fresh=True)
    assert whole.folder is not None
    for record in whole.folder.iterdir():
        record.unlink()
    ran = []
    part = whole
    for replayed in range(0, len(order), 3):
        part = prepare(*MATTERS, cap=9, trials=3)
        ran += measure(part, 2)
        assert part.replayed == replayed
    assert ran == order  # the numbers go on as well
    assert ends(part) == ends(whole)
    assert part.stopped is None


def test_without_being_asked_an_experiment_ignores_earlier_trials(prepare: Prepare) -> None:
    ran = measure(prepare(*MATTERS, cap=9), 2)
    again = prepare(*MATTERS, cap=9)
    assert measure(again, 2, fresh=True) == ran
    assert again.replayed == 0


def test_no_more_earlier_trials_count_than_the_cap_allows(prepare: Prepare) -> None:
    measure(prepare(*MATTERS, cap=3), 2, decision=NEVER)
    fewer = prepare(*MATTERS, cap=2)
    assert measure(fewer, 2, decision=NEVER) == []
    assert (len(fewer.comparisons[0].unchanged), fewer.replayed) == (2, 4)


def test_an_error_is_tried_again(prepare: Prepare) -> None:
    broken = session("a", SAY, when=WITHOUT, keys='error = "It broke."')
    measure(prepare(task("a"), session("a", OK, when=WITH), broken, cap=2), 2, decision=NEVER)
    repaired = prepare(*MATTERS, cap=2)
    assert measure(repaired, 2, decision=NEVER) == ["C1", "C2", "U2"]
    assert repaired.replayed == 1


def test_a_trial_that_the_budget_cut_short_is_tried_again(prepare: Prepare) -> None:
    before = prepare(*MATTERS, cap=1)
    before.runner = CutShort(before.runner, 2)
    assert measure(before, 2, decision=NEVER) == ["U1", "C1"]
    assert before.comparisons[0].cut is Turn.CHANGED
    after = prepare(*MATTERS, cap=1)
    after.runner = CutShort(after.runner, 0)
    assert measure(after, 2, decision=NEVER) == ["C1"]
    assert (after.replayed, after.comparisons[0].cut) == (1, None)


def test_a_cut_trial_of_another_model_is_still_the_budget_s(prepare: Prepare) -> None:
    before = reporting(prepare, "old", *MATTERS, cap=1)
    measure(before, 2, decision=NEVER)
    backdate(before)
    experiment = prepare(*MATTERS, cap=2)
    cut = CutShort(experiment.runner, 1)
    experiment.runner = Reports(cut, "new", on_error=Session(model="new"))
    assert measure(experiment, 2, 3, decision=NEVER) == ["C2"]
    first, second = experiment.comparisons
    assert experiment.outdated
    assert (first.cut, second.cut) == (Turn.CHANGED, None)


def test_what_a_trial_depends_on_leaves_its_record_out(prepare: Prepare, root: Path) -> None:
    def new(*, prompt: str = "Go.", mode: str = "") -> tuple[int, int]:
        parts = [part.replace('"Go."', f'"{prompt}"') for part in MATTERS]
        experiment = prepare(*parts, cap=1)
        experiment.runner = Reports(experiment.runner, "m", mode)
        trials = measure(experiment, 2, decision=NEVER)
        return len(trials), experiment.replayed

    assert new() == (2, 0)
    assert new() == (0, 2)
    assert new(prompt="Go!") == (2, 0)
    assert new(mode="other") == (2, 0)
    (root / "CLAUDE.md").write_bytes(RULES.replace(b"kind", b"kinD"))
    assert new() == (2, 0)
    (root / "CLAUDE.md").write_bytes(RULES)
    assert new() == (0, 2)


def reporting(prepare: Prepare, model: str, *parts: str, cap: int, trials: int = 50) -> Experiment:
    experiment = prepare(*parts, cap=cap, trials=trials)
    experiment.runner = Reports(experiment.runner, model)
    return experiment


def backdate(experiment: Experiment) -> None:
    """Let the trials of a run have started long ago, and not within the second of the next run."""
    assert experiment.folder is not None
    for name in record_names(experiment):
        path = experiment.folder / name
        fields = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**fields, "started": "2026-01-01T00:00:00Z"}), encoding="utf-8")


def test_another_model_makes_the_earlier_trials_outdated(prepare: Prepare) -> None:
    before = reporting(prepare, "old", *MATTERS, cap=2)
    measure(before, 2, 3, decision=NEVER)
    backdate(before)
    experiment = reporting(prepare, "new", *MATTERS, cap=3)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        experiment.use_earlier_trials()
        # The earlier ones have two a side, so the third unchanged trial is the first new one.
        assert finish(experiment, first) == ["U3"]
        assert (experiment.outdated, experiment.replayed, experiment.stopped) == (True, 0, None)
        assert ends(experiment) == [(Verdict.UNDECIDED, [Outcome.PASSED], [])] * 2
        # Once more from the first: what this run has tried is not tried again.
        assert finish(experiment, first) == ["C3", "C4", "U4", "U5", "C5"]
        assert finish(experiment, second) == ["C3", "C4", "C5"]
        assert experiment.outdated
    assert first.sides == (Side(3, 3), Side(0, 3))
    assert second.sides == (Side(3, 3), Side(3, 3))
    assert len(record_names(experiment)) == len(experiment.trials) == 9
    # The next run takes those of the new model, and none of the old one.
    after = reporting(prepare, "new", *MATTERS, cap=3)
    assert measure(after, 2, 3, decision=NEVER) == []
    assert results(after) == results(experiment)


def test_a_verdict_from_outdated_trials_does_not_stay(prepare: Prepare) -> None:
    measure(reporting(prepare, "old", *MATTERS, cap=30), 2)
    experiment = reporting(prepare, "new", *MATTERS, cap=30)
    with experiment.opened():
        first, second = compare(experiment, line=2), compare(experiment, line=3)
        experiment.use_earlier_trials()
        assert finish(experiment, first, USUAL) == []
        before = first.verdict
        assert len(finish(experiment, second, USUAL)) == 1  # a trial of its own variant
        assert (before, first.verdict) == (Verdict.LOAD_BEARING, Verdict.UNDECIDED)
        assert (first.sides, second.sides) == (
            (Side(0, 0), Side(0, 0)),
            (Side(0, 0), Side(1, 1)),
        )
        assert len(finish(experiment, first, USUAL)) == len(until_settled(USUAL, passes=False))
    assert first.verdict is Verdict.LOAD_BEARING


def test_forgetting_the_earlier_trials_keeps_a_verdict_that_those_of_this_run_give(
    prepare: Prepare,
) -> None:
    experiment = prepare(*MATTERS, cap=30)
    with experiment.opened():
        settled, other = compare(experiment, line=2), compare(experiment, line=3)
        finish(experiment, settled, USUAL)
        before = results(experiment)[0]
        experiment._forget(USUAL)
    assert results(experiment)[0] == before
    assert settled.verdict is Verdict.LOAD_BEARING
    assert (other.verdict, other.unchanged) == (Verdict.UNDECIDED, settled.unchanged)


@pytest.mark.parametrize(
    ("known", "outdated"),
    [
        pytest.param(Session(), False, id="neither"),
        pytest.param(Session(model="m"), False, id="same model"),
        pytest.param(Session(version="1"), False, id="same version"),
        pytest.param(Session(model="m", version="1"), False, id="same"),
        pytest.param(Session(model="n"), True, id="other model"),
        pytest.param(Session(version="2"), True, id="other version"),
        pytest.param(Session(model="m", version="2"), True, id="same model, other version"),
    ],
)
def test_an_error_makes_the_earlier_trials_outdated_only_by_what_it_reports(
    prepare: Prepare, known: Session, outdated: bool
) -> None:
    measure(reporting(prepare, "m", *MATTERS, cap=1), 2, decision=NEVER)
    broken = session("a", SAY, keys='error = "It broke."')
    experiment = prepare(task("a"), broken, cap=2)
    experiment.runner = Reports(experiment.runner, "m", on_error=known)
    trials = measure(experiment, 2, decision=NEVER)
    assert experiment.outdated is outdated
    if outdated:  # the first new trial ends the comparison, and only its error is left
        assert (trials, experiment.replayed) == (["C2"], 0)
        assert ends(experiment) == [(Verdict.UNDECIDED, [], [Outcome.ERROR])]
    else:
        assert (trials, experiment.replayed) == (["C2", "U2"], 2)


def test_a_model_that_changes_during_a_run_changes_nothing(prepare: Prepare) -> None:
    experiment = reporting(prepare, "old", *MATTERS, cap=2)
    with experiment.opened():
        comparison = compare(experiment, line=2)
        experiment.use_earlier_trials()
        trials = experiment.run(comparison, NEVER)
        next(trials)
        experiment.runner = Reports(experiment.runner, "new")
        assert len(list(trials)) == 3
    assert not experiment.outdated
