"""`button.wireless_baseline_accept_all`: "this is normal now" for all."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import WirelessBaselineEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the accept-all button."""
    async_add_entities([AcceptAllButton(entry)])


class AcceptAllButton(WirelessBaselineEntity, ButtonEntity):
    """Accept every open incident (ADR-0005)."""

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        super().__init__(entry, "accept_all")
        self._coordinator: IntegrationCoordinator = entry.runtime_data.coordinator

    async def async_press(self) -> None:
        await self._coordinator.async_accept_all()
