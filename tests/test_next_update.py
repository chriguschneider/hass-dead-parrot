"""What would be updated next, and the sensor that shows it (#228, ADR-0013
sections 3, 4 and 7): the dry run, nothing is installed.

The first half is pure Python, the second goes through Home Assistant with the
clock moved.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import updates
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.updates import Candidate, OpenUpdate

from .test_devices import T0, _at, _setup, _unmark_sources  # noqa: F401
from .test_rollout import _device, _get_updates

SENSOR = "sensor.dead_parrot_next_update"
UPDATE = "update"
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def _candidate(
    name: str,
    integration: str,
    due_at: datetime | None,
    *,
    problem: bool = False,
) -> Candidate:
    update = OpenUpdate(
        entity_id=name,
        name=name,
        installed="1.0",
        latest="1.1",
        integration=integration,
    )
    limit = updates.time_limit(update)
    assert limit is not None
    return Candidate(update, limit, due_at, problem)


def _names(items: Any) -> list[str]:
    return [i.update.name for i in items]


def test_order() -> None:
    """ADR-0013 section 4: the shorter time limit first, then due the longest,
    then by name; a device with a problem is passed over."""
    now = T0 + 10 * DAY
    found = updates.plan(
        [
            # Slow group: Zigbee/Z-Wave, 12 hours.
            _candidate("slow old", "zwave_js", T0 + 1 * DAY),
            _candidate("slow new", "zwave_js", T0 + 3 * DAY),
            # Fast group: Wi-Fi, 1 hour.
            _candidate("fast new", "shelly", T0 + 5 * DAY),
            _candidate("fast old b", "esphome", T0 + 2 * DAY),
            _candidate("fast old a", "shelly", T0 + 2 * DAY),
            # Fast and the longest due, but it has a problem.
            _candidate("fast sick", "shelly", T0, problem=True),
            # Not waited yet, and not seen yet.
            _candidate("fast later", "shelly", now + HOUR),
            _candidate("fast unseen", "shelly", None),
        ],
        now,
    )
    assert _names(found.ordered) == [
        "fast old a",
        "fast old b",
        "fast new",
        "slow old",
        "slow new",
    ]
    assert _names(found.waiting) == ["fast sick", "fast later", "fast unseen"]
    assert found.state == updates.DUE


def test_the_plan_is_idle_waiting_or_due() -> None:
    now = T0 + DAY
    assert updates.plan([], now).state == updates.IDLE
    later = _candidate("a", "shelly", now + HOUR)
    assert updates.plan([later], now).state == updates.WAITING
    assert updates.plan([later], now + HOUR).state == updates.DUE
    sick = _candidate("b", "shelly", T0, problem=True)
    assert updates.plan([sick], now).state == updates.WAITING


# --- Through Home Assistant ---------------------------------------------------


async def _automatic(hass: HomeAssistant, **data: Any) -> None:
    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": UPDATE, "install": "automatic", **data},
        blocking=True,
    )
    await hass.async_block_till_done()


async def _listing(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    return {u["entity_id"]: u for u in (await _get_updates(hass))["updates"]}


async def test_without_any_setting_the_sensor_is_idle(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _, entity_id = _device(hass)
    await _setup(hass, config_entry)

    state = hass.states.get(SENSOR)
    assert state is not None
    assert state.state == "idle"
    assert state.attributes["options"] == [
        "idle",
        "waiting",
        "due",
        "running",
        "stopped",
    ]
    assert {k: state.attributes[k] for k in ("device_id", "name", "due")} == {
        "device_id": None,
        "name": None,
        "due": None,
    }
    found = (await _listing(hass))[entity_id]
    assert (found["due"], found["position"]) == (False, None)

    # Even long after: manual is never due.
    await _at(hass, freezer, timedelta(days=30))
    assert hass.states.get(SENSOR).state == "idle"


async def test_a_group_on_automatic(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp, lamp_entity = _device(hass, "zwave_js", model="Lamp")
    lock, lock_entity = _device(
        hass, "zwave_js", extra=(("lock", None),), model="Lock"
    )
    await _setup(hass, config_entry)
    group = (
        await hass.services.async_call(
            "dead_parrot",
            "set_group",
            {"name": "Garden", "devices": [lamp.id, lock.id]},
            blocking=True,
            return_response=True,
        )
    )["group_id"]
    await _automatic(hass, group_id=group, wait=1)

    state = hass.states.get(SENSOR)
    assert state.state == "waiting"
    assert state.attributes["device_id"] == lamp.id
    assert state.attributes["entity_id"] == lamp_entity
    assert state.attributes["installed_version"] == "1.0"
    assert state.attributes["latest_version"] == "1.1"
    assert state.attributes["due"] == (T0 + DAY).isoformat()

    await _at(hass, freezer, DAY + timedelta(minutes=1))
    found = await _listing(hass)
    assert (found[lamp_entity]["due"], found[lamp_entity]["position"]) == (True, 1)
    # A rule, not a setting: the lock is never due.
    assert (found[lock_entity]["due"], found[lock_entity]["position"]) == (
        False,
        None,
    )
    state = hass.states.get(SENSOR)
    assert (state.state, state.attributes["device_id"]) == ("due", lamp.id)


async def test_the_order_over_two_groups_and_a_device_with_a_problem(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    slow, slow_entity = _device(hass, "zwave_js", model="Slow")
    fast, fast_entity = _device(hass, "shelly", model="Fast")
    sick, sick_entity = _device(hass, "shelly", model="Sick")
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator
    for name, devices in (("Slow", [slow.id]), ("Fast", [fast.id, sick.id])):
        group = (
            await hass.services.async_call(
                "dead_parrot",
                "set_group",
                {"name": name, "devices": devices},
                blocking=True,
                return_response=True,
            )
        )["group_id"]
        await _automatic(hass, group_id=group, wait=0)
    await _at(hass, freezer, timedelta(minutes=1))

    found = await _listing(hass)
    # The fast group goes first, the slow one after both of its devices.
    assert {found[e]["position"] for e in (fast_entity, sick_entity)} == {1, 2}
    assert found[slow_entity]["position"] == 3

    # A `daily` problem passes the device over; the others do not wait for it.
    coordinator.devices.results[sick.id] = {
        "offline": CheckResult(Answer.PROBLEM, Level.DAILY, "gone")
    }
    found = await _listing(hass)
    assert (found[sick_entity]["due"], found[sick_entity]["position"]) == (False, None)
    assert [found[e]["position"] for e in (fast_entity, slow_entity)] == [1, 2]

    # `info` is no reason to wait.
    coordinator.devices.results[sick.id] = {
        "offline": CheckResult(Answer.PROBLEM, Level.INFO, "weak")
    }
    assert (await _listing(hass))[sick_entity]["due"] is True


async def test_the_sensor_turns_due_by_the_clock_and_writes_only_on_change(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    await _automatic(hass, wait=1)

    writes: list[Event] = []
    hass.bus.async_listen(
        EVENT_STATE_CHANGED,
        lambda event: writes.append(event)
        if event.data["entity_id"] == SENSOR
        else None,
    )

    # Hours go by without anything changing: no write.
    for hours in (1, 5, 10, 20):
        await _at(hass, freezer, hours * HOUR)
    assert hass.states.get(SENSOR).state == "waiting"
    assert writes == []

    # No state change of the update entity: the clock does it.
    await _at(hass, freezer, DAY + timedelta(minutes=1))
    assert hass.states.get(SENSOR).state == "due"
    assert hass.states.get(SENSOR).attributes["device_id"] == device.id
    assert len(writes) == 1

    await _at(hass, freezer, DAY + timedelta(hours=3))
    assert len(writes) == 1
