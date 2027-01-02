"""Sensors: open incidents, the health of every watched device and the house,
and the number of devices of each group (ADR-0010)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import incidents, updates
from .const import SIGNAL_HEALTH, signal_device_health
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .entity import (
    DeadParrotEntity,
    GroupEntity,
    async_follow_devices,
    async_follow_groups,
    better_attributes,
    check_attributes,
    group,
    incident_attributes,
    state_of,
)
from .levels import (
    STATES,
    Answer,
    CheckResult,
    Level,
    count_unset,
    device_level,
    house_counts,
    house_entry,
    house_level,
    is_affected,
    is_muted,
)
from .settings import until_to_json

PARALLEL_UPDATES = 0

# A change of a check's `value` alone is written at most this often (#61).
VALUE_WRITE_INTERVAL = timedelta(hours=1)

HEALTH = "health"
_HEALTH_SUFFIX = f"_{HEALTH}"
NEXT_UPDATE = "next_update"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the incidents and house sensors, and one health sensor per device.

    Devices that start to be watched get theirs on the next check; a device
    that is no longer watched loses it from the registry.
    """
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [IncidentsSensor(entry), HouseHealthSensor(entry), NextUpdateSensor(entry)]
    )
    async_follow_devices(
        hass,
        entry,
        SENSOR_DOMAIN,
        _HEALTH_SUFFIX,
        lambda: coordinator.health.keys(),
        lambda device: HealthSensor(coordinator, device),
        async_add_entities,
        keep=frozenset({f"{entry.entry_id}{_HEALTH_SUFFIX}"}),
    )
    async_follow_groups(
        entry,
        lambda subentry: [GroupDevicesSensor(coordinator, entry, subentry)],
        async_add_entities,
    )


class GroupDevicesSensor(GroupEntity, SensorEntity):
    """How many devices are in one group (ADR-0010 section 2); Dead Parrot's
    own devices are never among them."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: IntegrationCoordinator,
        entry: IntegrationConfigEntry,
        subentry: ConfigSubentry,
    ) -> None:
        super().__init__(coordinator, entry, subentry, SENSOR_DOMAIN, "devices")

    def _count(self) -> int:
        watcher = self.coordinator.devices
        return sum(1 for d in watcher.raw if watcher.group_id(d) == self._group_id)

    @property
    def native_value(self) -> int:
        return self._count()

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self._count())


class IncidentsSensor(
    DeadParrotEntity, CoordinatorEntity[IntegrationCoordinator], SensorEntity
):
    """Number of open incidents that are not ongoing (ADR-0005)."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    # The lists change with every value and are only useful as they are now.
    _unrecorded_attributes = frozenset({"incidents", "better"})

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        CoordinatorEntity.__init__(self, entry.runtime_data.coordinator)
        DeadParrotEntity.__init__(self, entry, SENSOR_DOMAIN, "incidents")

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self) -> int:
        return len(self.coordinator.incidents.warnings(dt_util.now()))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        now = dt_util.now()
        checks = self.coordinator.data or {}
        state = self.coordinator.incidents
        groups = Counter(group(rid, c, state) for rid, c in checks.items())
        return {
            "incidents": [
                incident_attributes(self.hass, i, checks, now)
                for i in state.incidents
            ],
            "better": better_attributes(self.hass, checks),
            "watched": len(checks),
            "normal": groups[incidents.NORMAL],
            "learning": groups[incidents.LEARNING],
        }


class NextUpdateSensor(
    DeadParrotEntity, CoordinatorEntity[IntegrationCoordinator], SensorEntity
):
    """What would be updated next (ADR-0013 section 7), the dry run.

    `running` while an install handed out or started by hand runs, `stopped`
    with its `reason` while the queue is stopped. It turns to `due` by the
    clock: the minute timer of the watcher sends `SIGNAL_HEALTH`, and a state
    is written only when what it shows changed. A change of settings reaches it
    through the coordinator's listeners.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [*updates.STATES]
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    # Only useful as they are now.
    _unrecorded_attributes = frozenset(
        {
            "device_id",
            "name",
            "entity_id",
            "installed_version",
            "latest_version",
            "due",
            "since",
        }
    )

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        CoordinatorEntity.__init__(self, entry.runtime_data.coordinator)
        DeadParrotEntity.__init__(self, entry, SENSOR_DOMAIN, NEXT_UPDATE)
        self._shown: tuple[str, dict[str, Any]] = (updates.IDLE, {})

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    def _read(self) -> tuple[str, dict[str, Any]]:
        return self.coordinator.devices.rollout.next_update()

    @property
    def native_value(self) -> str:
        return self._shown[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._shown[1]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._shown = self._read()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_HEALTH, self._handle_coordinator_update
            )
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        shown = self._read()
        if shown == self._shown:
            return
        self._shown = shown
        self.async_write_ha_state()


class _HealthBase(CoordinatorEntity[IntegrationCoordinator], SensorEntity):
    """An enum of `ok`, `info`, `daily`, `critical`; None is unknown (ADR-0008).

    Writes a state at once when the state or an attribute other than a
    check's `value` changed; a new `value` alone at most once an hour, as
    every signal value would otherwise be a row in the recorder (#61).
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(STATES)
    _attr_translation_key = HEALTH
    _written: tuple[Any, ...] | None = None
    _written_key: tuple[Any, ...] | None = None
    _written_at: datetime | None = None
    # Sent when the health changed between two runs of the coordinator.
    _signal: str

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    def _snapshot(self) -> tuple[Any, ...]:
        return (self.available, self.native_value, self.extra_state_attributes)

    @staticmethod
    def _key(snapshot: tuple[Any, ...]) -> tuple[Any, ...]:
        """The snapshot without the values of the checks."""
        return snapshot

    def _remember(self, snapshot: tuple[Any, ...]) -> None:
        self._written = snapshot
        self._written_key = self._key(snapshot)
        self._written_at = dt_util.utcnow()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._signal, self._handle_coordinator_update
            )
        )
        # The platform writes the first state right after this.
        self._remember(self._snapshot())

    @callback
    def _handle_coordinator_update(self) -> None:
        snapshot = self._snapshot()
        if snapshot == self._written:
            return
        if (
            self._key(snapshot) == self._written_key
            and self._written_at is not None
            and dt_util.utcnow() - self._written_at < VALUE_WRITE_INTERVAL
        ):
            return
        self._remember(snapshot)
        self.async_write_ha_state()


def updates_attributes(updates: list[tuple[str, int]]) -> dict[str, Any]:
    """The open updates: their number, and per integration, highest first."""
    return {
        "count": sum(count for _, count in updates),
        "by_integration": [
            {"integration": integration, "count": count}
            for integration, count in updates
        ],
    }


def _without_value(attributes: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in attributes.items() if k != "value"}


class HealthSensor(_HealthBase):
    """Health of one watched device, on that device (ADR-0008, section 6).

    `device_entry` instead of `device_info`: the entity sits on the device of
    the other integration without adding this config entry to it.
    """

    _attr_has_entity_name = True
    # The checks change with every value and are only useful as they are now.
    _unrecorded_attributes = frozenset({"checks"})

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry
    ) -> None:
        super().__init__(coordinator)
        self.device_entry = device
        self._device_id = device.id
        self._attr_unique_id = f"{device.id}{_HEALTH_SUFFIX}"
        self._signal = signal_device_health(device.id)

    @property
    def suggested_object_id(self) -> str:
        """`health` in every language, after the device's name as Home
        Assistant puts it in front; the shown name stays translated (#62)."""
        return HEALTH

    def _results(self) -> Mapping[str, CheckResult]:
        return self.coordinator.health.get(self._device_id, {})

    @staticmethod
    def _key(snapshot: tuple[Any, ...]) -> tuple[Any, ...]:
        available, state, attributes = snapshot
        checks = {
            name: _without_value(check) for name, check in attributes["checks"].items()
        }
        return (available, state, attributes | {"checks": checks})

    @property
    def native_value(self) -> str | None:
        return state_of(device_level(self._results().values()))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes: dict[str, Any] = {
            "checks": {
                name: check_attributes(result)
                for name, result in sorted(self._results().items())
            },
            "new": self._device_id in self.coordinator.devices.new,
        }
        # A muted device keeps its Health; only the house leaves it out (#50).
        # null while muted without an end (#73).
        if (until := self.coordinator.muted_until(self._device_id)) is not None:
            attributes["muted_until"] = until_to_json(until)
        return attributes


class HouseHealthSensor(DeadParrotEntity, _HealthBase):
    """The highest level of all devices, with the devices per state, those
    only affected by a cause, those with a muted problem, the integrations
    that are not loaded, the number of new devices and of fault sensors
    without a default.

    `updates` counts the open updates per integration; information only, it
    changes neither the state nor anything else here (#100).

    An own check on a sensor without a device has no Health sensor: it
    counts like a device of its own and is listed in `own` (#54).
    """

    _signal = SIGNAL_HEALTH
    # The checks change with every value and are only useful as they are now;
    # so does the number of open updates (#100).
    _unrecorded_attributes = frozenset({"own", "updates"})

    def __init__(self, entry: IntegrationConfigEntry) -> None:
        _HealthBase.__init__(self, entry.runtime_data.coordinator)
        DeadParrotEntity.__init__(self, entry, SENSOR_DOMAIN, HEALTH)

    @staticmethod
    def _key(snapshot: tuple[Any, ...]) -> tuple[Any, ...]:
        available, state, attributes = snapshot
        own = [_without_value(check) for check in attributes["own"]]
        return (available, state, attributes | {"own": own})

    def _entries(self) -> list[Level | Answer | None]:
        return [
            house_entry(results.values())
            for results in self.coordinator.health.values()
        ]

    @property
    def native_value(self) -> str | None:
        level = house_level(e for e in self._entries() if e is not None)
        # An integration that does not load is worth knowing today (#46).
        if self.coordinator.devices.integrations and (
            not isinstance(level, Level) or level < Level.DAILY
        ):
            level = Level.DAILY
        return state_of(level)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        new = self.coordinator.devices.new
        health = self.coordinator.health.values()
        entries = self._entries()
        return house_counts(e for e in entries if e is not None) | {
            "affected": sum(is_affected(r.values()) for r in health),
            "muted": sum(is_muted(r.values()) for r in health),
            "integrations": [
                {"domain": domain, "since": since.isoformat()}
                for domain, since in self.coordinator.devices.integrations
            ],
            "new": sum(d in new for d in self.coordinator.health),
            "unset": count_unset(self.coordinator.health.values()),
            "own": self._own(),
            "updates": updates_attributes(self.coordinator.devices.updates),
        }

    def _own(self) -> list[dict[str, Any]]:
        """The own checks without a device: name, entity id, area of the
        entity, and the check as the Health sensor lists it."""
        coordinator = self.coordinator
        own = coordinator.devices.settings.own
        ent_reg = er.async_get(self.hass)
        area_reg = ar.async_get(self.hass)
        listed = []
        for key, results in coordinator.health.items():
            if key not in own or key not in results:
                continue
            entity_id = next(iter(coordinator.devices.own_entities(key)), None)
            entity = None if entity_id is None else ent_reg.async_get(entity_id)
            area = (
                None
                if entity is None or entity.area_id is None
                else area_reg.async_get_area(entity.area_id)
            )
            listed.append(
                {
                    "check": key,
                    "name": own[key].name,
                    "entity_id": entity_id,
                    "area": None if area is None else area.name,
                }
                | check_attributes(results[key])
            )
        listed.sort(key=lambda item: (item["name"], item["check"]))
        return listed
