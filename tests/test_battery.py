"""`battery`, pure (#48)."""

from __future__ import annotations

import pytest

from custom_components.dead_parrot.checks import battery
from custom_components.dead_parrot.levels import Answer, CheckResult, Level


def _check(value=None, *, low=None, last=None, offline=False) -> CheckResult:
    return battery.check(value=value, low=low, last=last, offline=offline)


@pytest.mark.parametrize(
    ("value", "level"),
    [
        (0.0, Level.DAILY),
        (9.9, Level.DAILY),
        (10.0, Level.INFO),
        (29.9, Level.INFO),
        (30.0, None),
        (100.0, None),
    ],
)
def test_every_limit(value: float, level: Level | None) -> None:
    result = _check(value)
    assert result.level is level
    assert result.value == value
    assert result.answer is (Answer.OK if level is None else Answer.PROBLEM)
    assert result.reason == (None if level is None else "low")


@pytest.mark.parametrize(
    ("previous", "value", "level"),
    [
        # Ends 5 points above the limit, not at it.
        (Level.INFO, 30.0, Level.INFO),
        (Level.INFO, 34.9, Level.INFO),
        (Level.INFO, 35.0, None),
        (Level.DAILY, 10.0, Level.DAILY),
        (Level.DAILY, 14.9, Level.DAILY),
        (Level.DAILY, 15.0, Level.INFO),
        # A daily problem that goes up far ends in one step.
        (Level.DAILY, 34.9, Level.INFO),
        (Level.DAILY, 35.0, None),
        # Without a problem the limit itself counts.
        (None, 32.0, None),
        (Level.INFO, 12.0, Level.INFO),
    ],
)
def test_ends_five_points_above_the_limit(
    previous: Level | None, value: float, level: Level | None
) -> None:
    assert battery.level(value, previous) is level


def test_up_and_down_around_the_limit_is_one_problem() -> None:
    last = None
    levels = []
    for value in (31, 29, 31, 30, 32, 29, 34, 36, 33):
        last = _check(float(value), last=last)
        levels.append(last.level)
    assert levels == [None, *[Level.INFO] * 6, None, None]


def test_binary_source() -> None:
    assert _check(low=True) == CheckResult(Answer.PROBLEM, Level.DAILY, "low")
    assert _check(low=False) == CheckResult(Answer.OK)


def test_no_value_is_unknown() -> None:
    assert _check() == CheckResult(Answer.UNKNOWN)
    # Online without a value: unknown, also after a low battery.
    low = _check(5.0)
    assert _check(last=low) == CheckResult(Answer.UNKNOWN)


def test_a_device_that_dies_with_a_low_battery_keeps_it() -> None:
    low = _check(8.0)
    assert _check(last=low, offline=True) == low
    binary = _check(low=True)
    assert _check(last=binary, offline=True) == binary
    # A battery that was fine says nothing about why the device went away.
    assert _check(last=_check(80.0), offline=True) == CheckResult(Answer.UNKNOWN)


@pytest.mark.parametrize(
    ("state", "value"),
    [("42", 42.0), ("7.5", 7.5), ("unavailable", None), ("nan", None), (None, None)],
)
def test_percent(state: str | None, value: float | None) -> None:
    assert battery.percent(state) == value
