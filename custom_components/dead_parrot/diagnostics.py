"""Diagnostics for Dead Parrot (integration page -> ⋮ -> Download diagnostics).

Users attach this file to bug reports, and bug reports are public: every
secret and everything that locates the user is redacted. Add new keys to
``TO_REDACT`` in the same PR that stores them.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import (
    CONF_API_KEY,
    CONF_HOST,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant

from .const import VERSION
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .levels import count_unset, house_counts, house_entry

TO_REDACT = {
    CONF_API_KEY,
    CONF_HOST,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    "serial",
    "serial_number",
    "unique_id",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data.coordinator
    checks = list((coordinator.data or {}).values())
    # Counts and numbers only: no device, area or entity name and no id that
    # leads to one (ADR-0002).
    counts = Counter((c.radio, c.result.status) for c in checks)
    by_radio: dict[str, dict[str, int]] = {}
    for (radio, status), count in sorted(counts.items()):
        by_radio.setdefault(radio, {})[status] = count
    better_by_radio = {
        radio: sum(c.radio == radio and c.better_since is not None for c in checks)
        for radio in sorted({c.radio for c in checks})
    }
    entries = [house_entry(r.values()) for r in coordinator.health.values()]
    devices = sorted(
        (
            {
                "radio": c.radio,
                "status": c.result.status,
                "current": c.current,
                "mean_24h": _round(c.mean_24h),
                "usual": _round(c.result.usual),
                "spread": _round(c.result.spread),
                "distance": _round(c.result.distance),
                "limit": _round(c.result.limit),
            }
            for c in checks
        ),
        key=lambda d: (d["radio"], d["status"], d["usual"] or 0.0),
    )
    return async_redact_data(
        {
            "version": VERSION,
            "entry": {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "coordinator": {
                "last_update_success": coordinator.last_update_success,
                "last_exception": (
                    repr(coordinator.last_exception)
                    if coordinator.last_exception
                    else None
                ),
                "update_interval": str(coordinator.update_interval),
            },
            "devices_by_radio": by_radio,
            "better_by_radio": better_by_radio,
            "devices": devices,
            "devices_by_integration": _by_integration(coordinator),
            "health": house_counts(e for e in entries if e is not None),
            "affected": entries.count(None),
            "integrations_not_loaded": len(coordinator.devices.integrations),
            "new": sum(d in coordinator.devices.new for d in coordinator.health),
            "unset": count_unset(coordinator.health.values()),
        },
        TO_REDACT,
    )


def _by_integration(coordinator: IntegrationCoordinator) -> dict[str, dict[str, int]]:
    """Devices per integration and level of `offline`; `off` when not checked."""
    counts = Counter(
        (d.integration, "off" if d.default is None else d.default.level.value)
        for d in coordinator.devices.devices.values()
    )
    by_integration: dict[str, dict[str, int]] = {}
    for (integration, level), count in sorted(counts.items()):
        by_integration.setdefault(integration, {})[level] = count
    return by_integration


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)
