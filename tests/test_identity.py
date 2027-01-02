"""A device's identity and the names of its checks stay (#59).

The main entry of a device is chosen once; fault and value checks keep the
name they were given first; any entry of a device leaves out the device.
Time is frozen; the minute timer and the registry debouncer are fired by
moving the clock.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import count
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES, DOMAIN
from custom_components.dead_parrot.store import DEVICES_KEY

from .helpers import add_device, add_signal_sensor, mark_loaded
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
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
from .test_notify import PHONE, SMOKE, _options, _phone, _sensor_of, _smoke, _with

LIGHT = ("light", None)
SENSOR = ("sensor", None)
_extra = count(1)


async def _call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, service, data, blocking=True)


def _add_entities(
    hass: HomeAssistant,
    device: dr.DeviceEntry,
    *entities: tuple[str, str | None] | tuple[str, str | None, str],
    state: str = "on",
) -> list[str]:
    """More entities of the device's own integration."""
    source = hass.config_entries.async_get_entry(device.config_entry_id)
    assert source is not None
    added = []
    for domain, key, *device_class in entities:
        entity = er.async_get(hass).async_get_or_create(
            domain,
            source.domain,
            f"extra_{next(_extra)}",
            config_entry=source,
            device_id=device.id,
            translation_key=key,
            original_device_class=device_class[0] if device_class else None,
        )
        hass.states.async_set(entity.entity_id, state)
        added.append(entity.entity_id)
    return added


def _checks(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"]


def _registry_id(hass: HomeAssistant, entity_id: str) -> str:
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    return entry.id


# --- 1. the main entry of a device stays -------------------------------------


async def test_the_main_entry_stays_when_another_gets_more_entities(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "shelly", (LIGHT,), mac=MAC))
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (SENSOR,), mac=MAC))
    await _setup(hass, config_entry)
    health = _health_id(hass, main)
    assert health is not None
    assert _health_id(hass, other) is None
    await _call(hass, "set_check", check="offline", device_id=main.id, level="info")
    await _call(hass, "mute", device_id=main.id, until="2027-01-01")

    def _still_main() -> None:
        assert _health_id(hass, main) == health
        assert _health_id(hass, other) is None
        state = _health(hass, main)
        assert state.attributes["new"] is False
        assert state.attributes["muted_until"].startswith("2027-01-01")
        assert _offline(hass, main)["adjusted"] is True

    # The other entry now has more entities of its own.
    _add_entities(hass, other, SENSOR, SENSOR)
    await _at(hass, freezer, timedelta(seconds=10))
    _still_main()

    # Also over a restart, with yet more entities added meanwhile.
    await _restart(
        hass,
        config_entry,
        freezer,
        timedelta(hours=1),
        lambda: _add_entities(hass, other, SENSOR, SENSOR),
    )
    _still_main()


@pytest.mark.parametrize("restart", [False, True])
async def test_a_removed_main_entry_hands_on_what_is_kept(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    restart: bool,
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "hue", (LIGHT, LIGHT), mac=MAC))
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (LIGHT,), mac=MAC))
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    _set_all(hass, main, STATE_UNAVAILABLE)
    _set_all(hass, other, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _since(hass, main) == T0
    await _call(hass, "set_check", check="offline", device_id=main.id, after=2880)
    await _call(
        hass, "mute", device_id=main.id, check="offline", until="2027-01-01"
    )
    assert _health_id(hass, other) is None

    def _remove() -> None:
        dr.async_get(hass).async_remove_device(main.id)

    if restart:
        await _restart(hass, config_entry, freezer, timedelta(hours=1), _remove)
    else:
        _remove()
        await _at(hass, freezer, timedelta(seconds=10))

    # The same device: not new, its setting, mute and outage follow.
    assert _health(hass, other).attributes["new"] is False
    offline = _offline(hass, other)
    assert offline["adjusted"] is True
    assert offline["muted_until"].startswith("2027-01-01")
    assert _since(hass, other) == T0
    await config_entry.runtime_data.coordinator.async_save_now()
    stored = hass_storage[DEVICES_KEY]["data"]["devices"]
    assert main.id not in stored
    assert stored[other.id]["offline_since"] == T0.isoformat()


# --- 2. the names of fault and value checks stay ------------------------------


async def test_an_open_alarm_is_not_sent_again_for_a_second_sensor(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    first = _sensor_of(hass, smoke)
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(first, "on")
    await _at(hass, freezer, timedelta(seconds=31))
    assert len(phone) == 1

    (second,) = _add_entities(hass, smoke, SMOKE, state="off")
    await _at(hass, freezer, timedelta(minutes=1))
    await _at(hass, freezer, timedelta(minutes=5))
    # Neither cleared nor sent again.
    assert len(phone) == 1
    checks = _checks(hass, smoke)
    assert checks["fault:smoke"]["entity"] == first
    assert checks[f"fault:smoke:{_registry_id(hass, second)}"]["entity"] == second


async def test_names_and_a_mute_stay_with_a_second_sensor_and_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    smoke = _smoke(hass)
    first = _sensor_of(hass, smoke)
    await _setup(hass, config_entry)
    await _call(
        hass, "mute", device_id=smoke.id, check="fault:smoke", until="2027-01-01"
    )

    (second,) = _add_entities(hass, smoke, SMOKE, state="off")
    await _at(hass, freezer, timedelta(seconds=10))
    names = {"fault:smoke": first, f"fault:smoke:{_registry_id(hass, second)}": second}

    def _same() -> None:
        checks = _checks(hass, smoke)
        assert {name: checks[name]["entity"] for name in names} == names
        assert checks["fault:smoke"]["muted_until"].startswith("2027-01-01")

    _same()
    await _restart(hass, config_entry, freezer, timedelta(hours=1))
    _same()


async def test_the_oldest_of_several_found_at_once_gets_the_plain_name(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    # The newer sensor comes first in the registry.
    freezer.move_to(T0 + timedelta(hours=1))
    alarm = _loaded(hass, add_device(hass, "shelly", (SMOKE,), state="off"))
    newer = _sensor_of(hass, alarm)
    freezer.move_to(T0)
    (oldest,) = _add_entities(hass, alarm, SMOKE, state="off")
    await _setup(hass, config_entry)

    checks = _checks(hass, alarm)
    assert checks["fault:smoke"]["entity"] == oldest
    assert checks[f"fault:smoke:{_registry_id(hass, newer)}"]["entity"] == newer

    # A setting for all devices applies to every one of them.
    await _call(hass, "set_check", check="fault:smoke", level="daily")
    assert all(
        result["adjusted"] is True
        for name, result in _checks(hass, alarm).items()
        if name.startswith("fault:smoke")
    )


# --- 3. any entry leaves out the whole device ---------------------------------


@pytest.mark.parametrize("left_out", ["main", "signal"])
async def test_any_entry_leaves_out_the_device(
    hass: HomeAssistant, freezer, left_out: str
) -> None:
    freezer.move_to(T0)
    sensor = add_signal_sensor(hass, "wifi_drop_1")
    mark_loaded(hass, sensor)
    hass.states.async_set(sensor.entity_id, "-50")
    radio = dr.async_get(hass).async_get(sensor.device_id)
    assert radio is not None
    (mac,) = (value for _, value in radio.connections)
    freezer.tick(1)
    # More entities: the main entry, though the signal sensor is on the other.
    main = _loaded(hass, add_device(hass, "esphome", (LIGHT, LIGHT), mac=mac))
    excluded = main.id if left_out == "main" else radio.id
    entry = MockConfigEntry(domain=DOMAIN, options={CONF_EXCLUDED_DEVICES: [excluded]})
    entry.add_to_hass(hass)
    coordinator = await _setup(hass, entry)

    assert _health_id(hass, main) is None
    assert _health_id(hass, radio) is None
    assert coordinator.data == {}
    assert hass.states.get("sensor.dead_parrot_health").attributes["ok"] == 0
