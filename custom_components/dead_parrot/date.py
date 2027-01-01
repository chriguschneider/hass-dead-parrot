"""The last battery change on the device page (#74, ADR-0009), with
`source: detected` when Dead Parrot entered it (#95, ADR-0011)."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from homeassistant.components.date import DOMAIN as DATE_DOMAIN
from homeassistant.components.date import DateEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import batteries, questions
from .const import DOMAIN
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import BatteryEntity, async_follow_battery_devices, async_require_admin

PARALLEL_UPDATES = 0

BATTERY_REPLACED = "battery_replaced"
DETECTED = "detected"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One date on every device with the check `battery`."""
    coordinator = entry.runtime_data.coordinator
    async_follow_battery_devices(
        hass,
        entry,
        DATE_DOMAIN,
        BATTERY_REPLACED,
        lambda device: BatteryReplacedDate(coordinator, device),
        async_add_entities,
    )


class BatteryReplacedDate(BatteryEntity, DateEntity):
    """The local day of the last change; unknown without one. A date set
    here corrects the last change, or is the first one."""

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator, device, BATTERY_REPLACED)

    @property
    def native_value(self) -> date | None:
        last = self._battery.last
        return None if last is None else dt_util.as_local(last).date()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """`source`: `detected` for a change entered without asking, null
        when it was entered by hand or answered with Yes."""
        battery = self._battery
        last = battery.last
        detected = last is not None and last in battery.detected
        return {"source": DETECTED if detected else None}

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self.native_value, self.extra_state_attributes)

    async def async_set_value(self, value: date) -> None:
        await async_require_admin(self.hass, self._context)
        moment = datetime.combine(value, time(), dt_util.get_default_time_zone())
        if moment > dt_util.now():
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="in_the_future",
                translation_placeholders={"moment": value.isoformat()},
            )
        # A day near the moment of an open question is that change (ADR-0011
        # section 3): the question closes as Yes and keeps the detected moment.
        now = dt_util.utcnow()
        data = self._batteries
        question = questions.open_question(data, self._device_id, now)
        if question is not None and abs(moment - question.moment) <= (
            questions.SAME_CHANGE
        ):
            questions.answer(data, question.id, True, now)
            self._changed()
            return
        self._store(batteries.with_last(self._battery, moment))
