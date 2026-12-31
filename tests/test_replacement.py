"""Battery change, the rule of ADR-0011 section 1, pure (#93).

Every history is made here with invented values: hourly means from
midnight of day 0, and the rule runs once a day at 08:00 on what has been
recorded until then.
"""

import ast
import random
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from custom_components.dead_parrot import replacement
from custom_components.dead_parrot.replacement import (
    NOTHING,
    SURE,
    UNSURE,
    WAIT,
    decide,
    judge,
    profile,
)

DAY0 = datetime(2026, 1, 1)
RUN_HOUR = 8
H = 24


def _decline(days, start, stop, seed=1):
    """A slow decline, rounded to whole points as sensors report it."""
    rng = random.Random(seed)
    hours = days * H
    return [
        float(round(start + (stop - start) * i / hours + rng.uniform(-0.4, 0.4)))
        for i in range(hours)
    ]


def _run(series, day, firmware=None):
    """The rule at 08:00 of `day`, on the hours recorded until then."""
    hours = series[: day * H + RUN_HOUR]
    end = DAY0 + timedelta(hours=len(hours))
    prof = profile(hours)
    judgement = judge(hours, end, prof)
    return decide(judgement, prof, firmware), judgement


def _runs(series, first_day, firmware=None):
    last = (len(series) - RUN_HOUR) // H
    return {day: _run(series, day, firmware)[0] for day in range(first_day, last + 1)}


def _change(rise_hour, new_level, days_after=4):
    """60 days down from 60 to 20, then a new battery at `rise_hour`."""
    series = _decline(60, 60, 20)
    series += [20.0] * rise_hour
    after = days_after * H - rise_hour
    series += [float(round(new_level - i / 48)) for i in range(after)]
    return series


def test_no_homeassistant_import():
    tree = ast.parse(Path(replacement.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
        else:
            continue
        assert not any(m.split(".")[0] == "homeassistant" for m in mods)


@pytest.mark.parametrize("rise_hour", [0, 3, 7, 9, 14, 20, 23])
def test_20_to_100_waits_then_sure(rise_hour):
    series = _change(rise_hour, 100)
    rise = 60 * H + rise_hour
    sure_runs = []
    for day, outcome in _runs(series, 58).items():
        age = day * H + RUN_HOUR - rise
        if age <= 0:
            assert outcome == NOTHING, day
        elif age < 24:
            assert outcome == WAIT, (day, age)
        elif age < 24 + 2 * H:
            assert outcome in (WAIT, SURE), (day, age, outcome)
            if outcome == SURE:
                sure_runs.append(day)
    assert sure_runs, "sure in one of the two runs after the first day"


def test_20_to_100_moment_and_hints():
    series = _change(14, 100)
    outcome, judgement = _run(series, 62)
    assert outcome == SURE
    assert judgement.start == DAY0 + timedelta(days=60, hours=14)
    assert judgement.before == 20
    assert judgement.level == 100
    assert judgement.days == 60
    assert set(judgement.hints) == {
        "prior",
        "jump",
        "level_before",
        "return",
        "holding",
    }
    assert judgement.hints["prior"] == -2.7
    assert judgement.hints["return"] == 0
    assert judgement.hints["holding"] == 1.5
    assert judgement.probability >= 0.99


@pytest.mark.parametrize("rise_hour", [0, 7, 14, 23])
def test_20_to_85_unsure_never_sure(rise_hour):
    outcomes = _runs(_change(rise_hour, 85), 58)
    assert SURE not in outcomes.values()
    assert UNSURE in outcomes.values()


def test_100_to_100_nothing():
    series = [100.0] * (70 * H)
    assert set(_runs(series, 5).values()) == {NOTHING}


def test_100_to_98_with_one_hour_at_0_nothing():
    series = [100.0] * (60 * H + 5) + [0.0] + [98.0] * (5 * H)
    assert set(_runs(series, 55).values()) == {NOTHING}


@pytest.mark.parametrize("low", [0.0, 45.0])
@pytest.mark.parametrize("dip_hour", [2, 13, 22])
def test_dip_and_back_nothing(low, dip_hour):
    series = _decline(60, 98, 95)
    series += [95.0] * dip_hour + [low] * 5 + [95.0] * (5 * H)
    assert set(_runs(series, 55).values()) == {NOTHING}


def test_cold_spell_nothing():
    series = _decline(40, 98, 95)
    rng = random.Random(3)
    series += [float(round(95 - 20 * i / 6)) for i in range(6)]
    series += [float(round(75 + rng.uniform(-0.4, 0.4))) for _ in range(5 * H)]
    series += [float(round(75 + 20 * i / H)) for i in range(H)]
    series += [95.0] * (5 * H)
    assert set(_runs(series, 35).values()) == {NOTHING}


@pytest.mark.parametrize("rise_hour", [0, 7, 14, 20, 22])
def test_rise_that_falls_back_after_10_hours(rise_hour):
    series = _decline(60, 60, 50)
    series += [50.0] * rise_hour + [100.0] * 10 + [50.0] * (5 * H)
    outcomes = _runs(series, 55)
    assert SURE not in outcomes.values()
    assert UNSURE not in outcomes.values()


def test_short_history_never_sure():
    series = [20.0] * (6 * H) + [100.0] * (4 * H)
    assert _run(series, 8)[1].days == 6
    outcomes = _runs(series, 1)
    assert SURE not in outcomes.values()
    assert UNSURE in outcomes.values()


@pytest.mark.parametrize("hours_off", [-23, 0, 20])
def test_new_firmware_near_the_rise_never_sure(hours_off):
    series = _change(14, 100)
    firmware = DAY0 + timedelta(days=60, hours=14 + hours_off)
    outcomes = _runs(series, 58, firmware)
    assert SURE not in outcomes.values()
    assert UNSURE in outcomes.values()


def test_firmware_long_before_does_not_hold_back():
    series = _change(14, 100)
    firmware = DAY0 + timedelta(days=50)
    assert _run(series, 62, firmware)[0] == SURE


def test_level_below_90_only_holds_back():
    """The 90 % never makes a change: below it, a strong case is unsure."""
    strong = replacement.Judgement(
        start=DAY0,
        before=5.0,
        level=89.0,
        days=60,
        hours_after=48,
        hours_at_level=48,
        hints={"prior": -2.7, "jump": 4.0, "holding": 1.5},
    )
    prof = profile([])
    assert strong.probability >= 0.99
    assert decide(strong, prof) == UNSURE
    assert decide(replace(strong, level=90.0), prof) == SURE


def test_gaps_empty_and_constant_raise_nothing():
    assert _run([], 0)[0] == NOTHING
    assert decide(None, profile([])) == NOTHING
    assert profile([]).top is None
    assert _run([None] * (10 * H), 9)[0] == NOTHING
    assert set(_runs([50.0] * (70 * H), 1).values()) == {NOTHING}

    series = _change(14, 100)
    for index in range(0, len(series), 5):
        series[index] = None
    outcomes = _runs(series, 1)
    assert set(outcomes.values()) <= {NOTHING, WAIT, SURE, UNSURE}
    assert SURE in outcomes.values()


def test_profile_spread_and_step():
    prof = profile(_decline(60, 60, 20))
    assert prof.spread == 1.0
    assert prof.step == 1.0

    coarse = [float(10 * (i % 2)) + 50 for i in range(20 * H)]
    assert profile(coarse).step == 10.0
