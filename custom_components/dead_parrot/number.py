"""The battery quantity on the device page (#82, ADR-0009)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import batteries
from .const import DOMAIN
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import BatteryEntity, async_follow_battery_devices, async_require_admin

PARALLEL_UPDATES = 0

BATTERY_QUANTITY = "battery_quantity"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One number on every device with the check `battery`."""
    coordinator = entry.runtime_data.coordinator
    async_follow_battery_devices(
        hass,
        entry,
        NUMBER_DOMAIN,
        BATTERY_QUANTITY,
        lambda device: BatteryQuantityNumber(coordinator, device),
        async_add_entities,
    )


class BatteryQuantityNumber(BatteryEntity, NumberEntity):
    """How many batteries a device needs; unknown when nothing says.

    A quantity that was not entered comes with the type of the device itself
    or of the same model, and has the attribute `source`. Entering one keeps
    the type.
    """

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_max_value = batteries.MAX_QUANTITY
    _attr_native_step = 1

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_QUANTITY)

    def _quantity(self) -> tuple[int | None, str | None]:
        """The quantity and where it comes from; None when entered."""
        entered = self._battery.quantity
        if entered is not None:
            return entered, None
        kind = self.coordinator.devices.battery_kind(self._device_id)
        if kind is None or kind.quantity is None:
            return None, None
        return kind.quantity, kind.source

    @property
    def native_value(self) -> int | None:
        return self._quantity()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        source = self._quantity()[1]
        # Only on a quantity that was not entered.
        return {} if source is None else {"source": source}

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self._quantity())

    async def async_set_native_value(self, value: float) -> None:
        await async_require_admin(self.hass, self._context)
        # Home Assistant checks the range, not the step.
        if value != int(value):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="quantity_not_whole",
                translation_placeholders={"value": str(value)},
            )
        self._store(replace(self._battery, quantity=int(value)))
