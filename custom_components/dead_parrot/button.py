"""`button.dead_parrot_accept_all`: "this is normal now" for all, "battery
replaced now" on every device with a battery (#74), and Yes and No to a
detected battery change (#95, ADR-0011 section 4)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import questions
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import (
    BatteryEntity,
    DeadParrotEntity,
    async_follow_battery_devices,
    async_require_admin,
)

PARALLEL_UPDATES = 0

BATTERY_REPLACED_NOW = "battery_replaced_now"
BATTERY_CHANGE_YES = "battery_change_yes"
BATTERY_CHANGE_NO = "battery_change_no"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the accept-all button, and three per device with a battery."""
    async_add_entities([AcceptAllButton(entry)])
    coordinator = entry.runtime_data.coordinator
    for key, make in (
        (BATTERY_REPLACED_NOW, BatteryReplacedButton),
        (BATTERY_CHANGE_YES, BatteryChangeYesButton),
        (BATTERY_CHANGE_NO, BatteryChangeNoButton),
    ):
        async_follow_battery_devices(
            hass,
            entry,
            BUTTON_DOMAIN,
            key,
            lambda device, make=make: make(coordinator, device),
            async_add_entities,
        )


class AcceptAllButton(DeadParrotEntity, ButtonEntity):
    """Accept every open incident (ADR-0005)."""

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        super().__init__(entry, BUTTON_DOMAIN, "accept_all")
        self._coordinator: IntegrationCoordinator = entry.runtime_data.coordinator

    async def async_press(self) -> None:
        await async_require_admin(self.hass, self._context)
        await self._coordinator.async_accept_all()


class BatteryReplacedButton(BatteryEntity, ButtonEntity):
    """A battery change now; the ones before stay. Within 3 days of an open
    question it answers Yes, and of a detected change it is that one."""

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_REPLACED_NOW)

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available,)

    async def async_press(self) -> None:
        await async_require_admin(self.hass, self._context)
        now = dt_util.utcnow()
        questions.by_hand(self._batteries, self._device_id, now, now)
        self._changed()


class BatteryChangeYesButton(BatteryEntity, ButtonEntity):
    """Yes to the open question: the change is entered at its moment."""

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_CHANGE_YES)

    @property
    def available(self) -> bool:
        return super().available and (
            questions.open_question(
                self._batteries, self._device_id, dt_util.utcnow()
            )
            is not None
        )

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available,)

    async def async_press(self) -> None:
        await async_require_admin(self.hass, self._context)
        now = dt_util.utcnow()
        question = questions.open_question(self._batteries, self._device_id, now)
        if question is not None and questions.answer(
            self._batteries, question.id, True, now
        ):
            self._changed()


class BatteryChangeNoButton(BatteryEntity, ButtonEntity):
    """No to the open question; without one, takes back the change entered
    without asking, for 30 days."""

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_CHANGE_NO)

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        now = dt_util.utcnow()
        data = self._batteries
        return questions.open_question(
            data, self._device_id, now
        ) is not None or questions.can_take_back(data, self._device_id, now)

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available,)

    async def async_press(self) -> None:
        await async_require_admin(self.hass, self._context)
        now = dt_util.utcnow()
        data = self._batteries
        question = questions.open_question(data, self._device_id, now)
        if question is not None:
            done = questions.answer(data, question.id, False, now)
        else:
            done = questions.take_back(data, self._device_id, now)
        if done:
            self._changed()
