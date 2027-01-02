"""Groups of one's own: added, changed and deleted from the integration page,
and the gear of an automatic group (ADR-0010 sections 1 and 2, #85)."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import group_edit, groups
from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.settings import Setting

from .helpers import add_device
from .test_device_page import LIGHT, LOCK, _call, _select
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    MAC,
    T0,
    _at,
    _health,
    _loaded,
    _set_all,
    _setup,
    _since,
    _unmark_sources,
)
from .test_groups import _group_ids, _state
from .test_notify import PHONE, _options, _phone
from .test_offline_after import _number

# --- the pure part -------------------------------------------------------------


def test_a_device_is_in_the_first_group_that_holds_it() -> None:
    main_of = {"second_entry": "lamp"}.get
    found = groups.members(
        {"g1": ("second_entry", "tv"), "g2": ("lamp", "lock")},
        lambda device_id: main_of(device_id, device_id),
    )
    assert found == {"lamp": "g1", "tv": "g1", "lock": "g2"}


def test_a_device_chosen_again_leaves_its_group() -> None:
    main_of = {"second_entry": "lamp"}.get
    changed = groups.without(
        {"g1": ("lamp", "tv"), "g2": ("lock",)},
        ["second_entry"],
        lambda device_id: main_of(device_id, device_id),
    )
    assert changed == {"g1": ("tv",)}


def test_a_group_follows_the_registry_as_the_settings_do() -> None:
    changed = groups.follow(
        {"g1": ("old", "new", "tv"), "g2": ("gone",), "g3": ("lock",)},
        {"old": "new"},
        lambda device_id: device_id != "gone",
    )
    assert changed == {"g1": ("new", "tv"), "g2": ()}


def test_the_form_sets_only_what_was_changed() -> None:
    twelve = timedelta(hours=12)
    # The default option and the waiting time shown: nothing.
    assert groups.edit(None, twelve, None, twelve) == (Setting(), ())
    # Critical with the time shown stays quick: no waiting time is set.
    assert groups.edit(None, twelve, "critical", twelve) == (
        Setting(level="critical"),
        (),
    )
    # The default option takes back a level; a new time is set.
    assert groups.edit(Setting(level="info"), twelve, None, timedelta(minutes=5)) == (
        Setting(after=timedelta(minutes=5)),
        ("level",),
    )
    # The level it already has is not set again.
    assert groups.edit(Setting(level="info"), twelve, "info", twelve) == (
        Setting(),
        (),
    )


def test_the_row_of_a_subentry() -> None:
    assert groups.row({"key": "locks"}).key == "locks"
    assert groups.row({"devices": []}) is groups.OWN
    assert groups.row({"key": "gone"}) is None
    assert groups.row({}) is None
    assert groups.chosen({"devices": ["a", 1, "b"]}) == ("a", "b")
    assert groups.chosen({"key": "locks"}) == ()


# --- the flow ------------------------------------------------------------------


def _own(entry: MockConfigEntry) -> dict[str, Any]:
    """The groups of one's own, by title."""
    return {
        s.title: s
        for s in entry.subentries.values()
        if s.subentry_type == "group" and "key" not in s.data
    }


async def _add(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    name: str,
    devices: list[str],
    when_offline: str = "default_daily",
    offline_after: int = 720,
) -> dict[str, Any]:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "group"), context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "name": name,
            "devices": devices,
            "when_offline": when_offline,
            "offline_after": offline_after,
        },
    )
    await hass.async_block_till_done()
    return result


async def _reconfigure(
    hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str, **given: Any
) -> dict[str, Any]:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "group"),
        context={"source": "reconfigure", "subentry_id": subentry_id},
    )
    assert result["type"] is FlowResultType.FORM
    shown = {
        key.schema: key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], shown | given
    )
    await hass.async_block_till_done()
    return result


def _no_reload(hass: HomeAssistant) -> list[None]:
    reloads: list[None] = []
    original = hass.config_entries.async_reload

    async def _reload(entry_id: str) -> bool:
        reloads.append(None)
        return await original(entry_id)

    hass.config_entries.async_reload = _reload  # type: ignore[method-assign]
    return reloads


async def test_add_a_group_of_ones_own(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    coordinator = await _setup(hass, config_entry)
    grace_end = coordinator.grace_end
    reloads = _no_reload(hass)

    result = await _add(hass, config_entry, " Garden ", [lamp.id], "critical")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    garden = _own(config_entry)["Garden"]
    assert dict(garden.data) == {"devices": [lamp.id]}

    # Level in the settings only; critical with the time shown is quick.
    response = await _call(hass, "get_settings")
    assert response["checks"] == [
        {
            "check": "offline",
            "scope": "group",
            "group_id": garden.subentry_id,
            "group": None,
            "name": "Garden",
            "level": "critical",
            "default": {"level": "daily", "after": 720},
        }
    ]
    # Its page, below Dead Parrot, and the same on the device page.
    assert _state(hass, "select", "garden", "when_offline").state == "critical"
    assert _state(hass, "number", "garden", "offline_after").state == "15"
    assert _state(hass, "sensor", "garden", "devices").state == "1"
    assert _state(hass, "sensor", "other", "devices").state == "0"
    assert _number(hass, lamp).state == "15"
    assert _select(hass, lamp).state == "default_critical"
    # The lock is still in its automatic group.
    assert _number(hass, lock).state == "15"
    assert _state(hass, "sensor", "locks", "devices").state == "1"
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, garden.subentry_id), config_entry.entry_id
    )
    assert device is not None
    assert device.name == "Garden"

    # What was changed on the page shows in the form.
    await _call(
        hass, "set_check", check="offline", group_id=garden.subentry_id, after=30
    )
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "group"),
        context={"source": "reconfigure", "subentry_id": garden.subentry_id},
    )
    shown = {
        key.schema: key.description["suggested_value"]
        for key in result["data_schema"].schema
    }
    assert shown == {
        "name": "Garden",
        "devices": [lamp.id],
        "when_offline": "critical",
        "offline_after": 30,
    }

    await hass.async_block_till_done()
    assert reloads == []
    assert config_entry.runtime_data.coordinator is coordinator
    assert coordinator.grace_end == grace_end


async def test_a_group_needs_a_name_of_its_own(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    result = await _add(hass, config_entry, "   ", [lamp.id])
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"name": "no_name"}
    # The name of an automatic group, in other letters.
    result = await _add(hass, config_entry, "other DEVICES", [lamp.id])
    assert result["errors"] == {"name": "name_exists"}
    assert await _add(hass, config_entry, "Garden", [])
    result = await _add(hass, config_entry, "garden", [lamp.id])
    assert result["errors"] == {"name": "name_exists"}
    # Its own name is no other group's.
    garden = _own(config_entry)["Garden"]
    result = await _reconfigure(hass, config_entry, garden.subentry_id)
    assert result["type"] is FlowResultType.ABORT
    result = await _reconfigure(
        hass, config_entry, garden.subentry_id, name="Other devices"
    )
    assert result["errors"] == {"name": "name_exists"}
    assert set(_own(config_entry)) == {"Garden"}


@pytest.mark.parametrize(
    "name", ["Schlösser", "schlösser", "LOCKS", "wlan", "Wi-Fi", "  Andere Geräte "]
)
def test_the_name_of_an_automatic_group_is_taken_in_both_languages(name: str) -> None:
    # No automatic group has a subentry here: the names come from the tables.
    entry = SimpleNamespace(subentries={})
    assert group_edit.name_error(entry, name.strip(), None) == group_edit.NAME_EXISTS
    assert group_edit.name_error(entry, "Garden", None) is None


async def test_a_device_chosen_in_a_second_group_moves(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    tv = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    await _add(hass, config_entry, "Garden", [lamp.id, tv.id], "info")
    await _add(hass, config_entry, "Porch", [lamp.id], "critical", 60)

    own = _own(config_entry)
    assert list(own["Garden"].data["devices"]) == [tv.id]
    assert list(own["Porch"].data["devices"]) == [lamp.id]
    assert _state(hass, "sensor", "garden", "devices").state == "1"
    assert _state(hass, "sensor", "porch", "devices").state == "1"
    assert _number(hass, lamp).state == "60"
    assert _select(hass, lamp).state == "default_critical"
    assert _select(hass, tv).state == "default_info"

    # The gear moves it back, renames the group and its device.
    result = await _reconfigure(
        hass,
        config_entry,
        own["Garden"].subentry_id,
        name="Back garden",
        devices=[tv.id, lamp.id],
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    own = _own(config_entry)
    assert set(own) == {"Back garden", "Porch"}
    assert list(own["Porch"].data["devices"]) == []
    assert _select(hass, lamp).state == "default_info"
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, own["Back garden"].subentry_id), config_entry.entry_id
    )
    assert device.name == "Back garden"


async def test_the_gear_of_an_automatic_group(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    coordinator = await _setup(hass, config_entry)
    reloads = _no_reload(hass)
    locks = _group_ids(config_entry)["locks"]

    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "group"),
        context={"source": "reconfigure", "subentry_id": locks},
    )
    # Level and waiting time only, as its page shows them.
    fields = {key.schema for key in result["data_schema"].schema}
    assert fields == {"when_offline", "offline_after"}
    result = await _reconfigure(hass, config_entry, locks, when_offline="info")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert _state(hass, "select", "locks", "when_offline").state == "info"
    assert _number(hass, lock).state == "15"
    assert config_entry.subentries[locks].title == "Locks"
    assert dict(config_entry.subentries[locks].data) == {"key": "locks"}

    await _reconfigure(hass, config_entry, locks, offline_after=5)
    assert _number(hass, lock).state == "5"
    # The default option takes the level back, the waiting time stays.
    await _reconfigure(hass, config_entry, locks, when_offline="default_critical")
    response = await _call(hass, "get_settings")
    assert [
        (c["scope"], c.get("level"), c.get("after")) for c in response["checks"]
    ] == [("group", None, 5)]

    await hass.async_block_till_done()
    assert reloads == []
    assert config_entry.runtime_data.coordinator is coordinator


async def test_a_deleted_group_gives_its_devices_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    coordinator = await _setup(hass, config_entry)
    await _add(hass, config_entry, "Garden", [lamp.id], "critical", 60)
    garden = _own(config_entry)["Garden"].subentry_id
    assert _number(hass, lamp).state == "60"

    hass.config_entries.async_remove_subentry(config_entry, garden)
    await hass.async_block_till_done()
    assert config_entry.runtime_data.coordinator is coordinator
    assert _number(hass, lamp).state == "720"
    assert _select(hass, lamp).state == "default_daily"
    assert _state(hass, "sensor", "other", "devices").state == "1"
    assert (await _call(hass, "get_settings"))["checks"] == []
    assert hass.states.get("select.dead_parrot_garden_when_offline") is None
    assert (
        dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, garden), config_entry.entry_id
        )
        is None
    )

    # Over a reload the group stays gone, the automatic one is there.
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _own(config_entry) == {}
    assert _number(hass, lamp).state == "720"


async def test_a_group_holds_its_devices_over_a_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    await _add(hass, config_entry, "Garden", [lamp.id], "info", 30)
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _select(hass, lamp).state == "default_info"
    assert _number(hass, lamp).state == "30"
    assert _state(hass, "select", "garden", "when_offline").state == "info"


async def test_a_group_follows_a_deleted_device_and_a_new_main_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "hue", (LIGHT, LIGHT), mac=MAC))
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (LIGHT,), mac=MAC))
    tv = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    await _add(hass, config_entry, "Garden", [main.id, tv.id], "info", 30)
    assert _select(hass, main).state == "default_info"

    # The main entry is deleted: the device goes on with the other one, and
    # stays in the group, as its settings do (#59).
    dr.async_get(hass).async_remove_device(main.id)
    await _at(hass, freezer, timedelta(seconds=10))
    assert list(_own(config_entry)["Garden"].data["devices"]) == [other.id, tv.id]
    assert _select(hass, other).state == "default_info"
    assert _number(hass, other).state == "30"

    # A deleted device leaves the group.
    dr.async_get(hass).async_remove_device(tv.id)
    await _at(hass, freezer, timedelta(seconds=20))
    assert list(_own(config_entry)["Garden"].data["devices"]) == [other.id]
    assert _state(hass, "sensor", "garden", "devices").state == "1"


async def test_changing_groups_sends_nothing_again(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    coordinator = await _setup(hass, config_entry)
    # After the quiet 10 minutes.
    await _at(hass, freezer, timedelta(minutes=11))
    grace_end = coordinator.grace_end
    reloads = _no_reload(hass)
    _set_all(hass, lock, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=27))
    # The critical message keeps its 30 second bundle.
    await _at(hass, freezer, timedelta(minutes=28))
    assert _health(hass, lock).state == "critical"
    sent = len(phone)
    assert sent == 1
    since = _since(hass, lock)

    # Added to a group of one's own that is as critical, changed, deleted.
    await _add(hass, config_entry, "Front door", [lock.id], "critical")
    await _at(hass, freezer, timedelta(minutes=29))
    assert _health(hass, lock).state == "critical"
    front = _own(config_entry)["Front door"].subentry_id
    await _reconfigure(hass, config_entry, front, name="Doors", offline_after=10)
    await _at(hass, freezer, timedelta(minutes=30))
    hass.config_entries.async_remove_subentry(config_entry, front)
    await _at(hass, freezer, timedelta(minutes=31))
    await _at(hass, freezer, timedelta(minutes=33))

    assert _health(hass, lock).state == "critical"
    assert _since(hass, lock) == since
    assert len(phone) == sent
    assert reloads == []
    assert coordinator.grace_end == grace_end


async def test_no_group_while_dead_parrot_is_not_loaded(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    result = await hass.config_entries.subentries.async_init(
        (config_entry.entry_id, "group"), context={"source": "user"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"
