"""`offline` for every device: which devices, waiting time, restart, new.

Time is frozen; the minute timer and the registry debouncer are fired by
moving the clock with `async_fire_time_changed`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_UNAVAILABLE
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES, DOMAIN
from custom_components.dead_parrot.store import DEVICES_KEY

from .helpers import add_device, device_entities

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())
HOUSE = "sensor.dead_parrot_health"
MAC = "02:00:00:00:aa:01"


@pytest.fixture(autouse=True)
async def _unmark_sources(hass: HomeAssistant):
    """Sources marked as loaded would be unloaded, and imported, at teardown."""
    yield
    for entry in hass.config_entries.async_entries():
        if entry.domain != DOMAIN and entry.state is ConfigEntryState.LOADED:
            entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


def _loaded(
    hass: HomeAssistant,
    device: dr.DeviceEntry,
    state: ConfigEntryState = ConfigEntryState.LOADED,
) -> dr.DeviceEntry:
    source = hass.config_entries.async_get_entry(device.config_entry_id)
    assert isinstance(source, MockConfigEntry)
    source.mock_state(hass, state)
    return device


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def _at(hass: HomeAssistant, freezer, delta: timedelta) -> None:
    """Move the clock to T0 + delta and run what is due.

    What a state set before caused runs first, at the time it was set: the
    house is looked at again on the next turn of the event loop (#61).
    """
    await hass.async_block_till_done()
    freezer.move_to(T0 + delta)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _health_id(hass: HomeAssistant, device: dr.DeviceEntry) -> str | None:
    return er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{device.id}_health"
    )


def _health(hass: HomeAssistant, device: dr.DeviceEntry):
    entity_id = _health_id(hass, device)
    assert entity_id is not None
    return hass.states.get(entity_id)


def _offline(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"]["offline"]


def _since(hass: HomeAssistant, device: dr.DeviceEntry) -> datetime | None:
    since = _offline(hass, device)["since"]
    return None if since is None else datetime.fromisoformat(since)


def _set_all(hass: HomeAssistant, device: dr.DeviceEntry, state: str) -> None:
    for entity_id in device_entities(hass, device):
        hass.states.async_set(entity_id, state)


@pytest.mark.parametrize("client_first", [True, False])
async def test_one_mac_is_one_device_on_the_entry_that_is_no_client(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, client_first: bool
) -> None:
    freezer.move_to(T0)
    client_entities = (("device_tracker", None), ("sensor", None))
    if client_first:
        client = add_device(hass, "unifi", client_entities, mac=MAC)
        freezer.tick(1)
        own = add_device(hass, "shelly", mac=MAC)
    else:
        own = add_device(hass, "shelly", mac=MAC)
        freezer.tick(1)
        client = add_device(hass, "unifi", client_entities, mac=MAC)
    _loaded(hass, own)
    _loaded(hass, client)
    coordinator = await _setup(hass, config_entry)

    assert _health_id(hass, client) is None
    assert _health(hass, own).state == "ok"
    assert coordinator.devices.main_of(client.id) == own.id
    assert hass.states.get(HOUSE).attributes["ok"] == 1

    # The client's entities say nothing about the device.
    _set_all(hass, client, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _offline(hass, own)["reason"] is None


async def test_more_entities_then_the_oldest_carries_the_health(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    older = add_device(hass, "esphome", mac=MAC)
    freezer.tick(1)
    larger = add_device(hass, "shelly", (("sensor", None), ("light", None)), mac=MAC)
    freezer.tick(1)
    newer = add_device(hass, "other", (("sensor", None), ("light", None)), mac=MAC)
    await _setup(hass, config_entry)
    assert _health_id(hass, larger) is not None
    assert _health_id(hass, older) is None
    assert _health_id(hass, newer) is None


async def test_left_out_devices_have_no_health(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = add_device(hass, "mobile_app")
    tracker = add_device(hass, "bermuda")
    service = add_device(hass, "backup", entry_type=dr.DeviceEntryType.SERVICE)
    disabled = add_device(hass, "shelly", disabled_by=dr.DeviceEntryDisabler.USER)
    client = add_device(hass, "unifi", (("device_tracker", None),), mac=MAC)
    cast = add_device(hass, "cast", (("media_player", None),))
    helper_only = add_device(hass, "zha", ())
    helper = MockConfigEntry(domain="battery_notes")
    helper.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "sensor",
        "battery_notes",
        "battery_type",
        config_entry=helper,
        device_id=helper_only.id,
    )
    equipment = add_device(
        hass, "unifi", (("sensor", "device_state"), ("update", None)), state="online"
    )
    kept = add_device(hass, "shelly")
    await _setup(hass, config_entry)

    for device in (phone, tracker, service, disabled, client, cast, helper_only):
        assert _health_id(hass, device) is None
    assert _health(hass, equipment).state == "ok"
    assert _health(hass, kept).state == "ok"
    assert hass.states.get(HOUSE).attributes["ok"] == 2


async def test_excluded_devices_apply_to_every_device(
    hass: HomeAssistant, freezer
) -> None:
    freezer.move_to(T0)
    left = add_device(hass, "hue", (("light", None),))
    kept = add_device(hass, "hue", (("light", None),))
    entry = MockConfigEntry(
        domain=DOMAIN, options={CONF_EXCLUDED_DEVICES: [left.id]}
    )
    entry.add_to_hass(hass)
    await _setup(hass, entry)
    assert _health_id(hass, left) is None
    assert _health(hass, kept).state == "ok"


async def test_nothing_that_tells_is_unknown(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    buttons = add_device(hass, "shelly", (("button", None), ("update", None)))
    bthome = add_device(hass, "bthome", (("sensor", None),))
    await _setup(hass, config_entry)
    for device in (buttons, bthome):
        assert _health(hass, device).state == "unknown"
        assert _offline(hass, device)["answer"] == "unknown"


async def test_waiting_time_just_before_and_after(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (("light", None), ("scene", None))))
    await _setup(hass, config_entry)
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    state = _health(hass, lamp)
    assert state.state == "ok"
    assert state.attributes["checks"]["offline"] | {"since": None} == {
        "answer": "ok",
        "level": None,
        "reason": "waiting",
        "value": None,
        "since": None,
    }
    assert _since(hass, lamp) == T0

    await _at(hass, freezer, timedelta(hours=11, minutes=59))
    assert _health(hass, lamp).state == "ok"
    await _at(hass, freezer, timedelta(hours=12))
    state = _health(hass, lamp)
    assert state.state == "daily"
    assert state.attributes["checks"]["offline"]["reason"] == "gone"
    assert _since(hass, lamp) == T0
    assert hass.states.get(HOUSE).state == "daily"

    # Back: ok at once, without waiting for the timer.
    hass.states.async_set(device_entities(hass, lamp)[0], "on")
    await hass.async_block_till_done()
    assert _health(hass, lamp).state == "ok"
    assert _offline(hass, lamp)["since"] is None


async def test_network_equipment_by_its_state(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    entities = (("sensor", "device_state"), ("sensor", None))
    switch = _loaded(hass, add_device(hass, "unifi", entities, state="online"))
    state_id, other_id = device_entities(hass, switch)
    if er.async_get(hass).async_get(state_id).translation_key != "device_state":
        state_id, other_id = other_id, state_id
    await _setup(hass, config_entry)

    hass.states.async_set(state_id, "disconnected")
    await _at(hass, freezer, timedelta(minutes=14))
    assert _offline(hass, switch)["reason"] == "waiting"
    await _at(hass, freezer, timedelta(minutes=15))
    assert _health(hass, switch).state == "critical"

    # The controller is missing, not the switch.
    hass.states.async_set(state_id, STATE_UNAVAILABLE)
    hass.states.async_set(other_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _health(hass, switch).state == "unknown"


async def _restart(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    freezer,
    delta: timedelta,
    meanwhile: Callable[[], None] = lambda: None,
):
    """Unload, start Home Assistant again at T0 + delta, set up again."""
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    meanwhile()
    freezer.move_to(T0 + delta)
    hass.set_state(CoreState.starting)
    coordinator = await _setup(hass, entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    return coordinator


async def test_restart_keeps_the_start_of_an_outage(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (("light", None),)))
    await _setup(hass, config_entry)
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    await _restart(hass, config_entry, freezer, timedelta(hours=6))
    stored = hass_storage[DEVICES_KEY]["data"]["devices"]
    assert datetime.fromisoformat(stored[lamp.id]["offline_since"]) == T0
    # During the startup grace and after it, the old start counts.
    assert _since(hass, lamp) == T0
    await _at(hass, freezer, timedelta(hours=6, minutes=11))
    assert _since(hass, lamp) == T0
    await _at(hass, freezer, timedelta(hours=12))
    assert _health(hass, lamp).state == "daily"


async def test_restart_during_which_the_device_came_back_ends_it(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (("light", None),)))
    await _setup(hass, config_entry)
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    coordinator = await _restart(
        hass,
        config_entry,
        freezer,
        timedelta(hours=6),
        lambda: _set_all(hass, lamp, "on"),
    )
    assert _health(hass, lamp).state == "ok"
    # Not ended during the startup grace ...
    await coordinator.devices.async_save_now()
    assert "offline_since" in hass_storage[DEVICES_KEY]["data"]["devices"][lamp.id]
    # ... but after it.
    await _at(hass, freezer, timedelta(hours=6, minutes=11))
    await coordinator.devices.async_save_now()
    assert hass_storage[DEVICES_KEY]["data"]["devices"][lamp.id] == {}

    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _since(hass, lamp) == T0 + timedelta(hours=6, minutes=11)


async def test_integration_not_loaded_changes_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    away = add_device(hass, "hue", (("light", None),))
    started = _loaded(hass, add_device(hass, "hue", (("light", None),)))
    await _setup(hass, config_entry)
    _set_all(hass, away, STATE_UNAVAILABLE)
    _set_all(hass, started, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _since(hass, started) == T0

    # Not loaded: no outage starts, and a running one does not end.
    _loaded(hass, started, ConfigEntryState.NOT_LOADED)
    _set_all(hass, started, "on")
    await _at(hass, freezer, timedelta(hours=13))
    assert _offline(hass, away)["answer"] == "unknown"
    assert _offline(hass, away)["since"] is None
    _set_all(hass, started, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _since(hass, started) == T0
    assert _health(hass, started).state == "daily"


async def test_new_devices_and_confirm(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    first = add_device(hass, "hue", (("light", None),))
    await _setup(hass, config_entry)
    # Everything present on the first run is confirmed.
    assert _health(hass, first).attributes["new"] is False
    assert hass.states.get(HOUSE).attributes["new"] == 0

    second = add_device(hass, "hue", (("light", None),))
    third = add_device(hass, "shelly", (("lock", None),))
    await _at(hass, freezer, timedelta(seconds=10))
    for device in (second, third):
        assert _health(hass, device).attributes["new"] is True
    # It gets its default at once.
    assert _offline(hass, third)["answer"] == "ok"
    assert hass.states.get(HOUSE).attributes["new"] == 2

    await hass.services.async_call(
        DOMAIN, "confirm", {"device_id": second.id}, blocking=True
    )
    assert _health(hass, second).attributes["new"] is False
    assert _health(hass, third).attributes["new"] is True
    assert hass.states.get(HOUSE).attributes["new"] == 1

    # Kept over a reload.
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _health(hass, third).attributes["new"] is True

    await hass.services.async_call(DOMAIN, "confirm", {}, blocking=True)
    assert _health(hass, third).attributes["new"] is False
    assert hass.states.get(HOUSE).attributes["new"] == 0

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "confirm", {"device_id": "not_a_device"}, blocking=True
        )


async def test_registry_changes_are_followed_without_a_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = add_device(hass, "hue", (("light", None),))
    await _setup(hass, config_entry)
    health = _health_id(hass, lamp)

    dr.async_get(hass).async_update_device(
        lamp.id, disabled_by=dr.DeviceEntryDisabler.USER
    )
    await _at(hass, freezer, timedelta(seconds=10))
    assert hass.states.get(health) is None
    assert hass.states.get(HOUSE).attributes["ok"] == 0
    # Disabled with the device, and enabled with it again.
    entity = er.async_get(hass).async_get(health)
    assert entity.disabled_by is er.RegistryEntryDisabler.DEVICE

    dr.async_get(hass).async_update_device(lamp.id, disabled_by=None)
    await _at(hass, freezer, timedelta(seconds=20))
    assert _health(hass, lamp) is not None
    assert hass.states.get(HOUSE).attributes["ok"] == 1

    # A renamed entity is followed under its new id.
    (old,) = device_entities(hass, lamp)
    er.async_get(hass).async_update_entity(old, new_entity_id="light.test_renamed")
    await _at(hass, freezer, timedelta(seconds=30))
    _loaded(hass, lamp)
    hass.states.async_set("light.test_renamed", STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _offline(hass, lamp)["reason"] == "waiting"


async def test_removing_the_integration_deletes_the_devices_file(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
) -> None:
    add_device(hass, "hue", (("light", None),))
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert DEVICES_KEY in hass_storage
    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert DEVICES_KEY not in hass_storage


async def test_diagnostics_count_by_integration_and_level(
    hass: HomeAssistant, hass_client, config_entry: MockConfigEntry
) -> None:
    add_device(hass, "hue", (("light", None),))
    add_device(hass, "hue", (("light", None),))
    add_device(hass, "shelly", (("lock", None),))
    add_device(hass, "cast", (("media_player", None),))
    await _setup(hass, config_entry)

    result = await get_diagnostics_for_config_entry(hass, hass_client, config_entry)
    assert result["devices_by_integration"] == {
        "cast": {"off": 1},
        "hue": {"daily": 2},
        "shelly": {"critical": 1},
    }
    assert result["health"]["ok"] == 3
    assert result["new"] == 0
    dumped = json.dumps(result).lower()
    assert "test device" not in dumped
    for device in dr.async_get(hass).devices:
        assert device.id not in dumped


async def test_load_follows_only_what_is_checked(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """400 devices with 20 entities each, as on a real system."""
    freezer.move_to(T0)
    source = MockConfigEntry(domain="shelly")
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    entities = tuple(("sensor", None) for _ in range(20))
    devices = [add_device(hass, "shelly", entities, source=source) for _ in range(400)]
    coordinator = await _setup(hass, config_entry)
    assert hass.states.get(HOUSE).attributes["ok"] == 400

    ours = {
        e.entity_id
        for e in er.async_entries_for_config_entry(
            er.async_get(hass), config_entry.entry_id
        )
    }
    writes: list[str] = []

    @callback
    def _written(event: Event) -> None:
        if event.data["entity_id"] in ours:
            writes.append(event.data["entity_id"])

    hass.bus.async_listen("state_changed", _written)
    target = devices[123]
    *first, last = device_entities(hass, target)
    with patch.object(
        coordinator.devices, "_judge", wraps=coordinator.devices._judge
    ) as judge:
        hass.states.async_set("sensor.outside_temperature", "3")
        await hass.async_block_till_done()
        judge.assert_not_called()

        for entity_id in first:
            hass.states.async_set(entity_id, STATE_UNAVAILABLE)
        await hass.async_block_till_done()
        assert judge.call_count == 19
        assert writes == []

        hass.states.async_set(last, STATE_UNAVAILABLE)
        await hass.async_block_till_done()
    assert writes == [_health_id(hass, target)]
