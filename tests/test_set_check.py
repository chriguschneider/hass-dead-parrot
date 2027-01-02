"""Changing checks per sensor, device or for all, and muting them (#50).

Time is frozen; the minute timer and the registry debouncer are fired by
moving the clock.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.auth.models import User
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.store import SETTINGS_KEY

from .helpers import add_device, add_signal_sensor, device_entities, mark_loaded
from .test_battery_fault import BATTERY, PROBLEM, _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _offline,
    _restart,
    _set_all,
    _setup,
    _unmark_sources,
)

LOCK = ("lock", None)
LIGHT = ("light", None)


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(
        DOMAIN,
        service,
        data,
        blocking=True,
        return_response=service in ("get_settings", "set_own_check"),
    )


def _checks(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"]


async def test_a_device_that_may_be_off_for_two_days(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    other = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    _set_all(hass, other, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=2))

    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=2880)
    assert _offline(hass, lamp)["adjusted"] is True
    assert "adjusted" not in _offline(hass, other)
    await _at(hass, freezer, timedelta(hours=12))
    assert _health(hass, lamp).state == "ok"
    assert _health(hass, other).state == "daily"

    # A shorter waiting time counts from the stored start: a problem at once.
    await _at(hass, freezer, timedelta(hours=13))
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=60)
    offline = _offline(hass, lamp)
    assert offline["reason"] == "gone"
    assert datetime.fromisoformat(offline["since"]) == T0
    assert _health(hass, lamp).state == "daily"

    # For all, per field: the device keeps its waiting time, the level is
    # the one for all.
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=2880)
    await _call(hass, "set_check", check="offline", level="critical")
    assert _health(hass, lamp).state == "ok"
    assert _health(hass, other).state == "critical"
    await _at(hass, freezer, timedelta(hours=48))
    assert _health(hass, lamp).state == "critical"

    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    await _call(hass, "reset_check", check="offline")
    assert _health(hass, lamp).state == "daily"
    assert "adjusted" not in _offline(hass, lamp)


async def test_switched_off_and_on(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT, BATTERY)))
    tv = _loaded(hass, add_device(hass, "cast", (("media_player", None),)))
    hass.states.async_set(_ids(hass, lamp)[1], "50")
    await _setup(hass, config_entry)
    assert _health_id(hass, tv) is None

    await _call(hass, "set_check", check="offline", level="off")
    assert set(_checks(hass, lamp)) == {"battery"}
    # Switched on again for one device, also one not checked by default:
    # it waits 12 hours.
    await _call(hass, "set_check", check="offline", device_id=lamp.id, level="info")
    await _call(hass, "set_check", check="offline", device_id=tv.id, level="info")
    assert _offline(hass, lamp)["answer"] == "ok"
    _set_all(hass, tv, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=11, minutes=59))
    assert _offline(hass, tv)["reason"] == "waiting"
    await _at(hass, freezer, timedelta(hours=12))
    assert _health(hass, tv).state == "info"

    await _call(hass, "reset_check", check="offline", device_id=tv.id)
    await _at(hass, freezer, timedelta(hours=12, minutes=1, seconds=10))
    assert _health_id(hass, tv) is None


async def test_a_fault_sensor_that_gets_a_level(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plant = _loaded(hass, add_device(hass, "zha", (PROBLEM, PROBLEM, LIGHT)))
    first, second, _ = _ids(hass, plant)
    registry = er.async_get(hass)
    names = ["fault:problem", f"fault:problem:{registry.async_get(second).id}"]
    await _setup(hass, config_entry)
    assert hass.states.get(HOUSE).attributes["unset"] == 2

    await _call(
        hass, "set_check", check="fault:problem", entity_id=first, level="daily"
    )
    checks = _checks(hass, plant)
    assert checks[names[0]]["answer"] == "ok"
    assert checks[names[0]]["adjusted"] is True
    assert checks[names[1]]["answer"] == "unset"
    assert hass.states.get(HOUSE).attributes["unset"] == 1

    hass.states.async_set(first, "on")
    await _at(hass, freezer, timedelta(minutes=4, seconds=59))
    assert _checks(hass, plant)[names[0]]["reason"] == "waiting"
    await _at(hass, freezer, timedelta(minutes=5))
    assert _health(hass, plant).state == "daily"

    # The sensor's own setting comes before the device's.
    await _call(
        hass, "set_check", check="fault:problem", device_id=plant.id, level="off"
    )
    assert set(_checks(hass, plant)) == {"offline", names[0]}
    await _call(hass, "set_check", check="fault:problem", entity_id=first, urgent=True)
    assert _checks(hass, plant)[names[0]]["urgent"] is True


async def test_battery_limits_for_all_and_dropouts(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    remote = add_device(hass, "zha", (BATTERY, LIGHT))
    hass.states.async_set(_ids(hass, remote)[0], "35")
    ap = add_device(hass, "unifi", (("sensor", "device_state"),), state="online")
    (state_id,) = device_entities(hass, ap)
    await _setup(hass, config_entry)
    assert _health(hass, remote).state == "ok"

    await _call(hass, "set_check", check="battery", limits={"daily": 20, "info": 40})
    battery = _checks(hass, remote)["battery"]
    assert battery["level"] == "info"
    assert battery["adjusted"] is True

    await _call(hass, "set_check", check="dropouts", count=2, level="daily")
    for minute in (1, 3):
        await _at(hass, freezer, timedelta(minutes=minute))
        hass.states.async_set(state_id, "disconnected")
        await _at(hass, freezer, timedelta(minutes=minute + 1))
        hass.states.async_set(state_id, "online")
    await hass.async_block_till_done()
    assert _checks(hass, ap)["dropouts"]["level"] == "daily"
    assert _health(hass, ap).state == "daily"


async def test_signal_off_leaves_the_health(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = add_signal_sensor(hass, "garden_sensor")
    mark_loaded(hass, sensor)
    hass.states.async_set(sensor.entity_id, "-50")
    device = dr.async_get(hass).async_get(sensor.device_id)
    await _setup(hass, config_entry)
    assert "signal" in _checks(hass, device)

    await _call(hass, "set_check", check="signal", device_id=device.id, level="off")
    assert set(_checks(hass, device)) == {"offline"}
    await _call(hass, "reset_check", check="signal", device_id=device.id)
    assert "signal" in _checks(hass, device)


async def test_a_muted_critical_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    door = _loaded(hass, add_device(hass, "zwave_js", (LOCK, BATTERY), state="locked"))
    lock, battery = _ids(hass, door)
    hass.states.async_set(battery, "5")
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    hass.states.async_set(lock, "jammed")
    await _at(hass, freezer, timedelta(minutes=1))
    assert _health(hass, door).state == "critical"
    assert hass.states.get(HOUSE).state == "critical"

    until = T0 + timedelta(hours=2)
    await _call(
        hass, "mute", device_id=door.id, check="fault:lock", until=until.isoformat()
    )
    # One check muted, the other still counts.
    state = _health(hass, door)
    assert state.state == "critical"
    assert "muted_until" not in state.attributes
    assert state.attributes["checks"]["fault:lock"]["muted_until"] == until.isoformat()
    assert "muted_until" not in state.attributes["checks"]["battery"]
    house = hass.states.get(HOUSE)
    assert house.state == "daily"
    assert house.attributes | {"integrations": None} == house.attributes | {
        "critical": 0,
        "daily": 1,
        "ok": 1,
        "muted": 1,
        "integrations": None,
    }

    # The whole device: its Health stays, the house leaves it out.
    await _call(hass, "mute", device_id=door.id, until=until.isoformat())
    state = _health(hass, door)
    assert state.state == "critical"
    assert state.attributes["muted_until"] == until.isoformat()
    house = hass.states.get(HOUSE)
    assert house.state == "ok"
    assert house.attributes["critical"] == 0
    assert house.attributes["daily"] == 0
    assert house.attributes["ok"] == 1
    assert house.attributes["muted"] == 1
    assert _health(hass, lamp).state == "ok"

    # It ends by itself, noticed within a minute.
    await _at(hass, freezer, timedelta(hours=2, seconds=59))
    state = _health(hass, door)
    assert "muted_until" not in state.attributes
    assert "muted_until" not in state.attributes["checks"]["fault:lock"]
    house = hass.states.get(HOUSE)
    assert house.state == "critical"
    assert house.attributes["muted"] == 0

    # `unmute` ends it earlier; without a check everything of the device.
    later = T0 + timedelta(days=2)
    await _call(hass, "mute", device_id=door.id, until=later.isoformat())
    await _call(hass, "mute", device_id=door.id, check="battery", until=later)
    await _call(hass, "unmute", device_id=door.id, check="fault:lock")
    assert hass.states.get(HOUSE).state == "ok"
    await _call(hass, "unmute", device_id=door.id)
    assert hass.states.get(HOUSE).state == "critical"


async def test_a_date_alone_is_the_start_of_that_day(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """A garden sensor muted until spring."""
    freezer.move_to(T0)
    garden = _loaded(hass, add_device(hass, "zha", (LIGHT,)))
    await _setup(hass, config_entry)
    await _call(hass, "mute", device_id=garden.id, until="2027-03-21")
    spring = datetime(2027, 3, 21, tzinfo=dt_util.get_default_time_zone())
    assert _health(hass, garden).attributes["muted_until"] == spring.isoformat()


async def test_kept_over_a_restart_and_a_rename_and_gone_with_the_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    plant = _loaded(hass, add_device(hass, "zha", (PROBLEM, LIGHT)))
    (sensor, _) = _ids(hass, plant)
    await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=2880)
    await _call(
        hass, "set_check", check="fault:problem", entity_id=sensor, level="info"
    )
    until = T0 + timedelta(days=3)
    await _call(hass, "mute", device_id=lamp.id, until=until.isoformat())

    await _restart(hass, config_entry, freezer, timedelta(hours=1))
    stored = hass_storage[SETTINGS_KEY]["data"]
    assert len(stored["checks"]) == 2
    assert len(stored["mutes"]) == 1
    assert _offline(hass, lamp)["adjusted"] is True
    assert _health(hass, lamp).attributes["muted_until"] == until.isoformat()

    # A rename keeps them.
    dr.async_get(hass).async_update_device(lamp.id, name_by_user="Garden lamp")
    er.async_get(hass).async_update_entity(
        sensor, new_entity_id="binary_sensor.garden_problem"
    )
    hass.states.async_set("binary_sensor.garden_problem", "off")
    await _at(hass, freezer, timedelta(hours=1, seconds=10))
    assert _offline(hass, lamp)["adjusted"] is True
    assert _checks(hass, plant)["fault:problem"]["answer"] == "ok"
    response = await _call(hass, "get_settings")
    names = {c["check"]: c for c in response["checks"]}
    assert names["offline"]["name"] == "Garden lamp"
    assert names["fault:problem"]["entity_id"] == "binary_sensor.garden_problem"

    # Disabled: kept. Deleted: gone at the next registry change.
    dr.async_get(hass).async_update_device(
        lamp.id, disabled_by=dr.DeviceEntryDisabler.USER
    )
    await _at(hass, freezer, timedelta(hours=1, seconds=20))
    assert len(config_entry.runtime_data.coordinator.devices.settings.checks) == 2
    er.async_get(hass).async_remove("binary_sensor.garden_problem")
    dr.async_get(hass).async_remove_device(lamp.id)
    await _at(hass, freezer, timedelta(hours=1, seconds=30))
    response = await _call(hass, "get_settings")
    assert response["checks"] == []
    assert response["mutes"] == []
    await _at(hass, freezer, timedelta(hours=1, seconds=50))
    assert hass_storage[SETTINGS_KEY]["data"] == {"checks": [], "mutes": []}


async def test_get_settings(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=2880)
    await _call(hass, "set_check", check="battery", limits={"daily": 20, "info": 40})
    until = T0 + timedelta(days=1)
    await _call(hass, "mute", device_id=lamp.id, until=until.isoformat())

    response = await _call(hass, "get_settings")
    assert response["checks"] == [
        {
            "check": "battery",
            "scope": "all",
            "limits": {"daily": 20.0, "info": 40.0},
            "default": {"limits": {"daily": 10.0, "info": 30.0}},
        },
        {
            "check": "offline",
            "scope": "device",
            "device_id": lamp.id,
            "name": lamp.name,
            "after": 2880,
            "default": {"level": "daily", "after": 720},
        },
    ]
    assert response["mutes"] == [
        {
            "device_id": lamp.id,
            "name": lamp.name,
            "check": None,
            "until": until.isoformat(),
        }
    ]
    assert response["defaults"] == {
        "offline": {"level": "daily", "after": 720},
        "dropouts": {"level": "critical", "count": 5},
        "battery": {"limits": {"daily": 10.0, "info": 30.0}},
        "signal": {},
        "update": {"install": "manual", "wait": 7, "level": "daily"},
        "fault": {"after": 5},
    }


async def test_refused(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    tv = add_device(hass, "cast", (("media_player", None), BATTERY))
    plant = _loaded(hass, add_device(hass, "zha", (PROBLEM, ("lock", None))))
    problem, lock = _ids(hass, plant)
    await _setup(hass, config_entry)

    refused = [
        ({"check": "silent", "level": "info"}, "unknown_check"),
        ({"check": "fault:nothing", "level": "info"}, "unknown_check"),
        ({"check": "offline"}, "no_field"),
        ({"check": "battery", "after": 5}, "field_not_for_check"),
        ({"check": "offline", "count": 5}, "field_not_for_check"),
        ({"check": "signal", "level": "info"}, "signal_only_off"),
        (
            {"check": "battery", "limits": {"daily": 20}, "level": "info"},
            "limits_and_level",
        ),
        (
            {"check": "offline", "entity_id": problem, "level": "info"},
            "sensor_only_for_fault",
        ),
        (
            {"check": "fault:problem", "entity_id": lock, "level": "info"},
            "sensor_of_other_check",
        ),
        (
            {"check": "fault:problem", "entity_id": "light.nothing", "level": "info"},
            "unknown_sensor",
        ),
        (
            {"check": "offline", "device_id": "nothing", "level": "info"},
            "unknown_device",
        ),
        (
            {"check": "dropouts", "device_id": lamp.id, "count": 3},
            "check_not_on_device",
        ),
        (
            {"check": "signal", "device_id": lamp.id, "level": "off"},
            "check_not_on_device",
        ),
        ({"check": "offline", "device_id": tv.id, "after": 60}, "needs_level"),
        (
            {"check": "fault:problem", "entity_id": problem, "after": 60},
            "needs_level",
        ),
    ]
    for data, key in refused:
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, "set_check", **data)
        assert err.value.translation_key == key, data

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "mute", device_id=lamp.id, until="2026-12-09")
    assert err.value.translation_key == "in_the_past"
    with pytest.raises(ServiceValidationError) as err:
        await _call(
            hass, "mute", device_id=lamp.id, check="battery", until="2027-01-01"
        )
    assert err.value.translation_key == "check_not_on_device"
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "mute", device_id="nothing", until="2027-01-01")
    assert err.value.translation_key == "unknown_device"
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "reset_check", check="silent")
    assert err.value.translation_key == "unknown_check"
    # Out of range is refused by the schema.
    for data in (
        {"check": "offline", "after": 20161},
        {"check": "dropouts", "count": 1},
        {"check": "battery", "limits": {"daily": 0}},
        {"check": "battery", "limits": {"soon": 10}},
        {"check": "offline", "level": "soon"},
        {
            "check": "offline",
            "device_id": lamp.id,
            "entity_id": problem,
            "level": "info",
        },
    ):
        with pytest.raises(vol.Invalid):
            await _call(hass, "set_check", **data)
    assert await _call(hass, "get_settings") | {"defaults": None} == {
        "checks": [],
        "mutes": [],
        "defaults": None,
    }


async def test_only_administrators(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    context = Context(user_id=hass_read_only_user.id)
    for service, data in (
        ("set_check", {"check": "offline", "level": "info"}),
        ("reset_check", {"check": "offline"}),
        ("mute", {"device_id": lamp.id, "until": "2027-01-01"}),
        ("unmute", {"device_id": lamp.id}),
        ("get_settings", {}),
        # For administrators too since #224.
        ("confirm", {}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                context=context,
                return_response=service == "get_settings",
            )


async def test_diagnostics_without_names_or_ids(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    plant = _loaded(hass, add_device(hass, "zha", (PROBLEM, LIGHT)))
    (sensor, _) = _ids(hass, plant)
    await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=2880)
    await _call(
        hass, "set_check", check="fault:problem", entity_id=sensor, level="info"
    )
    await _call(hass, "set_check", check="battery", limits={"daily": 20})
    await _call(hass, "mute", device_id=lamp.id, until="2027-01-01")
    await _call(hass, "mute", device_id=plant.id, check="offline", until="2027-01-01")

    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["settings"] == {
        "checks": [
            {"check": "battery", "scope": "all", "limits": {"daily": 20.0}},
            {"check": "fault", "scope": "sensor", "level": "info"},
            {"check": "offline", "scope": "device", "after": 2880},
        ],
        "mutes": {"device": 1, "check": 1},
    }
    assert result["muted"] == 0
    dumped = json.dumps(result).lower()
    assert "test device" not in dumped
    assert "binary_sensor." not in dumped
    for device in dr.async_get(hass).devices:
        assert device.id not in dumped
    for entity in er.async_get(hass).entities.values():
        assert entity.id not in dumped


async def test_huge_limits_and_after_are_refused(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#197: huge `older_than`, `value` or `after` raise a validation error,
    not `OverflowError`."""
    freezer.move_to(T0)
    backup = add_device(
        hass,
        "backup",
        (("sensor", "last_successful_automatic_backup"),),
        entry_type=dr.DeviceEntryType.SERVICE,
        state=(T0 - timedelta(hours=10)).isoformat(),
    )
    (backup_sensor,) = _ids(hass, backup)
    await _setup(hass, config_entry)

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "set_check", check="value:backup", limits={"daily": 1e11})
    assert err.value.translation_key == "value_needs_positive"

    # Refused by the schema of the action already.
    for service, data in (
        ("set_check", {"check": "value:backup", "limits": {"daily": 10**400}}),
        ("set_check", {"check": "offline", "after": float("inf")}),
        ("set_check", {"check": "dropouts", "count": float("inf")}),
        (
            "set_own_check",
            {
                "name": "Endless after",
                "entity_id": backup_sensor,
                "condition": "above",
                "value": 5,
                "level": "daily",
                "after": float("inf"),
            },
        ),
    ):
        with pytest.raises(vol.Invalid):
            await _call(hass, service, **data)

    for data, key in (
        (
            {
                "name": "Backup too old",
                "entity_id": backup_sensor,
                "condition": "older_than",
                "value": 1e11,
                "level": "daily",
            },
            "value_needs_positive",
        ),
        (
            {
                "name": "Huge value",
                "entity_id": backup_sensor,
                "condition": "above",
                "value": 10**400,
                "level": "daily",
            },
            "value_needs_number",
        ),
        (
            {
                "name": "Huge after",
                "entity_id": backup_sensor,
                "condition": "above",
                "value": 5,
                "level": "daily",
                "after": 10**15,
            },
            "after_out_of_range",
        ),
        (
            {
                "name": "Huge step after",
                "entity_id": backup_sensor,
                "condition": "above",
                "steps": [{"value": 5, "level": "daily", "after": 10**15}],
            },
            "after_out_of_range",
        ),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, "set_own_check", **data)
        assert err.value.translation_key == key, data


async def test_stored_huge_values_do_not_break_setup_or_evaluation(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    """#197: a stored settings file with huge `older_than` or `after` loads
    cleanly (dropping the bad entries) and evaluation runs."""
    freezer.move_to(T0)
    backup = add_device(
        hass,
        "backup",
        (("sensor", "last_successful_automatic_backup"),),
        entry_type=dr.DeviceEntryType.SERVICE,
        state=(T0 - timedelta(hours=40)).isoformat(),
    )
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    (backup_sensor,) = _ids(hass, backup)
    backup_reg_id = er.async_get(hass).async_get(backup_sensor).id
    hass_storage[SETTINGS_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": SETTINGS_KEY,
        "data": {
            "checks": [
                {
                    "check": "value:backup",
                    "scope": "all",
                    "id": None,
                    "limits": {"daily": 1e11},
                },
                {
                    "check": "offline",
                    "scope": "all",
                    "id": None,
                    "after": 10**15,
                },
                {
                    "check": "offline",
                    "scope": "device",
                    "id": lamp.id,
                    "level": "info",
                },
            ],
            "mutes": [],
            "own": [
                {
                    "check": "own:bad1",
                    "name": "Too old",
                    "sensors": [backup_reg_id],
                    "condition": "older_than",
                    "steps": [{"value": 1e11, "level": "daily", "after": 0}],
                    "urgent": False,
                },
                {
                    "check": "own:bad2",
                    "name": "Too long",
                    "sensors": [backup_reg_id],
                    "condition": "above",
                    "steps": [{"value": 5, "level": "daily", "after": 10**15}],
                    "urgent": False,
                },
            ],
        },
    }

    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.runtime_data.coordinator.last_update_success
    # The built-in backup check ran without OverflowError, and the valid
    # device setting survived.
    assert _checks(hass, backup)["value:backup"]["level"] == "daily"
    assert _offline(hass, lamp)["adjusted"] is True
    response = await _call(hass, "get_settings")
    assert len(response["checks"]) == 1
    assert "own" not in response


async def test_newly_reached_critical_waits_full_time_on_disk(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#197: daily > 85 runs since 10:00, value rises to 92 at 10:19,
    critical set to 91 (5 min) at 10:20: no critical before 10:25, and
    daily stays due with its old start."""
    t1000 = T0.replace(hour=10, minute=0)
    freezer.move_to(t1000)
    server = add_device(
        hass,
        "systemmonitor",
        (("sensor", "disk_use_percent"),),
        entry_type=dr.DeviceEntryType.SERVICE,
        state="86",
    )
    (disk,) = _ids(hass, server)
    await _setup(hass, config_entry)
    # Start with daily > 85 only (no critical yet).
    await _call(hass, "set_check", check="value:disk", limits={"daily": 85})
    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=5))
    assert _checks(hass, server)["value:disk"]["level"] == "daily"
    assert datetime.fromisoformat(_checks(hass, server)["value:disk"]["since"]) == t1000

    # Value rises to 92 at 10:19.
    freezer.move_to(t1000 + timedelta(minutes=19))
    hass.states.async_set(disk, "92")
    await hass.async_block_till_done()
    assert _checks(hass, server)["value:disk"]["level"] == "daily"

    # At 10:20 critical is set to 91 (built-in 5 min waiting time).
    freezer.move_to(t1000 + timedelta(minutes=20))
    await _call(
        hass, "set_check", check="value:disk", limits={"daily": 85, "critical": 91}
    )
    # Daily stays due with its old start; critical must not fire before 10:25.
    check = _checks(hass, server)["value:disk"]
    assert check["level"] == "daily"
    assert datetime.fromisoformat(check["since"]) == t1000
    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=24))
    assert _checks(hass, server)["value:disk"]["level"] == "daily"
    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=25))
    assert _checks(hass, server)["value:disk"]["level"] == "critical"


async def test_changed_waiting_rule_restarts_from_the_change(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#197: value 88 since 10:00, rule `above 85, after 10m` changed at 10:04
    to `above 86, after 4m`: due at 10:08, not at 10:04. Also when a rule was
    not holding yet (`above 90` -> `above 86`)."""
    t1000 = T0.replace(hour=10, minute=0)
    freezer.move_to(t1000)
    device = _loaded(
        hass,
        add_device(
            hass, "zha", (("sensor", None, "temperature"), LIGHT), state="88"
        ),
    )
    sensor = _ids(hass, device)[0]
    await _setup(hass, config_entry)

    waiting = (
        await _call(
            hass,
            "set_own_check",
            name="Too warm",
            entity_id=sensor,
            condition="above",
            value=85,
            level="daily",
            after=10,
        )
    )["check"]
    quiet = (
        await _call(
            hass,
            "set_own_check",
            name="Way too warm",
            entity_id=sensor,
            condition="above",
            value=90,
            level="daily",
            after=4,
        )
    )["check"]
    assert _checks(hass, device)[waiting]["reason"] == "waiting"
    assert _checks(hass, device)[quiet]["answer"] == "ok"
    assert _checks(hass, device)[quiet]["reason"] is None

    # At 10:04 both rules are changed to `above 86, after 4m`.
    freezer.move_to(t1000 + timedelta(minutes=4))
    await _call(
        hass,
        "set_own_check",
        check=waiting,
        name="Too warm",
        entity_id=sensor,
        condition="above",
        value=86,
        level="daily",
        after=4,
    )
    await _call(
        hass,
        "set_own_check",
        check=quiet,
        name="Way too warm",
        entity_id=sensor,
        condition="above",
        value=86,
        level="daily",
        after=4,
    )
    for key in (waiting, quiet):
        assert _checks(hass, device)[key]["answer"] == "ok"
        assert _checks(hass, device)[key]["reason"] == "waiting"

    # Renaming alone does not restart the waiting time.
    freezer.move_to(t1000 + timedelta(minutes=5))
    await _call(
        hass,
        "set_own_check",
        check=waiting,
        name="Still too warm",
        entity_id=sensor,
        condition="above",
        value=86,
        level="daily",
        after=4,
    )

    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=7))
    for key in (waiting, quiet):
        assert _checks(hass, device)[key]["reason"] == "waiting"

    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=8))
    for key in (waiting, quiet):
        check = _checks(hass, device)[key]
        assert check["level"] == "daily"
        assert datetime.fromisoformat(check["since"]) == t1000 + timedelta(minutes=4)


async def test_newly_reached_disk_limit_when_previously_ok_waits_full_time(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#197: a built-in value check that was ok (`kept == {}`) waits its full
    time from the change when a lowered limit is reached."""
    t1000 = T0.replace(hour=10, minute=0)
    freezer.move_to(t1000)
    server = add_device(
        hass,
        "systemmonitor",
        (("sensor", "disk_use_percent"),),
        entry_type=dr.DeviceEntryType.SERVICE,
        state="80",
    )
    await _setup(hass, config_entry)
    assert _checks(hass, server)["value:disk"]["answer"] == "ok"
    assert _checks(hass, server)["value:disk"]["reason"] is None

    # At 10:10 the limit is lowered to 75 (5 min waiting time).
    freezer.move_to(t1000 + timedelta(minutes=10))
    await _call(
        hass, "set_check", check="value:disk", limits={"daily": 75, "critical": 90}
    )
    assert _checks(hass, server)["value:disk"]["answer"] == "ok"
    assert _checks(hass, server)["value:disk"]["reason"] == "waiting"
    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=14))
    assert _checks(hass, server)["value:disk"]["reason"] == "waiting"
    await _at(hass, freezer, t1000 - T0 + timedelta(minutes=15))
    check = _checks(hass, server)["value:disk"]
    assert check["level"] == "daily"
    assert datetime.fromisoformat(check["since"]) == t1000 + timedelta(minutes=10)
