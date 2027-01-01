"""Connection lost: a connection sensor that is `off` (#98).

Time is frozen; the minute timer is fired by moving the clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.store import DEVICES_KEY

from .helpers import add_device
from .test_connection_offline import LOCK, SENSOR, STATUS, _esphome, _set, _split
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _restart,
    _setup,
    _unmark_sources,
)
from .test_groups import _choose_group
from .test_notify import PHONE, _options, _phone
from .test_own_checks import _call, _checks, _own

NAME = "fault:connectivity"
WEEK = timedelta(days=7)
SERVICE = dr.DeviceEntryType.SERVICE


def _connection(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any] | None:
    return _checks(hass, device).get(NAME)


async def test_which_sensors_have_the_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """One invented sensor per row of the table, and what has none."""
    freezer.move_to(T0)
    esphome, _, _ = _esphome(hass, STATUS, SENSOR)
    smlight = _loaded(
        hass,
        add_device(
            hass,
            "smlight",
            (
                ("binary_sensor", "ethernet", "connectivity"),
                ("binary_sensor", "internet", "connectivity"),
                ("binary_sensor", "vpn", "connectivity"),
                SENSOR,
            ),
        ),
    )
    cloud = ("binary_sensor", "cloud", "connectivity")
    shelly = _loaded(hass, add_device(hass, "shelly", (cloud, SENSOR)))
    aiper = _loaded(hass, add_device(hass, "aiper", (STATUS, SENSOR)))
    phone = add_device(hass, "mobile_app", (STATUS, SENSOR))
    service = add_device(hass, "home_connect", (STATUS,), entry_type=SERVICE)
    # A helper's connection sensor on a device, and one without a device.
    helper = MockConfigEntry(domain="template")
    helper.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    for unique_id, device_id in (("on_device", aiper.id), ("alone", None)):
        entity = ent_reg.async_get_or_create(
            "binary_sensor",
            "template",
            unique_id,
            config_entry=helper,
            device_id=device_id,
            original_device_class="connectivity",
        )
        hass.states.async_set(entity.entity_id, "on")
    await _setup(hass, config_entry)

    await _at(hass, freezer, WEEK)
    assert _connection(hass, esphome)["answer"] == "ok"
    assert set(_checks(hass, smlight)) == {"offline", "fault:ethernet"}
    assert set(_checks(hass, shelly)) == {"offline"}
    assert set(_checks(hass, aiper)) == {"offline"}
    assert _health_id(hass, phone) is None
    assert _health_id(hass, service) is None


async def test_the_check_is_there_after_seven_days_on(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    device, status, _ = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)

    await _at(hass, freezer, WEEK - timedelta(minutes=1))
    assert _connection(hass, device) is None
    await _at(hass, freezer, WEEK)
    assert _connection(hass, device)["answer"] == "ok"

    # Once there it stays; off for its waiting time is `daily`.
    await _set(hass, {status: "off"})
    await _at(hass, freezer, WEEK + timedelta(minutes=14))
    assert _connection(hass, device)["reason"] == "waiting"
    await _at(hass, freezer, WEEK + timedelta(minutes=15))
    assert _connection(hass, device) | {"since": None} == {
        "answer": "problem",
        "level": "daily",
        "reason": "connection_lost",
        "value": None,
        "since": None,
        "entity": status,
    }
    assert _health(hass, device).state == "daily"
    await _at(hass, freezer, WEEK + timedelta(days=3))
    assert _connection(hass, device)["answer"] == "problem"
    await _set(hass, {status: "on"})
    assert _connection(hass, device)["answer"] == "ok"
    registry_id = er.async_get(hass).async_get(status).id
    stored = hass_storage[DEVICES_KEY]["data"]["connected_since"]
    assert datetime.fromisoformat(stored[registry_id]) == T0


async def test_seven_days_over_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    device, status, others = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(days=3))

    def _restarted() -> None:
        # Home Assistant starts again: the sensors come back.
        for entity_id in (status, *others):
            hass.states.async_set(entity_id, STATE_UNAVAILABLE)
            hass.states.async_set(entity_id, "on")

    await _restart(hass, config_entry, freezer, timedelta(days=3, hours=1), _restarted)
    registry_id = er.async_get(hass).async_get(status).id
    stored = hass_storage[DEVICES_KEY]["data"]["connected_since"]
    assert datetime.fromisoformat(stored[registry_id]) == T0
    await _at(hass, freezer, WEEK - timedelta(minutes=1))
    assert _connection(hass, device) is None
    await _at(hass, freezer, WEEK)
    assert _connection(hass, device)["answer"] == "ok"


async def test_a_short_off_does_not_break_the_seven_days(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, _ = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)

    await _at(hass, freezer, timedelta(days=3))
    await _set(hass, {status: "off"})
    await _at(hass, freezer, timedelta(days=3, minutes=14))
    await _set(hass, {status: "on"})
    await _at(hass, freezer, timedelta(days=4))
    await _set(hass, {status: STATE_UNAVAILABLE})
    await _at(hass, freezer, timedelta(days=5))
    await _set(hass, {status: "unknown"})
    await _at(hass, freezer, timedelta(days=6))
    await _set(hass, {status: "on"})
    await _at(hass, freezer, WEEK)
    assert _connection(hass, device)["answer"] == "ok"


async def test_a_long_off_starts_the_seven_days_again(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, _ = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)

    await _at(hass, freezer, timedelta(days=3))
    await _set(hass, {status: "off"})
    await _at(hass, freezer, timedelta(days=3, minutes=15))
    # Still learning: nothing to report.
    assert _connection(hass, device) is None
    assert _health(hass, device).state == "ok"
    await _set(hass, {status: "on"})
    await _at(hass, freezer, WEEK)
    assert _connection(hass, device) is None
    await _at(hass, freezer, timedelta(days=10, minutes=14))
    assert _connection(hass, device) is None
    await _at(hass, freezer, timedelta(days=10, minutes=15))
    assert _connection(hass, device)["answer"] == "ok"


async def test_a_sensor_that_is_never_on_never_reports(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    port = ("binary_sensor", "ethernet", "connectivity")
    device = _loaded(hass, add_device(hass, "smlight", (port, SENSOR)))
    unused, _ = _split(hass, device)
    hass.states.async_set(unused, "off")
    await _setup(hass, config_entry)

    await _at(hass, freezer, timedelta(days=30))
    assert set(_checks(hass, device)) == {"offline"}
    assert _health(hass, device).state == "ok"


async def test_a_level_set_by_hand_starts_the_check_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, _ = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=1))
    assert _connection(hass, device) is None

    await _call(hass, "set_check", check=NAME, entity_id=status, level="critical")
    assert _connection(hass, device)["answer"] == "ok"
    await _set(hass, {status: "off"})
    await _at(hass, freezer, timedelta(minutes=16))
    assert _connection(hass, device)["level"] == "critical"
    # A level for the device does not.
    await _call(hass, "reset_check", check=NAME, entity_id=status)
    await _call(hass, "set_check", check=NAME, device_id=device.id, level="critical")
    assert _connection(hass, device) is None


async def test_a_failed_bridge_is_one_critical_message(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Zigbee2MQTT: the bridge's connection is lost, its devices go away."""
    freezer.move_to(T0)
    calls = _phone(hass)
    source = MockConfigEntry(domain="mqtt")
    source.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    bridge = dev_reg.async_update_device(
        add_device(hass, "mqtt", (STATUS, SENSOR), source=source).id,
        name_by_user="Garden bridge",
    )
    behind = [
        dev_reg.async_update_device(
            add_device(hass, "mqtt", (LOCK,), source=source).id,
            via_device_id=bridge.id,
        )
        for _ in range(10)
    ]
    _loaded(hass, bridge)
    status, others = _split(hass, bridge)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, WEEK)
    assert _connection(hass, bridge)["answer"] == "ok"
    sent = len(calls)

    await _set(hass, {status: "off"} | dict.fromkeys(others, STATE_UNAVAILABLE))
    await _set(
        hass,
        {
            entity_id: STATE_UNAVAILABLE
            for device in behind
            for entity_id in _split_all(hass, device)
        },
    )
    await _at(hass, freezer, WEEK + timedelta(minutes=15))
    # What others hang on is critical; the bridge itself is not offline.
    assert _connection(hass, bridge)["level"] == "critical"
    assert _checks(hass, bridge)["offline"]["answer"] == "ok"
    for device in behind:
        assert _checks(hass, device)["offline"]["cause"] == bridge.id
        assert _health(hass, device).state == "info"

    await _at(hass, freezer, WEEK + timedelta(minutes=15, seconds=31))
    [call] = calls[sent:]
    assert call.data["title"] == "Garden bridge"
    assert call.data["message"] == (
        "Connection lost for 15 minutes. 10 devices are affected."
    )


def _split_all(hass: HomeAssistant, device: dr.DeviceEntry) -> list[str]:
    return [
        e.entity_id
        for e in er.async_entries_for_device(er.async_get(hass), device.id)
        if e.config_entry_id == device.config_entry_id
    ]


async def test_an_offline_device_reports_offline_only(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """ESPHome: the status sensor `off` and everything else `unavailable`."""
    freezer.move_to(T0)
    calls = _phone(hass)
    device, status, others = _esphome(hass, STATUS, LOCK, SENSOR)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, WEEK)
    assert _connection(hass, device)["answer"] == "ok"
    sent = len(calls)

    await _set(hass, {status: "off"} | dict.fromkeys(others, STATE_UNAVAILABLE))
    await _at(hass, freezer, WEEK + timedelta(minutes=5))
    unknown = {"answer": "unknown", "reason": "offline"}
    assert {k: _connection(hass, device)[k] for k in unknown} == unknown
    await _at(hass, freezer, WEEK + timedelta(minutes=16))
    checks = _checks(hass, device)
    assert checks["offline"]["level"] == "critical"
    assert {k: checks[NAME][k] for k in unknown} == unknown
    await _at(hass, freezer, WEEK + timedelta(minutes=17))
    [call] = calls[sent:]
    assert call.data["message"].startswith("Offline for")

    await _set(hass, {status: "on"})
    assert _connection(hass, device)["answer"] == "ok"


async def test_an_own_check_on_the_sensor_goes_first(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, _ = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)
    await _at(hass, freezer, WEEK)
    assert _connection(hass, device)["answer"] == "ok"

    key = await _own(
        hass,
        name="Status lost",
        entity_id=status,
        condition="off",
        level="daily",
        after=5,
    )
    await _set(hass, {status: "off"})
    await _at(hass, freezer, WEEK + timedelta(minutes=20))
    checks = _checks(hass, device)
    assert NAME not in checks
    assert checks[key]["answer"] == "problem"
    assert [n for n, c in checks.items() if c["answer"] == "problem"] == [key]

    await _call(hass, "remove_own_check", check=key)
    assert _connection(hass, device)["answer"] == "problem"
    assert _connection(hass, device)["reason"] == "connection_lost"


async def _offline_off_for_device(hass: HomeAssistant, device: dr.DeviceEntry) -> None:
    await _call(hass, "set_check", check="offline", device_id=device.id, level="off")


async def _offline_off_for_group(hass: HomeAssistant, device: dr.DeviceEntry) -> None:
    await _choose_group(hass, "wifi", "off")


async def _offline_off_for_all(hass: HomeAssistant, device: dr.DeviceEntry) -> None:
    await _call(hass, "set_check", check="offline", level="off")


async def _offline_off_by_default(hass: HomeAssistant, device: dr.DeviceEntry) -> None:
    """Often off has no `offline` without a setting."""


@pytest.mark.parametrize(
    ("integration", "switch_off"),
    [
        ("esphome", _offline_off_for_device),
        ("esphome", _offline_off_for_group),
        ("esphome", _offline_off_for_all),
        ("prusalink", _offline_off_by_default),
    ],
)
async def test_an_offline_device_without_offline_stays_quiet(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, integration, switch_off
) -> None:
    """The status sensor `off` and everything else `unavailable` while
    `offline` is off: no lost connection either (#132)."""
    freezer.move_to(T0)
    calls = _phone(hass)
    device = _loaded(hass, add_device(hass, integration, (STATUS, SENSOR)))
    status, others = _split(hass, device)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await switch_off(hass, device)
    await _at(hass, freezer, WEEK)
    assert "offline" not in _checks(hass, device)
    assert _connection(hass, device)["answer"] == "ok"
    sent = len(calls)

    await _set(hass, {status: "off"} | dict.fromkeys(others, STATE_UNAVAILABLE))
    unknown = {"answer": "unknown", "reason": "offline"}
    # Past the waiting time and past the next summary.
    for delta in (
        timedelta(minutes=16),
        timedelta(days=1),
        timedelta(days=2, minutes=1),
    ):
        await _at(hass, freezer, WEEK + delta)
        assert {k: _connection(hass, device)[k] for k in unknown} == unknown
        assert _health(hass, device).state not in ("daily", "critical")
    assert calls[sent:] == []


async def test_without_offline_a_lost_connection_alone_is_still_reported(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Only the status sensor `off`, the rest still there (#132)."""
    freezer.move_to(T0)
    device, status, _ = _esphome(hass, STATUS, SENSOR)
    await _setup(hass, config_entry)
    await _offline_off_for_device(hass, device)
    await _at(hass, freezer, WEEK)
    assert "offline" not in _checks(hass, device)

    await _set(hass, {status: "off"})
    await _at(hass, freezer, WEEK + timedelta(minutes=14))
    assert _connection(hass, device)["reason"] == "waiting"
    await _at(hass, freezer, WEEK + timedelta(minutes=15))
    assert _connection(hass, device)["answer"] == "problem"
    assert _connection(hass, device)["reason"] == "connection_lost"
    assert _health(hass, device).state == "daily"
