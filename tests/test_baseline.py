"""Rules of ADR-0003 against the fixture and edge cases."""

import ast
import json
from pathlib import Path

import pytest

from custom_components.wireless_baseline import baseline
from custom_components.wireless_baseline.baseline import (
    LEARNING,
    NORMAL,
    WEAKER,
    evaluate,
    is_recovered,
)

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "daily_means.json").read_text()
)
DEVICES = FIXTURE["devices"]
DAY_DROP_WIFI = 70  # 2026-12-10
DAY_DROP_BT = 65  # 2026-12-05
LAST_DAY = 89  # 2026-12-29


def _on_day(name, day, problem_start=None):
    series = DEVICES[name]
    return evaluate(series[:day], series[day], series[day], problem_start)


def _names(prefix):
    return [n for n in DEVICES if n.startswith(prefix)]


def test_fixture_dates():
    assert FIXTURE["first_day"] == "2026-10-01"
    assert len(DEVICES["wifi_drop_1"]) == LAST_DAY + 1


def test_no_homeassistant_import():
    tree = ast.parse(Path(baseline.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
        else:
            continue
        assert not any(m.split(".")[0] == "homeassistant" for m in mods)


@pytest.mark.parametrize("name", _names("wifi_drop_"))
def test_wifi_drop_weaker(name):
    assert _on_day(name, DAY_DROP_WIFI).status == WEAKER


@pytest.mark.parametrize("name", _names("bluetooth_drop_"))
def test_bluetooth_drop_weaker(name):
    assert _on_day(name, DAY_DROP_BT).status == WEAKER


@pytest.mark.parametrize("name", _names("wifi_weak_"))
def test_weak_never_weaker(name):
    for day in range(LAST_DAY + 1):
        assert _on_day(name, day).status != WEAKER


def test_new_device_always_learning():
    for day in range(LAST_DAY + 1):
        assert _on_day("wifi_new_1", day).status == LEARNING


def test_frozen_stays_weaker():
    assert _on_day("wifi_drop_2", LAST_DAY, DAY_DROP_WIFI).status == WEAKER


def test_no_data():
    assert evaluate([], -50, -50).status == LEARNING


def test_only_gaps():
    assert evaluate([None] * 30, -50, -50).status == LEARNING


def test_six_and_seven_days():
    assert evaluate([-40.0] * 6, -80, -80).status == LEARNING
    assert evaluate([-40.0] * 7, -80, -80).status == WEAKER


def test_gaps_do_not_count_as_days():
    assert evaluate([-40.0] * 6 + [None] * 10, -80, -80).status == LEARNING


def test_equal_values_zero_spread():
    r = evaluate([-40.0] * 10, -49.0, -49.0)
    assert r.spread == 0
    assert r.limit == 10
    assert r.status == NORMAL
    assert evaluate([-40.0] * 10, -66.0, -66.0).status == WEAKER


def test_recovered_current_but_24h_mean_not():
    days = [-40.0] * 10
    assert evaluate(days, -80, -41).status == NORMAL
    assert evaluate(days, -80, None).status == NORMAL


def test_drop_above_floor_is_not_reported():
    r = evaluate([-30.0] * 10, -60.0, -60.0)
    assert r.distance == 30
    assert r.status == NORMAL


def test_spread_widens_limit():
    days = [-40.0, -50.0] * 5
    r = evaluate(days, -65.0, -65.0)
    assert r.limit == pytest.approx(3 * 1.4826 * 5)
    assert r.distance == 20  # past 10 dB but inside the widened limit
    assert r.status == NORMAL
    assert evaluate(days, -70.0, -70.0).status == WEAKER


def test_missing_24h_mean():
    assert evaluate([-40.0] * 10, None, None).status == NORMAL


def test_is_recovered():
    r = evaluate([-40.0] * 10, -80, -80)
    assert not is_recovered(r, -80)
    assert not is_recovered(r, -46)
    assert is_recovered(r, -45)
    assert not is_recovered(r, None)
    assert not is_recovered(evaluate([], -80, -80), -40)
