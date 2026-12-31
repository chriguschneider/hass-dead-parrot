"""`button.dead_parrot_accept_all`: "this is normal now" for all, and
"battery replaced now" on every device with a battery (#74)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import batteries
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import (
    BatteryEntity,
    DeadParrotEntity,
    async_follow_battery_devices,
    async_require_admin,
)

PARALLEL_UPDATES = 0

BATTERY_REPLACED_NOW = "battery_replaced_now"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the accept-all button, and one per device with a battery."""
    async_add_entities([AcceptAllButton(entry)])
    coordinator = entry.runtime_data.coordinator
    async_follow_battery_devices(
        hass,
        entry,
        BUTTON_DOMAIN,
        BATTERY_REPLACED_NOW,
        lambda device: BatteryReplacedButton(coordinator, device),
        async_add_entities,
    )


class AcceptAllButton(DeadParrotEntity, ButtonEntity):
    """Accept every open incident (ADR-0005)."""

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        super().__init__(entry, BUTTON_DOMAIN, "accept_all")
        self._coordinator: IntegrationCoordinator = entry.runtime_data.coordinator

    async def async_press(self) -> None:
        await self._coordinator.async_accept_all()


class BatteryReplacedButton(BatteryEntity, ButtonEntity):
    """A battery change now; the ones before stay."""

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_REPLACED_NOW)

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available,)

    async def async_press(self) -> None:
        await async_require_admin(self.hass, self._context)
        self._store(batteries.with_change(self._battery, dt_util.utcnow()))
