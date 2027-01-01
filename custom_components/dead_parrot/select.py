"""The level of `offline` on the device page (ADR-0009) and on the page of a
group (ADR-0010)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import batteries, groups
from .checks import OFFLINE
from .const import DOMAIN
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .defaults import GROUP_BY_KEY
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
    AFTER,
    DEVICE,
    GROUP,
    LEVEL,
    LEVELS,
    OFF,
    Invalid,
    Key,
    Setting,
)

PARALLEL_UPDATES = 0

BATTERY_TYPE = "battery_type"
# Takes back the type and quantity that were entered (#82).
NOT_ENTERED = "not_entered"
WHEN_OFFLINE = "when_offline"
_SUFFIX = f"_{WHEN_OFFLINE}"
# The default is an option of its own per level, so that it says what it
# means; a device offers only the one that applies to it.
DEFAULT_PREFIX = "default_"
# Where the default option of a device takes its values from (#103).
SOURCE_LIBRARY = batteries.LIBRARY
SOURCE_DEFAULT = "default"
# Highest level first, as the issue (#73) lists them.
CHOICES = (*reversed(LEVELS), OFF)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One select on every device of the registry that is not left out: each
    has the check `offline`, checked by default or not. It stays while the
    check is off and the device has no Health, so that it can be switched on
    again where it was switched off (#77)."""
    coordinator = entry.runtime_data.coordinator
    async_follow_devices(
        hass,
        entry,
        SELECT_DOMAIN,
        _SUFFIX,
        lambda: coordinator.devices.raw.keys(),
        lambda device: WhenOfflineSelect(coordinator, device),
        async_add_entities,
    )
    async_follow_battery_devices(
        hass,
        entry,
        SELECT_DOMAIN,
        BATTERY_TYPE,
        lambda device: BatteryTypeSelect(coordinator, device),
        async_add_entities,
    )
    async_follow_groups(
        entry,
        lambda subentry: [GroupWhenOfflineSelect(coordinator, entry, subentry)],
        async_add_entities,
    )


class _LevelSelect(SelectEntity):
    """Selects a level of `offline` for one scope (ADR-0010 section 4)."""

    coordinator: IntegrationCoordinator

    @property
    def _setting_key(self) -> Key:
        raise NotImplementedError

    def _async_changed(self) -> None:
        raise NotImplementedError

    async def async_select_option(self, option: str) -> None:
        """A level is `set_check` with that level, a waiting time stays; the
        default takes back level and waiting time."""
        await async_require_admin(self.hass, self._context)
        found = self.coordinator.devices.settings
        key = self._setting_key
        if option.startswith(DEFAULT_PREFIX):
            if not found.reset_fields(key, LEVEL, AFTER):
                return
        else:
            try:
                changed = found.with_fields(key, Setting(level=option))
            except Invalid as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key=err.key,
                    translation_placeholders=err.placeholders or None,
                ) from err
            self.coordinator.devices.settings = changed
        self._async_changed()


class WhenOfflineSelect(DeviceSettingEntity, _LevelSelect):
    """The level of `offline` on one device: its default, or a level of its
    own as `set_check` with this device sets it.

    `after` is the waiting time that applies now, in minutes; None while the
    check is off.
    """

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, WHEN_OFFLINE)

    @property
    def _setting_key(self) -> Key:
        return Key(OFFLINE, DEVICE, self._device_id)

    def _default(self) -> str:
        """The level of the group of the device, or of the library where it
        has one (ADR-0010 section 4, #103)."""
        devices = self.coordinator.devices
        raw = devices.raw.get(self._device_id)
        if raw is None:
            level = devices.settings.offline_default(None)
        else:
            level = devices.settings.offline_default(
                raw.default,
                devices.group_ids.get(raw.group),
                GROUP_BY_KEY[raw.group].after,
                devices.offline_library(self._device_id),
            )
        return f"{DEFAULT_PREFIX}{level}"

    def _source(self) -> str:
        """`library` when the library gives the level or the waiting time
        the default option brings back, else `default` (#103)."""
        devices = self.coordinator.devices
        from_library = devices.offline_library(self._device_id)
        raw = devices.raw.get(self._device_id)
        if from_library is None or raw is None:
            return SOURCE_DEFAULT
        above = devices.settings.resolve(
            OFFLINE, None, group_id=devices.group_ids.get(raw.group)
        )
        if (from_library.level is not None and above.level is None) or (
            from_library.after is not None and above.after is None
        ):
            return SOURCE_LIBRARY
        return SOURCE_DEFAULT

    def _shown(self) -> bool:
        return self._device_id in self.coordinator.devices.raw

    @property
    def available(self) -> bool:
        return super().available and self._shown()

    @property
    def options(self) -> list[str]:
        return [self._default(), *CHOICES]

    @property
    def current_option(self) -> str | None:
        setting = self.coordinator.devices.settings.checks.get(self._setting_key)
        if setting is None or setting.level is None:
            return self._default()
        return setting.level

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        device = self.coordinator.devices.devices.get(self._device_id)
        rule = None if device is None else device.default
        return {
            "after": None if rule is None else int(rule.after.total_seconds() // 60),
            "source": self._source(),
        }

    def _snapshot(self) -> tuple[Any, ...]:
        return (
            self.available,
            self.options,
            self.current_option,
            self.extra_state_attributes,
        )



class GroupWhenOfflineSelect(GroupEntity, _LevelSelect):
    """The level of `offline` of one group: its default, the setting for all
    devices over the table, or a level of its own as `set_check` with this
    group sets it (ADR-0010).

    `after` is the waiting time that applies to its devices, in minutes.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: IntegrationCoordinator,
        entry: IntegrationConfigEntry,
        subentry: ConfigSubentry,
    ) -> None:
        super().__init__(coordinator, entry, subentry, SELECT_DOMAIN, WHEN_OFFLINE)

    @property
    def _setting_key(self) -> Key:
        return Key(OFFLINE, GROUP, self._group_id)

    def _default(self) -> str:
        found = self.coordinator.devices.settings
        return f"{DEFAULT_PREFIX}{groups.offline_of(self._group, found, None).level}"

    @property
    def options(self) -> list[str]:
        return [self._default(), *CHOICES]

    @property
    def current_option(self) -> str | None:
        setting = self.coordinator.devices.settings.checks.get(self._setting_key)
        if setting is None or setting.level is None:
            return self._default()
        return setting.level

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        found = self.coordinator.devices.settings
        after = groups.offline_of(self._group, found, self._group_id).after
        return {"after": int(after.total_seconds() // 60)}

    def _snapshot(self) -> tuple[Any, ...]:
        return (
            self.available,
            self.options,
            self.current_option,
            self.extra_state_attributes,
        )


class BatteryTypeSelect(BatteryEntity, SelectEntity):
    """The battery type a device needs; unknown when nothing names one (#82).

    A type that was not entered comes from the device itself or from another
    device of the same model, and has the attribute `source`. The options are
    the usual types and every type of this house, so that none is lost.
    """

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_TYPE)

    @property
    def options(self) -> list[str]:
        return [
            *batteries.options(self.coordinator.devices.battery_types()),
            NOT_ENTERED,
        ]

    @property
    def current_option(self) -> str | None:
        kind = self.coordinator.devices.battery_kind(self._device_id)
        return None if kind is None else kind.type

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        kind = self.coordinator.devices.battery_kind(self._device_id)
        # Only on a type that was not entered.
        if kind is None or kind.source is None:
            return {}
        return {"source": kind.source}

    def _snapshot(self) -> tuple[Any, ...]:
        return (
            self.available,
            self.options,
            self.current_option,
            self.extra_state_attributes,
        )

    async def async_select_option(self, option: str) -> None:
        """A type keeps the quantity shown; `not_entered` takes back both."""
        await async_require_admin(self.hass, self._context)
        battery = self._battery
        if option == NOT_ENTERED:
            self._store(replace(battery, type=None, quantity=None))
            return
        quantity = battery.quantity
        if quantity is None:
            kind = self.coordinator.devices.battery_kind(self._device_id)
            quantity = None if kind is None else kind.quantity
        self._store(replace(battery, type=option, quantity=quantity))
