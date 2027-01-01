"""The decision of a measurement and the bound of a rehearsal: examples, properties, error rates."""

from __future__ import annotations

import math
from functools import cache

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from black_temple._stats import (
    Decision,
    Side,
    Verdict,
    _at_rates,
    _best_at_drop,
    _evidence_of_drop,
    _evidence_of_no_drop,
    upper_bound,
)

ERROR = 0.05
ONE = Decision(effect=0.5, error=ERROR, comparisons=1)
CAP = 30

SIDES = st.integers(0, 200).flatmap(
    lambda trials: st.builds(Side, st.integers(0, trials), st.just(trials))
)
TRIED = SIDES.filter(lambda side: side.trials > 0)
EFFECTS = st.sampled_from([0.1, 0.3, 0.5, 0.9, 1.0]) | st.floats(0.01, 1.0)
DECISIONS = st.builds(Decision, EFFECTS, st.sampled_from([0.01, 0.05, 0.2]), st.integers(1, 500))


@cache
def decide(passed: int, trials: int, changed_passed: int, changed_trials: int) -> Verdict:
    """Return the verdict of ``ONE``; the exact calculations ask for the same ones many times."""
    return ONE.verdict(Side(passed, trials), Side(changed_passed, changed_trials))


@pytest.mark.parametrize(("comparisons", "inert_at", "load_bearing_at"), [(1, 8, 5), (50, 14, 8)])
def test_the_first_decision_comes_where_the_formula_says(
    comparisons: int, inert_at: int, load_bearing_at: int
) -> None:
    decision = Decision(effect=0.5, error=ERROR, comparisons=comparisons)
    needed = 20 * comparisons
    for n in range(1, 21):
        # For these outcomes the evidence is a ratio of whole numbers, worked out by hand.
        no_drop = math.comb(4 * n, 2 * n) >= needed * 8**n
        drop = math.comb(2 * n, n) ** 2 >= needed * 4**n
        assert (no_drop, drop) == (n >= inert_at, n >= load_bearing_at)
        same = decision.verdict(Side(n, n), Side(n, n))
        assert same is (Verdict.INERT if no_drop else Verdict.UNDECIDED)
        lost = decision.verdict(Side(n, n), Side(0, n))
        assert lost is (Verdict.LOAD_BEARING if drop else Verdict.UNDECIDED)


def test_a_task_the_unchanged_setup_hardly_passes_is_never_inert() -> None:
    assert ONE.verdict(Side(0, 30), Side(0, 30)) is Verdict.UNDECIDED
    assert ONE.verdict(Side(99, 200), Side(200, 200)) is Verdict.UNDECIDED
    assert ONE.verdict(Side(100, 200), Side(200, 200)) is Verdict.INERT


def test_a_side_without_trials_decides_nothing() -> None:
    assert ONE.verdict(Side(200, 200), Side(0, 0)) is Verdict.UNDECIDED
    assert ONE.verdict(Side(0, 0), Side(0, 200)) is Verdict.UNDECIDED


def test_a_real_drop_smaller_than_the_effect_is_load_bearing() -> None:
    unchanged, changed = Side(100, 100), Side(85, 100)
    needed = math.log(1 / ERROR)
    assert _evidence_of_drop(unchanged, changed) >= needed
    assert _evidence_of_no_drop(unchanged, changed, ONE.effect) >= needed
    assert ONE.verdict(unchanged, changed) is Verdict.LOAD_BEARING


@given(DECISIONS, SIDES, SIDES)
def test_a_finding_agrees_with_what_was_seen(
    decision: Decision, unchanged: Side, changed: Side
) -> None:
    verdict = decision.verdict(unchanged, changed)
    if verdict is Verdict.LOAD_BEARING:
        assert changed.rate < unchanged.rate
    if verdict is Verdict.INERT:
        assert unchanged.rate - changed.rate < decision.effect <= unchanged.rate


@given(DECISIONS, st.integers(1, 500), SIDES, SIDES)
def test_more_comparisons_never_settle_earlier(
    decision: Decision, more: int, unchanged: Side, changed: Side
) -> None:
    stricter = Decision(decision.effect, decision.error, decision.comparisons + more)
    if decision.verdict(unchanged, changed) is Verdict.UNDECIDED:
        assert stricter.verdict(unchanged, changed) is Verdict.UNDECIDED


@given(DECISIONS, SIDES, SIDES)
def test_another_failure_never_takes_load_bearing_back(
    decision: Decision, unchanged: Side, changed: Side
) -> None:
    if decision.verdict(unchanged, changed) is Verdict.LOAD_BEARING:
        worse = decision.verdict(unchanged, changed + Side(0, 1))
        assert worse is Verdict.LOAD_BEARING


@given(TRIED, TRIED)
def test_the_evidence_of_a_drop_reads_the_same_from_the_failures(
    unchanged: Side, changed: Side
) -> None:
    # A lower pass rate with the change is a lower failure rate without it.
    failures = [Side(side.trials - side.passed, side.trials) for side in (changed, unchanged)]
    there, back = _evidence_of_drop(unchanged, changed), _evidence_of_drop(*failures)
    assert math.isclose(there, back, abs_tol=1e-9)


@example(Side(30, 30), Side(30, 30), 0.3205132854631714)
@given(TRIED, TRIED, st.floats(0.01, 0.99))
def test_the_best_rates_beat_a_fine_grid(unchanged: Side, changed: Side, effect: float) -> None:
    best = _best_at_drop(unchanged, changed, effect)
    steps = 1000
    grid = max(
        # Rounding can put the last rate just above 1; left out, the grid would miss its own end.
        _at_rates(unchanged, min(effect + drop, 1.0), changed, drop)
        for drop in ((1 - effect) * step / steps for step in range(steps + 1))
    )
    # Too low would overstate the evidence, so only rounding is allowed on that side.
    assert grid - 1e-9 <= best <= grid + 0.05


def chance(finding: Verdict, rates: tuple[float, float], order: str) -> float:
    """Return how likely ``finding`` is at these true rates, asking after every trial.

    It follows every course the trials can take, so it is exact. ``order`` names the setup of each
    trial: ``u`` for the unchanged one, ``c`` for the changed one.
    """
    running = {(0, 0): 1.0}
    found = 0.0
    for done in range(1, len(order) + 1):
        setup = "uc".index(order[done - 1])
        trials = order.count("u", 0, done), order.count("c", 0, done)
        ahead: dict[tuple[int, int], float] = {}
        for passed, weight in running.items():
            better = (passed[0] + 1, passed[1]) if setup == 0 else (passed[0], passed[1] + 1)
            for state, share in ((better, rates[setup]), (passed, 1 - rates[setup])):
                ahead[state] = ahead.get(state, 0.0) + weight * share
        running = {}
        for state, weight in ahead.items():
            verdict = decide(state[0], trials[0], state[1], trials[1])
            if verdict is Verdict.UNDECIDED:
                running[state] = weight
            elif verdict is finding:
                found += weight
    return found


WRONG = [
    *((Verdict.LOAD_BEARING, (rate, rate)) for rate in (0.1, 0.3, 0.5, 0.7, 0.9)),
    *((Verdict.INERT, (rate, rate - ONE.effect)) for rate in (0.5, 0.6, 0.75, 0.9, 1.0)),
]


@pytest.mark.parametrize(
    "order",
    [
        pytest.param("uc" * CAP, id="in turns"),
        pytest.param("uuc" * CAP, id="two unchanged to one"),
        pytest.param("ccu" * CAP, id="two changed to one"),
        pytest.param("u" * CAP + "c" * CAP, id="unchanged first"),
    ],
)
@pytest.mark.parametrize(("finding", "rates"), WRONG)
def test_a_wrong_finding_is_rarer_than_the_error(
    finding: Verdict, rates: tuple[float, float], order: str
) -> None:
    assert chance(finding, rates, order) <= ERROR


@pytest.mark.parametrize(("finding", "rates"), WRONG)
def test_no_choice_of_the_next_trial_makes_a_wrong_finding_likely(
    finding: Verdict, rates: tuple[float, float]
) -> None:
    cap = 12

    @cache
    def worst(passed: int, trials: int, changed_passed: int, changed_trials: int) -> float:
        """Return the chance when an opponent who sees every outcome picks each next setup."""
        verdict = decide(passed, trials, changed_passed, changed_trials)
        if verdict is not Verdict.UNDECIDED:
            return float(verdict is finding)
        choices = [0.0]
        if trials < cap:
            after = [worst(passed + k, trials + 1, changed_passed, changed_trials) for k in (0, 1)]
            choices.append((1 - rates[0]) * after[0] + rates[0] * after[1])
        if changed_trials < cap:
            after = [worst(passed, trials, changed_passed + k, changed_trials + 1) for k in (0, 1)]
            choices.append((1 - rates[1]) * after[0] + rates[1] * after[1])
        return max(choices)

    assert worst(0, 0, 0, 0) <= ERROR


def test_a_plain_difference_is_found() -> None:
    assert chance(Verdict.LOAD_BEARING, (0.95, 0.3), "uc" * CAP) > 0.9
    assert chance(Verdict.INERT, (0.95, 0.95), "uc" * CAP) > 0.9


@pytest.mark.parametrize(
    ("trials", "bound"), [(1, 0.95), (2, 0.7764), (5, 0.4507), (10, 0.2589), (59, 0.0495)]
)
def test_the_bound_after_no_success_is_the_exact_one(trials: int, bound: float) -> None:
    assert math.isclose(upper_bound(trials), bound, abs_tol=5e-5)


@given(st.integers(1, 10_000))
def test_at_the_bound_no_success_has_a_chance_of_one_in_twenty(trials: int) -> None:
    assert math.isclose((1 - upper_bound(trials)) ** trials, 0.05, rel_tol=1e-6)
    assert upper_bound(trials + 1) < upper_bound(trials)
