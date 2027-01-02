"""The update entities read for the rules of ADR-0013, and when each version was
first seen (#126). Nothing of it is visible yet.

Time is frozen; the clock is moved to run what is due.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import updates
from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES
from custom_components.dead_parrot.rollout import Rollout
from custom_components.dead_parrot.store import UPDATES_KEY

from .helpers import add_device, device_entities
from .test_devices import HOUSE, T0, _at, _loaded, _setup, _unmark_sources  # noqa: F401

INSTALL = 1
UPDATE = ("update", None)


def _offer(
    hass: HomeAssistant, entity_id: str, latest: str = "1.1", state: str = "on"
) -> None:
    hass.states.async_set(
        entity_id,
        state,
        {
            "installed_version": "1.0",
            "latest_version": latest,
            "supported_features": INSTALL,
            "auto_update": False,
        },
    )


def _device(
    hass: HomeAssistant,
    integration: str = "shelly",
    extra: tuple[tuple[str, str | None] | tuple[str, str | None, str], ...] = (),
    *,
    model: str | None = "Relay",
    latest: str | None = "1.1",
) -> tuple[dr.DeviceEntry, str]:
    """A device with an update entity that offers `latest`, and its entity id."""
    device = add_device(hass, integration, (UPDATE, *extra), state=None)
    dr.async_get(hass).async_update_device(device.id, manufacturer="Acme", model=model)
    _loaded(hass, device)
    entity_id = next(
        e for e in device_entities(hass, device) if e.startswith("update.")
    )
    if latest is not None:
        _offer(hass, entity_id, latest)
    return device, entity_id


def _rollout(hass: HomeAssistant, entry: MockConfigEntry) -> Rollout:
    return entry.runtime_data.coordinator.devices.rollout


def _why_not(rollout: Rollout) -> dict[str, str | None]:
    """The reason each open update is not automatic, by device id."""
    return {u.device_id: updates.why_not(u) for u in rollout.open_updates()}


def _writes(key: str) -> int:
    return sum(
        1 for call in Store._async_write_data.call_args_list if call.args[0].key == key
    )


async def test_first_seen_survives_restart_and_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    _, entity_id = _device(hass)
    await _setup(hass, config_entry)
    [first] = _rollout(hass, config_entry).seen.values()
    assert first == T0

    # Unavailable for a while: not offered, but not forgotten either.
    await _at(hass, freezer, timedelta(hours=1))
    hass.states.async_set(entity_id, "unavailable")
    await _at(hass, freezer, timedelta(days=3))
    _offer(hass, entity_id)
    await _at(hass, freezer, timedelta(days=3, minutes=1))
    assert list(_rollout(hass, config_entry).seen.values()) == [first]

    # A reload and a restart read it from the store.
    assert UPDATES_KEY in hass_storage
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert list(_rollout(hass, config_entry).seen.values()) == [first]
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert list(_rollout(hass, config_entry).seen.values()) == [first]


async def test_first_seen_of_a_newer_version(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _, entity_id = _device(hass)
    await _setup(hass, config_entry)

    # The entity never leaves `on`: only its latest version changes.
    await _at(hass, freezer, timedelta(hours=5))
    _offer(hass, entity_id, latest="1.2")
    await hass.async_block_till_done()

    seen = _rollout(hass, config_entry).seen
    assert sorted(seen.values()) == [T0, T0 + timedelta(hours=5)]
    # The version seen before keeps its moment.
    await _at(hass, freezer, timedelta(hours=6))
    _offer(hass, entity_id, latest="1.1")
    await hass.async_block_till_done()
    assert sorted(seen.values()) == [T0, T0 + timedelta(hours=5)]


async def test_a_second_device_of_the_model_does_not_wait_again(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _device(hass)
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(hours=2))
    _device(hass)
    await _at(hass, freezer, timedelta(hours=3))
    assert list(_rollout(hass, config_entry).seen.values()) == [T0]


async def test_kind_of_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    plain, _ = _device(hass)
    lock, _ = _device(hass, extra=(("lock", None),))
    switch, _ = _device(hass)
    disabled, _ = _device(hass)
    relay, _ = _device(hass)

    # A valve made of a switch by a helper: another config entry, same device.
    helper = MockConfigEntry(domain="switch_as_x")
    helper.add_to_hass(hass)
    ent_reg.async_get_or_create(
        "valve", "switch_as_x", "garden_valve", config_entry=helper, device_id=switch.id
    )
    # A disabled valve still counts.
    ent_reg.async_get_or_create(
        "valve",
        "shelly",
        "disabled_valve",
        config_entry=hass.config_entries.async_get_entry(disabled.config_entry_id),
        device_id=disabled.id,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    # A garage door on a child device of the relay, as Shelly's channels are.
    if not hasattr(dr.DeviceRegistry, "async_get_or_create_child"):
        pytest.skip("no child devices in this Home Assistant")
    child = dev_reg.async_get_or_create_child(
        config_entry_id=relay.config_entry_id,
        identifiers={("shelly", "channel_2")},
        parent_device_id=relay.id,
        name="Channel 2",
    )
    ent_reg.async_get_or_create(
        "cover",
        "shelly",
        "garage_door",
        config_entry=hass.config_entries.async_get_entry(relay.config_entry_id),
        device_id=child.id,
        original_device_class="garage",
    )
    await _setup(hass, config_entry)
    rollout = _rollout(hass, config_entry)

    assert _why_not(rollout) == {
        plain.id: None,
        lock.id: updates.KIND,
        switch.id: updates.KIND,
        disabled.id: updates.KIND,
        relay.id: updates.KIND,
    }
    assert rollout.could_be_automatic(plain.id)
    for device in (lock, switch, disabled, relay):
        assert not rollout.could_be_automatic(device.id)


async def test_the_class_the_user_chose_counts(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    ent_reg = er.async_get(hass)
    door, _ = _device(hass, extra=(("cover", None, "shutter"),))
    await _setup(hass, config_entry)
    rollout = _rollout(hass, config_entry)
    assert _why_not(rollout) == {door.id: None}

    cover = next(e for e in device_entities(hass, door) if e.startswith("cover."))
    ent_reg.async_update_entity(cover, device_class="garage")
    await hass.async_block_till_done()
    assert _why_not(rollout) == {door.id: updates.KIND}
    assert not rollout.could_be_automatic(door.id)


async def test_integration_and_bridge(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    dev_reg = dr.async_get(hass)
    bridge, _ = _device(hass, "matter")
    behind = add_device(hass, "matter", (("sensor", None),))
    dev_reg.async_update_device(behind.id, via_device_id=bridge.id)
    # What hangs on a device counts when nothing is watched about it too.
    hidden = add_device(
        hass, "matter", (("sensor", None),), disabled_by=dr.DeviceEntryDisabler.USER
    )
    alone, _ = _device(hass, "matter")
    dev_reg.async_update_device(hidden.id, via_device_id=alone.id)
    extension, _ = _device(hass, "hacs")
    network, _ = _device(hass, "unifi")
    unknown, _ = _device(hass, "acme_cloud")
    plain, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    rollout = _rollout(hass, config_entry)

    assert _why_not(rollout) == {
        bridge.id: updates.HANGS_ON_IT,
        alone.id: updates.HANGS_ON_IT,
        extension.id: updates.INTEGRATION,
        network.id: updates.INTEGRATION,
        unknown.id: updates.INTEGRATION,
        plain.id: None,
    }
    assert rollout.could_be_automatic(plain.id)
    for device in (bridge, alone, extension, network, unknown):
        assert not rollout.could_be_automatic(device.id)


async def test_the_controls_do_not_depend_on_the_offer(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, entity_id = _device(hass, latest=None)
    await _setup(hass, config_entry)
    rollout = _rollout(hass, config_entry)
    # Nothing offered: no open update, but the device can have the controls.
    assert rollout.open_updates() == []
    assert rollout.could_be_automatic(device.id)
    hass.states.async_set(entity_id, "unavailable")
    assert rollout.could_be_automatic(device.id)
    _offer(hass, entity_id, latest="2.0b1")
    assert rollout.could_be_automatic(device.id)


async def test_unreadable_stored_data_start_empty(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    freezer.move_to(T0)
    caplog.set_level(logging.WARNING)
    hass_storage[UPDATES_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": UPDATES_KEY,
        "data": {"seen": {"[1]": "not a moment", "[2]": T0.isoformat()}},
    }
    await _setup(hass, config_entry)
    assert list(_rollout(hass, config_entry).seen) == ["[2]"]
    assert "Dropping an unreadable moment" in caplog.text

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    hass_storage[UPDATES_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": UPDATES_KEY,
        "data": ["not", "a", "dict"],
    }
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _rollout(hass, config_entry).seen == {}


async def test_300_versions_found_at_once_write_the_store_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    found = [_device(hass, model=f"Model {i}", latest=None)[1] for i in range(300)]
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=5))
    before = _writes(UPDATES_KEY)

    for entity_id in found:
        _offer(hass, entity_id)
    await _at(hass, freezer, timedelta(minutes=10))

    assert len(_rollout(hass, config_entry).seen) == 300
    assert _writes(UPDATES_KEY) == before + 1
    assert len(hass_storage[UPDATES_KEY]["data"]["seen"]) == 300


async def test_the_attribute_of_the_house_is_unchanged(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _device(hass)
    _device(hass, "hacs")
    await _setup(hass, config_entry)
    attributes: dict[str, Any] = hass.states.get(HOUSE).attributes["updates"]
    assert attributes == {
        "count": 2,
        "by_integration": [
            {"integration": "hacs", "count": 1},
            {"integration": "shelly", "count": 1},
        ],
    }


async def test_removing_the_entry_removes_the_file(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    _device(hass)
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert UPDATES_KEY in hass_storage
    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert UPDATES_KEY not in hass_storage


# --- get_updates (#227) ------------------------------------------------------


async def _get_updates(hass: HomeAssistant, user_id: str | None = None) -> Any:
    return await hass.services.async_call(
        "dead_parrot",
        "get_updates",
        blocking=True,
        return_response=True,
        context=Context(user_id=user_id) if user_id else None,
    )


async def test_get_updates(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    area = ar.async_get(hass).async_create("Hall")
    plain, plain_entity = _device(hass, "zwave_js")
    dr.async_get(hass).async_update_device(plain.id, area_id=area.id)
    lock, lock_entity = _device(hass, extra=(("lock", None),), model="Lock")
    network, network_entity = _device(hass, "unifi", model="Switch")
    # An update entity without a device, and one with a skipped version (`off`).
    loose = er.async_get(hass).async_get_or_create(
        "update", "zwave_js", "loose", suggested_object_id="loose"
    )
    _offer(hass, loose.entity_id, latest="2.0")
    skipped, skipped_entity = _device(hass, "zwave_js", model="Skipped")
    _offer(hass, skipped_entity, state="off")
    await _setup(hass, config_entry)

    found = {u["entity_id"]: u for u in (await _get_updates(hass))["updates"]}

    assert set(found) == {plain_entity, lock_entity, network_entity, loose.entity_id}
    assert found[plain_entity] == {
        "entity_id": plain_entity,
        "device_id": plain.id,
        "name": plain.name,
        "area": "Hall",
        "installed_version": "1.0",
        "latest_version": "1.1",
        "first_seen": T0.isoformat(),
        "mode": "manual",
        "why": None,
        "due": False,
        "position": None,
    }
    assert found[lock_entity]["why"] == updates.KIND
    assert found[network_entity]["why"] == updates.INTEGRATION
    assert all(u["mode"] == "manual" for u in found.values())
    assert found[loose.entity_id]["device_id"] is None
    assert found[loose.entity_id]["area"] is None
    assert found[loose.entity_id]["latest_version"] == "2.0"


async def test_get_updates_leaves_out_a_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _, kept = _device(hass, "zwave_js")
    out, _ = _device(hass, "zwave_js", model="Out")
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, CONF_EXCLUDED_DEVICES: [out.id]},
    )
    await _setup(hass, config_entry)

    found = (await _get_updates(hass))["updates"]
    assert [u["entity_id"] for u in found] == [kept]


async def test_get_updates_is_for_administrators_with_a_response(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user,
    hass_admin_user,
) -> None:
    await _setup(hass, config_entry)
    with pytest.raises(Unauthorized):
        await _get_updates(hass, hass_read_only_user.id)
    assert await _get_updates(hass, hass_admin_user.id) == {"updates": []}
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "dead_parrot", "get_updates", blocking=True, return_response=False
        )
