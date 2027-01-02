"""Diagnostics are downloadable and leak no secret or location."""

from __future__ import annotations

import json

from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import CONF_API_KEY, CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES

from .helpers import BLUETOOTH, FakeBluetooth, add_signal_sensor, bluetooth_address
from .test_devices import _setup, _unmark_sources  # noqa: F401
from .test_rollout import _device

SECRET = "s3cr3t-api-key"


async def test_diagnostics_redact_secrets_and_location(
    hass: HomeAssistant,
    hass_client,
    config_entry: MockConfigEntry,
) -> None:
    hass.config_entries.async_update_entry(
        config_entry,
        data={
            **config_entry.data,
            CONF_API_KEY: SECRET,
            CONF_LATITUDE: 46.948,
            CONF_LONGITUDE: 7.447,
        },
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    data = result["entry"]["data"]
    assert data[CONF_API_KEY] == REDACTED
    assert data[CONF_LATITUDE] == REDACTED
    assert data[CONF_LONGITUDE] == REDACTED
    dumped = json.dumps(result)
    assert SECRET not in dumped
    assert "46.948" not in dumped
    assert "coordinator" in result


async def test_diagnostics_counts_without_names(
    hass: HomeAssistant,
    hass_client,
    config_entry: MockConfigEntry,
    bluetooth: FakeBluetooth,
) -> None:
    wifi = add_signal_sensor(hass, "garden_sensor_rssi", device_name="Garden sensor")
    bt = add_signal_sensor(
        hass,
        "kitchen_sensor_rssi",
        platform="bthome",
        connection=BLUETOOTH,
        device_name="Kitchen sensor",
    )
    hass.states.async_set(wifi.entity_id, "-48")
    hass.states.async_set(bt.entity_id, "-90")
    bluetooth.heard[bluetooth_address(hass, bt)] = [-71]
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert result["devices_by_radio"] == {
        "bluetooth": {"learning": 1},
        "wifi": {"learning": 1},
    }
    assert result["better_by_radio"] == {"bluetooth": 0, "wifi": 0}
    assert sorted(d["current"] for d in result["devices"]) == [-71.0, -48.0]
    dumped = json.dumps(result).lower()
    for entry in (wifi, bt):
        assert entry.id not in dumped
        assert entry.device_id not in dumped
    for leak in ("garden", "kitchen", "sensor.", "02:00:00"):
        assert leak not in dumped


async def test_diagnostics_redact_excluded_devices(
    hass: HomeAssistant,
    hass_client,
    config_entry: MockConfigEntry,
) -> None:
    sensor = add_signal_sensor(hass, "hall_sensor_rssi", device_name="Hall sensor")
    assert sensor.device_id is not None
    excluded = [sensor.device_id, "0123456789abcdef0123456789abcdef"]
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, CONF_EXCLUDED_DEVICES: excluded},
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert result["entry"]["options"][CONF_EXCLUDED_DEVICES] == REDACTED
    dumped = json.dumps(result)
    for device_id in excluded:
        assert device_id not in dumped


async def test_diagnostics_count_open_updates_by_reason(
    hass: HomeAssistant,
    hass_client,
    config_entry: MockConfigEntry,
) -> None:
    _device(hass, "zwave_js")
    _device(hass, "unifi", model="Switch")
    _device(hass, "unifi", model="Switch 2")
    await _setup(hass, config_entry)

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert result["open_updates"] == {"none": 1, "integration": 2}
    assert "Switch" not in json.dumps(result["open_updates"])
