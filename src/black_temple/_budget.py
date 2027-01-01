"""The budget: what a run has spent, and whether another trial may start."""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from black_temple._text import count, dollars

if TYPE_CHECKING:
    from collections.abc import Callable

    from black_temple._config import Budget


class Spending:
    """Keeps the account of one run, whose time runs from here on."""

    def __init__(self, budget: Budget, clock: Callable[[], float] = time.monotonic) -> None:
        """Start the clock."""
        self._budget = budget
        self._clock = clock
        self.deadline = clock() + budget.minutes * 60
        """When the time is up, on the same clock."""
        self._trials = 0
        self._cost: float | None = 0.0

    def add(self, cost: float | None) -> None:
        """Count a trial that has ended, with what it cost; None where that is not known."""
        self._trials += 1
        self._cost = None if cost is None or self._cost is None else self._cost + cost

    def over(self) -> str | None:
        """Return why no further trial may start and what to do about it, or None if one may."""
        budget = self._budget
        # First, because more trials or minutes would not help.
        if budget.cost is not None and self._cost is None:
            return (
                f"what a trial cost is not known, so the limit of {dollars(budget.cost)} cannot be "
                "kept. Take cost out of [budget] to run without that limit."
            )
        if self._trials >= budget.trials:
            return f"the budget allows {count(budget.trials, 'trial')}. Raise trials in [budget]."
        if self._clock() >= self.deadline:
            time_up = count(budget.minutes, "minute")
            return f"the budget's time is up, which is {time_up}. Raise minutes in [budget]."
        if budget.cost is None or self._cost is None:
            return None
        # Ten times 0.1 is a little less than 1.0 when it is added up.
        if self._cost >= budget.cost or math.isclose(self._cost, budget.cost):
            spent = f"{dollars(self._cost)} of {dollars(budget.cost)}"
            return f"the budget is spent, {spent}. Raise cost in [budget]."
        return None

    def cost_left(self) -> float | None:
        """Return the US dollars the next trial may spend, None for no limit; ask ``over`` first."""
        limit = self._budget.cost
        return None if limit is None or self._cost is None else limit - self._cost
