"""Own checks on any sensor, and the built-in value checks (#54).

Time is frozen; the minute timer and the registry debouncer are fired by
moving the clock.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.store import DEVICES_KEY, SETTINGS_KEY

from .helpers import add_device
from .test_battery_fault import _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _restart,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone, _with

TEMPERATURE = ("sensor", None, "temperature")
LIGHT = ("light", None)
SERVICE = dr.DeviceEntryType.SERVICE


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(
        DOMAIN,
        service,
        data,
        blocking=True,
        return_response=service in ("get_settings", "set_own_check"),
    )


async def _own(hass: HomeAssistant, **data: Any) -> str:
    response = await _call(hass, "set_own_check", **data)
    return response["check"]


def _checks(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"]


async def _until(hass: HomeAssistant, freezer, delta: timedelta) -> None:
    """Move the clock to T0 + delta a minute at a time, as the minute timer
    runs: one jump would fire it once and move it after the jump."""
    while (now := dt_util.utcnow()) + timedelta(minutes=1) < T0 + delta:
        await _at(hass, freezer, now + timedelta(minutes=1) - T0)
    await _at(hass, freezer, delta)


def _named(hass: HomeAssistant, device: dr.DeviceEntry, name: str) -> dr.DeviceEntry:
    return dr.async_get(hass).async_update_device(device.id, name_by_user=name)


def _alone(
    hass: HomeAssistant,
    name: str,
    state: str,
    *,
    area: str | None = None,
    attributes: dict[str, Any] | None = None,
) -> str:
    """A sensor without a device, as a helper makes it."""
    source = MockConfigEntry(domain="template")
    source.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    entity = ent_reg.async_get_or_create(
        "sensor", "template", name, suggested_object_id=name, config_entry=source
    )
    if area is not None:
        area_id = ar.async_get(hass).async_create(area).id
        ent_reg.async_update_entity(entity.entity_id, area_id=area_id)
    hass.states.async_set(entity.entity_id, state, attributes or {})
    return entity.entity_id


async def test_an_own_check_on_a_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    freezer_box = _named(
        hass, _loaded(hass, add_device(hass, "zha", (TEMPERATURE, LIGHT))), "Freezer"
    )
    sensor = _ids(hass, freezer_box)[0]
    hass.states.async_set(sensor, "-18")
    await _with(hass, config_entry, _options(PHONE))

    key = await _own(
        hass,
        name="Freezer too warm",
        entity_id=sensor,
        condition="above",
        value=-15,
        level="critical",
        after=10,
    )
    assert key.startswith("own:")
    assert _checks(hass, freezer_box)[key] == {
        "answer": "ok",
        "level": None,
        "reason": None,
        "value": -18.0,
        "since": None,
        "entity": sensor,
    }

    hass.states.async_set(sensor, "-9.5")
    await hass.async_block_till_done()
    assert _checks(hass, freezer_box)[key]["reason"] == "waiting"
    # The waiting time survives a restart.
    await _restart(hass, config_entry, freezer, timedelta(minutes=4))
    assert len(hass_storage[DEVICES_KEY]["data"]["values"][key]) == 1
    await _until(hass, freezer, timedelta(minutes=9))
    assert _health(hass, freezer_box).state == "ok"
    await _until(hass, freezer, timedelta(minutes=10))
    assert _health(hass, freezer_box).state == "critical"
    assert datetime.fromisoformat(_checks(hass, freezer_box)[key]["since"]) == T0
    house = hass.states.get(HOUSE)
    assert (house.state, house.attributes["critical"]) == ("critical", 1)

    # Sent after the startup grace of the restart.
    await _until(hass, freezer, timedelta(minutes=15))
    [call] = phone
    assert call.data["title"] == "Freezer"
    assert call.data["message"] == "Freezer too warm: -9.5."
    page = f"/config/devices/device/{freezer_box.id}"
    assert call.data["data"]["clickAction"] == page

    # Muted like every other check.
    await _call(hass, "mute", device_id=freezer_box.id, check=key, until="2027-01-01")
    assert _checks(hass, freezer_box)[key]["muted_until"].startswith("2027-01-01")
    house = hass.states.get(HOUSE)
    assert (house.state, house.attributes["muted"]) == ("unknown", 1)

    # Removed: gone from the Health, its mute and its start too.
    await _call(hass, "remove_own_check", check=key)
    assert key not in _checks(hass, freezer_box)
    await _at(hass, freezer, timedelta(minutes=20))
    assert "own" not in hass_storage[SETTINGS_KEY]["data"]
    assert key not in hass_storage[DEVICES_KEY]["data"].get("values", {})
    response = await _call(hass, "get_settings")
    assert "own" not in response
    assert response["mutes"] == []


async def test_a_device_left_out_today_is_shown_with_its_own_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    # A service without a row of the tables, a device not checked for
    # offline and without any other check.
    service = add_device(
        hass,
        "backup",
        (("sensor", "next_scheduled_automatic_backup"),),
        entry_type=SERVICE,
        state="2026-12-11T04:45:00+00:00",
    )
    tv = add_device(hass, "cast", (("media_player", None),), state="off")
    await _setup(hass, config_entry)
    assert _health_id(hass, service) is None
    assert _health_id(hass, tv) is None

    key = await _own(
        hass,
        name="Backup planned",
        entity_id=_ids(hass, service)[0],
        condition="older_than",
        value=1,
        level="info",
    )
    other = await _own(
        hass,
        name="Television on",
        entity_id=_ids(hass, tv)[0],
        condition="on",
        level="info",
    )
    assert set(_checks(hass, service)) == {key}
    assert set(_checks(hass, tv)) == {other}
    assert _health(hass, service).state == "ok"
    assert _health(hass, tv).state == "ok"
    hass.states.async_set(_ids(hass, tv)[0], "on")
    await hass.async_block_till_done()
    assert _health(hass, tv).state == "info"


async def test_an_own_check_without_a_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    humidity = _alone(
        hass,
        "cellar_humidity",
        "60",
        area="Cellar",
        attributes={"friendly_name": "Cellar humidity", "unit_of_measurement": "%"},
    )
    await _with(hass, config_entry, _options(PHONE))
    key = await _own(
        hass,
        name="Cellar too damp",
        entity_id=humidity,
        condition="above",
        steps=[
            {"value": 70, "level": "daily"},
            {"value": 80, "level": "critical"},
        ],
    )
    house = hass.states.get(HOUSE)
    assert house.attributes["ok"] == 1
    assert house.attributes["own"] == [
        {
            "check": key,
            "name": "Cellar too damp",
            "entity_id": humidity,
            "area": "Cellar",
            "answer": "ok",
            "level": None,
            "reason": None,
            "value": 60.0,
            "since": None,
            "entity": humidity,
        }
    ]

    hass.states.async_set(humidity, "75", {"friendly_name": "Cellar humidity"})
    await hass.async_block_till_done()
    house = hass.states.get(HOUSE)
    assert (house.state, house.attributes["daily"]) == ("daily", 1)
    assert house.attributes["own"][0]["level"] == "daily"

    # Muted by its check alone: it counts in no level, like a muted device.
    await _call(hass, "mute", check=key, until="2027-01-01")
    house = hass.states.get(HOUSE)
    assert (house.state, house.attributes["muted"]) == ("unknown", 1)
    assert house.attributes["own"][0]["muted_until"].startswith("2027-01-01")
    await _call(hass, "unmute", check=key)
    assert hass.states.get(HOUSE).state == "daily"

    hass.states.async_set(humidity, "85", {"friendly_name": "Cellar humidity"})
    await _at(hass, freezer, timedelta(minutes=1))
    [call] = phone
    # Named by its sensor, without a device page to open.
    assert call.data["title"] == "Cellar humidity"
    assert call.data["message"] == "Cellar too damp: 85."
    assert "clickAction" not in call.data["data"]

    # Not knowing is no all-clear (#52): unavailable keeps it on the phone.
    named = {"friendly_name": "Cellar humidity"}
    hass.states.async_set(humidity, STATE_UNAVAILABLE, named)
    await _at(hass, freezer, timedelta(minutes=5))
    assert len(phone) == 1
    hass.states.async_set(humidity, "50", named)
    await _at(hass, freezer, timedelta(minutes=6))
    assert phone[-1].data["title"] == "OK again: Cellar humidity"


async def test_a_network_whose_sensors_fall_silent(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensors = []
    for _ in range(3):
        device = _loaded(hass, add_device(hass, "zha", (TEMPERATURE,), state="20"))
        sensors.append(_ids(hass, device)[0])
    first, _, third = sensors
    coordinator = await _setup(hass, config_entry)
    followed = set(coordinator.devices.followed)
    key = await _own(
        hass,
        name="Zigbee silent",
        entity_id=sensors,
        condition="not_reported",
        value=30,
        level="critical",
    )
    # Nothing more is followed: `last_reported` is read once a minute.
    assert coordinator.devices.followed == followed
    home = coordinator.devices.main_of(er.async_get(hass).async_get(first).device_id)

    def own() -> dict[str, Any]:
        return coordinator.health[home][key]

    # The first sensor still reports the same value every few minutes; the
    # last values of the other two stay in place.
    for minute in range(0, 60, 5):
        freezer.move_to(T0 + timedelta(minutes=minute))
        hass.states.async_set(first, "20")
        await _at(hass, freezer, timedelta(minutes=minute, seconds=30))
    assert own().answer == "ok"

    # All silent: a problem 30 minutes after the last report.
    await _until(hass, freezer, timedelta(minutes=84))
    assert own().answer == "ok"
    await _until(hass, freezer, timedelta(minutes=85))
    assert (own().level, own().reason) == ("critical", "not_reported")
    assert own().since == T0 + timedelta(minutes=55)
    # One report ends it, a changed state or the same one.
    hass.states.async_set(third, "20")
    await _until(hass, freezer, timedelta(minutes=86))
    assert own().answer == "ok"

    # After a restart the silence counts from the start of Home Assistant.
    coordinator = await _restart(hass, config_entry, freezer, timedelta(hours=3))
    assert coordinator.health[home][key].answer == "ok"
    await _until(hass, freezer, timedelta(hours=3, minutes=29))
    assert coordinator.health[home][key].answer == "ok"
    await _until(hass, freezer, timedelta(hours=3, minutes=30))
    assert coordinator.health[home][key].level == "critical"
    assert coordinator.health[home][key].since == T0 + timedelta(hours=3)


async def test_the_system_with_two_disks(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.config.language = "de"
    phone = _phone(hass)
    disk = ("sensor", "disk_use_percent")
    server = _named(
        hass,
        add_device(
            hass,
            "systemmonitor",
            (disk, disk, ("sensor", "memory_use_percent"), ("sensor", "disk_free")),
            entry_type=SERVICE,
            state="50",
        ),
        "Home server",
    )
    root, media, memory, _ = _ids(hass, server)
    for entity_id in (root, media, memory):
        hass.states.async_set(entity_id, "50", {"unit_of_measurement": "%"})
    await _with(hass, config_entry, _options(PHONE))

    registry = er.async_get(hass)
    names = {root: "value:disk", media: f"value:disk:{registry.async_get(media).id}"}
    # Each mount point is a check of its own; a service has no offline.
    assert set(_checks(hass, server)) == {*names.values(), "value:memory"}

    hass.states.async_set(root, "91", {"unit_of_measurement": "%"})
    await _at(hass, freezer, timedelta(minutes=4, seconds=59))
    assert _health(hass, server).state == "ok"
    await _at(hass, freezer, timedelta(minutes=5))
    assert _health(hass, server).state == "critical"
    await _at(hass, freezer, timedelta(minutes=6))
    [call] = phone
    assert call.data["title"] == "Home server"
    assert call.data["message"] == "Speicherplatz zu 91 % belegt."

    # Limits for one mount, level off for the memory of all.
    await _call(
        hass,
        "set_check",
        check="value:disk",
        entity_id=media,
        limits={"daily": 70, "critical": 95},
    )
    await _call(hass, "set_check", check="value:memory", level="off")
    checks = _checks(hass, server)
    assert "value:memory" not in checks
    assert checks[names[media]]["adjusted"] is True
    assert "adjusted" not in checks[names[root]]
    hass.states.async_set(media, "75", {"unit_of_measurement": "%"})
    await _at(hass, freezer, timedelta(minutes=12))
    assert _checks(hass, server)[names[media]]["level"] == "daily"

    response = await _call(hass, "get_settings")
    item = next(c for c in response["checks"] if c["scope"] == "sensor")
    assert item["default"]["limits"] == {"daily": 85, "critical": 90}


async def test_the_backup_and_the_vacuum(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    backup = add_device(
        hass,
        "backup",
        (("sensor", "last_successful_automatic_backup"),),
        entry_type=SERVICE,
        state=(T0 - timedelta(hours=40)).isoformat(),
    )
    vacuum = _loaded(
        hass,
        add_device(
            hass,
            "dreame_vacuum",
            (("sensor", "main_brush_left"), ("sensor", "detergent_status")),
            state="40",
        ),
    )
    brush, detergent = _ids(hass, vacuum)
    hass.states.async_set(detergent, "normal")
    await _setup(hass, config_entry)

    checks = _checks(hass, backup)
    assert set(checks) == {"value:backup"}
    assert (checks["value:backup"]["level"], checks["value:backup"]["value"]) == (
        "daily",
        40.0,
    )
    assert set(_checks(hass, vacuum)) == {
        "offline",
        "value:main_brush_left",
        "value:detergent",
    }
    hass.states.async_set(brush, "0")
    hass.states.async_set(detergent, "low_detergent")
    await _at(hass, freezer, timedelta(minutes=59))
    assert _health(hass, vacuum).state == "ok"
    await _at(hass, freezer, timedelta(hours=1))
    assert _health(hass, vacuum).state == "daily"
    # Older with the clock alone.
    await _at(hass, freezer, timedelta(hours=33))
    assert _checks(hass, backup)["value:backup"]["level"] == "critical"


async def test_a_renamed_and_a_deleted_sensor(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    box = _loaded(hass, add_device(hass, "zha", (TEMPERATURE, LIGHT)))
    sensor = _ids(hass, box)[0]
    hass.states.async_set(sensor, "-18")
    await _setup(hass, config_entry)
    key = await _own(
        hass,
        name="Freezer too warm",
        entity_id=sensor,
        condition="above",
        value=-15,
        level="daily",
    )

    renamed = "sensor.freezer_temperature"
    er.async_get(hass).async_update_entity(sensor, new_entity_id=renamed)
    hass.states.async_set(renamed, "-5")
    await _at(hass, freezer, timedelta(seconds=10))
    own = _checks(hass, box)[key]
    assert (own["level"], own["entity"]) == ("daily", renamed)
    hass.states.async_set(renamed, "-20")
    await hass.async_block_till_done()
    assert _checks(hass, box)[key]["answer"] == "ok"
    response = await _call(hass, "get_settings")
    assert response["own"][0]["entity_id"] == [renamed]

    # Deleted: unknown, and not removed by itself.
    er.async_get(hass).async_remove(renamed)
    await _at(hass, freezer, timedelta(seconds=20))
    # Shown where it was.
    assert _checks(hass, box)[key] == {
        "answer": "unknown",
        "level": None,
        "reason": "missing",
        "value": None,
        "since": None,
    }
    response = await _call(hass, "get_settings")
    assert response["own"][0] | {"check": None} == {
        "check": None,
        "name": "Freezer too warm",
        "condition": "above",
        "steps": [{"value": -15.0, "level": "daily", "after": 0}],
        "urgent": False,
        "entity_id": [None],
        "device_id": None,
        "device_name": None,
    }


async def test_refused(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    box = _loaded(hass, add_device(hass, "zha", (TEMPERATURE, LIGHT)))
    sensor = _ids(hass, box)[0]
    await _setup(hass, config_entry)
    key = await _own(
        hass, name="Freezer on", entity_id=sensor, condition="on", level="info"
    )
    base = {"name": "Check", "entity_id": sensor}
    refused = [
        ({**base, "condition": "between", "level": "info"}, "unknown_condition"),
        (
            {**base, "entity_id": "sensor.nothing", "condition": "on", "level": "info"},
            "unknown_entity",
        ),
        (
            {
                **base,
                "condition": "above",
                "value": 5,
                "level": "info",
                "steps": [{"value": 5, "level": "info"}],
            },
            "steps_and_single",
        ),
        ({**base, "condition": "above", "level": "info"}, "value_needs_number"),
        ({**base, "condition": "above"}, "no_step"),
        (
            {**base, "condition": "on", "value": 3, "level": "info"},
            "value_not_for_condition",
        ),
        (
            {
                **base,
                "entity_id": [sensor, sensor + "x"],
                "condition": "on",
                "level": "info",
            },
            "unknown_entity",
        ),
        (
            {**base, "condition": "on", "level": "info", "check": "own:nothing"},
            "unknown_own_check",
        ),
    ]
    for data, translation_key in refused:
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, "set_own_check", **data)
        assert err.value.translation_key == translation_key, data
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "remove_own_check", check="own:nothing")
    assert err.value.translation_key == "unknown_own_check"
    # A check on a device is muted with its device.
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "mute", check=key, until="2027-01-01")
    assert err.value.translation_key == "check_needs_device"
    # Changed, keeping its key.
    assert await _own(hass, **base, condition="off", level="daily", check=key) == key
    response = await _call(hass, "get_settings")
    assert [o["condition"] for o in response["own"]] == ["off"]


async def test_only_the_entities_behind_a_check_are_followed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT, TEMPERATURE)))
    server = add_device(
        hass,
        "systemmonitor",
        (("sensor", "disk_use_percent"), ("sensor", "disk_free")),
        entry_type=SERVICE,
    )
    humidity = _alone(hass, "cellar_humidity", "60")
    silent = _alone(hass, "garden_rain", "0")
    _alone(hass, "unrelated", "1")
    coordinator = await _setup(hass, config_entry)
    await _own(
        hass,
        name="Too damp",
        entity_id=humidity,
        condition="above",
        value=70,
        level="daily",
    )
    await _own(
        hass,
        name="Rain silent",
        entity_id=silent,
        condition="not_reported",
        value=60,
        level="info",
    )
    light, temperature = _ids(hass, lamp)
    disk = _ids(hass, server)[0]
    # `offline` of the lamp follows its entities; the disk, the own check;
    # not the silent sensor, nor the free space, nor anything else.
    assert coordinator.devices.followed == {light, temperature, disk, humidity}
    assert len(hass.states.async_entity_ids()) > len(coordinator.devices.followed)


async def test_diagnostics_count_own_checks_without_names(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    humidity = _alone(hass, "cellar_humidity", "60", area="Cellar")
    await _setup(hass, config_entry)
    await _own(
        hass,
        name="Cellar too damp",
        entity_id=humidity,
        condition="above",
        value=70,
        level="daily",
    )
    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["own_checks"] == {"above": 1}
    dumped = json.dumps(result).lower()
    for text in ("cellar", "damp", "own:"):
        assert text not in dumped
