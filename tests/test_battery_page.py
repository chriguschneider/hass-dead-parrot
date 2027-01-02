"""Battery type and changes on the device page, in place of Battery Notes
(#74, ADR-0009).

Time is frozen; the minute timer and the registry debouncer are fired by
moving the clock.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.auth.models import User
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.const import ATTR_RESTORED, STATE_UNAVAILABLE
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dead_parrot.batteries import USUAL
from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.store import BATTERIES_KEY

from .helpers import add_device
from .test_battery_fault import BATTERY, _battery_notes, _checks, _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    MAC,
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _restart,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options

LIGHT = ("light", None)
TYPE = ("select", "battery_type")
QUANTITY = ("number", "battery_quantity")
REPLACED = ("date", "battery_replaced")
NOW_BUTTON = ("button", "battery_replaced_now")
MATTER_TYPE = ("sensor", "battery_replacement_description")
MATTER_QUANTITY = ("sensor", "battery_quantity")


def _entity_id(
    hass: HomeAssistant, device: dr.DeviceEntry, which: tuple[str, str]
) -> str | None:
    domain, key = which
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{device.id}_{key}")


def _state(hass: HomeAssistant, device: dr.DeviceEntry, which: tuple[str, str]):
    entity_id = _entity_id(hass, device, which)
    assert entity_id is not None
    return hass.states.get(entity_id)


def _with_battery(hass: HomeAssistant, value: str = "50", **kw) -> dr.DeviceEntry:
    device = _loaded(hass, add_device(hass, "zha", (LIGHT, BATTERY), **kw))
    hass.states.async_set(_ids(hass, device)[1], value)
    return device


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(
        DOMAIN,
        service,
        data,
        blocking=True,
        return_response=service == "get_batteries",
    )


async def _enter(hass: HomeAssistant, device: dr.DeviceEntry, option: str) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": _entity_id(hass, device, TYPE), "option": option},
        blocking=True,
    )


async def _count(hass: HomeAssistant, device: dr.DeviceEntry, value: int) -> None:
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": _entity_id(hass, device, QUANTITY), "value": value},
        blocking=True,
    )


def _shown(hass: HomeAssistant, device: dr.DeviceEntry) -> tuple[str, str]:
    """Type and quantity as the device page shows them."""
    return _state(hass, device, TYPE).state, _state(hass, device, QUANTITY).state


def _sources(hass: HomeAssistant, device: dr.DeviceEntry) -> tuple[Any, Any]:
    return tuple(
        _state(hass, device, which).attributes.get("source")
        for which in (TYPE, QUANTITY)
    )


async def _set_day(hass: HomeAssistant, device: dr.DeviceEntry, day: date) -> None:
    await hass.services.async_call(
        "date",
        "set_value",
        {"entity_id": _entity_id(hass, device, REPLACED), "date": day.isoformat()},
        blocking=True,
    )


async def _press(hass: HomeAssistant, device: dr.DeviceEntry) -> None:
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": _entity_id(hass, device, NOW_BUTTON)},
        blocking=True,
    )


async def _batteries(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    response = await _call(hass, "get_batteries")
    return {d["device_id"]: d for d in response["devices"]}


async def test_entities_on_every_device_with_a_battery(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.config.language = "de"
    sensor = _with_battery(hass)
    dr.async_get(hass).async_update_device(sensor.id, name_by_user="Garden sensor")
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)

    assert _state(hass, sensor, TYPE).entity_id == "select.garden_sensor_battery_type"
    assert (
        _state(hass, sensor, QUANTITY).entity_id
        == "number.garden_sensor_battery_quantity"
    )
    assert (
        _state(hass, sensor, REPLACED).entity_id
        == "date.garden_sensor_battery_replaced"
    )
    assert (
        _state(hass, sensor, NOW_BUTTON).entity_id
        == "button.garden_sensor_battery_replaced_now"
    )
    assert _state(hass, sensor, TYPE).attributes["friendly_name"] == (
        "Garden sensor Batterietyp"
    )
    assert _state(hass, sensor, QUANTITY).attributes["friendly_name"] == (
        "Garden sensor Batterieanzahl"
    )
    registry = er.async_get(hass)
    for which in (TYPE, QUANTITY, REPLACED, NOW_BUTTON):
        entry = registry.async_get(_entity_id(hass, sensor, which))
        assert entry.entity_category == "config"
        assert entry.device_id == sensor.id
        assert _entity_id(hass, lamp, which) is None
    # Unknown: no type, no quantity, no change.
    assert _shown(hass, sensor) == ("unknown", "unknown")
    assert _state(hass, sensor, REPLACED).state == "unknown"
    quantity = _state(hass, sensor, QUANTITY).attributes
    assert (quantity["min"], quantity["max"], quantity["step"], quantity["mode"]) == (
        1,
        100,
        1,
        "box",
    )

    # Without the check `battery` they go; the data stay.
    await _enter(hass, sensor, "AAA")
    await _call(hass, "set_check", check="battery", device_id=sensor.id, level="off")
    for which in (TYPE, QUANTITY, REPLACED, NOW_BUTTON):
        assert _entity_id(hass, sensor, which) is None
    assert (await _batteries(hass))[sensor.id]["type"] == "AAA"
    await _call(hass, "reset_check", check="battery", device_id=sensor.id)
    assert _state(hass, sensor, TYPE).state == "AAA"


async def test_type_and_quantity_are_chosen_on_the_page(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _with_battery(hass)
    coordinator = await _setup(hass, config_entry)

    assert _state(hass, sensor, TYPE).attributes["options"] == [
        *USUAL,
        "Rechargeable",
        "not_entered",
    ]

    # Each keeps the other.
    await _count(hass, sensor, 2)
    assert _shown(hass, sensor) == ("unknown", "2")
    for kind in ("AAA", "Rechargeable"):
        await _enter(hass, sensor, kind)
        assert _shown(hass, sensor) == (kind, "2")
    await _count(hass, sensor, 3)
    assert _shown(hass, sensor) == ("Rechargeable", "3")
    assert _sources(hass, sensor) == (None, None)
    found = (await _batteries(hass))[sensor.id]
    assert (found["type"], found["quantity"], found["source"]) == (
        "Rechargeable",
        3,
        None,
    )
    await coordinator.async_save_now()
    assert hass_storage[BATTERIES_KEY]["data"]["devices"][sensor.id] == {
        "type": "Rechargeable",
        "quantity": 3,
        "replaced": [],
    }

    # Whole numbers from 1 to 100 only.
    for value in (0, 101, 2.5):
        with pytest.raises((ServiceValidationError, vol.Invalid)):
            await _count(hass, sensor, value)
    assert _shown(hass, sensor) == ("Rechargeable", "3")

    # `not_entered` takes back both.
    await _enter(hass, sensor, "not_entered")
    assert _shown(hass, sensor) == ("unknown", "unknown")
    await coordinator.async_save_now()
    assert hass_storage[BATTERIES_KEY]["data"]["devices"] == {}


async def test_where_a_type_that_was_not_entered_comes_from(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    dev_reg = dr.async_get(hass)
    # A Matter device names its battery itself.
    lock = _loaded(hass, add_device(hass, "matter", (LIGHT, BATTERY, MATTER_TYPE)))
    _, level, kind = _ids(hass, lock)
    hass.states.async_set(level, "60")
    hass.states.async_set(kind, "CR123A")
    first, second, other = (_with_battery(hass) for _ in range(3))
    for device in (first, second):
        dev_reg.async_update_device(device.id, manufacturer="Acme", model="Door 2")
    dev_reg.async_update_device(other.id, manufacturer="Acme", model="Plug")
    await _setup(hass, config_entry)

    assert _shown(hass, lock) == ("CR123A", "unknown")
    assert _sources(hass, lock) == ("sensor", None)
    # A Matter type sensor is no fault or value check.
    assert set(_checks(hass, lock)) == {"offline", "battery"}

    # Entered on one, the same model shows it too; another model does not.
    await _enter(hass, first, "AAA")
    await _count(hass, first, 2)
    assert _shown(hass, second) == ("AAA", "2")
    assert _sources(hass, second) == ("same_model", "same_model")
    assert _shown(hass, other) == ("unknown", "unknown")
    found = await _batteries(hass)
    assert (found[second.id]["type"], found[second.id]["source"]) == (
        "AAA",
        "same_model",
    )

    # What is entered comes first; a quantity alone goes with the model's type.
    await _count(hass, second, 4)
    assert _shown(hass, second) == ("AAA", "4")
    assert _sources(hass, second) == ("same_model", None)
    await _enter(hass, lock, "CR2")
    await _enter(hass, second, "CR2450")
    for device, shown in ((lock, ("CR2", "unknown")), (second, ("CR2450", "4"))):
        assert _shown(hass, device) == shown
        assert _sources(hass, device) == (None, None)
    # Taken back, the device's own and the model's show again.
    await _enter(hass, lock, "not_entered")
    assert _shown(hass, lock) == ("CR123A", "unknown")
    await _enter(hass, second, "not_entered")
    assert _shown(hass, second) == ("AAA", "2")
    assert _sources(hass, second) == ("same_model", "same_model")


async def test_the_quantity_comes_from_the_device_too(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    # Home Assistant 2026.12 adds the sensor; the pinned version only needs
    # the registry entry.
    lock = _loaded(
        hass, add_device(hass, "matter", (LIGHT, BATTERY, MATTER_TYPE, MATTER_QUANTITY))
    )
    _, level, kind, quantity = _ids(hass, lock)
    hass.states.async_set(level, "60")
    hass.states.async_set(kind, "AAA")
    hass.states.async_set(quantity, "2")
    await _setup(hass, config_entry)

    assert _shown(hass, lock) == ("AAA", "2")
    assert _sources(hass, lock) == ("sensor", "sensor")
    assert set(_checks(hass, lock)) == {"offline", "battery"}

    async def shown(value: str, type_: str = "AAA") -> tuple[str, str]:
        hass.states.async_set(kind, type_)
        hass.states.async_set(quantity, value)
        config_entry.runtime_data.coordinator.async_update_listeners()
        await hass.async_block_till_done()
        return _shown(hass, lock)

    assert await shown("1") == ("AAA", "1")
    # Missing or not a whole number: the type alone.
    for value in ("0", "-2", "2.5", "unavailable", "unknown", "two"):
        assert await shown(value) == ("AAA", "unknown")
    # A quantity in the type text wins.
    assert await shown("4", "3x AAA") == ("AAA", "3")
    assert await shown("3") == ("AAA", "3")
    # A type chosen keeps the quantity shown; entered, both win over the sensor.
    await _enter(hass, lock, "CR2")
    assert await shown("5") == ("CR2", "3")
    assert _sources(hass, lock) == (None, None)


async def test_every_change_is_kept_over_a_restart(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _with_battery(hass)
    await _setup(hass, config_entry)

    await _press(hass, sensor)
    assert _state(hass, sensor, REPLACED).state == T0.date().isoformat()
    await _at(hass, freezer, timedelta(days=40))
    await _press(hass, sensor)
    later = T0 + timedelta(days=40)
    assert _state(hass, sensor, REPLACED).state == later.date().isoformat()

    # The date corrects the newest change only.
    day = later.date() - timedelta(days=2)
    await _set_day(hass, sensor, day)
    assert _state(hass, sensor, REPLACED).state == day.isoformat()
    with pytest.raises(ServiceValidationError) as err:
        await _set_day(hass, sensor, later.date() + timedelta(days=1))
    assert err.value.translation_key == "in_the_future"

    # The start of that local day.
    corrected = datetime.combine(
        day, datetime.min.time(), dt_util.get_default_time_zone()
    )
    await _restart(hass, config_entry, freezer, timedelta(days=41))
    stored = hass_storage[BATTERIES_KEY]["data"]["devices"][sensor.id]
    assert [datetime.fromisoformat(m) for m in stored["replaced"]] == [T0, corrected]
    assert _state(hass, sensor, REPLACED).state == day.isoformat()
    await _press(hass, sensor)
    replaced = (await _batteries(hass))[sensor.id]["replaced"]
    assert [datetime.fromisoformat(m) for m in replaced] == [
        T0,
        corrected,
        T0 + timedelta(days=41),
    ]


async def test_set_battery_and_get_batteries(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _with_battery(hass, "8")
    dr.async_get(hass).async_update_device(sensor.id, name_by_user="Garden sensor")
    binary = _loaded(
        hass, add_device(hass, "zha", (LIGHT, ("binary_sensor", None, "battery")))
    )
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)

    earlier = T0 - timedelta(days=300)
    await _call(
        hass,
        "set_battery",
        device_id=sensor.id,
        type="2x AAA",
        note="Under the lid",
        replaced=[T0.isoformat(), earlier.isoformat()],
    )
    found = await _batteries(hass)
    assert set(found) == {sensor.id, binary.id}
    assert found[sensor.id] == {
        "device_id": sensor.id,
        "name": "Garden sensor",
        "area": None,
        "level": 8.0,
        "type": "AAA",
        "quantity": 2,
        "source": None,
        "note": "Under the lid",
        "replaced": [earlier.isoformat(), T0.isoformat()],
        "question": None,
    }
    assert found[binary.id]["level"] is None
    assert _shown(hass, sensor) == ("AAA", "2")
    assert _state(hass, sensor, REPLACED).state == T0.date().isoformat()

    # Only the fields given; `replaced` replaces every change. Each shows at
    # once.
    await _call(hass, "set_battery", device_id=sensor.id, quantity=3)
    assert _shown(hass, sensor) == ("AAA", "3")
    await _call(hass, "set_battery", device_id=sensor.id, replaced=earlier.isoformat())
    found = (await _batteries(hass))[sensor.id]
    assert (found["type"], found["quantity"], found["note"]) == (
        "AAA",
        3,
        "Under the lid",
    )
    assert found["replaced"] == [earlier.isoformat()]
    await _call(hass, "set_battery", device_id=sensor.id, note="", quantity=None)
    found = (await _batteries(hass))[sensor.id]
    assert (found["quantity"], found["note"]) == (None, None)
    # A type that is not in the list is an option of every device now.
    await _call(hass, "set_battery", device_id=sensor.id, type="Mignon")
    assert _state(hass, sensor, TYPE).state == "Mignon"
    for device in (sensor, binary):
        assert _state(hass, device, TYPE).attributes["options"][-2:] == [
            "Mignon",
            "not_entered",
        ]

    for data, key in (
        ({"device_id": sensor.id}, "no_battery_field"),
        ({"device_id": lamp.id, "type": "AAA"}, "no_battery"),
        ({"device_id": "nothing", "type": "AAA"}, "no_battery"),
        (
            {"device_id": sensor.id, "replaced": "2026-01-01T10:00:00"},
            "needs_time_zone",
        ),
        (
            {"device_id": sensor.id, "replaced": (T0 + timedelta(hours=1)).isoformat()},
            "in_the_future",
        ),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, "set_battery", **data)
        assert err.value.translation_key == key


async def test_only_administrators(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    hass_admin_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    sensor = _with_battery(hass)
    await _setup(hass, config_entry)
    calls = (
        (
            "select",
            "select_option",
            {"entity_id": _entity_id(hass, sensor, TYPE), "option": "AAA"},
        ),
        (
            "number",
            "set_value",
            {"entity_id": _entity_id(hass, sensor, QUANTITY), "value": 2},
        ),
        (
            "date",
            "set_value",
            {"entity_id": _entity_id(hass, sensor, REPLACED), "date": "2026-12-01"},
        ),
        ("button", "press", {"entity_id": _entity_id(hass, sensor, NOW_BUTTON)}),
        (DOMAIN, "set_battery", {"device_id": sensor.id, "type": "AAA"}),
    )
    for domain, service, data in calls:
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                domain,
                service,
                data,
                blocking=True,
                context=Context(user_id=hass_read_only_user.id),
            )
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "get_batteries",
            blocking=True,
            return_response=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    found = (await _batteries(hass))[sensor.id]
    assert (found["type"], found["quantity"], found["replaced"]) == (None, None, [])

    for domain, service, data in calls:
        await hass.services.async_call(
            domain,
            service,
            data,
            blocking=True,
            context=Context(user_id=hass_admin_user.id),
        )
    found = (await _batteries(hass))[sensor.id]
    # `set_battery` with `type: AAA` takes the quantity back, as before.
    assert (found["type"], found["quantity"]) == ("AAA", None)
    assert len(found["replaced"]) == 2


async def test_the_data_move_with_a_new_main_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "hue", (LIGHT, LIGHT, BATTERY), mac=MAC))
    hass.states.async_set(_ids(hass, main)[2], "40")
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (BATTERY,), mac=MAC))
    hass.states.async_set(_ids(hass, other)[0], "40")
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    await _enter(hass, main, "CR2032")
    await _press(hass, main)
    assert _entity_id(hass, other, TYPE) is None

    dr.async_get(hass).async_remove_device(main.id)
    await _at(hass, freezer, timedelta(seconds=10))

    for which in (TYPE, REPLACED, NOW_BUTTON):
        assert _entity_id(hass, main, which) is None
    assert _state(hass, other, TYPE).state == "CR2032"
    assert _state(hass, other, REPLACED).state == T0.date().isoformat()
    found = await _batteries(hass)
    assert set(found) == {other.id}
    assert found[other.id]["replaced"] == [T0.isoformat()]


def _sensor_device(hass: HomeAssistant, source: MockConfigEntry) -> dr.DeviceEntry:
    """A device with a battery, created as its integration does: added again,
    it gets the id it had."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id,
        identifiers={("zha", "garden_sensor")},
        name="Garden sensor",
    )
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        "zha",
        "garden_sensor_battery",
        config_entry=source,
        device_id=device.id,
        original_device_class="battery",
    )
    hass.states.async_set(entity.entity_id, "50")
    return device


async def test_a_deleted_device_keeps_its_data_for_30_days(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    source = MockConfigEntry(domain="zha")
    source.add_to_hass(hass)
    sensor = _sensor_device(hass, source)
    coordinator = await _setup(hass, config_entry)
    await _call(hass, "set_battery", device_id=sensor.id, type="AAA", replaced=T0)

    # The integration is removed and added again within 30 days.
    dr.async_get(hass).async_remove_device(sensor.id)
    await _at(hass, freezer, timedelta(days=29))
    assert _entity_id(hass, sensor, TYPE) is None
    await coordinator.async_save_now()
    stored = hass_storage[BATTERIES_KEY]["data"]["devices"][sensor.id]
    deleted = datetime.fromisoformat(stored["deleted"])
    assert T0 <= deleted < T0 + timedelta(minutes=10)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["batteries"]["deleted"] == 1

    again = _sensor_device(hass, source)
    assert again.id == sensor.id
    await _at(hass, freezer, timedelta(days=29, seconds=10))
    assert _state(hass, sensor, TYPE).state == "AAA"
    assert _state(hass, sensor, REPLACED).state == T0.date().isoformat()
    await coordinator.async_save_now()
    assert "deleted" not in hass_storage[BATTERIES_KEY]["data"]["devices"][sensor.id]

    # Gone for longer, they go too.
    dr.async_get(hass).async_remove_device(sensor.id)
    await _at(hass, freezer, timedelta(days=30))
    await _at(hass, freezer, timedelta(days=59))
    assert sensor.id in coordinator.devices.batteries.devices
    await _at(hass, freezer, timedelta(days=60, minutes=5))
    assert coordinator.devices.batteries.devices == {}


@pytest.mark.parametrize("direction", ["goes_away", "comes_back"])
async def test_the_battery_source_changes_without_a_message(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, direction: str
) -> None:
    """Battery Notes stays optional: its sensor going or coming changes the
    source of a running problem, nothing else."""
    freezer.move_to(T0)
    phone = async_mock_service(hass, "notify", PHONE.removeprefix("notify."))
    sensor = _with_battery(hass, "8")
    noted = None
    if direction == "goes_away":
        noted = _battery_notes(hass, sensor, "7")
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _call(
        hass, "set_check", check="battery", device_id=sensor.id, level="critical"
    )
    await _call(hass, "set_battery", device_id=sensor.id, type="2x AAA")
    await _at(hass, freezer, timedelta(minutes=11))
    await _at(hass, freezer, timedelta(minutes=12))
    assert _health(hass, sensor).state == "critical"
    assert _checks(hass, sensor)["battery"]["value"] == (7.0 if noted else 8.0)
    assert [c.data["message"] for c in phone] == [
        f"Battery {7 if noted else 8} %, needs 2× AAA."
    ]

    health = _health_id(hass, sensor)
    seen: list[tuple[str, Any]] = []

    @callback
    def _written(event: Event) -> None:
        if event.data["entity_id"] == health:
            new = event.data["new_state"]
            seen.append((new.state, new.attributes["checks"]["battery"]["answer"]))

    hass.bus.async_listen("state_changed", _written)
    if noted is not None:
        # Battery Notes is removed: unloaded first, then out of the registry.
        hass.states.async_set(noted, STATE_UNAVAILABLE, {ATTR_RESTORED: True})
        await hass.async_block_till_done()
        # At once: the Health sensor writes a new value alone hourly only.
        health_now = config_entry.runtime_data.coordinator.health[sensor.id]
        assert health_now["battery"].value == 8.0
        er.async_get(hass).async_remove(noted)
        hass.states.async_remove(noted)
    else:
        _battery_notes(hass, sensor, "7")
    await _at(hass, freezer, timedelta(minutes=13))
    await _at(hass, freezer, timedelta(hours=2))

    assert _checks(hass, sensor)["battery"]["value"] == (8.0 if noted else 7.0)
    assert _health(hass, sensor).state == "critical"
    assert all(s == ("critical", "problem") for s in seen)
    # No message, no all-clear, no new start.
    assert len(phone) == 1


async def test_a_running_problem_survives_every_way_battery_notes_leaves(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Unavailable, removed from the registry, its config entry disabled, and
    back: the problem stays open and nothing is sent: no message, no all-clear."""
    freezer.move_to(T0)
    phone = async_mock_service(hass, "notify", PHONE.removeprefix("notify."))
    sensor = _with_battery(hass, "8")
    noted = _battery_notes(hass, sensor, "7")
    helper = next(e for e in hass.config_entries.async_entries("battery_notes"))
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _call(
        hass, "set_check", check="battery", device_id=sensor.id, level="critical"
    )
    await _at(hass, freezer, timedelta(minutes=11))
    await _at(hass, freezer, timedelta(minutes=12))
    assert _health(hass, sensor).state == "critical"
    assert _checks(hass, sensor)["battery"]["value"] == 7.0
    assert len(phone) == 1

    minutes = 12

    async def _settled(answer: str, value: float | None) -> None:
        nonlocal minutes
        # The registry is looked at after a pause, the house on the next minute.
        await _at(hass, freezer, timedelta(minutes=minutes + 1))
        await _at(hass, freezer, timedelta(minutes=minutes + 2))
        minutes += 20
        await _at(hass, freezer, timedelta(minutes=minutes))
        battery = config_entry.runtime_data.coordinator.health[sensor.id]["battery"]
        assert (battery.answer.value, battery.value) == (answer, value)
        # No message, no all-clear.
        assert len(phone) == 1

    # The helper is unloaded: its sensor is unavailable, then gone.
    hass.states.async_set(noted, STATE_UNAVAILABLE)
    await _settled("unknown", None)
    registry = er.async_get(hass)
    registry.async_remove(noted)
    hass.states.async_remove(noted)
    await _settled("problem", 8.0)

    # It comes back, and is then only disabled with its config entry.
    noted = _battery_notes(hass, sensor, "7")
    await _settled("problem", 7.0)
    helper = hass.config_entries.async_entries("battery_notes")[-1]
    await hass.config_entries.async_set_disabled_by(
        helper.entry_id, ConfigEntryDisabler.USER
    )
    hass.states.async_remove(noted)
    await _settled("problem", 8.0)

    # Enabled again.
    await hass.config_entries.async_set_disabled_by(helper.entry_id, None)
    hass.states.async_set(noted, "7")
    await _settled("problem", 7.0)


async def test_the_data_of_beta_2_need_no_migration(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    """A store and a registry as 0.1.0-beta.2 left them (#82)."""
    freezer.move_to(T0)
    sensor, remote, lamp = (_with_battery(hass) for _ in range(3))
    stored = {
        sensor.id: {"type": "AAA", "quantity": 2, "replaced": [T0.isoformat()]},
        # Entered as free text then: not in the list.
        remote.id: {"type": "Mignon", "replaced": []},
    }
    hass_storage[BATTERIES_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": BATTERIES_KEY,
        "data": {"devices": stored},
    }
    registry = er.async_get(hass)
    for device in (sensor, remote):
        registry.async_get_or_create(
            "text",
            DOMAIN,
            f"{device.id}_battery_type",
            config_entry=config_entry,
            device_id=device.id,
            suggested_object_id=f"{device.id}_battery_type",
        )
    coordinator = await _setup(hass, config_entry)

    # The text is gone from the registry; the select and number took over.
    assert [
        e
        for e in er.async_entries_for_config_entry(registry, config_entry.entry_id)
        if e.domain == "text"
    ] == []
    assert _shown(hass, sensor) == ("AAA", "2")
    assert _state(hass, sensor, REPLACED).state == T0.date().isoformat()
    assert _shown(hass, remote) == ("Mignon", "unknown")
    assert _sources(hass, remote) == (None, None)
    for device in (sensor, remote, lamp):
        assert _state(hass, device, TYPE).attributes["options"][-2:] == [
            "Mignon",
            "not_entered",
        ]
    # A quantity chosen keeps the type.
    await _count(hass, remote, 4)
    assert _shown(hass, remote) == ("Mignon", "4")

    await coordinator.async_save_now()
    assert hass_storage[BATTERIES_KEY]["data"]["devices"] == {
        **stored,
        remote.id: {"type": "Mignon", "quantity": 4, "replaced": []},
    }


async def test_types_named_by_a_sensor_are_options(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lock = _loaded(hass, add_device(hass, "matter", (LIGHT, BATTERY, MATTER_TYPE)))
    _, level, kind = _ids(hass, lock)
    hass.states.async_set(level, "60")
    hass.states.async_set(kind, "2x LR6")
    sensor = _with_battery(hass)
    await _setup(hass, config_entry)

    assert _shown(hass, lock) == ("LR6", "2")
    for device in (lock, sensor):
        assert _state(hass, device, TYPE).attributes["options"][-2:] == [
            "LR6",
            "not_entered",
        ]
    # Chosen for another device, the type stays when the sensor changes.
    await _enter(hass, sensor, "LR6")
    hass.states.async_set(kind, "CR2")
    config_entry.runtime_data.coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert _shown(hass, lock) == ("CR2", "unknown")
    options = _state(hass, sensor, TYPE).attributes["options"]
    assert options.count("CR2") == 1
    assert options[-2:] == ["LR6", "not_entered"]


async def test_diagnostics_count_but_name_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _with_battery(hass)
    await _setup(hass, config_entry)
    await _call(
        hass,
        "set_battery",
        device_id=sensor.id,
        type="Secret cell",
        note="Behind the painting",
        replaced=[T0.isoformat(), (T0 - timedelta(days=9)).isoformat()],
    )
    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["batteries"] == {
        "devices": 1,
        "with_type": 1,
        "with_note": 1,
        "changes": 2,
        "deleted": 0,
        "questions": {
            "open": {"sure": 0, "unsure": 0},
            "answers": {
                "sure_yes": 0,
                "sure_no": 0,
                "sure_none": 0,
                "unsure_yes": 0,
                "unsure_no": 0,
                "unsure_none": 0,
            },
            "entered": 0,
            "taken_back": 0,
            "yes_in_a_row": 0,
        },
    }
    dumped = json.dumps(result)
    for text in (
        "Secret cell",
        "Behind the painting",
        sensor.id,
        T0.date().isoformat(),
    ):
        assert text not in dumped
