"""`offline` of a device whose connection sensor stays available (#97).

Time is frozen; the minute timer is fired by moving the clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .helpers import add_device, device_entities
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _offline,
    _setup,
    _since,
    _unmark_sources,
)
from .test_own_checks import _checks, _own

STATUS = ("binary_sensor", None, "connectivity")
# A lock: `offline` is critical after 15 minutes.
LOCK = ("lock", None)
SENSOR = ("sensor", None)


def _split(hass: HomeAssistant, device: dr.DeviceEntry) -> tuple[str, list[str]]:
    """The connection sensor of the device and its other entities."""
    ent_reg = er.async_get(hass)
    ids = device_entities(hass, device)
    status = next(
        e for e in ids if ent_reg.async_get(e).original_device_class == "connectivity"
    )
    return status, [e for e in ids if e != status]


def _esphome(hass: HomeAssistant, *entities) -> tuple[dr.DeviceEntry, str, list[str]]:
    device = _loaded(hass, add_device(hass, "esphome", entities))
    status, others = _split(hass, device)
    return device, status, others


async def _set(hass: HomeAssistant, states: dict[str, str]) -> None:
    for entity_id, state in states.items():
        hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()


async def test_status_off_and_the_rest_unavailable_is_offline(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, others = _esphome(hass, STATUS, LOCK, SENSOR)
    await _setup(hass, config_entry)

    await _set(hass, dict.fromkeys(others, STATE_UNAVAILABLE))
    assert _offline(hass, device)["reason"] is None
    # The outage starts when the last of them went away.
    await _at(hass, freezer, timedelta(minutes=2))
    await _set(hass, {status: "off"})
    assert _offline(hass, device)["reason"] == "waiting"
    assert _since(hass, device) == T0 + timedelta(minutes=2)

    # The waiting time and level of the device.
    await _at(hass, freezer, timedelta(minutes=16))
    assert _health(hass, device).state == "ok"
    await _at(hass, freezer, timedelta(minutes=17))
    state = _health(hass, device)
    assert state.state == "critical"
    assert state.attributes["checks"]["offline"]["reason"] == "gone"

    # The sensor `on` ends it.
    await _set(hass, {status: "on"})
    assert _health(hass, device).state == "ok"
    assert _offline(hass, device)["since"] is None


async def test_another_entity_back_ends_it(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, others = _esphome(hass, STATUS, LOCK, SENSOR)
    await _setup(hass, config_entry)

    await _set(hass, {status: "off"})
    await _at(hass, freezer, timedelta(minutes=1))
    await _set(hass, dict.fromkeys(others, STATE_UNAVAILABLE))
    assert _since(hass, device) == T0 + timedelta(minutes=1)
    await _at(hass, freezer, timedelta(minutes=16))
    assert _health(hass, device).state == "critical"

    await _set(hass, {others[0]: "12"})
    assert _health(hass, device).state == "ok"
    assert _offline(hass, device)["since"] is None


async def test_status_off_and_another_entity_available_is_not_offline(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, others = _esphome(hass, STATUS, LOCK, SENSOR)
    await _setup(hass, config_entry)

    await _set(hass, {status: "off", others[0]: STATE_UNAVAILABLE})
    await _at(hass, freezer, timedelta(hours=1))
    assert _offline(hass, device) | {"since": None} == {
        "answer": "ok",
        "level": None,
        "reason": None,
        "value": None,
        "since": None,
    }


async def test_a_connection_sensor_alone_is_as_before(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device = _loaded(hass, add_device(hass, "esphome", (STATUS, ("button", None))))
    (status,) = (
        e for e in device_entities(hass, device) if e.startswith("binary_sensor.")
    )
    await _setup(hass, config_entry)

    await _set(hass, {status: "off"})
    await _at(hass, freezer, timedelta(days=1))
    assert _offline(hass, device)["answer"] == "ok"
    assert _offline(hass, device)["reason"] is None

    await _set(hass, {status: STATE_UNAVAILABLE})
    assert _offline(hass, device)["reason"] == "waiting"


async def test_a_bridge_with_devices_behind_it_is_not_offline(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    source = MockConfigEntry(domain="mqtt")
    source.add_to_hass(hass)
    bridge = add_device(hass, "mqtt", (STATUS, LOCK), source=source)
    child = add_device(hass, "mqtt", (LOCK,), source=source)
    dr.async_get(hass).async_update_device(child.id, via_device_id=bridge.id)
    _loaded(hass, bridge)
    status, others = _split(hass, bridge)
    await _setup(hass, config_entry)

    await _set(hass, {status: "off"} | dict.fromkeys(others, STATE_UNAVAILABLE))
    await _at(hass, freezer, timedelta(hours=1))
    assert _offline(hass, bridge)["answer"] == "ok"
    assert _offline(hass, bridge)["reason"] is None


async def test_an_own_check_on_the_connection_sensor(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, status, others = _esphome(hass, STATUS, LOCK, SENSOR)
    await _setup(hass, config_entry)
    key = await _own(
        hass,
        name="Status lost",
        entity_id=status,
        condition="off",
        level="daily",
        after=5,
    )

    await _set(hass, {status: "off"})
    await _at(hass, freezer, timedelta(minutes=5))
    checks = _checks(hass, device)
    assert checks[key]["answer"] == "problem"
    assert checks[key]["level"] == "daily"
    assert datetime.fromisoformat(checks[key]["since"]) == T0
    # The rest is there: the device is not offline.
    assert checks["offline"]["answer"] == "ok"
