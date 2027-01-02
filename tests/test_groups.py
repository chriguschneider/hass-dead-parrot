"""Automatic groups of devices, each with its own page below the Dead Parrot
device (ADR-0010, #84)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.auth.models import User
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.store import SETTINGS_KEY, SETTINGS_VERSION

from .helpers import add_device
from .test_battery_fault import _ids
from .test_device_page import LIGHT, LOCK, _call, _choose, _select
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _set_all,
    _setup,
    _since,
    _unmark_sources,
)
from .test_no_false_all_clear import DISK, PERCENT
from .test_notify import PHONE, _options, _phone, _with
from .test_offline_after import _number
from .test_own_checks import SERVICE, _named, _until


def _group_ids(entry: MockConfigEntry) -> dict[str, str]:
    return {
        s.data["key"]: s.subentry_id
        for s in entry.subentries.values()
        if s.subentry_type == "group"
    }


def _state(hass: HomeAssistant, domain: str, group: str, key: str):
    return hass.states.get(f"{domain}.dead_parrot_{group}_{key}")


async def _choose_group(hass: HomeAssistant, group: str, option: str, **more) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": f"select.dead_parrot_{group}_when_offline", "option": option},
        blocking=True,
        **more,
    )


async def _set_group(hass: HomeAssistant, group: str, value: float, **more) -> None:
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": f"number.dead_parrot_{group}_offline_after", "value": value},
        blocking=True,
        **more,
    )


def _house(hass: HomeAssistant) -> dict[str, dr.DeviceEntry]:
    return {
        "lamp": _loaded(hass, add_device(hass, "hue", (LIGHT,))),
        "lock": _loaded(hass, add_device(hass, "shelly", (LOCK,))),
        "tv": _loaded(hass, add_device(hass, "cast", (("media_player", None),))),
        # A cat flap with a lock is a pet's device.
        "flap": _loaded(hass, add_device(hass, "surepetcare", (LOCK,))),
    }


async def test_a_page_for_every_group_with_a_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    freezer.move_to(T0)
    caplog.set_level(logging.WARNING)
    _house(hass)
    coordinator = await _setup(hass, config_entry)

    ids = _group_ids(config_entry)
    assert set(ids) == {"other", "locks", "often_off", "pets"}
    # Creating them did not reload the entry.
    assert config_entry.runtime_data.coordinator is coordinator
    assert {s.title for s in config_entry.subentries.values()} == {
        "Other devices",
        "Locks",
        "Often off",
        "Pets",
    }

    dev_reg = dr.async_get(hass)
    main = dev_reg.async_get_device_by_identifier(
        (DOMAIN, config_entry.entry_id), config_entry.entry_id
    )
    ent_reg = er.async_get(hass)
    for key, subentry_id in ids.items():
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, subentry_id), config_entry.entry_id
        )
        assert device is not None
        assert device.via_device_id == main.id
        assert device.entry_type is dr.DeviceEntryType.SERVICE
        for domain, name, category in (
            ("select", "when_offline", "config"),
            ("number", "offline_after", "config"),
            ("sensor", "devices", "diagnostic"),
        ):
            entity = ent_reg.async_get(f"{domain}.dead_parrot_{key}_{name}")
            assert entity is not None
            assert entity.device_id == device.id
            assert entity.config_subentry_id == subentry_id
            assert entity.entity_category == category

    assert _state(hass, "select", "locks", "when_offline").state == "default_critical"
    assert _state(hass, "select", "locks", "when_offline").attributes["after"] == 15
    assert _state(hass, "number", "locks", "offline_after").state == "15"
    assert _state(hass, "select", "pets", "when_offline").state == "default_daily"
    assert _state(hass, "number", "pets", "offline_after").state == "60"
    assert _state(hass, "select", "often_off", "when_offline").state == "default_off"
    assert _state(hass, "number", "often_off", "offline_after").state == "720"
    assert _state(hass, "select", "other", "when_offline").attributes["options"] == [
        "default_daily",
        "critical",
        "daily",
        "info",
        "off",
    ]
    # Dead Parrot's own devices are neither watched nor counted.
    for key in ids:
        assert _state(hass, "sensor", key, "devices").state == "1"
    assert (
        set(coordinator.devices.raw)
        & {
            d.id
            for d in dr.async_entries_for_config_entry(dev_reg, config_entry.entry_id)
        }
        == set()
    )

    # No deprecation, also not for `via_device`.
    assert not [
        r.getMessage()
        for r in caplog.records
        if r.levelno >= logging.WARNING
        and any(
            word in r.getMessage()
            for word in ("deprecat", "via_device", "stop working")
        )
    ]


async def test_a_group_changes_its_devices_without_a_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    house = _house(hass)
    lamp, tv = house["lamp"], house["tv"]
    coordinator = await _setup(hass, config_entry)
    grace_end = coordinator.grace_end
    reloads: list[None] = []
    original = hass.config_entries.async_reload

    async def _reload(entry_id: str) -> bool:
        reloads.append(None)
        return await original(entry_id)

    hass.config_entries.async_reload = _reload  # type: ignore[method-assign]

    # Critical for the group, without a waiting time: at most 15 minutes.
    await _choose_group(hass, "other", "critical")
    assert _state(hass, "select", "other", "when_offline").state == "critical"
    assert _state(hass, "number", "other", "offline_after").state == "15"
    assert _number(hass, lamp).state == "15"
    # The default option of the device names the level of its group.
    assert _select(hass, lamp).state == "default_critical"
    assert _select(hass, lamp).attributes["options"][0] == "default_critical"

    # A waiting time of the group wins over critical.
    await _set_group(hass, "other", 60)
    assert _number(hass, lamp).state == "60"
    assert _state(hass, "select", "other", "when_offline").attributes["after"] == 60

    # A setting of the device wins over its group.
    await _choose(hass, lamp, "info")
    assert _select(hass, lamp).state == "info"
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=30)
    assert _number(hass, lamp).state == "30"
    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    assert _number(hass, lamp).state == "60"

    # A TV is checked once its group has a level, after its group's 12 hours.
    assert _number(hass, tv).state == STATE_UNAVAILABLE
    await _choose_group(hass, "often_off", "daily")
    assert _number(hass, tv).state == "720"
    assert _select(hass, tv).state == "default_daily"

    # The default option takes back level and waiting time of the group.
    await _choose_group(hass, "other", "default_daily")
    assert _number(hass, lamp).state == "720"
    assert _select(hass, lamp).state == "default_daily"

    await hass.async_block_till_done()
    assert reloads == []
    assert config_entry.runtime_data.coordinator is coordinator
    assert coordinator.grace_end == grace_end


async def test_critical_for_the_group_reports_after_15_minutes(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    await _choose_group(hass, "other", "critical")
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=14))
    assert _health(hass, lamp).state == "ok"
    await _at(hass, freezer, timedelta(minutes=16))
    assert _health(hass, lamp).state == "critical"
    assert _since(hass, lamp) == T0
    assert _health(hass, lamp).attributes["checks"]["offline"]["adjusted"] is True


async def _server_and_lamp(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> tuple[dr.DeviceEntry, dr.DeviceEntry, list]:
    phone = _phone(hass)
    server = _named(
        hass,
        _loaded(hass, add_device(hass, "systemmonitor", (DISK,), entry_type=SERVICE)),
        "Server",
    )
    (disk,) = _ids(hass, server)
    hass.states.async_set(disk, "50", PERCENT)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _with(hass, config_entry, _options(PHONE))
    return server, lamp, phone


@pytest.mark.parametrize("target", [{"group_id": "other"}, {}])
async def test_a_level_for_a_group_or_all_does_not_reach_a_service(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, target
) -> None:
    freezer.move_to(T0)
    server, lamp, phone = await _server_and_lamp(hass, config_entry)
    assert "server" not in _group_ids(config_entry)
    await _call(hass, "set_check", check="offline", level="critical", **target)

    assert set(_health(hass, server).attributes["checks"]) == {"value:disk"}
    assert _select(hass, server).state == "default_off"
    assert _select(hass, server).attributes["options"][0] == "default_off"
    assert _select(hass, lamp).state == "default_critical"
    assert _health(hass, lamp).attributes["checks"]["offline"]["adjusted"] is True
    _set_all(hass, server, STATE_UNAVAILABLE)
    await _until(hass, freezer, timedelta(minutes=21))
    assert set(_health(hass, server).attributes["checks"]) == {"value:disk"}
    assert phone == []


@pytest.mark.parametrize("target", [{"group_id": "other"}, {}])
async def test_a_waiting_time_alone_needs_a_level_of_the_service_itself(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, target
) -> None:
    freezer.move_to(T0)
    server, lamp, _ = await _server_and_lamp(hass, config_entry)
    await _call(hass, "set_check", check="offline", level="critical", **target)

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "set_check", check="offline", device_id=server.id, after=5)
    assert err.value.translation_key == "needs_level"
    assert len((await _call(hass, "get_settings"))["checks"]) == 1
    # A normal device in the same group takes the level of its group.
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=5)

    await _call(
        hass, "set_check", check="offline", device_id=server.id, level="info", after=5
    )
    assert _select(hass, server).state == "info"
    assert _number(hass, server).state == "5"
    await _call(hass, "set_check", check="offline", device_id=server.id, after=30)
    assert _number(hass, server).state == "30"
    assert _select(hass, server).state == "info"


async def test_a_level_for_the_service_itself_switches_offline_on(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    server, _, phone = await _server_and_lamp(hass, config_entry)
    await _call(
        hass, "set_check", check="offline", device_id=server.id, level="critical"
    )
    offline = _health(hass, server).attributes["checks"]["offline"]
    assert offline["adjusted"] is True
    _set_all(hass, server, STATE_UNAVAILABLE)
    await _until(hass, freezer, timedelta(minutes=21))
    assert _health(hass, server).attributes["checks"]["offline"]["level"] == "critical"
    assert [call.data["title"] for call in phone] == ["Server"]


async def test_the_actions_know_the_group(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    house = _house(hass)
    await _setup(hass, config_entry)
    ids = _group_ids(config_entry)

    # By its key or by the id of its subentry.
    await _call(hass, "set_check", check="offline", group_id="locks", after=5)
    await _call(hass, "set_check", check="offline", group_id=ids["locks"], level="info")
    assert _state(hass, "select", "locks", "when_offline").state == "info"
    assert _number(hass, house["lock"]).state == "5"
    response = await _call(hass, "get_settings")
    assert response["checks"] == [
        {
            "check": "offline",
            "scope": "group",
            "group_id": ids["locks"],
            "group": "locks",
            "name": "Locks",
            "level": "info",
            "after": 5,
            "default": {"level": "critical", "after": 15},
        }
    ]

    for data in (
        {"check": "battery", "group_id": "locks", "level": "info"},
        {"check": "offline", "group_id": "nowhere", "level": "info"},
        {"check": "offline", "group_id": "locks", "device_id": "x", "level": "info"},
    ):
        with pytest.raises((ServiceValidationError, vol.Invalid)):
            await _call(hass, "set_check", **data)

    await _call(hass, "reset_check", check="offline", group_id="locks")
    assert (await _call(hass, "get_settings"))["checks"] == []
    assert _number(hass, house["lock"]).state == "15"


async def test_only_administrators_and_whole_minutes(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    context = Context(user_id=hass_read_only_user.id)
    with pytest.raises(Unauthorized):
        await _choose_group(hass, "other", "critical", context=context)
    with pytest.raises(Unauthorized):
        await _set_group(hass, "other", 60, context=context)
    with pytest.raises(ServiceValidationError):
        await _set_group(hass, "other", 2.5)
    assert _state(hass, "number", "other", "offline_after").state == "720"


async def test_a_deleted_group_comes_back_at_the_next_setup(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    house = _house(hass)
    coordinator = await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", group_id="locks", after=5)
    assert _number(hass, house["lock"]).state == "5"

    old = _group_ids(config_entry)["locks"]
    hass.config_entries.async_remove_subentry(config_entry, old)
    await hass.async_block_till_done()
    # No reload; its devices are back on the defaults, its setting is gone.
    assert config_entry.runtime_data.coordinator is coordinator
    assert _number(hass, house["lock"]).state == "15"
    assert (await _call(hass, "get_settings"))["checks"] == []
    assert hass.states.get("select.dead_parrot_locks_when_offline") is None
    # Not again while this setup runs.
    await _at(hass, freezer, timedelta(minutes=10))
    assert "locks" not in _group_ids(config_entry)

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    new = _group_ids(config_entry)["locks"]
    assert new != old
    assert _state(hass, "select", "locks", "when_offline").state == "default_critical"


async def test_a_new_kind_of_device_gets_its_group_without_a_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    coordinator = await _setup(hass, config_entry)
    assert set(_group_ids(config_entry)) == {"other"}

    _loaded(hass, add_device(hass, "zwave_js", (LIGHT,)))
    await _at(hass, freezer, timedelta(minutes=1))
    assert set(_group_ids(config_entry)) == {"other", "zwave"}
    assert config_entry.runtime_data.coordinator is coordinator
    assert _state(hass, "sensor", "zwave", "devices").state == "1"


async def test_settings_of_beta_2_load_unchanged_and_win(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    freezer,
) -> None:
    freezer.move_to(T0)
    house = _house(hass)
    lamp, lock = house["lamp"], house["lock"]
    # As 0.1.0-beta.2 stored them: no group yet.
    stored = {
        "checks": [
            {"check": "offline", "scope": "all", "id": None, "after": 240},
            {"check": "offline", "scope": "device", "id": lamp.id, "level": "info"},
        ],
        "mutes": [],
    }
    hass_storage[SETTINGS_KEY] = {
        "version": SETTINGS_VERSION,
        "minor_version": 1,
        "key": SETTINGS_KEY,
        "data": stored,
    }
    await _setup(hass, config_entry)

    assert _select(hass, lamp).state == "info"
    assert _number(hass, lamp).state == "240"
    # All devices over the table of the group.
    assert _number(hass, lock).state == "240"
    assert _state(hass, "number", "locks", "offline_after").state == "240"
    # The device over its group.
    await _call(hass, "set_check", check="offline", group_id="other", level="critical")
    assert _select(hass, lamp).state == "info"
    # The group over all devices.
    await _call(hass, "set_check", check="offline", group_id="locks", after=10)
    assert _number(hass, lock).state == "10"
    await hass.async_block_till_done()
    saved = hass_storage[SETTINGS_KEY]["data"]["checks"]
    checks = {(c["scope"], c.get("id")): c for c in saved}
    assert checks[("all", None)] == stored["checks"][0]
    assert checks[("device", lamp.id)] == stored["checks"][1]
