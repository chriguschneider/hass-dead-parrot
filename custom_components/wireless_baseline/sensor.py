"""`sensor.wireless_baseline_incidents`: open incidents that are warnings."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import incidents
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import WirelessBaselineEntity, incident_attributes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the incidents sensor."""
    async_add_entities([IncidentsSensor(entry)])


class IncidentsSensor(
    WirelessBaselineEntity, CoordinatorEntity[IntegrationCoordinator], SensorEntity
):
    """Number of open incidents that are not ongoing (ADR-0005)."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    # The list changes with every value and is only useful as it is now.
    _unrecorded_attributes = frozenset({"incidents"})

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        CoordinatorEntity.__init__(self, entry.runtime_data.coordinator)
        WirelessBaselineEntity.__init__(self, entry, "incidents")

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self) -> int:
        return len(self.coordinator.incidents.warnings(dt_util.now()))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        now = dt_util.now()
        checks = self.coordinator.data or {}
        return {
            "incidents": [
                incident_attributes(self.hass, i, checks, now)
                for i in self.coordinator.incidents.incidents
            ],
            "watched": len(checks),
            "learning": sum(c.status == incidents.LEARNING for c in checks.values()),
        }
