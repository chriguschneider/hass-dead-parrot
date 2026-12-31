"""The waiting time of `offline` and the battery quantity on the device page
(ADR-0010 section 4, #82, ADR-0009)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any

from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import batteries
from .checks import OFFLINE
from .const import DOMAIN
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import (
    BatteryEntity,
    DeviceSettingEntity,
    async_follow_battery_devices,
    async_follow_devices,
    async_require_admin,
)
from .settings import DEVICE, MAX_AFTER, Invalid, Key, Setting

PARALLEL_UPDATES = 0

BATTERY_QUANTITY = "battery_quantity"
OFFLINE_AFTER = "offline_after"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One number "Offline after" on every device with the select "When
    offline", and one for the quantity on every device with the check
    `battery`."""
    coordinator = entry.runtime_data.coordinator
    async_follow_devices(
        hass,
        entry,
        NUMBER_DOMAIN,
        f"_{OFFLINE_AFTER}",
        lambda: coordinator.devices.raw.keys(),
        lambda device: OfflineAfterNumber(coordinator, device),
        async_add_entities,
    )
    async_follow_battery_devices(
        hass,
        entry,
        NUMBER_DOMAIN,
        BATTERY_QUANTITY,
        lambda device: BatteryQuantityNumber(coordinator, device),
        async_add_entities,
    )


def _whole(value: float, key: str) -> int:
    # Home Assistant checks the range, not the step.
    if value != int(value):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders={"value": str(value)},
        )
    return int(value)


class OfflineAfterNumber(DeviceSettingEntity, NumberEntity):
    """The waiting time of `offline` that applies to one device, in minutes;
    setting it is `set_check` with this device and `after`. Unavailable while
    the check is off."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_max_value = MAX_AFTER.total_seconds() // 60
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, OFFLINE_AFTER)

    def _shown(self) -> bool:
        return self._device_id in self.coordinator.devices.raw

    def _minutes(self) -> int | None:
        device = self.coordinator.devices.devices.get(self._device_id)
        rule = None if device is None else device.default
        return None if rule is None else int(rule.after.total_seconds() // 60)

    @property
    def available(self) -> bool:
        return super().available and self._shown() and self._minutes() is not None

    @property
    def native_value(self) -> int | None:
        return self._minutes()

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self._minutes())

    async def async_set_native_value(self, value: float) -> None:
        await async_require_admin(self.hass, self._context)
        minutes = _whole(value, "after_not_whole")
        devices = self.coordinator.devices
        try:
            devices.settings = devices.settings.with_fields(
                Key(OFFLINE, DEVICE, self._device_id),
                Setting(after=timedelta(minutes=minutes)),
            )
        except Invalid as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders or None,
            ) from err
        self._async_changed()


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
        quantity = _whole(value, "quantity_not_whole")
        self._store(replace(self._battery, quantity=quantity))
