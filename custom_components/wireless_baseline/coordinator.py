"""Data update coordinator for Wireless Baseline.

One coordinator per config entry runs the check every five minutes; entities
read ``coordinator.data`` and are told about new data through the
coordinator's listeners.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import sources
from .baseline import WINDOW_DAYS, BaselineResult, evaluate
from .const import CHECK_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


@dataclass
class IntegrationData:
    """Everything a loaded entry needs, stored on ``entry.runtime_data``."""

    coordinator: IntegrationCoordinator


type IntegrationConfigEntry = ConfigEntry[IntegrationData]


@dataclass(frozen=True, slots=True)
class DeviceCheck:
    """One device's signal sensor and how it compares with its usual level."""

    entity_id: str
    device_id: str
    radio: str
    current: float | None
    mean_24h: float | None
    result: BaselineResult


class IntegrationCoordinator(DataUpdateCoordinator[dict[str, DeviceCheck]]):
    """Compare every wireless device with its usual level.

    ``data`` is keyed by entity registry id, so a renamed sensor keeps its
    identity (ADR-0002).
    """

    config_entry: IntegrationConfigEntry

    def __init__(self, hass: HomeAssistant, entry: IntegrationConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=CHECK_INTERVAL,
        )
        self._daily: dict[str, list[float | None]] = {}
        self._daily_day: date | None = None
        self._hourly: dict[str, float | None] = {}
        self._hourly_hour: datetime | None = None

    @callback
    def async_start_listening(self) -> None:
        """Check again soon when a sensor is added, removed or renamed."""
        self.config_entry.async_on_unload(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED,
                self._async_registry_updated,
                event_filter=_is_sensor_event,
            )
        )

    async def _async_registry_updated(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        await self.async_request_refresh()

    def _history_days(self) -> int:
        # The frozen window of ADR-0003 needs the days since the oldest open
        # problem on top; incidents are not tracked yet.
        return WINDOW_DAYS

    async def _async_update_data(self) -> dict[str, DeviceCheck]:
        found = sources.async_discover(self.hass)
        entity_ids = {s.entity_id for s in found.values()}
        now = dt_util.now()
        today = now.date()
        hour = now.replace(minute=0, second=0, microsecond=0)

        if self._daily_day != today:
            self._daily = await sources.async_read_daily(
                self.hass, entity_ids, today, self._history_days()
            )
            self._daily_day = today
        elif missing := entity_ids - self._daily.keys():
            # A new or renamed sensor: read just those, in one query.
            self._daily |= await sources.async_read_daily(
                self.hass, missing, today, self._history_days()
            )

        if self._hourly_hour != hour:
            self._hourly = await sources.async_read_24h(self.hass, entity_ids, now)
            self._hourly_hour = hour
        elif missing := entity_ids - self._hourly.keys():
            self._hourly |= await sources.async_read_24h(self.hass, missing, now)

        checks: dict[str, DeviceCheck] = {}
        for registry_id, sensor in found.items():
            current = sources.current_value(self.hass, sensor.entity_id)
            mean_24h = self._hourly.get(sensor.entity_id)
            checks[registry_id] = DeviceCheck(
                entity_id=sensor.entity_id,
                device_id=sensor.device_id,
                radio=sensor.radio,
                current=current,
                mean_24h=mean_24h,
                result=evaluate(
                    self._daily.get(sensor.entity_id, ()), mean_24h, current
                ),
            )
        return checks


@callback
def _is_sensor_event(event_data: er.EventEntityRegistryUpdatedData) -> bool:
    return event_data["entity_id"].startswith("sensor.")
