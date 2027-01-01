"""The budget: what stops a run, and what the next trial may still spend."""

from __future__ import annotations

import pytest

from black_temple._budget import Spending
from black_temple._config import Budget
from black_temple._text import dollars


class Clock:
    """A clock that stands still until it is moved."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def test_a_run_stops_at_its_trials(clock: Clock) -> None:
    spending = Spending(Budget(trials=2, minutes=1, cost=None), clock)
    assert spending.over() is None
    spending.add(None)
    assert spending.over() is None  # without a limit, a cost that is not known does not matter
    spending.add(5.0)
    assert "2 trials" in (spending.over() or "")


def test_a_run_stops_when_its_time_is_up(clock: Clock) -> None:
    spending = Spending(Budget(trials=9, minutes=0.5, cost=None), clock)
    clock.now += 29.9
    assert spending.over() is None
    clock.now += 0.1
    assert "0.5 minutes" in (spending.over() or "")


def test_the_time_runs_from_the_start(clock: Clock) -> None:
    spending = Spending(Budget(trials=9, minutes=1, cost=None), clock)
    clock.now += 40
    assert (spending.deadline, spending.cost_left()) == (1060, None)


@pytest.mark.parametrize("last", [0.75, 2.0])
def test_a_run_stops_when_its_money_is_spent(clock: Clock, last: float) -> None:
    spending = Spending(Budget(trials=9, minutes=1, cost=1.0), clock)
    assert spending.cost_left() == 1.0
    spending.add(0.25)
    assert spending.over() is None
    assert spending.cost_left() == 0.75
    spending.add(last)
    assert f"${0.25 + last:.2f} of $1.00" in (spending.over() or "")


def test_money_spent_to_the_cent_is_spent(clock: Clock) -> None:
    spending = Spending(Budget(trials=20, minutes=1, cost=1.0), clock)
    for _ in range(9):
        spending.add(0.1)
        assert spending.over() is None
    spending.add(0.1)  # as floats, the ten come to a little less than 1
    assert "$1.00 of $1.00" in (spending.over() or "")


def test_a_cost_that_is_not_known_stops_a_run_with_a_limit(clock: Clock) -> None:
    spending = Spending(Budget(trials=9, minutes=1, cost=1.0), clock)
    spending.add(None)
    spending.add(0.1)  # what comes after does not make the sum known again
    assert "not known" in (spending.over() or "")


def test_a_cost_that_is_not_known_is_told_before_what_more_trials_would_not_help(
    clock: Clock,
) -> None:
    spending = Spending(Budget(trials=1, minutes=1, cost=1.0), clock)
    spending.add(None)
    clock.now += 60
    assert "not known" in (spending.over() or "")


def test_a_limit_below_a_cent_step_is_told_as_it_is(clock: Clock) -> None:
    spending = Spending(Budget(trials=9, minutes=1, cost=0.015), clock)
    spending.add(0.01)
    assert spending.over() is None
    spending.add(0.01)
    assert "$0.02 of $0.015" in (spending.over() or "")


@pytest.mark.parametrize(
    ("amount", "shown"),
    [
        (0, "$0.00"),
        (0.01, "$0.01"),
        (1.5, "$1.50"),
        (1200, "$1200.00"),
        (0.015, "$0.015"),
        (0.125, "$0.125"),
        (0.1 + 0.2, "$0.30"),
        (sum([0.1] * 10), "$1.00"),
        (0.0770056, "$0.0771"),
        (0.12341, "$0.1235"),  # never less than it is
        (0.99999, "$1.00"),
        (0.0042, "$0.0042"),
        (0.0000121, "$0.000013"),
    ],
)
def test_an_amount_is_never_shown_lower_than_it_is(amount: float, shown: str) -> None:
    assert dollars(amount) == shown


@pytest.mark.parametrize("amount", [5e-324, 1e300])
def test_an_absurd_amount_can_be_shown(amount: float) -> None:
    assert float(dollars(amount)[1:]) == pytest.approx(amount)


def test_a_sum_beyond_every_number_can_be_shown() -> None:
    assert dollars(float("inf")) == "$inf"
