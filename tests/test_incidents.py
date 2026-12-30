"""Rules of ADR-0004 against the fixture and edge cases."""

import ast
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from custom_components.wireless_baseline import baseline, incidents
from custom_components.wireless_baseline.incidents import (
    ACCEPTED,
    CLOSED,
    GONE,
    GROWN,
    LEARNING,
    NORMAL,
    OPENED,
    WEAKER,
    Device,
    State,
    accept_device,
    accept_incident,
    from_json,
    to_json,
    update,
)

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "daily_means.json").read_text()
)
FIRST_DAY = datetime(2026, 10, 1, tzinfo=UTC)
T0 = datetime(2026, 12, 1, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


def _wifi(*statuses, prefix="wifi"):
    return {f"{prefix}_{n}": Device("wifi", s) for n, s in enumerate(statuses, 1)}


def _kinds(steps):
    return [s.kind for s in steps]


def test_no_homeassistant_import():
    tree = ast.parse(Path(incidents.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
        else:
            continue
        assert not any(m.split(".")[0] == "homeassistant" for m in mods)


def _replay():
    """Day by day, frozen while a device has a problem (ADR-0003)."""
    state = State()
    steps = []
    devices = FIXTURE["devices"]
    for day in range(len(devices["wifi_drop_1"])):
        now = FIRST_DAY + timedelta(days=day)
        report = {}
        for name, series in devices.items():
            open_in = state.open_problem(name)
            frozen = (
                (open_in.members[name].start - FIRST_DAY).days if open_in else None
            )
            result = baseline.evaluate(series[:day], series[day], series[day], frozen)
            if open_in is not None:
                status = (
                    NORMAL if baseline.is_recovered(result, series[day]) else WEAKER
                )
            else:
                status = result.status
            report[name] = Device(name.split("_")[0], status)
        steps.extend((now, s) for s in update(state, now, report))
    return state, steps


def test_replay_fixture():
    _, steps = _replay()
    shared = {}
    for now, step in steps:
        if step.incident.shared:
            shared.setdefault(step.incident.id, []).append((now, step))
    assert len(shared) == 2
    by_radio = {s[0][1].incident.radio: s for s in shared.values()}
    assert set(by_radio) == {"bluetooth", "wifi"}
    bt_day, bt = by_radio["bluetooth"][0]
    assert bt_day.date().isoformat() == "2026-12-05"
    assert bt.incident.start.date().isoformat() == "2026-12-05"
    assert all(d.startswith("bluetooth_drop_") for d in bt.incident.members)
    wifi_day, wifi = by_radio["wifi"][0]
    assert wifi_day.date().isoformat() == "2026-12-10"
    assert wifi.incident.start.date().isoformat() == "2026-12-10"
    assert all(d.startswith("wifi_drop_") for d in wifi.incident.members)


def test_four_devices_stay_single():
    state = State()
    steps = update(state, T0, _wifi(WEAKER, WEAKER, WEAKER, WEAKER))
    assert _kinds(steps) == [OPENED] * 4
    assert not any(i.shared for i in state.incidents)
    assert len(state.incidents) == 4


def test_five_devices_at_once_open_one():
    state = State()
    steps = update(state, T0, _wifi(*[WEAKER] * 5))
    assert _kinds(steps) == [OPENED]
    assert steps[0].incident.shared
    assert len(steps[0].incident.members) == 5


def _fifth_after(delay):
    state = State()
    four = _wifi(*[WEAKER] * 4)
    update(state, T0, four)
    later = T0 + delay
    report = {**four, "wifi_5": Device("wifi", WEAKER)}
    return state, update(state, later, report)


def test_fifth_device_after_23_hours_merges():
    state, steps = _fifth_after(timedelta(hours=23))
    assert _kinds(steps) == [GROWN]
    assert len(steps[0].merged) == 3
    assert len(state.incidents) == 1
    incident = state.incidents[0]
    assert incident.shared
    assert incident.start == T0  # keeps the earliest start
    assert len(incident.members) == 5


def test_fifth_device_after_25_hours_stays_single():
    state, steps = _fifth_after(timedelta(hours=25))
    assert _kinds(steps) == [OPENED]
    assert not steps[0].incident.shared
    assert len(state.incidents) == 5


def test_two_radios_at_once():
    state = State()
    report = {**_wifi(*[WEAKER] * 5)}
    report.update(
        {f"bt_{n}": Device("bluetooth", WEAKER) for n in range(5)}
    )
    steps = update(state, T0, report)
    assert _kinds(steps) == [OPENED, OPENED]
    assert {s.incident.radio for s in steps} == {"wifi", "bluetooth"}
    assert all(s.incident.shared for s in steps)


def test_three_and_two_radios_do_not_merge():
    state = State()
    report = {**_wifi(*[WEAKER] * 3)}
    report.update({f"bt_{n}": Device("bluetooth", WEAKER) for n in range(2)})
    assert _kinds(update(state, T0, report)) == [OPENED] * 5


def test_follower_joins_and_grown_once_per_hour():
    state = State()
    report = _wifi(*[WEAKER] * 5)
    update(state, T0, report)
    report["wifi_6"] = Device("wifi", WEAKER)
    assert update(state, T0 + 10 * timedelta(minutes=1), report) == []
    report["wifi_7"] = Device("wifi", WEAKER)
    assert update(state, T0 + 30 * timedelta(minutes=1), report) == []
    steps = update(state, T0 + HOUR, report)
    assert _kinds(steps) == [GROWN]
    assert len(steps[0].incident.members) == 7
    assert update(state, T0 + 2 * HOUR, report) == []


def test_follower_after_24_hours_of_last_join_is_single():
    state = State()
    report = _wifi(*[WEAKER] * 5)
    update(state, T0, report)
    report["wifi_6"] = Device("wifi", WEAKER)
    update(state, T0 + 20 * HOUR, report)  # joins, last join moves on
    report["wifi_7"] = Device("wifi", WEAKER)
    steps = update(state, T0 + 43 * HOUR, report)
    assert _kinds(steps) == [GROWN]
    report["wifi_8"] = Device("wifi", WEAKER)
    steps = update(state, T0 + 68 * HOUR, report)
    assert _kinds(steps) == [OPENED]
    assert not steps[0].incident.shared


def test_one_device_recovers_others_stay():
    state = State()
    report = _wifi(*[WEAKER] * 5)
    update(state, T0, report)
    report["wifi_1"] = Device("wifi", NORMAL)
    assert update(state, T0 + HOUR, report) == []
    assert update(state, T0 + 2 * HOUR, report) == []
    incident = state.incidents[0]
    assert incident.members["wifi_1"].end == T0 + 2 * HOUR
    assert incident.end is None
    assert len(incident.open_devices()) == 4


def test_all_recover_closes_with_every_device():
    state = State()
    report = _wifi(*[WEAKER] * 5)
    update(state, T0, report)
    normal = _wifi(*[NORMAL] * 5)
    update(state, T0 + HOUR, normal)
    steps = update(state, T0 + 2 * HOUR, normal)
    assert _kinds(steps) == [CLOSED]
    closed = steps[0].incident
    assert closed.start == T0
    assert closed.end == T0 + 2 * HOUR
    assert len(closed.members) == 5
    assert state.incidents == []


def test_flapping_within_the_hour():
    state = State()
    update(state, T0, _wifi(WEAKER))
    t = T0
    for status in (NORMAL, WEAKER, NORMAL, WEAKER, NORMAL):
        t += 20 * timedelta(minutes=1)
        assert update(state, t, _wifi(status)) == []
    assert len(state.incidents) == 1
    # Normal since the last flap; closes one hour after it.
    assert update(state, t + 59 * timedelta(minutes=1), _wifi(NORMAL)) == []
    assert _kinds(update(state, t + HOUR, _wifi(NORMAL))) == [CLOSED]


def test_weaker_becomes_gone():
    state = State()
    update(state, T0, _wifi(WEAKER))
    assert update(state, T0 + HOUR, _wifi(GONE)) == []
    assert len(state.incidents) == 1
    assert state.incidents[0].members["wifi_1"].kind == GONE


def test_learning_leaves_the_problem_alone():
    state = State()
    update(state, T0, _wifi(WEAKER))
    assert update(state, T0 + 2 * HOUR, _wifi(LEARNING)) == []
    assert state.incidents[0].open_devices() == ["wifi_1"]
    assert update(state, T0 + HOUR, _wifi(LEARNING, LEARNING)) == []


def test_removed_device():
    state = State()
    update(state, T0, _wifi(WEAKER, WEAKER))
    steps = update(state, T0 + HOUR, _wifi(WEAKER))
    assert _kinds(steps) == [CLOSED]
    assert set(steps[0].incident.members) == {"wifi_2"}
    assert [i.open_devices() for i in state.incidents] == [["wifi_1"]]


def test_removed_device_from_shared():
    state = State()
    update(state, T0, _wifi(*[WEAKER] * 5))
    assert update(state, T0 + HOUR, _wifi(*[WEAKER] * 4)) == []
    assert len(state.incidents[0].open_devices()) == 4


def test_accept_incident():
    state = State()
    update(state, T0, _wifi(*[WEAKER] * 5))
    incident_id = state.incidents[0].id
    steps, restart = accept_incident(state, incident_id, T0 + HOUR)
    assert _kinds(steps) == [ACCEPTED]
    assert restart == {f"wifi_{n}": T0 + HOUR for n in range(1, 6)}
    assert state.incidents == []
    assert accept_incident(state, incident_id, T0 + HOUR) == ([], {})


def test_accept_device_in_shared():
    state = State()
    update(state, T0, _wifi(*[WEAKER] * 5))
    steps, restart = accept_device(state, "wifi_3", T0 + HOUR)
    assert steps == []
    assert restart == {"wifi_3": T0 + HOUR}
    assert len(state.incidents[0].open_devices()) == 4


def test_accept_last_device_closes():
    state = State()
    update(state, T0, _wifi(WEAKER))
    steps, restart = accept_device(state, "wifi_1", T0 + HOUR)
    assert _kinds(steps) == [ACCEPTED]
    assert steps[0].incident.end == T0 + HOUR
    assert restart == {"wifi_1": T0 + HOUR}
    assert state.incidents == []
    assert accept_device(state, "wifi_1", T0 + HOUR) == ([], {})


def test_ongoing():
    state = State()
    update(state, T0, _wifi(WEAKER))
    incident = state.incidents[0]
    almost = T0 + timedelta(days=14) - timedelta(seconds=1)
    assert not incident.is_ongoing(almost)
    assert state.warnings(almost) == [incident]
    later = T0 + timedelta(days=14)
    assert update(state, later, _wifi(WEAKER)) == []
    assert incident.is_ongoing(later)
    assert state.warnings(later) == []
    assert state.incidents == [incident]  # still listed


def test_same_input_twice_no_second_step():
    state = State()
    report = _wifi(*[WEAKER] * 5)
    assert update(state, T0, report)
    assert update(state, T0, report) == []
    assert update(state, T0 + 2 * HOUR, report) == []
    normal = _wifi(*[NORMAL] * 5)
    update(state, T0 + 3 * HOUR, normal)
    assert update(state, T0 + 4 * HOUR, normal)
    assert update(state, T0 + 4 * HOUR, normal) == []


def test_json_round_trip():
    state = State()
    report = _wifi(*[WEAKER] * 5)
    update(state, T0, report)
    update(state, T0, _wifi(WEAKER, prefix="other"))
    report["wifi_6"] = Device("wifi", GONE)
    report["wifi_1"] = Device("wifi", NORMAL)
    update(state, T0 + 10 * timedelta(minutes=1), report)
    data = json.loads(json.dumps(to_json(state)))
    assert data["version"] == 1
    restored = from_json(data)
    assert restored == state
    assert to_json(restored) == data
    # Behaves the same after a restart.
    later = T0 + 2 * HOUR
    assert _kinds(update(restored, later, report)) == _kinds(
        update(state, later, report)
    )


def test_from_json_broken(caplog):
    good = to_json(State())
    broken = [
        "nonsense",
        [],
        {},
        {**good, "version": 99},
        {**good, "incidents": [{"id": "1"}]},
        {**good, "incidents": [{"id": "1", "radio": "wifi", "start": 5}]},
        {
            **good,
            "incidents": [
                {
                    "id": "1",
                    "radio": "wifi",
                    "start": "not a time",
                    "shared": False,
                    "last_joined": None,
                    "last_grown": None,
                    "grown_pending": False,
                    "members": {},
                }
            ],
        },
    ]
    for data in broken:
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert from_json(data) == State()
        assert caplog.records
    assert from_json(None) == State()
