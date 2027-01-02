"""The level of `offline` and a mute on the device page (#73, ADR-0009).

Time is frozen; the minute timer and the registry debouncer are fired by
moving the clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.auth.models import User
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES, DOMAIN
from custom_components.dead_parrot.store import SETTINGS_KEY

from .helpers import add_device
from .test_battery_fault import BATTERY, _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    MAC,
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _offline,
    _restart,
    _set_all,
    _setup,
    _since,
    _unmark_sources,
)

LIGHT = ("light", None)
LOCK = ("lock", None)


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(
        DOMAIN,
        service,
        data,
        blocking=True,
        return_response=service in ("get_settings", "get_devices"),
    )


def _entity_id(hass: HomeAssistant, domain: str, device: dr.DeviceEntry) -> str | None:
    key = "when_offline" if domain == "select" else "muted"
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{device.id}_{key}")


def _select(hass: HomeAssistant, device: dr.DeviceEntry):
    entity_id = _entity_id(hass, "select", device)
    assert entity_id is not None
    return hass.states.get(entity_id)


def _switch(hass: HomeAssistant, device: dr.DeviceEntry):
    entity_id = _entity_id(hass, "switch", device)
    assert entity_id is not None
    return hass.states.get(entity_id)


async def _choose(hass: HomeAssistant, device: dr.DeviceEntry, option: str) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": _select(hass, device).entity_id, "option": option},
        blocking=True,
    )


async def _turn(hass: HomeAssistant, device: dr.DeviceEntry, on: bool) -> None:
    await hass.services.async_call(
        "switch",
        "turn_on" if on else "turn_off",
        {"entity_id": _switch(hass, device).entity_id},
        blocking=True,
    )


def _device_of(response: Any, device: dr.DeviceEntry) -> dict[str, Any]:
    return next(d for d in response["devices"] if d["device_id"] == device.id)


async def test_entity_ids_names_and_category(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.config.language = "de"
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    dr.async_get(hass).async_update_device(lamp.id, name_by_user="Garden lamp")
    await _setup(hass, config_entry)

    select = _select(hass, lamp)
    switch = _switch(hass, lamp)
    # English in every language (#62), the names translated.
    assert select.entity_id == "select.garden_lamp_when_offline"
    assert switch.entity_id == "switch.garden_lamp_muted"
    assert select.attributes["friendly_name"] == "Garden lamp Wenn offline"
    assert switch.attributes["friendly_name"] == "Garden lamp Stummgeschaltet"
    registry = er.async_get(hass)
    for entity_id in (select.entity_id, switch.entity_id):
        entry = registry.async_get(entity_id)
        assert entry.entity_category == "config"
        assert entry.device_id == lamp.id


async def test_the_default_is_shown_and_followed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    # With a battery: a device whose only check is off has no Health.
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT, BATTERY)))
    hass.states.async_set(_ids(hass, lamp)[1], "50")
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    tv = _loaded(hass, add_device(hass, "cast", (("media_player", None), BATTERY)))
    hass.states.async_set(_ids(hass, tv)[1], "50")
    await _setup(hass, config_entry)

    select = _select(hass, lamp)
    assert select.state == "default_daily"
    assert select.attributes["options"] == [
        "default_daily",
        "critical",
        "daily",
        "info",
        "off",
    ]
    assert select.attributes["after"] == 720
    assert _select(hass, lock).state == "default_critical"
    assert _select(hass, lock).attributes["after"] == 15
    # Not checked by default: the default is off, without a waiting time.
    assert _select(hass, tv).state == "default_off"
    assert _select(hass, tv).attributes["after"] is None

    # A setting for all devices is the default now; the options follow.
    await _call(hass, "set_check", check="offline", level="info")
    select = _select(hass, lamp)
    assert select.state == "default_info"
    assert select.attributes["options"][0] == "default_info"
    assert _select(hass, tv).state == "default_info"
    assert _select(hass, tv).attributes["after"] == 720
    await _call(hass, "set_check", check="offline", level="off")
    assert _select(hass, lamp).state == "default_off"
    assert _select(hass, lamp).attributes["after"] is None
    await _call(hass, "reset_check", check="offline")
    assert _select(hass, lamp).state == "default_daily"


async def test_a_level_set_and_taken_back_during_an_outage(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT, BATTERY)))
    battery = _ids(hass, lamp)[1]
    hass.states.async_set(battery, "50")
    await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=60)
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=2))
    assert _health(hass, lamp).state == "daily"
    assert _select(hass, lamp).attributes["after"] == 60

    await _choose(hass, lamp, "critical")
    assert _select(hass, lamp).state == "critical"
    assert _health(hass, lamp).state == "critical"
    assert _since(hass, lamp) == T0
    settings = await _call(hass, "get_settings")
    assert [
        {k: c[k] for k in ("check", "scope", "device_id", "level", "after")}
        for c in settings["checks"]
    ] == [
        {
            "check": "offline",
            "scope": "device",
            "device_id": lamp.id,
            "level": "critical",
            "after": 60,
        }
    ]

    # The default takes back level and waiting time (ADR-0010 section 4);
    # `urgent` stays. Two hours are within the 12 of the default.
    await _call(hass, "set_check", check="offline", device_id=lamp.id, urgent=True)
    await _choose(hass, lamp, "default_daily")
    assert _select(hass, lamp).state == "default_daily"
    assert _health(hass, lamp).state == "ok"
    assert _select(hass, lamp).attributes["after"] == 720
    settings = await _call(hass, "get_settings")
    assert [
        (c["check"], c.get("level"), c.get("after"), c.get("urgent"))
        for c in settings["checks"]
    ] == [("offline", None, None, True)]
    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=60)

    # Off is the check switched off; a level given alone leaves nothing else.
    await _choose(hass, lamp, "off")
    assert "offline" not in _health(hass, lamp).attributes["checks"]
    assert _select(hass, lamp).attributes["after"] is None
    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    await _choose(hass, lamp, "info")
    await _choose(hass, lamp, "default_daily")
    assert (await _call(hass, "get_settings"))["checks"] == []


async def test_action_and_entity_agree(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)

    await _call(hass, "set_check", check="offline", device_id=lamp.id, level="info")
    assert _select(hass, lamp).state == "info"
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=30)
    assert _select(hass, lamp).attributes["after"] == 30
    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    assert _select(hass, lamp).state == "default_daily"

    # A mute with a date shows, with its end; one of a single check does not.
    until = T0 + timedelta(days=2)
    await _call(hass, "mute", device_id=lamp.id, check="offline", until=until)
    assert _switch(hass, lamp).state == "off"
    await _call(hass, "mute", device_id=lamp.id, until=until)
    switch = _switch(hass, lamp)
    assert switch.state == "on"
    assert datetime.fromisoformat(switch.attributes["until"]) == until

    # Off ends the mute of the device only.
    await _turn(hass, lamp, False)
    assert _switch(hass, lamp).state == "off"
    assert _switch(hass, lamp).attributes["until"] is None
    settings = await _call(hass, "get_settings")
    assert [(m["device_id"], m["check"]) for m in settings["mutes"]] == [
        (lamp.id, "offline")
    ]

    # A dated mute ends by itself, within a minute.
    await _call(hass, "mute", device_id=lamp.id, until=T0 + timedelta(hours=1))
    assert _switch(hass, lamp).state == "on"
    await _at(hass, freezer, timedelta(hours=1, minutes=1))
    assert _switch(hass, lamp).state == "off"


async def test_a_mute_without_an_end_over_a_restart(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    other = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=13))
    assert hass.states.get(HOUSE).state == "daily"

    await _turn(hass, lamp, True)

    def _muted() -> None:
        switch = _switch(hass, lamp)
        assert switch.state == "on"
        assert switch.attributes["until"] is None
        health = _health(hass, lamp)
        assert health.state == "daily"
        assert health.attributes["muted_until"] is None
        assert _offline(hass, lamp)["muted_until"] is None
        house = hass.states.get(HOUSE)
        assert house.state == "ok"
        assert house.attributes["muted"] == 1

    _muted()
    await config_entry.runtime_data.coordinator.async_save_now()
    assert hass_storage[SETTINGS_KEY]["data"]["mutes"] == [
        {"device": lamp.id, "check": None, "until": None}
    ]
    await _restart(hass, config_entry, freezer, timedelta(days=400))
    await _at(hass, freezer, timedelta(days=400, minutes=11))
    _muted()

    devices = await _call(hass, "get_devices")
    assert {
        k: _device_of(devices, lamp)[k] for k in ("muted", "muted_until")
    } == {"muted": True, "muted_until": None}
    assert {
        k: _device_of(devices, other)[k] for k in ("muted", "muted_until")
    } == {"muted": False, "muted_until": None}
    settings = await _call(hass, "get_settings")
    assert [(m["device_id"], m["check"], m["until"]) for m in settings["mutes"]] == [
        (lamp.id, None, None)
    ]

    await _turn(hass, lamp, False)
    assert _switch(hass, lamp).state == "off"
    assert "muted_until" not in _health(hass, lamp).attributes
    assert hass.states.get(HOUSE).state == "daily"


async def test_mute_without_until_is_until_unmuted(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)

    await _call(hass, "mute", device_id=lamp.id)
    assert _switch(hass, lamp).state == "on"
    await _call(hass, "mute", device_id=lamp.id, check="offline")
    assert _offline(hass, lamp)["muted_until"] is None
    await _call(hass, "unmute", device_id=lamp.id)
    assert _switch(hass, lamp).state == "off"
    assert "muted_until" not in _offline(hass, lamp)


async def test_old_settings_store_loads_unchanged(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    until = T0 + timedelta(days=3)
    old = {
        "checks": [
            {"check": "offline", "scope": "device", "id": lamp.id, "after": 60}
        ],
        "mutes": [{"device": lamp.id, "check": None, "until": until.isoformat()}],
    }
    hass_storage[SETTINGS_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": SETTINGS_KEY,
        "data": old,
    }
    coordinator = await _setup(hass, config_entry)

    assert _select(hass, lamp).state == "default_daily"
    assert _select(hass, lamp).attributes["after"] == 60
    switch = _switch(hass, lamp)
    assert switch.state == "on"
    assert datetime.fromisoformat(switch.attributes["until"]) == until
    await coordinator.async_save_now()
    assert hass_storage[SETTINGS_KEY]["data"] == old


async def test_only_administrators(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    hass_admin_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    calls = (
        ("select", "select_option", _select(hass, lamp).entity_id, {"option": "info"}),
        ("switch", "turn_on", _switch(hass, lamp).entity_id, {}),
        ("switch", "turn_off", _switch(hass, lamp).entity_id, {}),
    )
    for domain, service, entity_id, data in calls:
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                domain,
                service,
                {"entity_id": entity_id} | data,
                blocking=True,
                context=Context(user_id=hass_read_only_user.id),
            )
    assert _select(hass, lamp).state == "default_daily"
    assert _switch(hass, lamp).state == "off"

    for domain, service, entity_id, data in calls[:2]:
        await hass.services.async_call(
            domain,
            service,
            {"entity_id": entity_id} | data,
            blocking=True,
            context=Context(user_id=hass_admin_user.id),
        )
    assert _select(hass, lamp).state == "info"
    assert _switch(hass, lamp).state == "on"


async def test_they_move_with_a_new_main_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "hue", (LIGHT, LIGHT), mac=MAC))
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (LIGHT,), mac=MAC))
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    await _choose(hass, main, "critical")
    await _turn(hass, main, True)
    assert _entity_id(hass, "select", other) is None
    assert _entity_id(hass, "switch", other) is None

    dr.async_get(hass).async_remove_device(main.id)
    await _at(hass, freezer, timedelta(seconds=10))

    assert _entity_id(hass, "select", main) is None
    assert _entity_id(hass, "switch", main) is None
    assert _select(hass, other).state == "critical"
    assert _switch(hass, other).state == "on"
    assert _switch(hass, other).attributes["until"] is None


async def test_a_main_entry_with_a_sensor_hands_them_on_cleanly(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """A removed sensor starts a run of the coordinator at once, while Home
    Assistant is still taking the entries of the removed device off it; the
    controls of that device must not be removed before they have handled it
    (#74). Before, Home Assistant failed an assertion in the entity."""
    freezer.move_to(T0)
    main = _loaded(
        hass, add_device(hass, "hue", (LIGHT, LIGHT, ("sensor", None)), mac=MAC)
    )
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (LIGHT,), mac=MAC))
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    await _choose(hass, main, "critical")

    dr.async_get(hass).async_remove_device(main.id)
    await _at(hass, freezer, timedelta(seconds=10))

    assert _entity_id(hass, "select", main) is None
    assert _entity_id(hass, "switch", main) is None
    assert _select(hass, other).state == "critical"


async def test_they_go_with_a_device_left_out(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    other = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    assert _entity_id(hass, "select", lamp) is not None

    hass.config_entries.async_update_entry(
        config_entry, options={CONF_EXCLUDED_DEVICES: [lamp.id]}
    )
    await hass.async_block_till_done()

    assert _health_id(hass, lamp) is None
    assert _entity_id(hass, "select", lamp) is None
    assert _entity_id(hass, "switch", lamp) is None
    assert _select(hass, other).state == "default_daily"
    assert _switch(hass, other).state == "off"


async def test_a_device_whose_only_check_is_off_keeps_the_select(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Without a check there is no Health and nothing to mute, but the
    select stays, so the check can be switched on where it was switched off
    (#77)."""
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)

    await _choose(hass, lamp, "off")
    assert _health_id(hass, lamp) is None
    assert _entity_id(hass, "switch", lamp) is None
    select = _select(hass, lamp)
    assert select.state == "off"
    assert select.attributes["options"][0] == "default_daily"
    assert select.attributes["after"] is None

    # The default brings the check back, and Health and the switch with it.
    await _choose(hass, lamp, "default_daily")
    assert _select(hass, lamp).state == "default_daily"
    assert _health(hass, lamp).state == "ok"
    assert _switch(hass, lamp).state == "off"
    assert (await _call(hass, "get_settings"))["checks"] == []

    # The action does the same.
    await _choose(hass, lamp, "off")
    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    assert _select(hass, lamp).state == "default_daily"
    assert _switch(hass, lamp).state == "off"


async def test_off_and_back_over_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    await _choose(hass, lamp, "off")

    await _restart(hass, config_entry, freezer, timedelta(days=1))
    await _at(hass, freezer, timedelta(days=1, minutes=11))
    assert _health_id(hass, lamp) is None
    assert _entity_id(hass, "switch", lamp) is None
    assert _select(hass, lamp).state == "off"

    await _choose(hass, lamp, "default_daily")
    assert _health(hass, lamp).state == "ok"
    assert _switch(hass, lamp).state == "off"
    assert _select(hass, lamp).attributes["after"] == 720


async def test_a_device_not_checked_by_default_is_switched_on_from_the_select(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    # Without a battery a TV has no check at all, and so no Health.
    tv = _loaded(hass, add_device(hass, "cast", (("media_player", None),)))
    await _setup(hass, config_entry)
    assert _health_id(hass, tv) is None
    assert _entity_id(hass, "switch", tv) is None
    select = _select(hass, tv)
    assert select.state == "default_off"
    assert select.attributes["options"][0] == "default_off"

    await _choose(hass, tv, "critical")
    assert _select(hass, tv).state == "critical"
    assert _select(hass, tv).attributes["after"] is not None
    assert _health(hass, tv).state == "ok"
    assert _switch(hass, tv).state == "off"

    # Back to the default: off again, the select stays alone.
    await _choose(hass, tv, "default_off")
    assert _health_id(hass, tv) is None
    assert _entity_id(hass, "switch", tv) is None
    assert _select(hass, tv).state == "default_off"


async def test_a_left_out_device_has_no_select_even_without_health(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    tv = _loaded(hass, add_device(hass, "cast", (("media_player", None),)))
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    await _choose(hass, lamp, "off")
    assert _entity_id(hass, "select", tv) is not None

    hass.config_entries.async_update_entry(
        config_entry, options={CONF_EXCLUDED_DEVICES: [tv.id, lamp.id]}
    )
    await hass.async_block_till_done()

    for device in (tv, lamp):
        assert _health_id(hass, device) is None
        assert _entity_id(hass, "select", device) is None
        assert _entity_id(hass, "switch", device) is None
