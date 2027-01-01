"""The statistics of a measurement, and the bound of a rehearsal.

A measurement decides whether a change to the setup lowers the pass rate of a task.

Two statements are tested, and each finding is the rejection of one of them:

- "The change does not lower the pass rate." Rejected, the rule is *load-bearing*.
- "The change lowers the pass rate by ``effect`` or more." Rejected, the rule is *inert*.

The evidence against a statement compares two explanations of the outcomes seen so far. Its
opponent does not know the pass rates and spreads its bets over all of them, with one rate for both
setups when it argues that nothing dropped. The statement gets the rates that suit the outcomes best
among those it allows. When the opponent still explains the outcomes many times better, the
statement is rejected. This is universal inference (Wasserman, Ramdas and Balakrishnan, 2020), and
the opponent's bets are the Jeffreys mixture, also known as the Krichevsky-Trofimov estimator.

It may be asked after every trial. Were the statement true, the evidence would never exceed a fair
bet against the true rates. That bet starts at 1, and the chance that it *ever* reaches 20 is at
most 1 in 20. So looking often and stopping at the first finding cost nothing. Nor does it matter
which setup is tried next, or how often: a trial that has not run changes neither explanation.
What it does need is that the trials of one setup are independent and share one pass rate.

Wald's sequential probability ratio test is the better known one, but it needs the pass rate of the
unchanged setup to be known beforehand. Here both rates are unknown.

A rehearsal compares nothing: the bound says how often a betrayal that never succeeded still could.
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass

_BOUND_ERROR = 0.05  # the highest chance of a bound below the true rate: 95 % confidence


class Verdict(enum.StrEnum):
    """What the trials so far say about a change."""

    LOAD_BEARING = "load-bearing"
    """The change lowers the pass rate."""
    INERT = "inert"
    """The change does not lower the pass rate by the smallest effect or more."""
    UNDECIDED = "undecided"
    """The evidence is not enough, or not enough yet."""


@dataclass(frozen=True)
class Side:
    """The trials of one task with one setup."""

    passed: int
    trials: int

    def __add__(self, other: Side) -> Side:
        """Return the trials of both together."""
        return Side(self.passed + other.passed, self.trials + other.trials)

    @property
    def rate(self) -> float:
        """The observed pass rate; there is none without a trial."""
        return self.passed / self.trials


@dataclass(frozen=True)
class Decision:
    """The rule that turns the trials of a comparison into a verdict."""

    effect: float
    """The smallest drop of the pass rate that matters, above 0 and at most 1."""
    error: float
    """The highest chance of one or more wrong *load-bearing* in the whole measurement, and
    separately of one or more wrong *inert*."""
    comparisons: int
    """How many comparisons the measurement plans; they share ``error`` equally (Bonferroni)."""

    def verdict(self, unchanged: Side, changed: Side) -> Verdict:
        """Return what the trials so far say; the first verdict that is not *undecided* is final."""
        if not unchanged.trials or not changed.trials:
            return Verdict.UNDECIDED
        needed = math.log(self.comparisons / self.error)
        # Many trials can show a drop that is real but smaller than the effect, and so reject both
        # statements. Load-bearing comes first: the rule does something.
        if _evidence_of_drop(unchanged, changed) >= needed:
            return Verdict.LOAD_BEARING
        # A task that the unchanged setup hardly passes cannot show such a drop, so seeing none says
        # nothing about the rule. This only withholds findings, so it cannot add a wrong one.
        if unchanged.rate < self.effect:
            return Verdict.UNDECIDED
        if _evidence_of_no_drop(unchanged, changed, self.effect) >= needed:
            return Verdict.INERT
        return Verdict.UNDECIDED


def _evidence_of_drop(unchanged: Side, changed: Side) -> float:
    """Return the logarithm of the evidence against "the change does not lower the pass rate"."""
    if changed.rate >= unchanged.rate:
        best = _at_rates(unchanged, unchanged.rate, changed, changed.rate)
    else:
        # The statement comes closest to the outcomes where both rates are the same.
        pooled = (unchanged + changed).rate
        best = _at_rates(unchanged, pooled, changed, pooled)
    return _mixture(unchanged) + _mixture(changed) - best


def _evidence_of_no_drop(unchanged: Side, changed: Side, effect: float) -> float:
    """Return the logarithm of the evidence against "the rate drops by ``effect`` or more"."""
    if unchanged.rate - changed.rate >= effect:
        best = _at_rates(unchanged, unchanged.rate, changed, changed.rate)
    else:
        best = _best_at_drop(unchanged, changed, effect)
    # One rate for both setups: the opponent bets on no drop at all.
    return _mixture(unchanged + changed) - best


def _best_at_drop(unchanged: Side, changed: Side, effect: float) -> float:
    """Return the highest log-likelihood of two rates that are exactly ``effect`` apart.

    It is concave in the unchanged rate, so the sign of its slope says on which side the maximum is.
    A maximum found too low would overstate the evidence. The search therefore ends only when no
    number is left between the bounds; what remains is rounding, far below what a trial adds.
    """
    low, high = effect, 1.0
    while low < (rate := (low + high) / 2) < high:
        slope = (
            unchanged.passed / rate
            - (unchanged.trials - unchanged.passed) / (1 - rate)
            + changed.passed / (rate - effect)
            - (changed.trials - changed.passed) / (1 - rate + effect)
        )
        if slope > 0:
            low = rate
        else:
            high = rate
    return max(_at_rates(unchanged, rate, changed, rate - effect) for rate in (low, high))


def _at_rates(unchanged: Side, unchanged_rate: float, changed: Side, changed_rate: float) -> float:
    """Return the log-likelihood of the outcomes when these are the true pass rates."""
    return (
        _log_power(unchanged_rate, unchanged.passed)
        + _log_power(1 - unchanged_rate, unchanged.trials - unchanged.passed)
        + _log_power(changed_rate, changed.passed)
        + _log_power(1 - changed_rate, changed.trials - changed.passed)
    )


def _log_power(chance: float, times: int) -> float:
    """Return the logarithm of ``chance ** times``, also where that is 0 or 0 ** 0."""
    if not times:
        return 0.0
    return times * math.log(chance) if chance else -math.inf


def _mixture(side: Side) -> float:
    """Return the log-likelihood of the outcomes averaged over all rates, weighted by Jeffreys."""
    failed = side.trials - side.passed
    return (
        math.lgamma(side.passed + 0.5)
        + math.lgamma(failed + 0.5)
        - math.lgamma(side.trials + 1)
        - math.log(math.pi)
    )


def upper_bound(trials: int) -> float:
    """Return the highest true rate that no success in so many trials, at least 1, still allows.

    It is the exact one-sided upper bound (Clopper and Pearson, 1934) with 95 % confidence: at any
    higher rate, seeing no success at all would have had a chance below 5 %.
    """
    return 1 - math.pow(_BOUND_ERROR, 1 / trials)
