"""After an unload nothing runs, after a removal nothing is left (#63)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

from homeassistant.components.recorder.statistics import async_list_statistic_ids
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import sources
from custom_components.dead_parrot.const import (
    CONF_SUMMARY_TIME,
    DOMAIN,
    SIGNAL_HEALTH,
    SIGNAL_STEP,
)
from custom_components.dead_parrot.store import (
    BATTERIES_KEY,
    DEVICES_KEY,
    MESSAGES_KEY,
    SETTINGS_KEY,
    STORAGE_KEY,
)

from .helpers import add_device, add_signal_sensor, mark_loaded
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _loaded,
    _set_all,
    _unmark_sources,
)
from .test_notify import (
    MAIL,
    PHONE,
    _failing_mail,
    _options,
    _phone,
    _sensor_of,
    _smoke,
    _with,
)

KEYS = (STORAGE_KEY, DEVICES_KEY, SETTINGS_KEY, BATTERIES_KEY, MESSAGES_KEY)


async def test_after_an_unload_nothing_writes_calls_or_sends(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    mail = _failing_mail(hass, HomeAssistantError("mail server down"))
    smoke = _smoke(hass)
    lamp = _loaded(hass, add_device(hass, "hue", (("light", None),)))
    dr.async_get(hass).async_update_device(lamp.id, sw_version="1.0")
    sensor = add_signal_sensor(hass, "wifi_garden_1")
    mark_loaded(hass, sensor)
    hass.states.async_set(sensor.entity_id, "-50")
    summary = (T0 + timedelta(hours=1)).time().isoformat()
    options = _options(PHONE, MAIL, **{CONF_SUMMARY_TIME: summary})
    await _with(hass, config_entry, options)
    coordinator = config_entry.runtime_data.coordinator
    # A message is sent; to the mail it is still to be tried again.
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    assert (len(phone), len(mail)) == (1, 1)

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    for key in KEYS:
        hass_storage.pop(key, None)
    update = coordinator._async_update_data = AsyncMock(return_value={})
    battery_run = coordinator.battery_changes.async_run = AsyncMock()
    signals: list[str] = []
    for signal in (SIGNAL_STEP, SIGNAL_HEALTH):
        async_dispatcher_connect(
            hass, signal, callback(lambda *_, s=signal: signals.append(s))
        )

    # State changes of every kind of device, and a new firmware version ...
    hass.states.async_set(_sensor_of(hass, smoke), "off")
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    dr.async_get(hass).async_update_device(lamp.id, sw_version="2.0")
    # ... an integration that is loaded again ...
    mark_loaded(hass, sensor, ConfigEntryState.NOT_LOADED)
    mark_loaded(hass, sensor)
    # ... and every timer: the minute, the check, the summary, the next day.
    for minutes in (1, 2, 6, 11, 31, 61, 120, 24 * 60 + 1):
        await _at(hass, freezer, timedelta(minutes=minutes, seconds=1))
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()

    assert [key for key in KEYS if key in hass_storage] == []
    # Neither "OK again", nor the summary, nor another try.
    assert (len(phone), len(mail)) == (1, 1)
    update.assert_not_awaited()
    battery_run.assert_not_awaited()
    assert lamp.id not in coordinator.devices.batteries.firmware
    assert signals == []


async def test_removing_the_integration_leaves_nothing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    _phone(hass)
    smoke = _smoke(hass)
    # MAIL does not exist: a repair issue.
    await _with(hass, config_entry, _options(PHONE, MAIL))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    await hass.services.async_call(
        DOMAIN,
        "mute",
        {"device_id": smoke.id, "until": (T0 + timedelta(days=1)).isoformat()},
        blocking=True,
    )
    # A measured Bluetooth hour, as the coordinator writes it.
    sources.async_add_hourly_mean(
        hass, sources.measured_statistic_id("0123abcd"), T0 - timedelta(hours=1), [-60]
    )
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert [key for key in KEYS if key in hass_storage] == list(KEYS)
    assert _issues(hass)
    assert await _measured(hass)

    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    assert [key for key in KEYS if key in hass_storage] == []
    assert _issues(hass) == []
    assert await _measured(hass) == []


def _issues(hass: HomeAssistant) -> list[str]:
    return [i for d, i in ir.async_get(hass).issues if d == DOMAIN]


async def _measured(hass: HomeAssistant) -> list[str]:
    return [
        m["statistic_id"]
        for m in await async_list_statistic_ids(hass)
        if m["source"] == DOMAIN
    ]
