"""Bluetooth is measured at the strongest scanner (ADR-0006).

The scanners are a stand-in (`bluetooth` fixture); the measured hours go into
the in-memory recorder as external statistics.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components.recorder import statistics
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    async_list_statistic_ids,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import incidents, sources
from custom_components.dead_parrot.baseline import LEARNING, NORMAL
from custom_components.dead_parrot.const import (
    DOMAIN,
    RADIO_BLUETOOTH,
    SIGNAL_STEP,
)
from custom_components.dead_parrot.store import STORAGE_KEY

from .helpers import (
    BLUETOOTH,
    FakeBluetooth,
    add_signal_sensor,
    bluetooth_address,
    import_means,
)

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())


def _bt_sensor(hass: HomeAssistant, name: str, value: str = "-90") -> er.RegistryEntry:
    entry = add_signal_sensor(hass, name, platform="bthome", connection=BLUETOOTH)
    hass.states.async_set(entry.entity_id, value)
    return entry


def _steps(hass: HomeAssistant) -> list[incidents.Step]:
    steps: list[incidents.Step] = []

    @callback
    def _add(step: incidents.Step, *_: object) -> None:
        steps.append(step)

    async_dispatcher_connect(hass, SIGNAL_STEP, _add)
    return steps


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


async def _measured(
    hass: HomeAssistant, sensor: er.RegistryEntry
) -> list[tuple[datetime, float]]:
    await async_wait_recording_done(hass)
    statistic_id = sources.measured_statistic_id(sensor.id)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        T0 - timedelta(days=1),
        T0 + timedelta(days=1),
        {statistic_id},
        "hour",
        None,
        {"mean"},
    )
    return [
        (dt_util.utc_from_timestamp(r["start"]), r["mean"])
        for r in rows.get(statistic_id, ())
    ]


def _open_problem(
    hass_storage: dict[str, Any], sensor: er.RegistryEntry, since: datetime
) -> None:
    """A stored open incident of a Bluetooth device, judged from its signal
    sensor's statistics, which are not read."""
    state = incidents.State()
    steps = incidents.update(
        state,
        since,
        {sensor.id: incidents.Device(RADIO_BLUETOOTH, incidents.WEAKER)},
        incidents.SHARED_MIN_DEVICES,
    )
    assert [s.kind for s in steps] == [incidents.OPENED]
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "data": {"incidents": incidents.to_json(state), "accepted": {}},
    }


async def test_strongest_scanner_is_the_current_value(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
) -> None:
    freezer.move_to(T0)
    sensor = _bt_sensor(hass, "bluetooth_drop_1", "-90")
    bluetooth.heard[bluetooth_address(hass, sensor)] = [-70, -40, -90]
    data = (await _setup(hass, config_entry)).data
    assert data[sensor.id].current == -40.0
    # The device is still known by its signal sensor.
    assert data[sensor.id].entity_id == sensor.entity_id

    hass.states.async_set(sensor.entity_id, "-30")
    data = await _check_at(hass, freezer, 5)
    assert data[sensor.id].current == -40.0


async def test_not_heard_leaves_an_open_problem_as_it_is(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _bt_sensor(hass, "bluetooth_drop_1", "-50")
    _open_problem(hass_storage, sensor, T0 - timedelta(days=5))
    steps = _steps(hass)
    coordinator = await _setup(hass, config_entry)
    assert coordinator.data[sensor.id].current is None
    assert coordinator.data[sensor.id].status == LEARNING

    await _check_at(hass, freezer, 90)
    await _check_at(hass, freezer, 180)
    assert steps == []
    assert coordinator.incidents.open_problem(sensor.id) is not None
    assert await _measured(hass, sensor) == []


async def test_hourly_mean_written_once_and_read_back(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
) -> None:
    freezer.move_to(T0 + timedelta(minutes=10))
    sensor = _bt_sensor(hass, "bluetooth_drop_1")
    address = bluetooth_address(hass, sensor)
    bluetooth.heard[address] = [-50]
    await _setup(hass, config_entry)

    # The hour the entry started in is not whole: it is not written.
    bluetooth.heard[address] = [-60]
    await _check_at(hass, freezer, 60)
    bluetooth.heard[address] = [-40]
    await _check_at(hass, freezer, 90)
    assert await _measured(hass, sensor) == []

    # A reload within the hour writes what it has, once.
    bluetooth.heard[address] = [-90]
    freezer.move_to(T0 + timedelta(minutes=100))
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    await _check_at(hass, freezer, 110)
    hour_1 = dt_util.as_utc(T0 + timedelta(hours=1))
    assert await _measured(hass, sensor) == [(hour_1, -50.0)]

    # The new entry started in that hour: it writes neither it nor a second
    # value for it, only the next whole hour.
    data = await _check_at(hass, freezer, 120)
    await _check_at(hass, freezer, 150)
    data = await _check_at(hass, freezer, 180)
    hour_2 = dt_util.as_utc(T0 + timedelta(hours=2))
    assert await _measured(hass, sensor) == [(hour_1, -50.0), (hour_2, -90.0)]
    # Read back in the same check that wrote it.
    assert data[sensor.id].mean_24h == pytest.approx(-70.0)


async def test_read_waits_for_a_slow_write(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
) -> None:
    """The recorder's queue is empty while its last task still runs."""
    freezer.move_to(T0)
    sensor = _bt_sensor(hass, "bluetooth_drop_1")
    bluetooth.heard[bluetooth_address(hass, sensor)] = [-50]
    coordinator = await _setup(hass, config_entry)
    await _check_at(hass, freezer, 60)

    started = threading.Event()
    write = statistics.import_statistics

    def slow(*args: Any) -> bool:
        started.set()
        time.sleep(0.3)
        return write(*args)

    def queued(*args: Any) -> None:
        async_add_external_statistics(*args)
        # Go on only once the recorder has taken the task from its queue.
        assert started.wait(5)

    freezer.move_to(T0 + timedelta(minutes=120))
    with (
        patch.object(statistics, "import_statistics", slow),
        patch.object(sources, "async_add_external_statistics", queued),
    ):
        await coordinator.async_refresh()
    assert coordinator.data[sensor.id].mean_24h == pytest.approx(-50.0)


@pytest.mark.parametrize(("days", "status"), [(6, LEARNING), (7, NORMAL)])
async def test_judged_after_seven_days_of_own_history(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
    days: int,
    status: str,
) -> None:
    freezer.move_to(T0)
    sensor = _bt_sensor(hass, "bluetooth_drop_1")
    bluetooth.heard[bluetooth_address(hass, sensor)] = [-52]
    for d in range(1, days + 1):
        sources.async_add_hourly_mean(
            hass,
            sources.measured_statistic_id(sensor.id),
            dt_util.as_utc(T0.replace(hour=3) - timedelta(days=d)),
            [-50.0],
        )
    await async_wait_recording_done(hass)

    data = (await _setup(hass, config_entry)).data
    assert data[sensor.id].result.status == status
    if status == NORMAL:
        assert data[sensor.id].result.usual == -50.0


async def test_open_incident_of_a_learning_device_closes_once(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    sensor = _bt_sensor(hass, "bluetooth_drop_1", "-90")
    # 30 days at -50 dBm in the BTHome sensor's statistics: read, they would
    # make today's -90 dBm a problem.
    import_means(
        hass,
        sensor.entity_id,
        [(T0.replace(hour=3) - timedelta(days=d), -50.0) for d in range(1, 31)],
    )
    await async_wait_recording_done(hass)
    _open_problem(hass_storage, sensor, T0 - timedelta(days=5))
    bluetooth.heard[bluetooth_address(hass, sensor)] = [-45]
    steps = _steps(hass)

    data = (await _setup(hass, config_entry)).data
    assert data[sensor.id].result.status == LEARNING
    assert data[sensor.id].status == incidents.NORMAL

    await _check_at(hass, freezer, 55)
    assert steps == []
    await _check_at(hass, freezer, 65)
    await _check_at(hass, freezer, 180)
    assert [s.kind for s in steps] == [incidents.CLOSED]


async def test_works_without_the_bluetooth_integration(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    assert "bluetooth" not in hass.config.components
    wifi = add_signal_sensor(hass, "wifi_drop_1")
    hass.states.async_set(wifi.entity_id, "-50")
    bt = _bt_sensor(hass, "bluetooth_drop_1", "-60")

    coordinator = await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    assert coordinator.data[wifi.id].current == -50.0
    assert coordinator.data[bt.id].current is None
    await _check_at(hass, freezer, 125)
    assert await _measured(hass, bt) == []


async def test_removing_the_entry_clears_its_statistics(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    bluetooth: FakeBluetooth,
) -> None:
    freezer.move_to(T0)
    wifi = add_signal_sensor(hass, "wifi_drop_1")
    import_means(hass, wifi.entity_id, [(T0 - timedelta(days=1), -50.0)])
    sensor = _bt_sensor(hass, "bluetooth_drop_1")
    bluetooth.heard[bluetooth_address(hass, sensor)] = [-50]
    await _setup(hass, config_entry)
    await _check_at(hass, freezer, 60)
    await _check_at(hass, freezer, 120)
    assert len(await _measured(hass, sensor)) == 1

    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    left = await async_list_statistic_ids(hass)
    assert [m["statistic_id"] for m in left] == [wifi.entity_id]
