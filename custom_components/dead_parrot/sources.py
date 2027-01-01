"""Find the signal sensors of wireless devices and read their statistics.

Inputs are the registries, the state machine, long-term statistics and, for
Bluetooth, what the scanners hear (ADR-0002, ADR-0006); facts about them are
in docs/upstream.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import fmean

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    async_list_statistic_ids,
    statistics_during_period,
)
from homeassistant.components.recorder.tasks import SynchronizeTask
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    EXCLUDED_PLATFORMS,
    RADIO_BLUETOOTH,
    RADIO_WIFI,
    RADIO_ZIGBEE,
    RADIO_ZWAVE,
    UNIT_LQI,
    ZIGBEE2MQTT_IDENTIFIER_PREFIX,
    ZIGBEE2MQTT_PLATFORM,
    ZWAVE_NODE_SIGNAL_KEY,
    ZWAVE_PLATFORM,
)

BLUETOOTH_DOMAIN = "bluetooth"
# The unit class of `%` in the recorder, and the unit asked for (#95).
PERCENT = {"unitless": PERCENTAGE}
MQTT_DOMAIN = "mqtt"


@dataclass(frozen=True, slots=True)
class SignalSensor:
    """The one signal sensor chosen for a device.

    ``statistic_id`` is where its history is read: the sensor's own statistics
    for Wi-Fi, Z-Wave and Zigbee, the one this integration writes for Bluetooth
    (ADR-0006). ``address`` is the device's Bluetooth address, else None.
    """

    registry_id: str
    entity_id: str
    device_id: str
    radio: str
    config_entry_id: str | None
    address: str | None = None
    platform: str | None = None

    @property
    def statistic_id(self) -> str:
        if self.radio == RADIO_BLUETOOTH:
            return measured_statistic_id(self.registry_id)
        return self.entity_id


def measured_statistic_id(registry_id: str) -> str:
    """External statistic of a Bluetooth device; the registry id is hex."""
    return f"{DOMAIN}:{registry_id}"


def radio_of(connections: Iterable[tuple[str, str]]) -> str | None:
    """Radio from the device connection, never from the entity id (ADR-0002)."""
    kinds = {kind for kind, _ in connections}
    if dr.CONNECTION_BLUETOOTH in kinds:
        return RADIO_BLUETOOTH
    if dr.CONNECTION_NETWORK_MAC in kinds:
        return RADIO_WIFI
    return None


def _radio_of_sensor(entry: er.RegistryEntry, device: dr.DeviceEntry) -> str | None:
    # A Z-Wave node has no connection; it is told by the platform and the
    # translation key of its RSSI sensor, never by the entity id.
    if entry.platform == ZWAVE_PLATFORM:
        return RADIO_ZWAVE if entry.translation_key == ZWAVE_NODE_SIGNAL_KEY else None
    # A Zigbee2MQTT device has no connection either; its link quality is the
    # only `mqtt` sensor in `lqi`, on a device with a `zigbee2mqtt_0x…`
    # identifier: a group, the bridge or another MQTT device is left out
    # (docs/upstream.md).
    if _is_link_quality(entry):
        return RADIO_ZIGBEE if _is_zigbee2mqtt_device(device) else None
    return radio_of(device.connections)


def _bluetooth_address(connections: Iterable[tuple[str, str]]) -> str | None:
    # `bthome` registers the address the Bluetooth manager gave it, and the
    # device registry keeps a `bluetooth` connection unchanged.
    return next((v for k, v in connections if k == dr.CONNECTION_BLUETOOTH), None)


def _is_zigbee2mqtt_device(device: dr.DeviceEntry) -> bool:
    return any(
        domain == MQTT_DOMAIN and ident.startswith(ZIGBEE2MQTT_IDENTIFIER_PREFIX)
        for domain, ident in device.identifiers
    )


def _is_link_quality(entry: er.RegistryEntry) -> bool:
    return (
        entry.platform == ZIGBEE2MQTT_PLATFORM
        and entry.unit_of_measurement == UNIT_LQI
        and (entry.device_class or entry.original_device_class) is None
    )


def _is_signal_sensor(entry: er.RegistryEntry) -> bool:
    return (
        entry.domain == SENSOR_DOMAIN
        and entry.disabled_by is None
        and entry.device_id is not None
        and entry.platform not in EXCLUDED_PLATFORMS
        and (
            (
                (entry.device_class or entry.original_device_class)
                == SensorDeviceClass.SIGNAL_STRENGTH
                and entry.unit_of_measurement == SIGNAL_STRENGTH_DECIBELS_MILLIWATT
            )
            or _is_link_quality(entry)
        )
        and (entry.capabilities or {}).get("state_class")
        == SensorStateClass.MEASUREMENT
    )


@callback
def async_discover(hass: HomeAssistant) -> dict[str, SignalSensor]:
    """Signal sensors keyed by entity registry id, one per device."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    by_device: dict[str, SignalSensor] = {}
    for entry in ent_reg.entities.values():
        if not _is_signal_sensor(entry):
            continue
        device = dev_reg.async_get(entry.device_id)
        # A child device has no `connections` (docs/upstream.md); where the
        # registry has none, every device is a `DeviceEntry`.
        if not isinstance(device, dr.DeviceEntry):
            continue
        if (radio := _radio_of_sensor(entry, device)) is None:
            continue
        chosen = by_device.get(device.id)
        # The registry id is stable across renames, so the choice is too.
        if chosen is None or entry.id < chosen.registry_id:
            by_device[device.id] = SignalSensor(
                entry.id,
                entry.entity_id,
                device.id,
                radio,
                entry.config_entry_id,
                _bluetooth_address(device.connections),
                entry.platform,
            )
    return {s.registry_id: s for s in by_device.values()}


@callback
def strongest_rssi(hass: HomeAssistant, address: str) -> float | None:
    """Highest RSSI of all scanners that hear `address` now (ADR-0006).

    None when no scanner hears it or the Bluetooth integration is not loaded;
    never an old value.
    """
    if BLUETOOTH_DOMAIN not in hass.config.components:
        return None
    # Imported only when loaded: without Bluetooth everything else must work.
    from homeassistant.components import bluetooth

    heard = bluetooth.async_scanner_devices_by_address(
        hass, address, connectable=False
    )
    return max((float(d.advertisement.rssi) for d in heard), default=None)


@callback
def async_add_hourly_mean(
    hass: HomeAssistant, statistic_id: str, start: datetime, values: list[float]
) -> None:
    """Write one finished hour of measured values as an external statistic."""
    async_add_external_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.ARITHMETIC,
            "has_sum": False,
            "name": None,
            "source": DOMAIN,
            "statistic_id": statistic_id,
            "unit_class": None,
            "unit_of_measurement": SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        },
        [
            {
                "start": start,
                "mean": fmean(values),
                "min": min(values),
                "max": max(values),
            }
        ],
    )


async def async_recorder_written(hass: HomeAssistant) -> None:
    """Wait until everything queued for the recorder so far is in the database.

    `Recorder.async_block_till_done` returns at once when the queue is empty,
    although the last task may still be running. A task of our own always
    waits behind it.
    """
    done = hass.loop.create_future()
    get_instance(hass).queue_task(SynchronizeTask(done))
    await done


async def async_clear_measured(hass: HomeAssistant) -> None:
    """Delete every statistic this integration wrote."""
    ids = [
        m["statistic_id"]
        for m in await async_list_statistic_ids(hass)
        if m["source"] == DOMAIN
    ]
    if ids:
        get_instance(hass).async_clear_statistics(ids)


@callback
def current_value(hass: HomeAssistant, entity_id: str) -> float | None:
    """The sensor's current value, None if it has none or it is not a number."""
    state = hass.states.get(entity_id)
    if state is None:
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


async def _async_query(
    hass: HomeAssistant,
    start: datetime,
    end: datetime,
    entity_ids: set[str],
    period: str,
    units: dict[str, str] | None = None,
) -> dict[str, list]:
    # Blocking database read: always through the recorder's executor
    # (docs/upstream.md, "Long-term statistics"). One call for all sensors;
    # sensor and external statistic ids mix in one set.
    return await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        end,
        entity_ids,
        period,
        units,
        {"mean"},
    )


async def async_read_daily(
    hass: HomeAssistant, entity_ids: set[str], today: date, days: int
) -> dict[str, list[float | None]]:
    """Daily means of the `days` local days before `today`, oldest first.

    A day without a value is None; a sensor without statistics gets only Nones.
    """
    if not entity_ids:
        return {}
    first = today - timedelta(days=days)
    start = dt_util.start_of_local_day(first)
    end = dt_util.start_of_local_day(today)
    rows = await _async_query(hass, start, end, entity_ids, "day")
    result: dict[str, list[float | None]] = {}
    for entity_id in entity_ids:
        series: list[float | None] = [None] * days
        for row in rows.get(entity_id, ()):
            index = (
                dt_util.as_local(dt_util.utc_from_timestamp(row["start"])).date()
                - first
            ).days
            if 0 <= index < days and row.get("mean") is not None:
                series[index] = row["mean"]
        result[entity_id] = series
    return result


async def async_read_hourly(
    hass: HomeAssistant, entity_ids: set[str], end: datetime, days: int
) -> dict[str, list[float | None]]:
    """Hourly means of the `days` days before `end`, the top of an hour,
    oldest first (#95). An hour without a value is None."""
    if not entity_ids:
        return {}
    hours = days * 24
    start = end - timedelta(hours=hours)
    # In percent whatever the sensor shows now: without a unit in its state,
    # as while it is unavailable, the recorder would give a ratio of 0 to 1
    # (docs/upstream.md, "Long-term statistics").
    rows = await _async_query(hass, start, end, entity_ids, "hour", PERCENT)
    result: dict[str, list[float | None]] = {}
    for entity_id in entity_ids:
        series: list[float | None] = [None] * hours
        for row in rows.get(entity_id, ()):
            index = int((row["start"] - start.timestamp()) // 3600)
            if 0 <= index < hours and row.get("mean") is not None:
                series[index] = row["mean"]
        result[entity_id] = series
    return result


async def async_read_24h(
    hass: HomeAssistant, entity_ids: set[str], now: datetime
) -> dict[str, float | None]:
    """Mean of the hourly means of the last 24 hours, None without any."""
    if not entity_ids:
        return {}
    rows = await _async_query(hass, now - timedelta(hours=24), now, entity_ids, "hour")
    result: dict[str, float | None] = {}
    for entity_id in entity_ids:
        means = [
            r["mean"] for r in rows.get(entity_id, ()) if r.get("mean") is not None
        ]
        result[entity_id] = fmean(means) if means else None
    return result
