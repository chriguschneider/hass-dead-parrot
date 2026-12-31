"""`button.dead_parrot_accept_all`: "this is normal now" for all."""

from __future__ import annotations

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import DeadParrotEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the accept-all button."""
    async_add_entities([AcceptAllButton(entry)])


class AcceptAllButton(DeadParrotEntity, ButtonEntity):
    """Accept every open incident (ADR-0005)."""

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        super().__init__(entry, BUTTON_DOMAIN, "accept_all")
        self._coordinator: IntegrationCoordinator = entry.runtime_data.coordinator

    async def async_press(self) -> None:
        await self._coordinator.async_accept_all()
