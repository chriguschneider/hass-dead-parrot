"""Signal sensors are found, their statistics read and compared (ADR-0003).

Daily history comes from `tests/fixtures/daily_means.json`, imported into the
in-memory recorder as one hourly mean per day.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import sources
from custom_components.dead_parrot.baseline import LEARNING, NORMAL, WEAKER
from custom_components.dead_parrot.const import (
    RADIO_BLUETOOTH,
    RADIO_WIFI,
    RADIO_ZWAVE,
)

from .helpers import BLUETOOTH, add_signal_sensor, bluetooth_address, import_means

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "daily_means.json").read_text()
)
DEVICES = FIXTURE["devices"]
DAY_DROP_WIFI = 70  # 2026-12-10, index into the fixture series


def _local(*args: int) -> datetime:
    return datetime(*args, tzinfo=dt_util.get_default_time_zone())


def _import_fixture(hass: HomeAssistant, entity_id: str, name: str, today: int) -> None:
    """60 days before `today` at 03:00, and today's hours at today's value."""
    series = DEVICES[name]
    first = _local(2026, 10, 1, 3)
    rows = [
        (first + timedelta(days=i), series[i])
        for i in range(max(0, today - 60), today)
        if series[i] is not None
    ]
    midnight = _local(2026, 12, 10)
    rows += [(midnight + timedelta(hours=h), series[today]) for h in range(23)]
    import_means(hass, entity_id, rows)


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def test_normal_weaker_learning(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(_local(2026, 12, 10, 23, 40))
    drop = add_signal_sensor(hass, "wifi_drop_1")
    weak = add_signal_sensor(hass, "wifi_weak_1")
    new = add_signal_sensor(hass, "wifi_new_1")
    bt = add_signal_sensor(
        hass, "bluetooth_drop_1", platform="bthome", connection=BLUETOOTH
    )
    for entry, name in (
        (drop, "wifi_drop_1"),
        (weak, "wifi_weak_1"),
        (new, "wifi_new_1"),
        (bt, "bluetooth_drop_1"),
    ):
        _import_fixture(hass, entry.entity_id, name, DAY_DROP_WIFI)
        hass.states.async_set(entry.entity_id, str(DEVICES[name][DAY_DROP_WIFI]))
    await async_wait_recording_done(hass)

    data = (await _setup(hass, config_entry)).data

    assert data[drop.id].result.status == WEAKER
    assert data[drop.id].radio == RADIO_WIFI
    assert data[drop.id].mean_24h == DEVICES["wifi_drop_1"][DAY_DROP_WIFI]
    assert data[weak.id].result.status == NORMAL
    assert data[new.id].result.status == LEARNING
    assert data[bt.id].radio == RADIO_BLUETOOTH
    # The BTHome sensor's own statistics are not its level (ADR-0006).
    assert data[bt.id].result.status == LEARNING


async def test_rename_keeps_identity(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(_local(2026, 12, 10, 23, 40))
    drop = add_signal_sensor(hass, "wifi_drop_1")
    _import_fixture(hass, drop.entity_id, "wifi_drop_1", DAY_DROP_WIFI)
    await async_wait_recording_done(hass)
    hass.states.async_set(drop.entity_id, "-70")
    coordinator = await _setup(hass, config_entry)
    assert coordinator.data[drop.id].result.status == WEAKER

    er.async_get(hass).async_update_entity(
        drop.entity_id, new_entity_id="sensor.garden_sensor_signal"
    )
    await hass.async_block_till_done()
    # The recorder moves the statistics to the new entity id.
    await async_wait_recording_done(hass)
    hass.states.async_set("sensor.garden_sensor_signal", "-70")
    await coordinator.async_refresh()

    assert list(coordinator.data) == [drop.id]
    assert coordinator.data[drop.id].entity_id == "sensor.garden_sensor_signal"
    assert coordinator.data[drop.id].result.status == WEAKER


async def test_what_is_left_out(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    no_stats = add_signal_sensor(hass, "wifi_no_stats_1")
    hass.states.async_set(no_stats.entity_id, "unavailable")
    add_signal_sensor(hass, "wifi_percent_1", unit="%")
    add_signal_sensor(hass, "wifi_no_class_1", device_class=None)
    add_signal_sensor(hass, "wifi_total_1", state_class="total")
    add_signal_sensor(hass, "wifi_off_1", disabled_by=er.RegistryEntryDisabler.USER)
    add_signal_sensor(hass, "tracker_1", platform="bermuda", connection=BLUETOOTH)
    add_signal_sensor(hass, "phone_1", platform="mobile_app", connection=None)
    add_signal_sensor(hass, "zwave_noise_1", platform="zwave_js", connection=None)

    data = (await _setup(hass, config_entry)).data

    assert list(data) == [no_stats.id]
    assert data[no_stats.id].result.status == LEARNING
    assert data[no_stats.id].current is None


async def test_zwave_node_rssi_only(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """The RSSI sensor of a node counts where the user enabled it; the
    controller's background noise never does (docs/upstream.md)."""
    freezer.move_to(_local(2026, 12, 10, 23, 40))
    node = add_signal_sensor(
        hass,
        "zwave_node_1",
        platform="zwave_js",
        connection=None,
        translation_key="signal_strength",
    )
    add_signal_sensor(
        hass,
        "zwave_node_off_1",
        platform="zwave_js",
        connection=None,
        translation_key="signal_strength",
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )
    noise = add_signal_sensor(
        hass,
        "zwave_noise_1",
        platform="zwave_js",
        connection=None,
        translation_key="signal_noise",
    )
    er.async_get(hass).async_get_or_create(
        "sensor",
        "zwave_js",
        "zwave_avg_noise_1",
        device_id=noise.device_id,
        original_device_class="signal_strength",
        unit_of_measurement="dBm",
        capabilities={"state_class": "measurement"},
        translation_key="avg_signal_noise",
    )
    # The node's own long-term statistics, as for Wi-Fi; the series only
    # proves that they are read.
    _import_fixture(hass, node.entity_id, "wifi_drop_1", DAY_DROP_WIFI)
    hass.states.async_set(node.entity_id, str(DEVICES["wifi_drop_1"][DAY_DROP_WIFI]))
    await async_wait_recording_done(hass)

    data = (await _setup(hass, config_entry)).data

    assert list(data) == [node.id]
    assert data[node.id].radio == RADIO_ZWAVE
    assert sources.async_discover(hass)[node.id].statistic_id == node.entity_id
    assert data[node.id].result.status == WEAKER


async def test_one_sensor_per_device(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    first = add_signal_sensor(hass, "wifi_twice_1")
    er.async_get(hass).async_get_or_create(
        "sensor",
        "shelly",
        "second_rssi",
        device_id=first.device_id,
        original_device_class="signal_strength",
        unit_of_measurement="dBm",
        capabilities={"state_class": "measurement"},
    )
    data = (await _setup(hass, config_entry)).data
    assert len(data) == 1
    assert next(iter(data.values())).device_id == first.device_id


async def test_registry_changes_without_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    coordinator = await _setup(hass, config_entry)
    assert coordinator.data == {}

    added = add_signal_sensor(hass, "wifi_later_1")
    await hass.async_block_till_done()
    assert list(coordinator.data) == [added.id]

    er.async_get(hass).async_update_entity(
        added.entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    # Past the refresh debouncer's cooldown.
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert coordinator.data == {}


async def test_constant_number_of_queries(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, bluetooth
) -> None:
    freezer.move_to(_local(2026, 12, 10, 12, 30))
    for i in range(150):
        entry = add_signal_sensor(hass, f"wifi_many_{i}")
        hass.states.async_set(entry.entity_id, "-40")
    # Bluetooth is read from its own statistics, in the same queries.
    for i in range(50):
        entry = add_signal_sensor(
            hass, f"bluetooth_many_{i}", platform="bthome", connection=BLUETOOTH
        )
        bluetooth.heard[bluetooth_address(hass, entry)] = [-40]

    calls: list[tuple[str, int]] = []
    loop_thread = threading.get_ident()

    def fake(hass, start, end, statistic_ids, period, units, types):
        assert threading.get_ident() != loop_thread, "ran on the event loop"
        calls.append((period, len(statistic_ids)))
        assert sum(s.startswith("sensor.") for s in statistic_ids) == 150
        step = timedelta(days=1) if period == "day" else timedelta(hours=1)
        starts = []
        t = start
        while t < end:
            starts.append(t.timestamp())
            t = dt_util.as_utc(dt_util.as_local(t) + step)
        return {
            sid: [{"start": s, "mean": -40.0} for s in starts] for sid in statistic_ids
        }

    with patch.object(sources, "statistics_during_period", fake):
        coordinator = await _setup(hass, config_entry)
        assert calls == [("day", 200), ("hour", 200)]
        assert len(coordinator.data) == 200
        assert {c.result.status for c in coordinator.data.values()} == {NORMAL}

        # Every five minutes: current values only.
        freezer.tick(timedelta(minutes=5))
        await coordinator.async_refresh()
        assert len(calls) == 2

        # Next hour: the 24-hour mean.
        freezer.move_to(_local(2026, 12, 10, 13, 0, 5))
        await coordinator.async_refresh()
        assert calls[2:] == [("hour", 200)]

        # Next day: the daily history too.
        freezer.move_to(_local(2026, 12, 11, 0, 0, 5))
        await coordinator.async_refresh()
        assert calls[3:] == [("day", 200), ("hour", 200)]
