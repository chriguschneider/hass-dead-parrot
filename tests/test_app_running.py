"""An app that normally runs has stopped (#99).

Time is frozen; the minute timer is fired by moving the clock.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.notify import CHANNEL_URGENT

from .helpers import add_device, device_entities
from .test_connection_offline import _set
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone
from .test_own_checks import _call, _checks, _own

NAME = "fault:running"
WEEK = timedelta(days=7)
RUNNING = ("binary_sensor", None, "running")
# What else the Supervisor puts on the device of an app.
VERSION = ("sensor", "version")
UPDATE = ("update", None)


def _app(hass: HomeAssistant, **more: Any) -> tuple[dr.DeviceEntry, str]:
    """The service device of an app, with its running sensor enabled."""
    device = _loaded(
        hass,
        add_device(
            hass,
            "hassio",
            (RUNNING, VERSION, UPDATE),
            entry_type=dr.DeviceEntryType.SERVICE,
            **more,
        ),
    )
    ent_reg = er.async_get(hass)
    running = next(
        e
        for e in device_entities(hass, device)
        if ent_reg.async_get(e).original_device_class == "running"
    )
    return device, running


def _running(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any] | None:
    return _checks(hass, device).get(NAME)


async def test_an_app_that_ran_for_seven_days_and_stops(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    calls = _phone(hass)
    device, running = _app(hass)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)

    # The device appears only once the check is there.
    await _at(hass, freezer, WEEK - timedelta(minutes=1))
    assert _health_id(hass, device) is None
    await _at(hass, freezer, WEEK)
    assert set(_checks(hass, device)) == {NAME}
    assert _running(hass, device)["answer"] == "ok"

    await _set(hass, {running: "off"})
    await _at(hass, freezer, WEEK + timedelta(minutes=14))
    assert _running(hass, device)["reason"] == "waiting"
    await _at(hass, freezer, WEEK + timedelta(minutes=15))
    assert _running(hass, device) | {"since": None} == {
        "answer": "problem",
        "level": "daily",
        "reason": "fault",
        "value": None,
        "since": None,
        "entity": running,
    }
    assert _health(hass, device).state == "daily"
    # `daily`: nothing at once.
    await _at(hass, freezer, WEEK + timedelta(minutes=16))
    assert calls == []

    await _set(hass, {running: "on"})
    assert _running(hass, device)["answer"] == "ok"


async def test_a_stop_of_five_minutes_is_quiet(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """An update or a backup stops the app for a moment."""
    freezer.move_to(T0)
    device, running = _app(hass)
    await _setup(hass, config_entry)
    await _at(hass, freezer, WEEK)
    assert _running(hass, device)["answer"] == "ok"

    await _set(hass, {running: "off"})
    await _at(hass, freezer, WEEK + timedelta(minutes=5))
    assert _running(hass, device)["reason"] == "waiting"
    await _set(hass, {running: "on"})
    await _at(hass, freezer, WEEK + timedelta(minutes=30))
    assert _running(hass, device) == {
        "answer": "ok",
        "level": None,
        "reason": None,
        "value": None,
        "since": None,
        "entity": running,
    }
    assert _health(hass, device).state == "ok"


async def test_an_app_that_runs_an_hour_a_day_never_has_a_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, running = _app(hass, state="off")
    await _setup(hass, config_entry)

    for day in range(14):
        start = timedelta(days=day, hours=3)
        await _at(hass, freezer, start)
        await _set(hass, {running: "on"})
        await _at(hass, freezer, start + timedelta(hours=1))
        await _set(hass, {running: "off"})
        await _at(hass, freezer, start + timedelta(hours=2))
        assert _health_id(hass, device) is None


async def test_a_disabled_sensor_has_no_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Home Assistant creates the sensor disabled; Dead Parrot leaves it so."""
    freezer.move_to(T0)
    device, running = _app(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_update_entity(
        running, disabled_by=er.RegistryEntryDisabler.INTEGRATION
    )
    await _setup(hass, config_entry)

    await _at(hass, freezer, WEEK + timedelta(days=1))
    assert _health_id(hass, device) is None
    assert (
        ent_reg.async_get(running).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    )


async def test_supervisor_away_is_unknown_without_a_message(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    calls = _phone(hass)
    device, running = _app(hass)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, WEEK)
    assert _running(hass, device)["answer"] == "ok"

    await _set(hass, {running: STATE_UNAVAILABLE})
    for hours in (1, 12, 36):
        await _at(hass, freezer, WEEK + timedelta(hours=hours))
        assert _running(hass, device)["answer"] == "unknown"
    assert _health(hass, device).state != "daily"
    assert calls == []


async def test_a_critical_level_set_by_the_user(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    calls = _phone(hass)
    device, running = _app(hass)
    dr.async_get(hass).async_update_device(device.id, name_by_user="Garden app")
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=1))
    assert _health_id(hass, device) is None

    # A level for this one sensor starts the check at once.
    await _call(
        hass,
        "set_check",
        check=NAME,
        entity_id=running,
        level="critical",
        urgent=True,
    )
    assert _running(hass, device)["answer"] == "ok"
    await _set(hass, {running: "off"})
    await _at(hass, freezer, timedelta(minutes=16))
    assert _running(hass, device)["level"] == "critical"
    await _at(hass, freezer, timedelta(minutes=17))
    [call] = calls
    assert call.data["title"] == "Garden app"
    assert call.data["message"] == "Not running for 16 minutes."
    assert call.data["data"]["channel"] == CHANNEL_URGENT

    # An app stopped for good is switched off.
    await _call(hass, "set_check", check=NAME, entity_id=running, level="off")
    await _at(hass, freezer, timedelta(minutes=18))
    assert _health_id(hass, device) is None


async def test_an_own_check_on_the_sensor_goes_first(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, running = _app(hass)
    await _setup(hass, config_entry)
    await _at(hass, freezer, WEEK)
    assert _running(hass, device)["answer"] == "ok"

    key = await _own(
        hass,
        name="App stopped",
        entity_id=running,
        condition="off",
        level="daily",
        after=5,
    )
    await _set(hass, {running: "off"})
    await _at(hass, freezer, WEEK + timedelta(minutes=20))
    checks = _checks(hass, device)
    assert NAME not in checks
    assert checks[key]["answer"] == "problem"
