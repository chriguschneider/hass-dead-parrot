"""No all-clear while nothing got better (#60).

A `not_reported` check over a reload and a restart, a changed setting on a
running problem, and `equal` with a number as text. Time is frozen; the
minute timer is fired by moving the clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.checks import battery, dropouts, value
from custom_components.dead_parrot.levels import Answer, CheckResult, Level

from .helpers import add_device
from .test_battery_fault import BATTERY, _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _restart,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone, _with
from .test_own_checks import LIGHT, SERVICE, TEMPERATURE, _call, _named, _own, _until

DISK = ("sensor", "disk_use_percent")
PERCENT = {"unit_of_measurement": "%"}
DAILY, CRITICAL = Level.DAILY, Level.CRITICAL


def _check(hass: HomeAssistant, device: dr.DeviceEntry, name: str) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"][name]


def _since(hass: HomeAssistant, device: dr.DeviceEntry, name: str) -> datetime:
    return datetime.fromisoformat(_check(hass, device, name)["since"])


def _titles(phone: list) -> list[str]:
    return [call.data["title"] for call in phone]


# --- `not_reported` over a reload and a restart -----------------------------


async def _silent_network(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> tuple[dr.DeviceEntry, list[str], str]:
    devices = [
        _loaded(hass, add_device(hass, "zha", (TEMPERATURE,), state="20"))
        for _ in range(2)
    ]
    sensors = [_ids(hass, device)[0] for device in devices]
    await _with(hass, config_entry, _options(PHONE))
    key = await _own(
        hass,
        name="Zigbee silent",
        entity_id=sensors,
        condition="not_reported",
        value=30,
        level="critical",
    )
    return devices[0], sensors, key


async def test_a_silent_network_stays_a_problem_over_a_reload_and_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    device, sensors, key = await _silent_network(hass, config_entry)
    await _until(hass, freezer, timedelta(minutes=31))
    assert _check(hass, device, key)["level"] == "critical"
    assert len(phone) == 1

    # Saving an option reloads the entry: the silence goes on.
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    await _until(hass, freezer, timedelta(minutes=40))
    assert _check(hass, device, key)["level"] == "critical"
    assert len(phone) == 1

    # A restart: the sensors have no state until their integration writes
    # the restored one, which is no report.
    def meanwhile() -> None:
        for sensor in sensors:
            hass.states.async_remove(sensor)

    await _restart(hass, config_entry, freezer, timedelta(hours=2), meanwhile)
    for sensor in sensors:
        hass.states.async_set(sensor, "20")
    await _until(hass, freezer, timedelta(hours=2, minutes=15))
    assert _check(hass, device, key)["level"] == "critical"
    assert _since(hass, device, key) == T0
    assert len(phone) == 1

    # A real report ends it, with one "OK again".
    hass.states.async_set(sensors[1], "20")
    await _until(hass, freezer, timedelta(hours=2, minutes=17))
    assert _check(hass, device, key)["answer"] == "ok"
    assert len(phone) == 2
    assert phone[1].data["title"].startswith("OK again")
    await _until(hass, freezer, timedelta(hours=2, minutes=20))
    assert len(phone) == 2


async def test_a_reload_without_a_problem_goes_on_counting(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, sensors, key = await _silent_network(hass, config_entry)
    await _until(hass, freezer, timedelta(minutes=10))
    hass.states.async_set(sensors[0], "20")
    await _until(hass, freezer, timedelta(minutes=20))
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    # 30 minutes after the last report, not after the reload.
    await _until(hass, freezer, timedelta(minutes=39))
    assert _check(hass, device, key)["answer"] == "ok"
    await _until(hass, freezer, timedelta(minutes=40))
    assert _check(hass, device, key)["level"] == "critical"
    assert _since(hass, device, key) == T0 + timedelta(minutes=10)


async def test_a_restart_without_a_problem_counts_from_the_start(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    device, sensors, key = await _silent_network(hass, config_entry)
    await _until(hass, freezer, timedelta(minutes=20))
    assert _check(hass, device, key)["answer"] == "ok"
    # Home Assistant switched off for the night: no alarm in the morning.
    await _restart(hass, config_entry, freezer, timedelta(hours=10))
    await _until(hass, freezer, timedelta(hours=10, minutes=29))
    assert _check(hass, device, key)["answer"] == "ok"
    assert phone == []
    await _until(hass, freezer, timedelta(hours=10, minutes=30))
    assert _check(hass, device, key)["level"] == "critical"


# --- A changed setting on a running problem ---------------------------------


async def test_a_changed_setting_keeps_a_running_disk_problem(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    server = _named(
        hass, add_device(hass, "systemmonitor", (DISK,), entry_type=SERVICE), "Server"
    )
    (disk,) = _ids(hass, server)
    hass.states.async_set(disk, "86", PERCENT)
    await _with(hass, config_entry, _options(PHONE))
    await _until(hass, freezer, timedelta(minutes=5))
    assert _check(hass, server, "value:disk")["level"] == "daily"
    # The disk reports a slightly different value now and then.
    freezer.move_to(T0 + timedelta(minutes=8))
    hass.states.async_set(disk, "86.1", PERCENT)
    await _at(hass, freezer, timedelta(minutes=9))

    # daily to critical: the problem goes on, and one critical message.
    await _call(hass, "set_check", check="value:disk", level="critical")
    check = _check(hass, server, "value:disk")
    assert (check["answer"], check["level"]) == ("problem", "critical")
    assert _since(hass, server, "value:disk") == T0
    await _until(hass, freezer, timedelta(minutes=11))
    assert _titles(phone) == ["Server"]

    # Back to the built-in steps: daily again, the same problem.
    await _call(hass, "reset_check", check="value:disk")
    assert _check(hass, server, "value:disk")["level"] == "daily"
    assert _since(hass, server, "value:disk") == T0
    # A new limit the disk is beyond too: still the same problem.
    await _call(
        hass, "set_check", check="value:disk", limits={"daily": 80, "critical": 95}
    )
    assert _check(hass, server, "value:disk")["level"] == "daily"
    assert _since(hass, server, "value:disk") == T0
    await _until(hass, freezer, timedelta(minutes=15))
    assert len(phone) == 1

    # A limit above the value is judged without the hold of the old one.
    await _call(
        hass, "set_check", check="value:disk", limits={"daily": 87, "critical": 95}
    )
    assert _check(hass, server, "value:disk")["answer"] == "ok"
    await _until(hass, freezer, timedelta(minutes=17))
    assert _titles(phone) == ["Server", "OK again: Server"]


async def test_a_changed_setting_keeps_a_running_fault(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    door = _named(
        hass,
        _loaded(hass, add_device(hass, "zwave_js", (("lock", None),), state="locked")),
        "Front door",
    )
    (lock,) = _ids(hass, door)
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(lock, "jammed")
    await _until(hass, freezer, timedelta(minutes=2))
    assert _check(hass, door, "fault:lock")["level"] == "critical"
    assert len(phone) == 1

    # A new waiting time keeps the start; a new level keeps the problem.
    await _call(hass, "set_check", check="fault:lock", after=2)
    assert _check(hass, door, "fault:lock")["level"] == "critical"
    await _call(hass, "set_check", check="fault:lock", level="daily")
    assert _check(hass, door, "fault:lock")["level"] == "daily"
    assert _since(hass, door, "fault:lock") == T0
    await _call(hass, "reset_check", check="fault:lock")
    assert _check(hass, door, "fault:lock")["level"] == "critical"
    await _until(hass, freezer, timedelta(minutes=5))
    assert len(phone) == 1


async def test_a_changed_setting_keeps_a_low_battery(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    remote = add_device(hass, "zha", (BATTERY, LIGHT), state="on")
    sensor = _ids(hass, remote)[0]
    hass.states.async_set(sensor, "25")
    await _setup(hass, config_entry)
    # Above 30 %, but within the 5 points of the limit it went below.
    hass.states.async_set(sensor, "32")
    await hass.async_block_till_done()
    assert _check(hass, remote, "battery")["level"] == "info"

    await _call(hass, "set_check", check="battery", level="critical")
    assert _check(hass, remote, "battery")["level"] == "critical"
    await _call(hass, "reset_check", check="battery")
    assert _check(hass, remote, "battery")["level"] == "info"
    # A new limit is judged afresh: 32 % is above 31.
    await _call(hass, "set_check", check="battery", limits={"daily": 10, "info": 31})
    assert _check(hass, remote, "battery")["answer"] == "ok"


# --- The rules alone -------------------------------------------------------


def _disk(*steps: tuple[float, Level]) -> value.Rule:
    return value.Rule(
        value.ABOVE,
        tuple(value.Step(level, limit, timedelta(minutes=5)) for limit, level in steps),
    )


def test_a_step_keeps_its_start_by_its_value() -> None:
    old = _disk((85, DAILY), (90, CRITICAL))
    later = T0 + timedelta(minutes=10)
    starts = {DAILY: T0}
    # A new level of the step that holds first.
    new = _disk((85, CRITICAL))
    assert value.starts_after_change(old, new, starts, {}, later) == {CRITICAL: T0}
    # A new limit that holds too, and one that does not.
    new = _disk((80, DAILY), (95, CRITICAL))
    fresh = {DAILY: later}
    assert value.starts_after_change(old, new, starts, fresh, later) == starts
    new = _disk((87, DAILY), (95, CRITICAL))
    assert value.starts_after_change(old, new, starts, {}, later) == {}
    # A new limit while only waiting starts that step again at the change.
    soon = T0 + timedelta(minutes=2)
    assert value.starts_after_change(old, _disk((80, DAILY)), starts, fresh, soon) == {
        DAILY: soon
    }
    # A new condition starts every holding step again at the change.
    below = value.Rule(value.BELOW, old.steps)
    assert value.starts_after_change(old, below, starts, fresh, later) == {DAILY: later}
    assert value.starts_after_change(old, below, starts, {}, later) == {}


def test_without_its_hold_86_is_no_problem_above_87() -> None:
    rule = _disk((87, DAILY))
    later = T0 + timedelta(minutes=10)
    result, starts = value.evaluate(
        rule, state="86", changed=T0, now=later, since={DAILY: T0}
    )
    assert result.answer is Answer.PROBLEM
    result, starts = value.evaluate(rule, state="86", changed=T0, now=later, since={})
    assert (result.answer, starts) == (Answer.OK, {})


def test_battery_after_a_change() -> None:
    info = CheckResult(Answer.PROBLEM, Level.INFO, battery.LOW, 32.0)
    default = battery.Rule()
    critical = battery.Rule(((10.0, CRITICAL), (30.0, CRITICAL)), low=CRITICAL)
    # The same limits keep their hold, with the new level.
    assert battery.after_change(info, default, critical) == CheckResult(
        Answer.PROBLEM, CRITICAL, battery.LOW, 32.0
    )
    # A new limit is judged afresh.
    other = battery.Rule(((10.0, DAILY), (31.0, Level.INFO)))
    assert battery.after_change(info, default, other) == CheckResult(
        Answer.OK, value=32.0
    )
    lower = CheckResult(Answer.PROBLEM, Level.INFO, battery.LOW, 29.0)
    assert battery.after_change(lower, default, other) == lower
    # A binary source takes the new level; nothing else changes.
    binary = CheckResult(Answer.PROBLEM, DAILY, battery.LOW)
    assert battery.after_change(binary, default, critical) == CheckResult(
        Answer.PROBLEM, CRITICAL, battery.LOW
    )
    ok = CheckResult(Answer.OK, value=80.0)
    assert battery.after_change(ok, default, critical) == ok
    assert battery.after_change(None, default, critical) is None


def test_dropouts_after_a_new_number() -> None:
    moments = [T0 + timedelta(minutes=m) for m in (0, 5, 10, 15, 20, 25)]
    now = T0 + timedelta(minutes=30)
    assert dropouts.since_after_change(moments, T0, now, 6) == T0
    assert dropouts.since_after_change(moments, T0, now, 7) is None
    assert dropouts.since_after_change(moments, None, now, 2) is None


# --- `equal` with a number as text -----------------------------------------


async def test_equal_takes_a_number_as_text(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    box = _loaded(hass, add_device(hass, "zha", (TEMPERATURE, LIGHT)))
    sensor = _ids(hass, box)[0]
    hass.states.async_set(sensor, "4")
    await _setup(hass, config_entry)
    alone = await _own(
        hass,
        name="Mode five",
        entity_id=sensor,
        condition="equal",
        value="5",
        level="info",
    )
    stepped = await _own(
        hass,
        name="Mode five too",
        entity_id=sensor,
        condition="equal",
        steps=[{"value": "5", "level": "daily"}],
    )
    above = await _own(
        hass,
        name="Above",
        entity_id=sensor,
        condition="above",
        value="4.5",
        level="info",
    )
    hass.states.async_set(sensor, "5")
    await hass.async_block_till_done()
    assert _check(hass, box, alone)["level"] == "info"
    assert _check(hass, box, stepped)["level"] == "daily"
    assert _check(hass, box, above)["level"] == "info"
