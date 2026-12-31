"""The battery type on the device page (#74, ADR-0009)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from homeassistant.components.text import DOMAIN as TEXT_DOMAIN
from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import batteries
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import BatteryEntity, async_follow_battery_devices, async_require_admin

PARALLEL_UPDATES = 0

BATTERY_TYPE = "battery_type"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One text on every device with the check `battery`."""
    coordinator = entry.runtime_data.coordinator
    async_follow_battery_devices(
        hass,
        entry,
        TEXT_DOMAIN,
        BATTERY_TYPE,
        lambda device: BatteryTypeText(coordinator, device),
        async_add_entities,
    )


class BatteryTypeText(BatteryEntity, TextEntity):
    """The battery a device needs, such as `2× AAA`; empty when unknown.

    A type that was not entered comes from the device itself or from another
    device of the same model, and has the attribute `source`. Entering one
    keeps quantity and type apart; an empty text takes it back.
    """

    _attr_native_max = batteries.MAX_TEXT

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_TYPE)

    @property
    def native_value(self) -> str:
        kind = self.coordinator.devices.battery_kind(self._device_id)
        return "" if kind is None else kind.text

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        kind = self.coordinator.devices.battery_kind(self._device_id)
        # Only on a type that was not entered.
        if kind is None or kind.source is None:
            return {}
        return {"source": kind.source}

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self.native_value, self.extra_state_attributes)

    async def async_set_value(self, value: str) -> None:
        await async_require_admin(self.hass, self._context)
        quantity, kind = batteries.parse(value)
        self._store(replace(self._battery, type=kind, quantity=quantity))
