"""Which devices there are (ADR-0008 section 3, #44).

Inputs are the device and entity registries and the config entries, nothing
else (ADR-0002). Registry entries that share a connection are one device: in
current Home Assistant every config entry has a registry entry of its own, so
a Wi-Fi device with a network client of another integration appears twice
(docs/upstream.md, "Devices").
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .checks.offline import NEVER_UNAVAILABLE
from .const import DOMAIN
from .defaults import (
    NETWORK_EQUIPMENT_KEY,
    Default,
    Kind,
    is_network_equipment,
    offline_default,
)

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


@dataclass(frozen=True, slots=True)
class Device:
    """One device: the main registry entry of its group and what tells.

    `entities` are the entity ids whose states tell whether it is offline;
    `network_state` replaces them for network equipment. `default` is None
    when `offline` is not checked for this kind of device.

    What it hangs on (#46): `via` are the `via_device_id`s of its registry
    entries, `trackers` the `device_tracker` entities of its network clients,
    whose `ap_mac` names the access point; `macs` its own `mac` connections,
    formatted, by which an access point is found.
    """

    id: str
    members: frozenset[str]
    integration: str
    config_entry_id: str
    entities: tuple[str, ...]
    network_state: str | None
    default: Default | None
    via: frozenset[str] = frozenset()
    trackers: tuple[str, ...] = ()
    macs: frozenset[str] = frozenset()

    @property
    def never_unavailable(self) -> bool:
        return self.integration in NEVER_UNAVAILABLE

    @property
    def followed(self) -> tuple[str, ...]:
        """Entity ids whose state changes are followed."""
        if self.network_state is not None:
            return (self.network_state,)
        return self.entities


@dataclass(frozen=True, slots=True)
class _Candidate:
    device: dr.DeviceEntry
    integration: str
    own: tuple[er.RegistryEntry, ...]
    kind: Kind

    @property
    def is_client(self) -> bool:
        return self.integration in NETWORK_CLIENT_PLATFORMS and not (
            is_network_equipment(self.kind)
        )


@callback
def async_discover(hass: HomeAssistant, excluded: Collection[str]) -> dict[str, Device]:
    """Every device with a main registry entry, keyed by that entry's id.

    Left out: disabled entries, services, entries without an enabled entity of
    their own integration, groups of network clients only, phones and
    trackers, and the devices in `excluded`. A device whose `offline` is not
    checked is kept with `default` None.
    """
    candidates = _candidates(hass)
    devices: dict[str, Device] = {}
    for group in _groups(candidates):
        main = _main(group)
        if main is None or main.device.id in excluded:
            continue
        devices[main.device.id] = _device(main, group)
    return devices


def _candidates(hass: HomeAssistant) -> list[_Candidate]:
    own: dict[str, list[er.RegistryEntry]] = {}
    for entity in er.async_get(hass).entities.values():
        if (
            entity.device_id is not None
            and entity.disabled_by is None
            and entity.config_entry_id is not None
        ):
            own.setdefault(entity.device_id, []).append(entity)

    candidates = []
    for device in dr.async_get(hass).devices:
        if device.disabled or device.entry_type is dr.DeviceEntryType.SERVICE:
            continue
        entry = hass.config_entries.async_get_entry(device.config_entry_id)
        if entry is None or entry.domain in LEFT_OUT_PLATFORMS | {DOMAIN}:
            continue
        # Helpers such as Battery Notes add entities to a device under their
        # own config entry: they are not the device's own.
        entities = tuple(
            e
            for e in own.get(device.id, ())
            if e.config_entry_id == device.config_entry_id
        )
        if not entities:
            continue
        kind = Kind(
            entry.domain,
            frozenset(e.domain for e in entities),
            frozenset(e.translation_key for e in entities if e.translation_key),
        )
        candidates.append(_Candidate(device, entry.domain, entities, kind))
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


def _main(group: list[_Candidate]) -> _Candidate | None:
    """The entry that carries the health: not a network client, then the one
    with the most entities of its own, then the oldest."""
    eligible = [c for c in group if not c.is_client]
    if not eligible:
        return None
    return min(
        eligible,
        key=lambda c: (-len(c.own), c.device.created_at, c.device.id),
    )


def _device(main: _Candidate, group: list[_Candidate]) -> Device:
    network_state = None
    if is_network_equipment(main.kind):
        network_state = next(
            e.entity_id for e in main.own if e.translation_key == NETWORK_EQUIPMENT_KEY
        )
    return Device(
        id=main.device.id,
        members=frozenset(c.device.id for c in group),
        integration=main.integration,
        config_entry_id=main.device.config_entry_id,
        entities=tuple(
            sorted(e.entity_id for e in main.own if e.domain not in SILENT_DOMAINS)
        ),
        network_state=network_state,
        default=offline_default(main.kind),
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
    )
