"""Find the signal sensors of wireless devices and read their statistics.

Inputs are only the registries, the state machine and long-term statistics
(ADR-0002); facts about them are in docs/upstream.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import fmean

from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .const import EXCLUDED_PLATFORMS, RADIO_BLUETOOTH, RADIO_WIFI


@dataclass(frozen=True, slots=True)
class SignalSensor:
    """The one signal sensor chosen for a device."""

    registry_id: str
    entity_id: str
    device_id: str
    radio: str
    config_entry_id: str | None


def radio_of(connections: Iterable[tuple[str, str]]) -> str | None:
    """Radio from the device connection, never from the entity id (ADR-0002)."""
    kinds = {kind for kind, _ in connections}
    if dr.CONNECTION_BLUETOOTH in kinds:
        return RADIO_BLUETOOTH
    if dr.CONNECTION_NETWORK_MAC in kinds:
        return RADIO_WIFI
    return None


def _is_signal_sensor(entry: er.RegistryEntry) -> bool:
    return (
        entry.domain == SENSOR_DOMAIN
        and entry.disabled_by is None
        and entry.device_id is not None
        and entry.platform not in EXCLUDED_PLATFORMS
        and (entry.device_class or entry.original_device_class)
        == SensorDeviceClass.SIGNAL_STRENGTH
        and entry.unit_of_measurement == SIGNAL_STRENGTH_DECIBELS_MILLIWATT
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
        if device is None or (radio := radio_of(device.connections)) is None:
            continue
        chosen = by_device.get(device.id)
        # The registry id is stable across renames, so the choice is too.
        if chosen is None or entry.id < chosen.registry_id:
            by_device[device.id] = SignalSensor(
                entry.id, entry.entity_id, device.id, radio, entry.config_entry_id
            )
    return {s.registry_id: s for s in by_device.values()}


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
) -> dict[str, list]:
    # Blocking database read: always through the recorder's executor
    # (docs/upstream.md, "Long-term statistics"). One call for all sensors.
    return await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        end,
        entity_ids,
        period,
        None,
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
