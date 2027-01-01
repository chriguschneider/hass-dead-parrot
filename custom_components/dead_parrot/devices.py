"""Which devices there are (ADR-0008 section 3, #44).

Inputs are the device and entity registries and the config entries, nothing
else (ADR-0002). Registry entries that share a connection are one device: in
current Home Assistant every config entry has a registry entry of its own, so
a Wi-Fi device with a network client of another integration appears twice
(docs/upstream.md, "Devices").
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .checks import VALUE, fault
from .checks.battery import Rule as BatteryRule
from .checks.dropouts import Rule as DropoutsRule
from .checks.offline import NEVER_UNAVAILABLE
from .checks.value import Rule as ValueRule
from .const import DOMAIN
from .defaults import (
    BINARY_SENSOR,
    CONNECTIVITY,
    NETWORK_EQUIPMENT_KEY,
    NO_BATTERY_TO_CHANGE,
    OTHER_GROUP,
    Default,
    Entity,
    Fault,
    Kind,
    fault_default,
    group_of,
    is_network_equipment,
    value_default,
)
from .library import Model

# Integrations that register a device for every network client they see,
# with the client's MAC: the client's own integration has the real one. Their
# network equipment is a device of its own and is kept (docs/upstream.md).
NETWORK_CLIENT_PLATFORMS = frozenset({"unifi"})

# A phone moves and Bermuda tracks distance (docs/upstream.md, "Not a
# device's link quality"): neither is a device of the house to watch.
LEFT_OUT_PLATFORMS = frozenset({"bermuda", "mobile_app"})

# The connections that make registry entries one device.
SHARED_CONNECTIONS = frozenset({dr.CONNECTION_NETWORK_MAC, dr.CONNECTION_BLUETOOTH})

# Entities of these domains say nothing about being offline: buttons, events
# and scenes have no state of the device, and an `update` entity often comes
# from somewhere else.
SILENT_DOMAINS = frozenset({"button", "event", "scene", "update"})

# The battery sources of a device in order (#48): the sensor that Battery
# Notes, a helper, adds to the device comes before the device's own.
BATTERY_NOTES = "battery_notes"
BATTERY_NOTES_KEY = "battery_plus"
BATTERY = "battery"
# The battery type a device names itself (#74, docs/upstream.md, "Batteries
# and faults"): Matter's replacement description.
BATTERY_TYPE_SENSORS = frozenset({("matter", "battery_replacement_description")})
# Home Assistant 2026.12 and later; an older one simply has no such entity.
BATTERY_QUANTITY_SENSORS = frozenset({("matter", "battery_quantity")})

# One battery source: its entity ids, and whether they are binary sensors.
type BatterySource = tuple[tuple[str, ...], bool]


@dataclass(frozen=True, slots=True)
class FaultSensor:
    """One fault sensor of a device: the name of its result and its default.

    `registry_id` is the entity registry id, which a rename keeps (#48).
    `key` is the check name a setting uses, `fault:<key>`, without the
    registry id that two sensors with the same key get in `name` (#50).
    `chosen`: a level is set for this one sensor, so a connection sensor's
    check is there at once (#98).
    """

    name: str
    entity_id: str
    registry_id: str
    fault: Fault
    key: str = ""
    chosen: bool = False


@dataclass(frozen=True, slots=True)
class ValueSensor:
    """One sensor of the built-in value table (#54), named like a fault
    sensor: `value:<key>`, with the registry id appended when two sensors of
    the device share the key. `key` is the check name a setting uses."""

    name: str
    entity_id: str
    registry_id: str
    rule: ValueRule
    key: str = ""


@dataclass(frozen=True, slots=True)
class Device:
    """One device: the main registry entry of its group and what tells.

    `entities` are the entity ids whose states tell whether it is offline;
    `network_state` replaces them for network equipment. `default` is None
    when `offline` is not checked for this kind of device. `group` is the key
    of its automatic group (ADR-0010); `service` is True for a service, which
    has no `offline` in any group (#48). `connections` are those of `entities`
    that are connection sensors, only when there is another one besides them
    (#97).

    What it hangs on (#46): `via` are the `via_device_id`s of its registry
    entries, `trackers` the `device_tracker` entities of its network clients,
    whose `ap_mac` names the access point; `macs` its own `mac` connections,
    formatted, by which an access point is found.

    `battery_sources` are its battery sources in order, `battery` the entity
    ids of all of them; the first that is there counts (#48, #74). `faults`
    are its fault sensors (#48), `values` its sensors of the built-in value
    table (#54). `battery_type` is the entity id of the battery type the
    device names itself, `model` its manufacturer and model (#74).
    `library_model` is what the library may look at: the manufacturer, model,
    model id and hardware version of the main entry and its integration
    (#102, ADR-0012).

    The rules of `dropouts` and `battery` are the built-in ones until the
    watcher applies the settings (#50): then `default`, `battery` and
    `faults` are those after the settings, `dropouts_rule` is None when
    it is off, `adjusted` holds the names of the results a setting applies to and
    `urgent` those that are urgent.
    """

    id: str
    members: frozenset[str]
    integration: str
    config_entry_id: str
    entities: tuple[str, ...]
    network_state: str | None
    default: Default | None
    group: str = OTHER_GROUP.key
    service: bool = False
    connections: frozenset[str] = frozenset()
    via: frozenset[str] = frozenset()
    trackers: tuple[str, ...] = ()
    macs: frozenset[str] = frozenset()
    battery: tuple[str, ...] = ()
    battery_sources: tuple[BatterySource, ...] = ()
    battery_type: str | None = None
    battery_quantity: str | None = None
    model: tuple[str, str] | None = None
    library_model: Model | None = None
    faults: tuple[FaultSensor, ...] = ()
    values: tuple[ValueSensor, ...] = ()
    dropouts_rule: DropoutsRule | None = DropoutsRule()
    battery_rule: BatteryRule = BatteryRule()
    adjusted: frozenset[str] = frozenset()
    urgent: frozenset[str] = frozenset()

    @property
    def never_unavailable(self) -> bool:
        return self.integration in NEVER_UNAVAILABLE

    @property
    def followed(self) -> tuple[str, ...]:
        """Entity ids whose states tell whether it is offline."""
        if self.network_state is not None:
            return (self.network_state,)
        return self.entities

    @property
    def has_dropouts(self) -> bool:
        """Network equipment whose `dropouts` is not off."""
        return self.network_state is not None and self.dropouts_rule is not None

    @property
    def checked(self) -> bool:
        """True when the device has at least one check of the watcher."""
        return (
            self.default is not None
            or self.has_dropouts
            or bool(self.battery or self.faults or self.values)
        )

    @property
    def watched(self) -> tuple[str, ...]:
        """Entity ids whose state changes are followed.

        Being offline matters for `offline`, and keeps a low battery (#48).
        """
        followed = self.default or self.battery or self.has_dropouts
        ids = list(self.followed) if followed else []
        ids += self.battery
        ids += (f.entity_id for f in self.faults)
        ids += (v.entity_id for v in self.values)
        return tuple(dict.fromkeys(ids))


@dataclass(frozen=True, slots=True)
class Found:
    """What a discovery found (#59).

    `devices` are keyed by main registry id. `left_out` holds every registry
    entry of a device the user left out, whichever of its entries was picked.
    `moved` maps a main entry that is gone or no longer eligible to the entry
    that carries the device now. `names` is the check name of every fault and
    value sensor, by entity registry id.
    """

    devices: dict[str, Device]
    left_out: frozenset[str] = frozenset()
    moved: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Candidate:
    """`own` are the entities of the entry's own integration, `others` those
    that helpers added to the device."""

    device: dr.DeviceEntry
    integration: str
    own: tuple[er.RegistryEntry, ...]
    kind: Kind
    others: tuple[er.RegistryEntry, ...] = ()

    @property
    def is_client(self) -> bool:
        return self.integration in NETWORK_CLIENT_PLATFORMS and not (
            is_network_equipment(self.kind)
        )

    @property
    def is_service(self) -> bool:
        return self.device.entry_type is dr.DeviceEntryType.SERVICE


@callback
def async_discover(
    hass: HomeAssistant,
    excluded: Collection[str],
    mains: Mapping[str, Collection[str]] | None = None,
    names: Mapping[str, str] | None = None,
) -> Found:
    """Every device with a main registry entry, keyed by that entry's id.

    Left out: disabled entries, entries without an enabled entity of their
    own integration, groups of network clients only, phones and trackers, and
    the devices of which any entry is in `excluded` (#59). A device whose
    `offline` is not checked is kept with `default` None. A service is kept
    only when a fault sensor of it has a default or a row of the value table
    matches one of its sensors, and then only for those (#48, #54).

    `mains` are the main entries chosen before, each with the registry ids of
    its group, and `names` the check names given before: both stay (#59).
    """
    mains = mains or {}
    given = names or {}
    devices: dict[str, Device] = {}
    left_out: set[str] = set(excluded)
    for group in _groups(_candidates(hass)):
        ids = {c.device.id for c in group}
        if ids & left_out:
            left_out |= ids
            continue
        main = _main(group, mains)
        if main is None:
            continue
        device = _device(main, group, given)
        if (
            main.is_service
            and not any(f.fault.level for f in device.faults)
            and not device.values
        ):
            continue
        devices[main.device.id] = device
    moved = {}
    for old, members in mains.items():
        if old in devices or old in left_out:
            continue
        linked = {old, *members}
        moved_to = next(
            (d.id for d in devices.values() if d.members & linked), None
        )
        if moved_to is not None:
            moved[old] = moved_to
    found_names = {
        s.registry_id: s.name
        for d in devices.values()
        for s in (*d.faults, *d.values)
    }
    return Found(devices, frozenset(left_out), moved, found_names)


def _candidates(hass: HomeAssistant) -> list[_Candidate]:
    enabled: dict[str, list[er.RegistryEntry]] = {}
    for entity in er.async_get(hass).entities.values():
        if (
            entity.device_id is not None
            and entity.disabled_by is None
            and entity.config_entry_id is not None
        ):
            enabled.setdefault(entity.device_id, []).append(entity)

    candidates = []
    for device in dr.async_get(hass).devices:
        if device.disabled:
            continue
        entry = hass.config_entries.async_get_entry(device.config_entry_id)
        if entry is None or entry.domain in LEFT_OUT_PLATFORMS | {DOMAIN}:
            continue
        # Helpers such as Battery Notes add entities to a device under their
        # own config entry: they are not the device's own.
        found = enabled.get(device.id, ())
        entities = tuple(
            e for e in found if e.config_entry_id == device.config_entry_id
        )
        if not entities:
            continue
        others = tuple(e for e in found if e.config_entry_id != device.config_entry_id)
        kind = Kind(
            entry.domain,
            frozenset(e.domain for e in entities),
            frozenset(e.translation_key for e in entities if e.translation_key),
            frozenset(device.identifiers),
        )
        candidates.append(_Candidate(device, entry.domain, entities, kind, others))
    return candidates


def _groups(candidates: list[_Candidate]) -> list[list[_Candidate]]:
    """Candidates that share a connection, transitively."""
    parent = list(range(len(candidates)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[tuple[str, str], int] = {}
    for i, candidate in enumerate(candidates):
        for connection in candidate.device.connections:
            if connection[0] not in SHARED_CONNECTIONS:
                continue
            if (j := first.setdefault(connection, i)) != i:
                parent[root(i)] = root(j)

    groups: dict[int, list[_Candidate]] = {}
    for i, candidate in enumerate(candidates):
        groups.setdefault(root(i), []).append(candidate)
    return list(groups.values())


def _main(
    group: list[_Candidate], mains: Collection[str]
) -> _Candidate | None:
    """The entry that carries the health: the one chosen before while it is
    eligible (#59), else not a network client, then the one with the most
    entities of its own, then the oldest."""
    eligible = [c for c in group if not c.is_client]
    if not eligible:
        return None
    chosen = [c for c in eligible if c.device.id in mains]
    return min(
        chosen or eligible,
        key=lambda c: (-len(c.own), c.device.created_at, c.device.id),
    )


def _device(
    main: _Candidate, group: list[_Candidate], names: Mapping[str, str]
) -> Device:
    network_state = None
    if is_network_equipment(main.kind):
        network_state = next(
            e.entity_id for e in main.own if e.translation_key == NETWORK_EQUIPMENT_KEY
        )
    sources: tuple[BatterySource, ...] = ()
    if not main.is_service and main.integration not in NO_BATTERY_TO_CHANGE:
        sources = _battery(group)
    device = main.device
    automatic = group_of(main.kind)
    telling = [e for e in main.own if e.domain not in SILENT_DOMAINS]
    connections = frozenset(
        e.entity_id
        for e in telling
        if e.domain == BINARY_SENSOR and _device_class(e) == CONNECTIVITY
    )
    return Device(
        id=main.device.id,
        members=frozenset(c.device.id for c in group),
        integration=main.integration,
        config_entry_id=main.device.config_entry_id,
        entities=tuple(sorted(e.entity_id for e in telling)),
        network_state=network_state,
        # A service has only its fault sensors (#48).
        default=None if main.is_service else automatic.default,
        group=automatic.key,
        service=main.is_service,
        # A connection sensor alone is the device: it stays as before.
        connections=connections if len(telling) > len(connections) else frozenset(),
        via=frozenset(
            c.device.via_device_id for c in group if c.device.via_device_id is not None
        ),
        trackers=tuple(
            sorted(
                e.entity_id
                for c in group
                if c.is_client
                for e in c.own
                if e.domain == "device_tracker"
            )
        ),
        macs=frozenset(
            dr.format_mac(value)
            for c in group
            for kind, value in c.device.connections
            if kind == dr.CONNECTION_NETWORK_MAC
        ),
        battery=tuple(e for ids, _ in sources for e in ids),
        battery_sources=sources,
        battery_type=next(
            (
                e.entity_id
                for c in group
                for e in c.own
                if e.domain == "sensor"
                and (e.platform, e.translation_key) in BATTERY_TYPE_SENSORS
            ),
            None,
        ),
        battery_quantity=next(
            (
                e.entity_id
                for c in group
                for e in c.own
                if e.domain == "sensor"
                and (e.platform, e.translation_key) in BATTERY_QUANTITY_SENSORS
            ),
            None,
        ),
        model=(
            (device.manufacturer, device.model)
            if device.manufacturer and device.model
            else None
        ),
        library_model=(
            Model(
                manufacturer=device.manufacturer,
                model=device.model,
                model_id=device.model_id,
                hw_version=device.hw_version,
                integrations=frozenset({main.integration}),
            )
            if device.manufacturer and device.model
            else None
        ),
        faults=_faults(group, names),
        values=_values(group, names),
    )


def _device_class(entity: er.RegistryEntry) -> str | None:
    """The device class the user chose, else the integration's."""
    return entity.device_class or entity.original_device_class


def _battery(group: list[_Candidate]) -> tuple[BatterySource, ...]:
    """The battery sources of a device that exist, in order (#48).

    All of them, not only the first: when the first goes away the next takes
    over without a gap (#74).
    """
    own = [e for c in group for e in c.own]
    every = own + [e for c in group for e in c.others]
    sources = (
        (
            [
                e
                for e in every
                if e.platform == BATTERY_NOTES
                and e.domain == "sensor"
                and e.translation_key == BATTERY_NOTES_KEY
            ],
            False,
        ),
        (
            [e for e in own if e.domain == "sensor" and _device_class(e) == BATTERY],
            False,
        ),
        (
            [
                e
                for e in own
                if e.domain == BINARY_SENSOR and _device_class(e) == BATTERY
            ],
            True,
        ),
    )
    return tuple(
        (tuple(sorted(e.entity_id for e in entities)), binary)
        for entities, binary in sources
        if entities
    )


def _faults(
    group: list[_Candidate], names: Mapping[str, str]
) -> tuple[FaultSensor, ...]:
    """The fault sensors of the device's own integrations, by name (#48).

    The name is `fault:<translation key or device class>`; a sensor that
    shares it with one named before gets its registry id appended, and a name
    once given stays (#59). A name chosen by the user has no influence.
    """
    found: list[tuple[str, er.RegistryEntry, Fault]] = []
    for candidate in group:
        for entity in candidate.own:
            device_class = _device_class(entity)
            default = fault_default(
                Entity(
                    entity.platform, entity.domain, device_class, entity.translation_key
                )
            )
            # The connection of a service is not that of a device (#98).
            if default is None or (default.connection and candidate.is_service):
                continue
            key = entity.translation_key or device_class or entity.domain
            found.append((fault.name(key), entity, default))
    named = stable_names([(base, entity) for base, entity, _ in found], names)
    return tuple(
        sorted(
            (
                FaultSensor(named[entity.id], entity.entity_id, entity.id, rule, base)
                for base, entity, rule in found
            ),
            key=lambda s: s.name,
        )
    )


def _values(
    group: list[_Candidate], names: Mapping[str, str]
) -> tuple[ValueSensor, ...]:
    """The sensors of the value table of the device's own integrations (#54).

    Named `value:<key>`; sensors that share a key, such as the disks of two
    mount points, are named as fault sensors are.
    """
    found: list[tuple[str, er.RegistryEntry, ValueRule]] = []
    for entity in (e for c in group for e in c.own):
        default = value_default(
            Entity(
                entity.platform,
                entity.domain,
                _device_class(entity),
                entity.translation_key,
            )
        )
        if default is not None:
            found.append((value_name(default[0]), entity, default[1]))
    named = stable_names([(base, entity) for base, entity, _ in found], names)
    return tuple(
        sorted(
            (
                ValueSensor(named[entity.id], entity.entity_id, entity.id, rule, base)
                for base, entity, rule in found
            ),
            key=lambda s: s.name,
        )
    )


def stable_names(
    found: list[tuple[str, er.RegistryEntry]], names: Mapping[str, str]
) -> dict[str, str]:
    """The check name of each sensor of one device, by registry id (#59).

    `found` are the plain names and the sensors. A sensor keeps the name it
    was given before, `names`, while that is still its plain name or the plain
    name with its registry id. Of the others the oldest gets the plain name
    if no sensor has it, the rest get their registry id appended.
    """
    named: dict[str, str] = {}
    rest = []
    for base, entity in found:
        name = names.get(entity.id)
        if name in (base, f"{base}:{entity.id}") and name not in named.values():
            named[entity.id] = name
        else:
            rest.append((base, entity))
    # A stable sort: the registry order decides between equal moments.
    for base, entity in sorted(rest, key=lambda f: f[1].created_at):
        taken = base in named.values()
        named[entity.id] = f"{base}:{entity.id}" if taken else base
    return named


def value_name(key: str) -> str:
    """The name of the result of a value sensor with this key."""
    return f"{VALUE}:{key}"
