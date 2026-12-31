"""Temporary measurement for #61; not committed."""

from __future__ import annotations

import time
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .helpers import add_device, device_entities
from .test_burst import _per_change
from .test_devices import (  # noqa: F401
    T0,
    _at,
    _setup,
    _unmark_sources,
)

DEVICES = 450
PER_DEVICE = 13  # 450 * 13 = 5850 followed entities, about the 5,750 of #61


@pytest.mark.parametrize("per_change", [True, False], ids=["before", "after"])
async def test_measure(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
    per_change: bool,
) -> None:
    freezer.move_to(T0)
    if per_change:
        _per_change(monkeypatch)
    source = MockConfigEntry(domain="zha")
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    dev_reg = dr.async_get(hass)
    bridge = add_device(hass, "zha", (("sensor", None),), source=source)
    devices = [
        dev_reg.async_update_device(
            add_device(
                hass, "zha", tuple(("sensor", None) for _ in range(PER_DEVICE)),
                source=source,
            ).id,
            via_device_id=bridge.id,
        )
        for _ in range(DEVICES)
    ]
    coordinator = await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=1))
    print("followed", len(coordinator.devices.followed))

    one = devices[0]
    start = time.process_time()
    for entity_id in device_entities(hass, one):
        hass.states.async_set(entity_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    print("one device", per_change, time.process_time() - start)

    start = time.process_time()
    for device in devices[1:201]:
        for entity_id in device_entities(hass, device):
            hass.states.async_set(entity_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    print("200 devices", per_change, time.process_time() - start)
