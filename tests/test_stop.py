"""A stop of Home Assistant writes what is pending, without an unload (#63).

The restart helper of the other tests unloads the entry, which saves every
store at once. A real stop does not unload: Home Assistant fires its final
write and each store writes only what it has pending.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.store import (
    DEVICES_KEY,
    MESSAGES_KEY,
    SAVE_DELAY,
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
from .test_notify import PHONE, _options, _phone, _sensor_of, _smoke, _with


@pytest.mark.parametrize("stop", ["final_write", "save_delay"])
async def test_a_stop_without_unload_writes_everything(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    stop: str,
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    lamp = _loaded(hass, add_device(hass, "hue", (("light", None),)))
    sensor = add_signal_sensor(hass, "wifi_garden_1")
    mark_loaded(hass, sensor)
    hass.states.async_set(sensor.entity_id, "-50")
    await _with(hass, config_entry, _options(PHONE))

    # The sensor gone long enough for an incident.
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=6))
    coordinator = config_entry.runtime_data.coordinator
    assert coordinator.incidents.open_problem(sensor.id) is not None

    # Smoke: a critical message, sent after its waiting time.
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(minutes=6, seconds=31))
    assert len(phone) == 1

    # In the same moment: accept, a changed check and a mute.
    signal_device = dr.async_get(hass).async_get(sensor.device_id)
    assert signal_device is not None
    await hass.services.async_call(
        DOMAIN, "accept", {"device_id": signal_device.id}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN,
        "set_check",
        {"check": "offline", "device_id": lamp.id, "level": "critical"},
        blocking=True,
    )
    until = T0 + timedelta(days=2)
    await hass.services.async_call(
        DOMAIN,
        "mute",
        {"device_id": lamp.id, "until": until.isoformat()},
        blocking=True,
    )
    # Last, so that no later save of the devices takes the outage along.
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    if stop == "final_write":
        hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
        await hass.async_block_till_done()
    else:
        await _at(
            hass, freezer, timedelta(minutes=6, seconds=31 + SAVE_DELAY + 1)
        )

    stored = hass_storage[STORAGE_KEY]["data"]
    assert sensor.id in stored["accepted"]
    assert stored["incidents"]["incidents"] == []

    records = hass_storage[DEVICES_KEY]["data"]["devices"]
    assert datetime.fromisoformat(records[lamp.id]["offline_since"]) == T0 + (
        timedelta(minutes=6, seconds=31)
    )

    found = hass_storage[SETTINGS_KEY]["data"]
    assert {
        "check": "offline",
        "scope": "device",
        "id": lamp.id,
        "level": "critical",
    } in found["checks"]
    assert [m["device"] for m in found["mutes"]] == [lamp.id]
    assert datetime.fromisoformat(found["mutes"][0]["until"]) == until

    sent = hass_storage[MESSAGES_KEY]["data"]["sent"]
    assert [p["device"] for problems in sent.values() for p in problems] == [
        smoke.id
    ]
    # Nothing was unloaded on the way.
    assert config_entry.runtime_data.coordinator is coordinator
