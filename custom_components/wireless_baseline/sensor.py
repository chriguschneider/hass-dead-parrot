"""`sensor.wireless_baseline_incidents`: open incidents that are warnings."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import incidents
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import (
    WirelessBaselineEntity,
    better_attributes,
    group,
    incident_attributes,
)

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
    # The lists change with every value and are only useful as they are now.
    _unrecorded_attributes = frozenset({"incidents", "better"})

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
        state = self.coordinator.incidents
        groups = Counter(group(rid, c, state) for rid, c in checks.items())
        return {
            "incidents": [
                incident_attributes(self.hass, i, checks, now)
                for i in state.incidents
            ],
            "better": better_attributes(self.hass, checks),
            "watched": len(checks),
            "normal": groups[incidents.NORMAL],
            "learning": groups[incidents.LEARNING],
        }
