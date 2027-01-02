"""Open updates as one number for the house, never a message (#100).

Time is frozen; the minute timer is fired by moving the clock.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES

from .helpers import add_device, device_entities
from .test_connection_offline import _set
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    T0,
    _at,
    _health_id,
    _loaded,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone

UPDATE = ("update", None)


def _updates(hass: HomeAssistant) -> dict[str, Any]:
    return hass.states.get(HOUSE).attributes["updates"]


def _source(hass: HomeAssistant, integration: str) -> MockConfigEntry:
    source = MockConfigEntry(domain=integration)
    source.add_to_hass(hass)
    return source


def _with_updates(
    hass: HomeAssistant,
    integration: str,
    devices: int,
    *,
    state: str = "on",
) -> list[str]:
    """`devices` devices of one integration with one update entity each."""
    source = _source(hass, integration)
    entity_ids = []
    for _ in range(devices):
        device = add_device(hass, integration, (UPDATE,), source=source, state=state)
        entity_ids += device_entities(hass, device)
    _loaded(hass, device)
    return entity_ids


async def test_no_updates(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    assert _updates(hass) == {"count": 0, "by_integration": []}


async def test_one_open_update(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _with_updates(hass, "shelly", 1)
    _with_updates(hass, "hacs", 2, state="off")
    await _setup(hass, config_entry)
    assert _updates(hass) == {
        "count": 1,
        "by_integration": [{"integration": "shelly", "count": 1}],
    }


async def test_300_open_updates_are_information_only(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """One entry per integration, highest first; a burst writes once."""
    freezer.move_to(T0)
    calls = _phone(hass)
    # A watched device that is fine: the house is `ok`, not `unknown`.
    _loaded(hass, add_device(hass, "zwave_js", (("lock", None),), state="locked"))
    shelly = _with_updates(hass, "shelly", 200, state="off")
    hacs = _with_updates(hass, "hacs", 70, state="off")
    hassio = _with_updates(hass, "hassio", 30, state="off")
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=20))
    assert hass.states.get(HOUSE).state == "ok"
    assert _updates(hass) == {"count": 0, "by_integration": []}

    writes: list[Event] = []

    def _written(event: Event) -> None:
        if event.data["entity_id"] == HOUSE:
            writes.append(event)

    hass.bus.async_listen("state_changed", _written)
    # Found at the same moment, as after a release of an integration.
    for entity_id in [*hassio, *shelly, *hacs]:
        hass.states.async_set(entity_id, "on")
    await hass.async_block_till_done()
    assert len(writes) == 1
    assert _updates(hass) == {
        "count": 300,
        "by_integration": [
            {"integration": "shelly", "count": 200},
            {"integration": "hacs", "count": 70},
            {"integration": "hassio", "count": 30},
        ],
    }

    house = hass.states.get(HOUSE)
    assert house.state == "ok"
    assert [house.attributes[k] for k in ("info", "daily", "critical")] == [0, 0, 0]
    # A day later, past the summary: nothing was sent.
    await _at(hass, freezer, timedelta(days=1, hours=1))
    assert hass.states.get(HOUSE).state == "ok"
    assert calls == []
    # No check on any device.
    for entity_id in shelly[:3]:
        device_id = er.async_get(hass).async_get(entity_id).device_id
        device = dr.async_get(hass).async_get(device_id)
        health = _health_id(hass, device)
        if health is not None:
            checks = hass.states.get(health).attributes["checks"]
            assert all("update" not in name for name in checks)


async def test_skipped_and_unavailable_do_not_count(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    first, second, third = _with_updates(hass, "shelly", 3)
    await _setup(hass, config_entry)
    assert _updates(hass)["count"] == 3

    # Home Assistant shows a skipped version as `off`.
    await _set(hass, {first: "off"})
    assert _updates(hass)["count"] == 2
    await _set(hass, {second: STATE_UNAVAILABLE})
    assert _updates(hass)["count"] == 1
    await _set(hass, {second: "on"})
    assert _updates(hass) == {
        "count": 2,
        "by_integration": [{"integration": "shelly", "count": 2}],
    }


async def test_an_entity_added_disabled_and_removed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    source = _source(hass, "hacs")
    await _setup(hass, config_entry)
    assert _updates(hass)["count"] == 0

    ent_reg = er.async_get(hass)
    entry = ent_reg.async_get_or_create(
        "update", "hacs", "garden_card", config_entry=source
    )
    hass.states.async_set(entry.entity_id, "on")
    await _at(hass, freezer, timedelta(minutes=1))
    assert _updates(hass) == {
        "count": 1,
        "by_integration": [{"integration": "hacs", "count": 1}],
    }

    ent_reg.async_update_entity(
        entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    await _at(hass, freezer, timedelta(minutes=2))
    assert _updates(hass)["count"] == 0
    # A disabled entity is no longer followed.
    hass.states.async_set(entry.entity_id, "on")
    await hass.async_block_till_done()
    assert _updates(hass)["count"] == 0

    ent_reg.async_update_entity(entry.entity_id, disabled_by=None)
    await _at(hass, freezer, timedelta(minutes=3))
    assert _updates(hass)["count"] == 1

    ent_reg.async_remove(entry.entity_id)
    await _at(hass, freezer, timedelta(minutes=4))
    assert _updates(hass)["count"] == 0


async def test_diagnostics_count_without_names(
    hass: HomeAssistant, hass_client, config_entry: MockConfigEntry
) -> None:
    # Real time: the access token of `hass_client` must not have expired.
    [entity_id] = _with_updates(hass, "shelly", 1)
    device_id = er.async_get(hass).async_get(entity_id).device_id
    await _setup(hass, config_entry)

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)

    assert result["updates"] == {
        "count": 1,
        "by_integration": [{"integration": "shelly", "count": 1}],
    }
    dumped = json.dumps(result)
    assert entity_id not in dumped
    assert device_id not in dumped


async def test_a_device_left_out_does_not_count(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    kept, left_out = _with_updates(hass, "shelly", 2)
    device_id = er.async_get(hass).async_get(left_out).device_id
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_EXCLUDED_DEVICES: [device_id]}
    )
    await _setup(hass, config_entry)
    assert _updates(hass)["count"] == 1
    await _set(hass, {left_out: "off"})
    await _set(hass, {left_out: "on"})
    assert _updates(hass)["count"] == 1
    await _set(hass, {kept: "off"})
    assert _updates(hass)["count"] == 0
