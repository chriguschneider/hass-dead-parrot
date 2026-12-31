"""A signal sensor on a child device is skipped, without touching `connections`.

Home Assistant 2026.12 logs a warning for every read of an attribute a
`ChildDeviceEntry` does not have (docs/upstream.md).
"""

from __future__ import annotations

import logging

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.dead_parrot import sources

from .helpers import add_signal_sensor


async def test_signal_sensor_on_child_device_is_skipped(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    if not hasattr(dr.DeviceRegistry, "async_get_or_create_child"):
        pytest.skip("no child devices in this Home Assistant")
    caplog.set_level(logging.WARNING)
    regular = add_signal_sensor(hass, "garden_sensor")
    parent = dr.async_get(hass).async_get(regular.device_id)
    source = hass.config_entries.async_get_entry(parent.config_entry_id)
    child = dr.async_get(hass).async_get_or_create_child(
        config_entry_id=source.entry_id,
        identifiers={("shelly", "child_1")},
        parent_device_id=parent.id,
        name="Garden channel",
    )
    er.async_get(hass).async_get_or_create(
        "sensor",
        "shelly",
        "child_signal",
        config_entry=source,
        device_id=child.id,
        original_device_class="signal_strength",
        unit_of_measurement="dBm",
        capabilities={"state_class": "measurement"},
    )

    found = sources.async_discover(hass)

    assert [s.device_id for s in found.values()] == [parent.id]
    assert "ChildDeviceEntry" not in caplog.text
