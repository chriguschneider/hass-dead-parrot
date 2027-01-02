"""Groups of one's own from an action, by the rules of the form
(`set_group`, `remove_group`), and the devices to choose from
(`dead_parrot/devices`) (ADR-0014 section 9, #156)."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.websocket import DEVICES

from .helpers import add_device
from .test_device_page import LIGHT, LOCK, _select
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    MAC,
    T0,
    _loaded,
    _setup,
    _unmark_sources,
)
from .test_groups import _group_ids, _state
from .test_offline_after import _number
from .test_own_groups import _add, _no_reload, _own
from .test_websocket import Clock


async def _set_group(hass: HomeAssistant, **data: Any) -> str:
    response = await hass.services.async_call(
        DOMAIN, "set_group", data, blocking=True, return_response=True
    )
    await hass.async_block_till_done()
    assert response is not None
    return str(response["group_id"])


async def _remove_group(hass: HomeAssistant, group_id: str) -> None:
    await hass.services.async_call(
        DOMAIN, "remove_group", {"group_id": group_id}, blocking=True
    )
    await hass.async_block_till_done()


async def _get_settings(hass: HomeAssistant) -> Any:
    return await hass.services.async_call(
        DOMAIN, "get_settings", {}, blocking=True, return_response=True
    )


def _device_of(hass: HomeAssistant, entry: MockConfigEntry, group_id: str) -> Any:
    return dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, group_id), entry.entry_id
    )


def _snapshot(entry: MockConfigEntry) -> dict[str, tuple[str, dict[str, Any]]]:
    return {
        subentry_id: (subentry.title, dict(subentry.data))
        for subentry_id, subentry in entry.subentries.items()
    }


async def test_add_rename_change_and_delete(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    tv = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    coordinator = await _setup(hass, config_entry)
    grace_end = coordinator.grace_end
    reloads = _no_reload(hass)

    # Added: the name is stripped, the answer has its id.
    garden = await _set_group(hass, name=" Garden ", devices=[lamp.id])
    subentry = config_entry.subentries[garden]
    assert subentry.title == "Garden"
    assert dict(subentry.data) == {"devices": [lamp.id]}
    assert _state(hass, "sensor", "garden", "devices").state == "1"
    assert _state(hass, "sensor", "other", "devices").state == "1"
    assert _device_of(hass, config_entry, garden).name == "Garden"
    # Without a level of its own it is as `other`; level and waiting time
    # stay with `set_check`.
    assert _select(hass, lamp).state == "default_daily"
    await hass.services.async_call(
        DOMAIN,
        "set_check",
        {"check": "offline", "group_id": garden, "level": "info", "after": 30},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _select(hass, lamp).state == "default_info"
    assert _number(hass, lamp).state == "30"

    # Renamed: only the name changes, the device of the group follows.
    assert await _set_group(hass, group_id=garden, name="Back garden") == garden
    subentry = config_entry.subentries[garden]
    assert subentry.title == "Back garden"
    assert dict(subentry.data) == {"devices": [lamp.id]}
    assert _device_of(hass, config_entry, garden).name == "Back garden"

    # Other devices: only they change.
    await _set_group(hass, group_id=garden, devices=[tv.id, lamp.id])
    subentry = config_entry.subentries[garden]
    assert subentry.title == "Back garden"
    assert list(subentry.data["devices"]) == [tv.id, lamp.id]
    assert _select(hass, tv).state == "default_info"
    assert _state(hass, "sensor", "other", "devices").state == "0"

    # Emptied.
    await _set_group(hass, group_id=garden, devices=[])
    assert list(config_entry.subentries[garden].data["devices"]) == []
    assert _select(hass, tv).state == "default_daily"

    # Deleted: its devices are back in their group, its settings gone.
    await _set_group(hass, group_id=garden, devices=[lamp.id])
    assert _number(hass, lamp).state == "30"
    await _remove_group(hass, garden)
    assert garden not in config_entry.subentries
    assert _number(hass, lamp).state == "720"
    assert _select(hass, lamp).state == "default_daily"
    assert _state(hass, "sensor", "other", "devices").state == "2"
    assert (await _get_settings(hass))["checks"] == []
    assert _device_of(hass, config_entry, garden) is None

    await hass.async_block_till_done()
    assert reloads == []
    assert config_entry.runtime_data.coordinator is coordinator
    assert coordinator.grace_end == grace_end


async def test_a_device_moved_to_another_group_is_in_one(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "hue", (LIGHT, LIGHT), mac=MAC))
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (LIGHT,), mac=MAC))
    tv = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    # One made in the form, one by the action.
    await _add(hass, config_entry, "Garden", [main.id, tv.id], "info")
    garden = _own(config_entry)["Garden"].subentry_id

    # The other registry entry of the same device: it moves, once.
    porch = await _set_group(hass, name="Porch", devices=[other.id, main.id])
    assert list(config_entry.subentries[porch].data["devices"]) == [other.id]
    assert list(config_entry.subentries[garden].data["devices"]) == [tv.id]
    assert _state(hass, "sensor", "garden", "devices").state == "1"
    assert _state(hass, "sensor", "porch", "devices").state == "1"
    assert _select(hass, main).state == "default_daily"

    # And back, with a change of the other group.
    await _set_group(hass, group_id=garden, devices=[tv.id, main.id])
    assert list(config_entry.subentries[porch].data["devices"]) == []
    assert _select(hass, main).state == "default_info"


async def test_each_refusal_changes_nothing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    await _setup(hass, config_entry)
    locks = _group_ids(config_entry)["locks"]
    garden = await _set_group(hass, name="Garden", devices=[lamp.id])
    before = _snapshot(config_entry)

    for service, data, key, placeholders in (
        ("set_group", {"devices": [lamp.id]}, "no_group_name", None),
        ("set_group", {"name": "   "}, "no_group_name", None),
        ("set_group", {"group_id": garden, "name": ""}, "no_group_name", None),
        ("set_group", {"name": "garden"}, "group_name_exists", {"name": "garden"}),
        # The name of an automatic group, in other letters.
        (
            "set_group",
            {"group_id": garden, "name": "LOCKS"},
            "group_name_exists",
            {"name": "LOCKS"},
        ),
        (
            "set_group",
            {"name": "Porch", "devices": [lamp.id, "nope"]},
            "unknown_device",
            {"device_id": "nope"},
        ),
        (
            "set_group",
            {"group_id": garden, "devices": ["nope"]},
            "unknown_device",
            {"device_id": "nope"},
        ),
        ("set_group", {"group_id": garden}, "no_group_field", None),
        (
            "set_group",
            {"group_id": "nope", "name": "Porch"},
            "unknown_group",
            {"group_id": "nope"},
        ),
        (
            "set_group",
            {"group_id": locks, "name": "Doors"},
            "not_own_group",
            {"group_id": locks},
        ),
        (
            "set_group",
            {"group_id": "locks", "devices": [lamp.id]},
            "not_own_group",
            {"group_id": "locks"},
        ),
        ("remove_group", {"group_id": "nope"}, "unknown_group", {"group_id": "nope"}),
        ("remove_group", {"group_id": locks}, "not_own_group", {"group_id": locks}),
        (
            "remove_group",
            {"group_id": "locks"},
            "not_own_group",
            {"group_id": "locks"},
        ),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                return_response=service == "set_group",
            )
        assert err.value.translation_key == key, data
        assert err.value.translation_placeholders == placeholders, data
        await hass.async_block_till_done()
        assert _snapshot(config_entry) == before, data

    for service, data in (
        ("set_group", {"name": "Porch"}),
        ("remove_group", {"group_id": garden}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                context=Context(user_id=hass_read_only_user.id),
            )
    await hass.async_block_till_done()
    assert _snapshot(config_entry) == before


async def test_the_devices_to_choose_from(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_ws_client,
    hass_read_only_access_token: str,
) -> None:
    clock = Clock(hass, freezer)
    main = _loaded(hass, add_device(hass, "hue", (LIGHT, LIGHT), mac=MAC))
    freezer.tick(1)
    _loaded(hass, add_device(hass, "esphome", (LIGHT,), mac=MAC))
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    freezer.move_to(clock.start)
    dev_reg = dr.async_get(hass)
    garden = ar.async_get(hass).async_create("Garden")
    dev_reg.async_update_device(
        main.id, name_by_user="garden lamp", area_id=garden.id
    )
    dev_reg.async_update_device(lock.id, name_by_user="Front door")
    await _setup(hass, config_entry)
    locks = _group_ids(config_entry)["locks"]
    porch = await _set_group(hass, name="Porch", devices=[main.id])

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": DEVICES})
    result = await client.receive_json()
    assert result["success"]
    # Two registry entries of one device: listed once, sorted by name.
    assert result["result"] == {
        "devices": [
            {
                "device_id": lock.id,
                "name": "Front door",
                "room": None,
                "group_id": locks,
            },
            {
                "device_id": main.id,
                "name": "garden lamp",
                "room": "Garden",
                "group_id": porch,
            },
        ]
    }

    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": DEVICES})
    result = await client.receive_json()
    assert not result["success"]
    assert result["error"]["code"] == "unauthorized"


async def test_the_devices_while_dead_parrot_is_not_loaded(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    Clock(hass, freezer)
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": DEVICES})
    result = await client.receive_json()
    assert not result["success"]
    assert result["error"]["code"] == "not_found"
