"""The waiting time of `offline` and the battery quantity on the device page
(ADR-0010 section 4, #82, ADR-0009), and the waiting time of a group
(ADR-0010 section 2)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from typing import Any

from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import batteries, groups
from .checks import OFFLINE, UPDATE
from .const import DOMAIN
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import (
    BatteryEntity,
    DeviceSettingEntity,
    GroupEntity,
    async_follow_battery_devices,
    async_follow_devices,
    async_follow_groups,
    async_require_admin,
)
from .settings import (
    DEVICE,
    GROUP,
    MAX_AFTER,
    MAX_WAIT_DAYS,
    Invalid,
    Key,
    Setting,
    update_rule,
)

PARALLEL_UPDATES = 0

UPDATE_WAITING_TIME = "update_waiting_time"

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
    async_follow_groups(
        entry,
        lambda subentry: [GroupOfflineAfterNumber(coordinator, entry, subentry)],
        async_add_entities,
    )
    rollout = coordinator.devices.rollout
    async_follow_groups(
        entry,
        lambda subentry: [GroupUpdateWaitNumber(coordinator, entry, subentry)],
        async_add_entities,
        rollout.async_automatic_groups,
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


class _AfterNumber(NumberEntity):
    """Sets the waiting time of `offline` for one scope, in minutes."""

    coordinator: IntegrationCoordinator

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_max_value = MAX_AFTER.total_seconds() // 60
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def _setting_key(self) -> Key:
        raise NotImplementedError

    def _async_changed(self) -> None:
        raise NotImplementedError

    async def async_set_native_value(self, value: float) -> None:
        """`set_check` with `after`."""
        await async_require_admin(self.hass, self._context)
        minutes = _whole(value, "after_not_whole")
        devices = self.coordinator.devices
        try:
            devices.settings = devices.settings.with_fields(
                self._setting_key, Setting(after=timedelta(minutes=minutes))
            )
        except Invalid as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders or None,
            ) from err
        self._async_changed()


class OfflineAfterNumber(DeviceSettingEntity, _AfterNumber):
    """The waiting time of `offline` that applies to one device, in minutes;
    setting it is `set_check` with this device and `after`. Unavailable while
    the check is off."""

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, OFFLINE_AFTER)

    @property
    def _setting_key(self) -> Key:
        return Key(OFFLINE, DEVICE, self._device_id)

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


class GroupOfflineAfterNumber(GroupEntity, _AfterNumber):
    """The waiting time of `offline` that applies to the devices of one
    group, in minutes; setting it is `set_check` with this group and `after`.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: IntegrationCoordinator,
        entry: IntegrationConfigEntry,
        subentry: ConfigSubentry,
    ) -> None:
        super().__init__(coordinator, entry, subentry, NUMBER_DOMAIN, OFFLINE_AFTER)

    @property
    def _setting_key(self) -> Key:
        return Key(OFFLINE, GROUP, self._group_id)

    def _minutes(self) -> int:
        found = self.coordinator.devices.settings
        after = groups.offline_of(self._group, found, self._group_id).after
        return int(after.total_seconds() // 60)

    @property
    def native_value(self) -> int:
        return self._minutes()

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self._minutes())


class GroupUpdateWaitNumber(GroupEntity, NumberEntity):
    """The waiting time of *Updates* that applies to the devices of one group,
    in days; setting it is `set_check` with this group and `wait`."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = MAX_WAIT_DAYS
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.DAYS

    def __init__(
        self,
        coordinator: IntegrationCoordinator,
        entry: IntegrationConfigEntry,
        subentry: ConfigSubentry,
    ) -> None:
        super().__init__(
            coordinator, entry, subentry, NUMBER_DOMAIN, UPDATE_WAITING_TIME
        )

    def _shown(self) -> bool:
        return self._group_id in self.coordinator.devices.rollout.automatic_groups

    def _days(self) -> int:
        found = self.coordinator.devices.settings
        return update_rule(
            found.resolve(UPDATE, None, group_id=self._group_id)
        ).wait.days

    @property
    def native_value(self) -> int:
        return self._days()

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self._days())

    async def async_set_native_value(self, value: float) -> None:
        await async_require_admin(self.hass, self._context)
        days = _whole(value, "wait_not_whole")
        devices = self.coordinator.devices
        try:
            devices.settings = devices.settings.with_fields(
                Key(UPDATE, GROUP, self._group_id), Setting(wait=days)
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
