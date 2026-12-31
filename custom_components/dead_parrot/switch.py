"""A device muted without an end, on the device page (ADR-0009)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import DeviceSettingEntity, async_follow_devices, async_require_admin
from .settings import FOREVER, until_to_json

PARALLEL_UPDATES = 0

MUTED = "muted"
_SUFFIX = f"_{MUTED}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One switch on every device with a Health sensor."""
    coordinator = entry.runtime_data.coordinator
    async_follow_devices(
        hass,
        entry,
        SWITCH_DOMAIN,
        _SUFFIX,
        lambda: coordinator.health.keys(),
        lambda device: MutedSwitch(coordinator, device),
        async_add_entities,
    )


class MutedSwitch(DeviceSettingEntity, SwitchEntity):
    """On while the whole device is muted, with or without an end; `until`
    is the end of a mute with one. A mute of one check is not shown here.

    On mutes the device without an end, off ends the mute of the device.
    """

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, MUTED)

    @property
    def is_on(self) -> bool:
        return self.coordinator.muted_until(self._device_id) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"until": until_to_json(self.coordinator.muted_until(self._device_id))}

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self.is_on, self.extra_state_attributes)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await async_require_admin(self.hass, self._context)
        self.coordinator.devices.settings.mute(
            self._device_id, None, FOREVER, dt_util.utcnow()
        )
        self._async_changed()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await async_require_admin(self.hass, self._context)
        if self.coordinator.devices.settings.end_mute(self._device_id):
            self._async_changed()
