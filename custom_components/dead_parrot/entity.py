"""Shared base entity and the attributes that describe incidents and devices.

Device and area names are looked up every time the attributes are built, so a
renamed device shows up without a reload (ADR-0005).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized, UnknownUser
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from . import batteries, groups, incidents
from .baseline import BETTER
from .const import DOMAIN, signal_device_health
from .coordinator import (
    DeviceCheck,
    IntegrationConfigEntry,
    IntegrationCoordinator,
    group_ids,
    own_groups,
)
from .defaults import Group
from .levels import Answer, CheckResult, Level
from .settings import until_to_json


class DeadParrotEntity(Entity):
    """An entity on the one service device of the entry."""

    _attr_has_entity_name = True

    def __init__(self, entry: IntegrationConfigEntry, platform: str, key: str) -> None:
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # Home Assistant would build the id from the translated name; the
        # guides and the card name the English one in every language (#62).
        # Only suggested: the registry keeps an id once given or renamed.
        self.entity_id = f"{platform}.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
            name="Dead Parrot",
        )


class DeviceSettingEntity(CoordinatorEntity[IntegrationCoordinator]):
    """A setting of one watched device on its device page (ADR-0009).

    Reads and writes `settings.py` only: nothing is kept in the entity, so a
    change by action shows here at once and the other way round. Writes a
    state only when it changed: the coordinator tells every entity on each
    run, and 450 devices have 900 of these.
    """

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _written: tuple[Any, ...] | None = None

    def __init__(
        self, coordinator: IntegrationCoordinator, device: dr.DeviceEntry, key: str
    ) -> None:
        super().__init__(coordinator)
        self.device_entry = device
        self._device_id = device.id
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{device.id}_{key}"

    @property
    def suggested_object_id(self) -> str:
        """The same in every language, after the device's name (#62)."""
        return self._key

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    def _snapshot(self) -> tuple[Any, ...]:
        raise NotImplementedError

    def _shown(self) -> bool:
        """True while the device keeps this entity: while it has Health."""
        return self._device_id in self.coordinator.health

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # A mute that ends by itself changes the Health of the device.
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_device_health(self._device_id),
                self._handle_coordinator_update,
            )
        )
        # The platform writes the first state right after this.
        self._written = self._snapshot()

    @callback
    def _handle_coordinator_update(self) -> None:
        # A device no longer watched loses this entity in the same turn; a
        # select that wrote new options now would update a registry entry
        # that is gone by the time Home Assistant handles it.
        if not self._shown():
            return
        snapshot = self._snapshot()
        if snapshot == self._written:
            return
        self._written = snapshot
        self.async_write_ha_state()

    @callback
    def _async_changed(self) -> None:
        """A setting changed: every device is judged again, and every entity
        that shows it is told."""
        self.coordinator.async_settings_changed()


class BatteryEntity(DeviceSettingEntity):
    """Battery data of one device with the check `battery` (#74).

    Reads and writes the battery data of the watcher only.
    """

    def _shown(self) -> bool:
        return self._device_id in self.coordinator.devices.with_battery

    @property
    def available(self) -> bool:
        return super().available and self._shown()

    @property
    def _battery(self) -> batteries.Battery:
        return self.coordinator.devices.batteries.get(self._device_id)

    @property
    def _batteries(self) -> batteries.Batteries:
        return self.coordinator.devices.batteries

    def _store(self, battery: batteries.Battery) -> None:
        self._batteries.set(self._device_id, battery)
        self._changed()

    def _changed(self) -> None:
        """The battery data were changed in place: save and show them."""
        self.coordinator.async_batteries_changed()


@callback
def async_follow_battery_devices(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    domain: str,
    key: str,
    make: Callable[[dr.DeviceEntry], Entity],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One entity on every device with the check `battery` (#74)."""
    coordinator = entry.runtime_data.coordinator
    async_follow_devices(
        hass,
        entry,
        domain,
        f"_{key}",
        lambda: coordinator.devices.with_battery,
        make,
        async_add_entities,
    )


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _names(
    hass: HomeAssistant, registry_id: str
) -> tuple[str | None, str | None, str | None, str | None]:
    """Entity id, device id, device name and area name of a signal sensor."""
    entity = er.async_get(hass).async_get(registry_id)
    if entity is None:
        return None, None, None, None
    device = (
        None
        if entity.device_id is None
        else dr.async_get(hass).async_get(entity.device_id)
    )
    name = None if device is None else device.name_by_user or device.name
    area_id = entity.area_id or (None if device is None else device.area_id)
    area = None if area_id is None else ar.async_get(hass).async_get_area(area_id)
    return (
        entity.entity_id,
        entity.device_id,
        name,
        None if area is None else area.name,
    )


def device_attributes(
    hass: HomeAssistant, registry_id: str, check: DeviceCheck | None
) -> dict[str, Any]:
    """`device_id`, `name`, `area`, `entity`, `usual` and `current` of a device."""
    entity_id, device_id, name, area = _names(hass, registry_id)
    return {
        "device_id": device_id if check is None else check.device_id,
        "name": name,
        "area": area,
        "entity": entity_id,
        "usual": None if check is None else _round(check.result.usual),
        "current": None if check is None else check.current,
    }


def incident_kind(incident: incidents.Incident) -> str:
    """The problem kind most of its devices have; a tie counts as `gone`."""
    counts = Counter(m.kind for m in incident.members.values())
    return max(counts, key=lambda k: (counts[k], k == incidents.GONE))


def incident_attributes(
    hass: HomeAssistant,
    incident: incidents.Incident,
    checks: dict[str, DeviceCheck] | None,
    now: datetime,
) -> dict[str, Any]:
    """One incident as listed on the sensor and sent with the event."""
    checks = checks or {}
    return {
        "id": incident.id,
        "kind": incident_kind(incident),
        "radio": incident.radio,
        "since": incident.start.isoformat(),
        "ongoing": incident.is_ongoing(now),
        "shared": incident.shared,
        "devices": [
            device_attributes(hass, registry_id, checks.get(registry_id))
            | {
                "kind": member.kind,
                "since": member.start.isoformat(),
                # Closing ends every problem at once; those did not recover.
                "recovered": member.end is not None
                and (incident.end is None or member.end < incident.end),
            }
            for registry_id, member in incident.members.items()
        ],
    }


def better_attributes(
    hass: HomeAssistant, checks: dict[str, DeviceCheck]
) -> list[dict[str, Any]]:
    """Devices better than usual, largest improvement first (ADR-0005)."""
    better: list[tuple[float, dict[str, Any]]] = []
    for registry_id, check in checks.items():
        if check.better_since is None:
            continue
        attributes = device_attributes(hass, registry_id, check)
        attributes["since"] = check.better_since.isoformat()
        gain = (check.current or 0.0) - (check.result.usual or 0.0)
        better.append((gain, attributes))
    better.sort(key=lambda b: (-b[0], b[1]["name"] or "", b[1]["entity"] or ""))
    return [attributes for _, attributes in better]


def group(
    registry_id: str, check: DeviceCheck, state: incidents.State
) -> str:
    """The one group a watched device counts in; together they are `watched`.

    A device with an open problem counts as that, even without a value.
    """
    if state.open_problem(registry_id) is not None:
        return "problem"
    if check.better_since is not None:
        return BETTER
    if check.status == incidents.LEARNING:
        return incidents.LEARNING
    return incidents.NORMAL


def signal_status(
    registry_id: str, check: DeviceCheck, state: incidents.State
) -> str:
    """`weaker` or `gone` while the device has an open problem, otherwise its
    group: the same as the incidents sensor counts it (#62)."""
    if (incident := state.open_problem(registry_id)) is not None:
        return incident.members[registry_id].kind
    return group(registry_id, check, state)


def state_of(level: Level | Answer) -> str | None:
    """The state of a Health sensor; None is unknown."""
    return None if level is Answer.UNKNOWN else level.value


def check_attributes(result: CheckResult) -> dict[str, Any]:
    """One check as the Health sensor lists it."""
    attributes = {
        "answer": result.answer.value,
        "level": None if result.level is None else result.level.value,
        "reason": result.reason,
        "value": result.value,
        "since": None if result.since is None else result.since.isoformat(),
    }
    # Only on a problem explained by what the device hangs on (#46).
    if result.cause is not None:
        attributes["cause"] = result.cause
    # Only on a check of one sensor, such as `fault:<key>` (#48).
    if result.entity is not None:
        attributes["entity"] = result.entity
    # Only when a setting applies, it is urgent or muted (#50).
    if result.adjusted:
        attributes["adjusted"] = True
    if result.urgent:
        attributes["urgent"] = True
    # null while muted without an end (#73).
    if result.muted_until is not None:
        attributes["muted_until"] = until_to_json(result.muted_until)
    return attributes


async def async_require_admin(hass: HomeAssistant, context: Context | None) -> None:
    """Refuse a user who is no administrator, as for the admin actions.

    Home Assistant hands an entity the context of the call that reached it;
    a call without a user (an automation) is allowed, as for the actions.
    """
    if context is None or context.user_id is None:
        return
    user = await hass.auth.async_get_user(context.user_id)
    if user is None:
        raise UnknownUser(context=context)
    if not user.is_admin:
        raise Unauthorized(context=context)


@callback
def async_follow_devices(
    hass: HomeAssistant,
    entry: IntegrationConfigEntry,
    domain: str,
    suffix: str,
    wanted: Callable[[], Iterable[str]],
    make: Callable[[dr.DeviceEntry], Entity],
    async_add_entities: AddConfigEntryEntitiesCallback,
    keep: frozenset[str] = frozenset(),
) -> None:
    """One entity per wanted device, on that device, until the entry unloads.

    A device that is no longer wanted (left out, or no longer the main entry
    of its group, #59) loses it from the registry; a device that becomes
    wanted gets it on the next run. `keep` are unique ids with the same
    suffix that belong to no device.
    """
    coordinator = entry.runtime_data.coordinator
    added: set[str] = set()

    def _stale(watched: set[str]) -> list[er.RegistryEntry]:
        ent_reg = er.async_get(hass)
        dev_reg = dr.async_get(hass)
        return [
            entity
            for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
            if entity.domain == domain
            and entity.unique_id.endswith(suffix)
            and entity.unique_id not in keep
            and (device_id := entity.unique_id.removesuffix(suffix)) not in watched
            # Home Assistant disables the entities of a disabled device and
            # enables them with it; one removed now would come back disabled.
            and not _is_disabled(dev_reg, device_id)
        ]

    async def _async_remove_later() -> None:
        ent_reg = er.async_get(hass)
        for entity in _stale(set(wanted())):
            ent_reg.async_remove(entity.entity_id)

    @callback
    def _sync() -> None:
        watched = set(wanted())
        ent_reg = er.async_get(hass)
        dev_reg = dr.async_get(hass)
        later = False
        for entity in _stale(watched):
            on = entity.device_id
            if on is None or dev_reg.async_get(on) is None:
                # Its device was just deleted: Home Assistant takes the
                # registry entries on it off the device one by one, and each
                # entity handles that in a task of its own; an entry removed
                # in between, by a run of the coordinator, is gone by then.
                later = True
            else:
                ent_reg.async_remove(entity.entity_id)
        if later:
            entry.async_create_task(hass, _async_remove_later(), eager_start=False)
        added.intersection_update(watched)

        new = []
        for device_id in sorted(watched - added):
            if (device := dev_reg.async_get(device_id)) is not None:
                new.append(make(device))
                added.add(device_id)
        if new:
            async_add_entities(new)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))


def _is_disabled(dev_reg: dr.DeviceRegistry, device_id: str) -> bool:
    device = dev_reg.async_get(device_id)
    return device is not None and device.disabled


class GroupEntity(CoordinatorEntity[IntegrationCoordinator]):
    """An entity on the service device of one group, below the Dead Parrot
    device (ADR-0010 section 2).

    Reads and writes `settings.py` only, like the device page; writes a
    state only when it changed.
    """

    _attr_has_entity_name = True
    _written: tuple[Any, ...] | None = None

    def __init__(
        self,
        coordinator: IntegrationCoordinator,
        entry: IntegrationConfigEntry,
        subentry: ConfigSubentry,
        platform: str,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self._group_id = subentry.subentry_id
        row = groups.row(subentry.data)
        self._group_row = groups.OWN if row is None else row
        self._attr_translation_key = key
        # Not `<id>_<key>`: the device page follows its entities by that
        # ending, and would take these for its own.
        self._attr_unique_id = f"{subentry.subentry_id}-group-{key}"
        # The same in every language (#62); only suggested. A group of one's
        # own by its name, as the user wrote it.
        name = (
            slugify(subentry.title)
            if row is groups.OWN
            else subentry.data[groups.KEY]
        )
        self.entity_id = f"{platform}.{DOMAIN}_{name}_{key}"
        # `via_device` by identifier is deprecated: identifiers are unique
        # within a config entry only (docs/upstream.md, "Devices").
        main = dr.async_get(coordinator.hass).async_get_device_by_identifier(
            (DOMAIN, entry.entry_id), entry.entry_id
        )
        # Given to the constructor, never written afterwards: newer Home
        # Assistant warns on `info[...] = ...` (docs/upstream.md, "Devices").
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            entry_type=DeviceEntryType.SERVICE,
            name=subentry.title,
            **({"via_device_id": main.id} if main is not None else {}),
        )

    @property
    def _group(self) -> Group:
        return self._group_row

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    def _snapshot(self) -> tuple[Any, ...]:
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._written = self._snapshot()

    def _shown(self) -> bool:
        """False while the group is about to lose this entity."""
        return True

    @callback
    def _handle_coordinator_update(self) -> None:
        if not self._shown():
            return
        snapshot = self._snapshot()
        if snapshot == self._written:
            return
        self._written = snapshot
        self.async_write_ha_state()

    @callback
    def _async_changed(self) -> None:
        """A setting changed: no reload, every device is judged again."""
        self.coordinator.async_settings_changed()


@callback
def async_follow_groups(
    entry: IntegrationConfigEntry,
    make: Callable[[ConfigSubentry], list[Entity]],
    async_add_entities: AddConfigEntryEntitiesCallback,
    wanted: Callable[[], Collection[str]] | None = None,
) -> None:
    """The entities of every group, added to its subentry; one added later
    gets them on the next run. Home Assistant removes those of a deleted
    subentry.

    With `wanted`, a group has them only while its subentry id is in what it
    returns: they come with the first reason and are removed from the registry
    with the last (#128).
    """
    coordinator = entry.runtime_data.coordinator
    added: dict[str, list[Entity]] = {}
    # Groups without a reason whose registry entries were already looked at.
    swept: set[str] = set()

    def _unregister(entities: list[Entity], ent_reg: er.EntityRegistry) -> None:
        for entity in entities:
            # Only what was registered; a deleted subentry took them.
            entity_id = ent_reg.async_get_entity_id(
                entity.entity_id.split(".", 1)[0], DOMAIN, entity.unique_id or ""
            )
            if entity_id is not None:
                ent_reg.async_remove(entity_id)

    @callback
    def _sync() -> None:
        found = {*group_ids(entry).values(), *own_groups(entry)}
        keep = found if wanted is None else found & set(wanted())
        ent_reg = er.async_get(coordinator.hass)
        for subentry_id in [s for s in added if s not in keep]:
            _unregister(added.pop(subentry_id), ent_reg)
            swept.add(subentry_id)
        if wanted is not None:
            # After a restart `added` is empty: what an earlier run left in the
            # registry for a group without a reason goes as well.
            swept.intersection_update(found - keep)
            for subentry_id in sorted((found - keep) - swept):
                swept.add(subentry_id)
                subentry = entry.subentries[subentry_id]
                if groups.row(subentry.data) is not None:
                    _unregister(make(subentry), ent_reg)
        for subentry_id in sorted(keep - added.keys()):
            subentry = entry.subentries[subentry_id]
            if groups.row(subentry.data) is None:
                continue
            entities = make(subentry)
            added[subentry_id] = entities
            swept.discard(subentry_id)
            async_add_entities(entities, config_subentry_id=subentry_id)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))
