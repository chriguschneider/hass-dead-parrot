"""`battery` and `fault` on the Health sensor of a device (#48).

Time is frozen; the minute timer is fired by moving the clock.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.store import DEVICES_KEY

from .helpers import add_device
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    T0,
    _at,
    _health,
    _health_id,
    _loaded,
    _restart,
    _set_all,
    _setup,
    _unmark_sources,
)

BATTERY = ("sensor", None, "battery")
LOW_BATTERY = ("binary_sensor", None, "battery")
PROBLEM = ("binary_sensor", None, "problem")
SMOKE = ("binary_sensor", None, "smoke")


def _ids(hass: HomeAssistant, device: dr.DeviceEntry) -> list[str]:
    """Entity ids of the device's own integration, in the order they were
    added."""
    entities = [
        e
        for e in er.async_entries_for_device(er.async_get(hass), device.id)
        if e.config_entry_id == device.config_entry_id
    ]
    entities.sort(key=lambda e: int(e.unique_id.rsplit("_", 1)[1]))
    return [e.entity_id for e in entities]


def _checks(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"]


def _battery_notes(hass: HomeAssistant, device: dr.DeviceEntry, state: str) -> str:
    """The battery sensor Battery Notes, a helper, adds to the device."""
    helper = MockConfigEntry(domain="battery_notes")
    helper.add_to_hass(hass)
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        "battery_notes",
        f"{device.id}_battery_plus",
        config_entry=helper,
        device_id=device.id,
        translation_key="battery_plus",
        original_device_class="battery",
    )
    hass.states.async_set(entity.entity_id, state)
    return entity.entity_id


async def test_battery_source_order(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    # Battery Notes first, though the device's own sensor is lower.
    noted = add_device(hass, "zha", (BATTERY, LOW_BATTERY), state="on")
    hass.states.async_set(_ids(hass, noted)[0], "5")
    noted_id = _battery_notes(hass, noted, "25")
    # The device's own sensors: the lowest counts, the binary one not at all.
    own = add_device(hass, "zha", (BATTERY, BATTERY, LOW_BATTERY), state="on")
    first, second, _ = _ids(hass, own)
    hass.states.async_set(first, "80")
    hass.states.async_set(second, "8")
    # Only a binary sensor: `on` is low, without a value.
    binary = add_device(hass, "zha", (LOW_BATTERY, ("light", None)), state="on")
    # They charge themselves: no battery to change.
    mower = add_device(hass, "husqvarna_automower", (BATTERY,), state="3")
    nothing = add_device(hass, "zha", (("light", None),))
    await _setup(hass, config_entry)

    assert _checks(hass, noted)["battery"] == {
        "answer": "problem",
        "level": "info",
        "reason": "low",
        "value": 25.0,
        "since": None,
    }
    assert _checks(hass, own)["battery"]["value"] == 8.0
    assert _health(hass, own).state == "daily"
    assert _checks(hass, binary)["battery"] | {"answer": None} == {
        "answer": None,
        "level": "daily",
        "reason": "low",
        "value": None,
        "since": None,
    }
    for device in (mower, nothing):
        assert "battery" not in _checks(hass, device)

    hass.states.async_set(noted_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _checks(hass, noted)["battery"]["answer"] == "unknown"


async def test_battery_limits_and_the_5_points(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device = add_device(hass, "zha", (BATTERY, ("light", None)), state="on")
    sensor = _ids(hass, device)[0]
    hass.states.async_set(sensor, "50")
    await _setup(hass, config_entry)

    seen = []
    for value in ("50", "30", "29", "33", "10", "9", "14", "15", "34", "35", "31"):
        hass.states.async_set(sensor, value)
        await hass.async_block_till_done()
        seen.append(_health(hass, device).state)
    assert seen == [
        "ok",
        "ok",
        "info",
        "info",
        "info",
        "daily",
        "daily",
        "info",
        "info",
        "ok",
        "ok",
    ]


async def test_a_device_that_dies_with_a_low_battery(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    low = _loaded(hass, add_device(hass, "zha", (BATTERY, ("light", None))))
    full = _loaded(hass, add_device(hass, "zha", (BATTERY, ("light", None))))
    hass.states.async_set(_ids(hass, low)[0], "8")
    hass.states.async_set(_ids(hass, full)[0], "80")
    await _setup(hass, config_entry)
    assert _health(hass, low).state == "daily"

    _set_all(hass, low, STATE_UNAVAILABLE)
    _set_all(hass, full, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    # The last value is why it went away.
    assert _checks(hass, low)["battery"] | {"value": None} == {
        "answer": "problem",
        "level": "daily",
        "reason": "low",
        "value": None,
        "since": None,
    }
    assert _checks(hass, low)["battery"]["value"] == 8.0
    assert _checks(hass, full)["battery"]["answer"] == "unknown"

    # Over a restart, while it is still away.
    await _restart(hass, config_entry, freezer, timedelta(hours=1))
    stored = hass_storage[DEVICES_KEY]["data"]["devices"]
    assert stored[low.id]["battery"] == {"level": "daily", "value": 8.0}
    assert _checks(hass, low)["battery"]["value"] == 8.0
    assert _health(hass, low).state == "daily"

    # A new battery: back and fine.
    hass.states.async_set(_ids(hass, low)[0], "100")
    hass.states.async_set(_ids(hass, low)[1], "on")
    await hass.async_block_till_done()
    assert _health(hass, low).state == "ok"


async def test_the_lock(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    door = _loaded(
        hass, add_device(hass, "zwave_js", (("lock", None),), state="locked")
    )
    (lock,) = _ids(hass, door)
    await _setup(hass, config_entry)
    assert _checks(hass, door)["fault:lock"] == {
        "answer": "ok",
        "level": None,
        "reason": None,
        "value": None,
        "since": None,
        "entity": lock,
    }

    # 2 seconds of `jammed` while locking are nothing.
    hass.states.async_set(lock, "jammed")
    await hass.async_block_till_done()
    assert _checks(hass, door)["fault:lock"]["reason"] == "waiting"
    freezer.tick(2)
    hass.states.async_set(lock, "locked")
    await _at(hass, freezer, timedelta(minutes=2))
    assert _health(hass, door).state == "ok"
    assert _checks(hass, door)["fault:lock"]["since"] is None

    # 1 minute is critical.
    await _at(hass, freezer, timedelta(minutes=10))
    hass.states.async_set(lock, "jammed")
    await _at(hass, freezer, timedelta(minutes=10, seconds=59))
    assert _health(hass, door).state == "ok"
    await _at(hass, freezer, timedelta(minutes=11))
    assert _health(hass, door).state == "critical"
    fault = _checks(hass, door)["fault:lock"]
    assert fault["reason"] == "fault"
    assert datetime.fromisoformat(fault["since"]) == T0 + timedelta(minutes=10)
    assert hass.states.get(HOUSE).state == "critical"

    # Unlocked again ends it.
    hass.states.async_set(lock, "unlocked")
    await hass.async_block_till_done()
    assert _health(hass, door).state == "ok"


async def test_a_holding_time_survives_a_restart(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    disk = ("binary_sensor", "disk_exceed_bad_sector_thr", "problem")
    nas = _loaded(hass, add_device(hass, "synology_dsm", (disk,), state="off"))
    (sensor,) = _ids(hass, nas)
    await _setup(hass, config_entry)
    hass.states.async_set(sensor, "on")
    await hass.async_block_till_done()
    name = "fault:disk_exceed_bad_sector_thr"
    assert _checks(hass, nas)[name]["reason"] == "waiting"

    await _restart(
        hass,
        config_entry,
        freezer,
        timedelta(minutes=3),
        lambda: hass.states.async_set(sensor, STATE_UNAVAILABLE),
    )
    stored = hass_storage[DEVICES_KEY]["data"]["devices"][nas.id]
    assert len(stored["fault_since"]) == 1
    assert _checks(hass, nas)[name]["answer"] == "unknown"
    hass.states.async_set(sensor, "on")
    await _at(hass, freezer, timedelta(minutes=4))
    assert _checks(hass, nas)[name]["reason"] == "waiting"
    await _at(hass, freezer, timedelta(minutes=5))
    assert _health(hass, nas).state == "critical"
    assert datetime.fromisoformat(_checks(hass, nas)[name]["since"]) == T0


async def test_unset_changes_no_level_and_is_counted(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plant = _loaded(hass, add_device(hass, "zha", (PROBLEM, PROBLEM, ("light", None))))
    first, second, _ = _ids(hass, plant)
    leak = _loaded(
        hass, add_device(hass, "zha", (("binary_sensor", None, "moisture"),))
    )
    # A helper's fault sensor on the device is not watched.
    helper = MockConfigEntry(domain="template")
    helper.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "template",
        "garden_problem",
        config_entry=helper,
        device_id=leak.id,
        original_device_class="problem",
    )
    await _setup(hass, config_entry)

    checks = _checks(hass, plant)
    registry = er.async_get(hass)
    # The first sensor has the plain name, the second its registry id (#59).
    names = ("fault:problem", f"fault:problem:{registry.async_get(second).id}")
    for name, entity_id in zip(names, (first, second), strict=True):
        assert checks[name] == {
            "answer": "unset",
            "level": None,
            "reason": None,
            "value": None,
            "since": None,
            "entity": entity_id,
        }
    assert _health(hass, plant).state == "ok"
    assert set(_checks(hass, leak)) == {"offline", "fault:moisture"}
    assert _health(hass, leak).state == "ok"

    house = hass.states.get(HOUSE)
    assert house.state == "ok"
    assert house.attributes["unset"] == 3
    assert house.attributes["ok"] == 2

    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["unset"] == 3
    dumped = json.dumps(result).lower()
    assert "test device" not in dumped
    assert "binary_sensor." not in dumped


async def test_the_highest_check_decides(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    alarm = _loaded(hass, add_device(hass, "zha", (BATTERY, SMOKE), state="off"))
    battery, smoke = _ids(hass, alarm)
    hass.states.async_set(battery, "20")
    await _setup(hass, config_entry)
    assert _health(hass, alarm).state == "info"

    # Smoke is critical at once, and the house with it.
    hass.states.async_set(smoke, "on")
    await hass.async_block_till_done()
    assert _health(hass, alarm).state == "critical"
    assert _checks(hass, alarm)["battery"]["level"] == "info"
    assert hass.states.get(HOUSE).attributes["critical"] == 1

    hass.states.async_set(smoke, "off")
    await hass.async_block_till_done()
    assert _health(hass, alarm).state == "info"


async def test_a_name_chosen_by_the_user_has_no_influence(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    alarm = _loaded(hass, add_device(hass, "zha", (SMOKE,), state="on"))
    (smoke,) = _ids(hass, alarm)
    await _setup(hass, config_entry)
    before = _checks(hass, alarm)["fault:smoke"]
    assert before["level"] == "critical"

    er.async_get(hass).async_update_entity(
        smoke, name="Kitchen problem", new_entity_id="binary_sensor.kitchen_problem"
    )
    hass.states.async_set("binary_sensor.kitchen_problem", "on")
    await _at(hass, freezer, timedelta(seconds=10))
    after = _checks(hass, alarm)
    assert set(after) == {"offline", "fault:smoke"}
    assert after["fault:smoke"] == before | {"entity": "binary_sensor.kitchen_problem"}


async def test_services_only_when_a_fault_row_covers_them(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    service = dr.DeviceEntryType.SERVICE
    twin = add_device(
        hass,
        "bright_side",
        (("binary_sensor", "weak_panel", "problem"), BATTERY),
        entry_type=service,
    )
    other = add_device(hass, "backup", (PROBLEM,), entry_type=service)
    # Not watched for offline: a fault sensor is enough for a Health sensor.
    cast = add_device(hass, "cast", (("media_player", None), BATTERY))
    hass.states.async_set(_ids(hass, cast)[1], "15")
    await _setup(hass, config_entry)

    assert _health_id(hass, other) is None
    # Only its fault sensors: no offline, no battery.
    assert set(_checks(hass, twin)) == {"fault:weak_panel"}
    hass.states.async_set(_ids(hass, twin)[0], "on")
    await _at(hass, freezer, timedelta(minutes=5))
    assert _health(hass, twin).state == "daily"

    assert set(_checks(hass, cast)) == {"battery"}
    assert _health(hass, cast).state == "info"
