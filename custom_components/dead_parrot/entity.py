"""Shared base entity and the attributes that describe incidents and devices.

Device and area names are looked up every time the attributes are built, so a
renamed device shows up without a reload (ADR-0005).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import incidents
from .baseline import BETTER
from .const import DOMAIN
from .coordinator import DeviceCheck, IntegrationConfigEntry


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
