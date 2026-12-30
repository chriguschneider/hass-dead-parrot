"""Answers, levels, the state of a device and of the house; the two checks.

Pure Python: no Home Assistant.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.dead_parrot.checks import offline, signal
from custom_components.dead_parrot.levels import (
    Answer,
    CheckResult,
    Level,
    count_unset,
    device_level,
    house_counts,
    house_level,
    worse,
)

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

OK = CheckResult(Answer.OK)
UNKNOWN = CheckResult(Answer.UNKNOWN)
INFO = CheckResult(Answer.PROBLEM, Level.INFO, "weak")
DAILY = CheckResult(Answer.PROBLEM, Level.DAILY, "gone")
CRITICAL = CheckResult(Answer.PROBLEM, Level.CRITICAL, "smoke")


def test_levels_are_ordered() -> None:
    assert Level.INFO < Level.DAILY < Level.CRITICAL
    assert max([Level.DAILY, Level.CRITICAL, Level.INFO]) is Level.CRITICAL
    # Not alphabetical.
    assert Level.CRITICAL > Level.DAILY


@pytest.mark.parametrize(
    ("answer", "level"),
    [(Answer.PROBLEM, None), (Answer.OK, Level.INFO), (Answer.UNKNOWN, Level.DAILY)],
)
def test_level_goes_with_a_problem_only(answer: Answer, level: Level | None) -> None:
    with pytest.raises(ValueError):
        CheckResult(answer, level)


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ([], Answer.UNKNOWN),
        ([UNKNOWN], Answer.UNKNOWN),
        ([UNKNOWN, OK], Answer.OK),
        ([OK, OK], Answer.OK),
        ([OK, INFO], Level.INFO),
        ([UNKNOWN, INFO], Level.INFO),
        ([INFO, DAILY, OK], Level.DAILY),
        ([CRITICAL, INFO, DAILY], Level.CRITICAL),
    ],
)
def test_device_level(results: list[CheckResult], expected: Level | Answer) -> None:
    assert device_level(results) is expected


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ([], Answer.UNKNOWN),
        ([Answer.UNKNOWN], Answer.UNKNOWN),
        ([Answer.UNKNOWN, Answer.OK], Answer.OK),
        ([Answer.OK, Level.INFO, Level.DAILY], Level.DAILY),
        ([Level.CRITICAL, Answer.UNKNOWN], Level.CRITICAL),
    ],
)
def test_house_level(states: list[Level | Answer], expected: Level | Answer) -> None:
    assert house_level(states) is expected


def test_house_counts_each_device_once() -> None:
    states = [Level.DAILY, Level.DAILY, Answer.OK, Answer.UNKNOWN, Level.INFO]
    assert house_counts(states) == {
        "critical": 0,
        "daily": 2,
        "info": 1,
        "ok": 1,
        "unknown": 1,
    }
    assert sum(house_counts(states).values()) == len(states)


def test_worse() -> None:
    assert worse(OK, UNKNOWN) is UNKNOWN
    assert worse(UNKNOWN, INFO) is INFO
    assert worse(DAILY, INFO) is DAILY
    assert worse(INFO, CRITICAL) is CRITICAL
    assert worse(OK, OK) is OK


def _signal(**kwargs) -> CheckResult:
    values = {
        "learning": False,
        "current": -50.0,
        "mean_24h": -50.0,
        "weaker_since": None,
        "shared": False,
    }
    return signal.check(**(values | kwargs))


def test_signal_weaker_is_info() -> None:
    assert _signal(current=-70.0, mean_24h=-70.0, weaker_since=T0) == CheckResult(
        Answer.PROBLEM, Level.INFO, "weaker", -70.0, T0
    )


def test_signal_weaker_in_a_shared_incident_is_daily() -> None:
    result = _signal(current=-70.0, weaker_since=T0, shared=True)
    assert result.level is Level.DAILY
    assert result.reason == "weaker"


def test_signal_weaker_counts_before_weak() -> None:
    result = _signal(current=-85.0, mean_24h=-85.0, weaker_since=T0)
    assert result.reason == "weaker"
    assert result.value == -85.0


def test_signal_open_problem_without_value() -> None:
    # The open problem stays a problem while the sensor has no value.
    result = _signal(current=None, mean_24h=None, weaker_since=T0, learning=True)
    assert result == CheckResult(Answer.PROBLEM, Level.INFO, "weaker", None, T0)


def test_signal_weak_at_the_limit() -> None:
    assert _signal(mean_24h=-75.0) == CheckResult(
        Answer.PROBLEM, Level.INFO, "weak", -75.0
    )
    assert _signal(mean_24h=-82.34).value == -82.3


def test_signal_just_above_the_limit_is_ok() -> None:
    assert _signal(mean_24h=-74.9) == CheckResult(Answer.OK, value=-50.0)


def test_signal_learning_can_be_weak() -> None:
    assert _signal(learning=True, mean_24h=-80.0).reason == "weak"


def test_signal_learning_is_unknown() -> None:
    assert _signal(learning=True).answer is Answer.UNKNOWN


def test_signal_without_value_is_unknown() -> None:
    assert _signal(current=None).answer is Answer.UNKNOWN
    assert _signal(current=None, mean_24h=None).answer is Answer.UNKNOWN
    # Weak needs only the 24 hours.
    assert _signal(current=None, mean_24h=-80.0).reason == "weak"


def test_signal_without_24_hours_is_ok_with_a_value() -> None:
    assert _signal(mean_24h=None).answer is Answer.OK


def test_offline_gone_is_daily_in_a_shared_incident() -> None:
    assert offline.check(
        gone_since=T0, shared=True, available=False, platform="shelly"
    ) == CheckResult(Answer.PROBLEM, Level.DAILY, "gone", None, T0)


def test_offline_single_gone_says_nothing() -> None:
    # The waiting time of `defaults.py` decides alone (#46).
    assert (
        offline.check(gone_since=T0, shared=False, available=False, platform="shelly")
        == UNKNOWN
    )


def test_offline_available_is_ok() -> None:
    assert (
        offline.check(gone_since=None, shared=False, available=True, platform="shelly")
        == OK
    )


def test_offline_unavailable_but_not_yet_gone_is_unknown() -> None:
    assert (
        offline.check(gone_since=None, shared=False, available=False, platform="shelly")
        == UNKNOWN
    )


def test_offline_bthome_is_unknown() -> None:
    assert (
        offline.check(gone_since=None, shared=False, available=True, platform="bthome")
        == UNKNOWN
    )
    # Gone is gone, also for a platform that rarely says so.
    assert (
        offline.check(
            gone_since=T0, shared=True, available=False, platform="bthome"
        ).reason
        == "gone"
    )


UNSET = CheckResult(Answer.UNSET, entity="binary_sensor.garden_sensor_problem")


def test_unset_changes_no_level_and_is_counted() -> None:
    """A fault sensor without a default is open work, nothing else (#48)."""
    with pytest.raises(ValueError):
        CheckResult(Answer.UNSET, Level.INFO)
    assert device_level([UNSET]) is Answer.UNKNOWN
    assert device_level([OK, UNSET]) is Answer.OK
    assert device_level([UNKNOWN, UNSET]) is Answer.UNKNOWN
    assert device_level([INFO, UNSET]) is Level.INFO
    assert worse(OK, UNSET) == OK
    assert count_unset([{"fault:a": UNSET, "fault:b": UNSET}, {"x": OK}, {}]) == 2


def test_the_highest_check_decides() -> None:
    battery = CheckResult(Answer.PROBLEM, Level.INFO, "low", 25.0)
    smoke = CheckResult(Answer.PROBLEM, Level.CRITICAL, "fault")
    assert device_level([DAILY, battery, OK, UNSET]) is Level.DAILY
    assert device_level([battery, smoke, DAILY]) is Level.CRITICAL
