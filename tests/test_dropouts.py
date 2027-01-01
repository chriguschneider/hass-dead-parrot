"""`dropouts` of network equipment, pure (#46)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.dead_parrot.checks import dropouts
from custom_components.dead_parrot.levels import Answer, CheckResult, Level

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _at(*minutes: float) -> list[datetime]:
    return [T0 + timedelta(minutes=m) for m in minutes]


def _since(moments: list[datetime], now: datetime, since=None):
    return dropouts.problem_since(moments, since, now)


@pytest.mark.parametrize(
    ("last", "new", "expected"),
    [
        ("online", "disconnected", True),
        ("online", "heartbeat_missed", True),
        ("online", "isolated", True),
        ("online", "adoption_failed", True),
        ("disconnected", "heartbeat_missed", False),
        ("disconnected", "online", False),
        ("online", "online", False),
        # `unavailable` and `unknown` are no dropout ...
        ("online", "unavailable", False),
        ("online", "unknown", False),
        # ... and before the first known state there is nothing to drop from.
        (None, "disconnected", False),
    ],
)
def test_is_dropout(last: str | None, new: str, expected: bool) -> None:
    assert dropouts.is_dropout(last, new) is expected


def test_four_within_an_hour_are_no_problem() -> None:
    moments = _at(0, 10, 20, 30)
    assert _since(moments, T0 + timedelta(minutes=30)) is None


def test_five_within_an_hour_are_a_problem() -> None:
    moments = _at(0, 10, 20, 30, 60)
    since = _since(moments, T0 + timedelta(minutes=60))
    assert since == T0
    result = dropouts.check(
        moments=moments, since=since, now=T0 + timedelta(minutes=60), available=True
    )
    # The first one is an hour old: four are left in the last hour.
    assert result == CheckResult(Answer.PROBLEM, Level.CRITICAL, "dropouts", 4, T0)


def test_five_across_the_hour_of_the_clock() -> None:
    # 12:40 to 13:20: a sliding hour, not the hour of the clock.
    moments = _at(40, 50, 60, 70, 80)
    assert _since(moments, T0 + timedelta(minutes=80)) == T0 + timedelta(minutes=40)


def test_five_spread_over_more_than_an_hour_are_no_problem() -> None:
    moments = _at(0, 15, 30, 45, 61)
    assert _since(moments, T0 + timedelta(minutes=61)) is None


def test_a_slow_series_never_reaches_five() -> None:
    # One every 16 minutes for a day: five span 64 minutes.
    moments: list[datetime] = []
    since = None
    for n in range(24 * 60 // 16):
        now = T0 + timedelta(minutes=16 * n)
        moments = [*dropouts.recent(moments, now), now]
        since = _since(moments, now, since)
        assert since is None


def test_ends_after_three_hours_without_a_dropout() -> None:
    moments = _at(0, 5, 10, 15, 20)
    since = _since(moments, T0 + timedelta(minutes=20))
    assert since == T0
    # Fewer than 5 in the hour: still a problem until 3 quiet hours.
    later = T0 + timedelta(hours=3, minutes=19)
    since = _since(moments, later, since)
    assert since == T0
    assert dropouts.check(
        moments=dropouts.recent(moments, later), since=since, now=later, available=True
    ) == CheckResult(Answer.PROBLEM, Level.CRITICAL, "dropouts", 0, T0)
    assert _since(moments, T0 + timedelta(hours=3, minutes=20), since) is None


def test_ok_and_unknown_without_a_problem() -> None:
    assert dropouts.check(moments=[], since=None, now=T0, available=True) == (
        CheckResult(Answer.OK)
    )
    # The controller is missing: nothing can be said.
    assert dropouts.check(moments=[], since=None, now=T0, available=False) == (
        CheckResult(Answer.UNKNOWN)
    )
    # A running problem stays one.
    moments = _at(0, 1, 2, 3, 4)
    assert (
        dropouts.check(moments=moments, since=T0, now=T0, available=False).answer
        is Answer.PROBLEM
    )


def test_unavailable_in_between_does_not_end_a_dropout() -> None:
    """online, disconnected, unavailable, disconnected: one dropout."""
    last = None
    count = 0
    for state in ("online", "disconnected", "unavailable", "disconnected", "online"):
        if dropouts.is_dropout(last, state):
            count += 1
        if state not in ("unavailable", "unknown"):
            last = state
    assert count == 1


def test_replay_of_the_measured_access_point_is_one_problem() -> None:
    """About 7 dropouts of one minute per hour for a day (docs/upstream.md)."""
    offsets = (0, 8, 17, 25, 34, 42, 51)
    moments: list[datetime] = []
    since = None
    problems = set()
    for hour in range(24):
        for minute in range(60):
            now = T0 + timedelta(hours=hour, minutes=minute)
            if minute in offsets:
                moments = [*dropouts.recent(moments, now), now]
            since = _since(moments, now, since)
            if since is not None:
                problems.add(since)
    assert problems == {T0}
    assert since == T0


# --- the last 24 hours on the page (ADR-0014 section 6, #150) -----------------

NOW = T0 + timedelta(hours=24)
START = NOW - timedelta(hours=24)


def _hourly(*states: tuple[float, str]):
    """States at minutes after the start of the 24 hours."""
    return dropouts.hourly([(START + timedelta(minutes=m), s) for m, s in states], NOW)


def test_hourly_several_in_one_hour() -> None:
    start, hours = _hourly(
        (-60, "online"),
        (70, "disconnected"),
        (71, "online"),
        (80, "disconnected"),
        (81, "online"),
        (90, "heartbeat_missed"),
        (91, "online"),
    )
    assert start == START
    assert hours == [0, 3, *[0] * 22]


def test_hourly_one_at_the_edge_of_an_hour() -> None:
    # 60 minutes after the start belongs to the second hour.
    _, hours = _hourly((-5, "online"), (60, "disconnected"), (61, "online"))
    assert hours == [0, 1, *[0] * 22]
    _, hours = _hourly((-5, "online"), (59.99, "disconnected"), (61, "online"))
    assert hours == [1, *[0] * 23]


def test_hourly_unavailable_between_two_states() -> None:
    """online, disconnected, unavailable, disconnected: one dropout; online,
    unavailable, disconnected: one too, as the check counts it."""
    _, hours = _hourly(
        (-5, "online"),
        (10, "disconnected"),
        (11, "unavailable"),
        (12, "disconnected"),
        (13, "online"),
        (70, "unavailable"),
        (71, "disconnected"),
        (72, "online"),
    )
    assert hours == [1, 1, *[0] * 22]


def test_hourly_offline_already_before_the_24_hours() -> None:
    _, hours = _hourly((-300, "disconnected"), (125, "online"), (130, "disconnected"))
    assert hours == [0, 0, 1, *[0] * 21]
    _, hours = _hourly((-300, "disconnected"))
    assert hours == [0] * 24


def test_hourly_nobody_knows_is_none_never_zero() -> None:
    # Before the first state nothing is known; an hour that is unavailable
    # from its start to its end neither; one that is so for 59 minutes is.
    _, hours = _hourly((150, "online"), (181, "unavailable"), (300, "online"))
    assert hours[:3] == [None, None, 0]
    assert hours[3] == 0  # online for its first minute
    assert hours[4] is None  # unavailable from its start to its end
    assert hours[5:] == [0] * 19
    _, hours = _hourly((-60, "unknown"))
    assert hours == [None] * 24


def test_hourly_without_states() -> None:
    start, hours = dropouts.hourly([], NOW)
    assert start == START
    assert hours == [None] * 24


def test_hourly_over_the_change_to_summer_time() -> None:
    """On 29 March 2026 Zurich has a day of 23 hours: still 24 bars of 60
    minutes, the last one the last 60 minutes."""
    zurich = ZoneInfo("Europe/Zurich")
    now = datetime(2026, 3, 29, 12, 0, tzinfo=zurich)
    # 03:30 summer time is 01:30 UTC, 15.5 hours after 10:00 UTC the day before.
    drop = datetime(2026, 3, 29, 3, 30, tzinfo=zurich)
    start, hours = dropouts.hourly(
        [(now - timedelta(days=2), "online"), (drop, "disconnected")], now
    )
    assert now - start == timedelta(hours=24)
    assert len(hours) == 24
    assert hours.index(1) == 15
    assert sum(h or 0 for h in hours) == 1
