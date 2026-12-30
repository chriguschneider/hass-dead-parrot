"""`event.wireless_baseline_incident`: one event per incident step."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import incidents
from .const import SIGNAL_STEP
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import WirelessBaselineEntity, incident_attributes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the incident event."""
    async_add_entities([IncidentEvent(entry)])


class IncidentEvent(WirelessBaselineEntity, EventEntity):
    """`opened`, `grown`, `closed` and `accepted` with the incident (ADR-0005)."""

    _attr_event_types = [
        incidents.OPENED,
        incidents.GROWN,
        incidents.CLOSED,
        incidents.ACCEPTED,
    ]
    _unrecorded_attributes = frozenset({"devices", "merged"})

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        super().__init__(entry, "incident")
        self._coordinator: IntegrationCoordinator = entry.runtime_data.coordinator

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_STEP, self._async_step)
        )

    @callback
    def _async_step(self, step: incidents.Step) -> None:
        incident = step.incident
        attributes = incident_attributes(
            self.hass, incident, self._coordinator.data, dt_util.now()
        )
        attributes["end"] = None if incident.end is None else incident.end.isoformat()
        # Incidents folded into this one by `grown`; they will not close.
        attributes["merged"] = list(step.merged)
        self._trigger_event(step.kind, attributes)
        self.async_write_ha_state()
