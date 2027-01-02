"""Gone devices, incidents from the coordinator and the stored state.

Time is frozen; every check is run by hand with `coordinator.async_refresh()`.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_UNAVAILABLE
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import incidents
from custom_components.dead_parrot.baseline import LEARNING
from custom_components.dead_parrot.const import DOMAIN, SIGNAL_STEP
from custom_components.dead_parrot.coordinator import _day_index, _history_after
from custom_components.dead_parrot.store import STORAGE_KEY

from .helpers import add_signal_sensor, import_means, mark_loaded

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())


@pytest.fixture(autouse=True)
async def _unmark_sources(hass: HomeAssistant):
    """Sources marked as loaded would be unloaded, and imported, at teardown."""
    yield
    for entry in hass.config_entries.async_entries():
        if entry.domain != DOMAIN and entry.state is ConfigEntryState.LOADED:
            entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


def _steps(hass: HomeAssistant) -> list[incidents.Step]:
    steps: list[incidents.Step] = []

    # A plain `steps.append` would run in the executor, after the assertions.
    @callback
    def _add(step: incidents.Step, *_: object) -> None:
        steps.append(step)

    async_dispatcher_connect(hass, SIGNAL_STEP, _add)
    return steps


def _sensor(hass: HomeAssistant, name: str, value: str = "-50") -> er.RegistryEntry:
    entry = add_signal_sensor(hass, name)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, value)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def _check_at(hass: HomeAssistant, freezer, minutes: float):
    freezer.move_to(T0 + timedelta(minutes=minutes))
    coordinator = next(
        iter(hass.config_entries.async_loaded_entries(DOMAIN))
    ).runtime_data.coordinator
    await coordinator.async_refresh()
    return coordinator.data


async def test_gone_after_five_minutes(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    steps = _steps(hass)
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)

    data = await _check_at(hass, freezer, 4)
    assert data[sensor.id].status == LEARNING
    assert steps == []

    data = await _check_at(hass, freezer, 6)
    assert data[sensor.id].status == incidents.GONE
    assert [(s.kind, s.incident.members[sensor.id].kind) for s in steps] == [
        (incidents.OPENED, incidents.GONE)
    ]

    await _check_at(hass, freezer, 11)
    assert len(steps) == 1


async def test_back_again_closes_after_the_recovery_rule(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    # 30 days at -50 dBm: usual level -50, spread 0, limit 10 dB.
    import_means(
        hass,
        sensor.entity_id,
        [(T0.replace(hour=3) - timedelta(days=d), -50.0) for d in range(30)],
    )
    await async_wait_recording_done(hass)
    steps = _steps(hass)
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)
    assert [s.kind for s in steps] == [incidents.OPENED]

    # Back, but 8 dB below the usual level: more than half of the limit.
    hass.states.async_set(sensor.entity_id, "-58")
    data = await _check_at(hass, freezer, 10)
    assert data[sensor.id].status == incidents.WEAKER
    await _check_at(hass, freezer, 90)
    assert [s.kind for s in steps] == [incidents.OPENED]

    # Within half of the limit, for one hour.
    hass.states.async_set(sensor.entity_id, "-52")
    data = await _check_at(hass, freezer, 95)
    assert data[sensor.id].status == incidents.NORMAL
    await _check_at(hass, freezer, 150)
    assert [s.kind for s in steps] == [incidents.OPENED]
    await _check_at(hass, freezer, 155)
    assert [s.kind for s in steps] == [incidents.OPENED, incidents.CLOSED]


async def test_not_in_the_startup_phase(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.set_state(CoreState.starting)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)

    freezer.move_to(T0 + timedelta(minutes=1))
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()

    # Unavailable time counts from minute 11 on.
    assert (await _check_at(hass, freezer, 10))[sensor.id].status == LEARNING
    assert (await _check_at(hass, freezer, 15))[sensor.id].status == LEARNING
    assert (await _check_at(hass, freezer, 16))[sensor.id].status == incidents.GONE


async def test_not_while_its_integration_is_not_loaded(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    steps = _steps(hass)
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    mark_loaded(hass, sensor, ConfigEntryState.NOT_LOADED)

    assert (await _check_at(hass, freezer, 30))[sensor.id].status == LEARNING
    assert steps == []


async def test_not_if_never_available_since_setup(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1", STATE_UNAVAILABLE)
    await _setup(hass, config_entry)

    assert (await _check_at(hass, freezer, 30))[sensor.id].status == LEARNING


async def test_reload_of_another_integration_reports_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensors = [_sensor(hass, f"wifi_drop_{i}") for i in range(6)]
    steps = _steps(hass)
    await _setup(hass, config_entry)

    for sensor in sensors:
        hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
        mark_loaded(hass, sensor, ConfigEntryState.NOT_LOADED)
    await _check_at(hass, freezer, 0.5)

    # Loaded again after a minute; one device stays away.
    freezer.move_to(T0 + timedelta(minutes=1))
    for sensor in sensors:
        mark_loaded(hass, sensor)
    for sensor in sensors[1:]:
        hass.states.async_set(sensor.entity_id, "-50")
    data = await _check_at(hass, freezer, 5.5)
    assert {c.status for c in data.values()} == {LEARNING}
    assert steps == []

    # Five minutes after the reload it counts as gone.
    data = await _check_at(hass, freezer, 6)
    assert data[sensors[0].id].status == incidents.GONE
    assert [s.kind for s in steps] == [incidents.OPENED]


async def test_reload_keeps_incidents_and_sends_no_step_twice(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    steps = _steps(hass)
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)
    assert [s.kind for s in steps] == [incidents.OPENED]

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    stored = hass_storage[STORAGE_KEY]["data"]["incidents"]["incidents"]
    assert [list(i["members"]) for i in stored] == [[sensor.id]]

    coordinator = config_entry.runtime_data.coordinator
    assert [list(i.members) for i in coordinator.incidents.incidents] == [[sensor.id]]
    await _check_at(hass, freezer, 20)
    assert [s.kind for s in steps] == [incidents.OPENED]

    # Back for an hour: the incident from before the reload closes.
    hass.states.async_set(sensor.entity_id, "-50")
    await _check_at(hass, freezer, 25)
    await _check_at(hass, freezer, 85)
    assert [s.kind for s in steps] == [incidents.OPENED, incidents.CLOSED]
    assert coordinator.incidents.incidents == []


async def test_saved_with_a_delay(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)
    assert STORAGE_KEY not in hass_storage

    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(hass_storage[STORAGE_KEY]["data"]["incidents"]["incidents"]) == 1


@pytest.mark.parametrize(
    "stored",
    [
        {"version": 1, "data": {"incidents": "not a state", "accepted": []}},
        {"version": 1, "data": ["not", "a", "dict"]},
        {"version": 1, "data": {"incidents": {"version": 1, "next_id": "x"}}},
        {"version": 99, "data": {}},
        {"version": 1, "data": {"accepted": {"abc": "yesterday", "def": 3}}},
    ],
)
async def test_broken_stored_file_does_not_stop_setup(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_storage: dict[str, Any],
    stored: dict[str, Any],
) -> None:
    hass_storage[STORAGE_KEY] = stored
    coordinator = await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    assert coordinator.incidents.incidents == []
    assert coordinator.accepted == {}


async def test_accept_starts_the_history_again(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    import_means(
        hass,
        sensor.entity_id,
        [(T0.replace(hour=3) - timedelta(days=d), -50.0) for d in range(30)],
    )
    await async_wait_recording_done(hass)
    steps = _steps(hass)
    coordinator = await _setup(hass, config_entry)
    assert coordinator.data[sensor.id].result.usual == -50.0
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)

    await coordinator.async_accept_device(sensor.id)
    assert [s.kind for s in steps] == [incidents.OPENED, incidents.ACCEPTED]
    assert coordinator.accepted == {sensor.id: T0 + timedelta(minutes=6)}
    assert coordinator.data[sensor.id].result.status == LEARNING

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    coordinator = config_entry.runtime_data.coordinator
    assert coordinator.accepted == {sensor.id: T0 + timedelta(minutes=6)}
    assert coordinator.data[sensor.id].result.status == LEARNING


async def test_removing_the_integration_deletes_its_file(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert STORAGE_KEY in hass_storage

    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert STORAGE_KEY not in hass_storage


def test_frozen_and_accepted_days() -> None:
    series = [1.0, 2.0, 3.0, 4.0, 5.0]  # the five days before T0
    today = T0.date()
    # A problem that began two days ago: the window ends before that day.
    assert _day_index(series, today, T0 - timedelta(days=2)) == 3
    assert _day_index(series, today, T0) == 5
    assert _day_index(series, today, T0 - timedelta(days=30)) == 0
    # Accepted three days ago: that day and the ones before it are left out.
    assert _history_after(series, today, T0 - timedelta(days=3)) == [
        None,
        None,
        None,
        4.0,
        5.0,
    ]
    assert _history_after(series, today, T0) == [None] * 5
    assert _history_after(series, today, T0 - timedelta(days=30)) == series
