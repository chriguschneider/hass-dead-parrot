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

from .const import CONF_EXCLUDED_DEVICES, CONF_TARGETS, CONF_VIEWERS, VERSION
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator
from .levels import count_unset, house_counts, house_entry, is_affected, is_muted
from .sensor import updates_attributes
from .settings import kind, setting_to_json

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
    # A notify action is named after a phone, and so after its owner (#52).
    CONF_TARGETS,
    # Registry ids of excluded devices lead to a device (ADR-0002, #198).
    CONF_EXCLUDED_DEVICES,
    # The ids of users who see the page lead to a person (#224).
    CONF_VIEWERS,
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
    health = list(coordinator.health.values())
    entries = [house_entry(r.values()) for r in health]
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
            "affected": sum(is_affected(r.values()) for r in health),
            "muted": sum(is_muted(r.values()) for r in health),
            "settings": _settings(coordinator),
            "own_checks": _own(coordinator),
            "integrations_not_loaded": len(coordinator.devices.integrations),
            "new": sum(d in coordinator.devices.new for d in coordinator.health),
            "unset": count_unset(coordinator.health.values()),
            "messages": _messages(entry),
            "batteries": _batteries(coordinator),
            # Integrations and counts only, as `devices_by_integration` (#100).
            "updates": updates_attributes(coordinator.devices.updates),
            # Counts by reason only, no names (ADR-0013 section 9).
            "open_updates": _open_updates(coordinator),
            "rollout": _rollout(coordinator),
        },
        TO_REDACT,
    )


def _rollout(coordinator: IntegrationCoordinator) -> dict[str, Any]:
    """The install handed out, the stop and the failed attempts, counted;
    the reason of the stop is no name (ADR-0013 section 9)."""
    rollout = coordinator.devices.rollout
    stop = rollout.queue.stop
    return {
        "running": int(rollout.running is not None),
        "stopped": int(stop is not None),
        "stop_reason": None if stop is None else stop.reason,
        "failed": len(rollout.queue.failures),
    }


def _open_updates(coordinator: IntegrationCoordinator) -> dict[str, int]:
    """Open updates by the reason they are not automatic, `none` if they could be."""
    listing = coordinator.devices.rollout.listing()
    return dict(Counter(u["why"] or "none" for u in listing))


def _batteries(coordinator: IntegrationCoordinator) -> dict[str, Any]:
    """Counts only: a type, a note or a moment can name a device (#74)."""
    data = coordinator.devices.batteries
    found = data.devices.values()
    open_questions = Counter(
        "sure" if q.sure else "unsure" for q in data.questions.values()
    )
    return {
        "devices": len(found),
        "with_type": sum(b.type is not None for b in found),
        "with_note": sum(b.note is not None for b in found),
        "changes": sum(len(b.replaced) for b in found),
        "deleted": sum(b.deleted is not None for b in found),
        # How the questions ended, so that the assumptions of ADR-0011 can be
        # checked on real changes (#95): `sure_yes`, `unsure_none`, ...
        "questions": {
            "open": {k: open_questions[k] for k in ("sure", "unsure")},
            "answers": {
                f"{kind}_{answer}": data.answers.get(f"{kind}_{answer}", 0)
                for kind in ("sure", "unsure")
                for answer in ("yes", "no", "none")
            },
            "entered": data.answers.get("entered", 0),
            "taken_back": data.answers.get("taken_back", 0),
            "yes_in_a_row": data.streak,
        },
    }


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


def _settings(coordinator: IntegrationCoordinator) -> dict[str, Any]:
    """Settings by kind of check and scope, with their fields, and mutes.

    No device, sensor or check key: a fault key can name a device (#50).
    """
    found = coordinator.devices.settings
    checks = sorted(
        (
            (kind(key.check), key.scope, setting_to_json(setting))
            for key, setting in found.checks.items()
        ),
        key=lambda item: (item[0], item[1], sorted(item[2])),
    )
    return {
        "checks": [
            {"check": check, "scope": scope} | fields for check, scope, fields in checks
        ],
        "mutes": {
            "device": sum(name is None for _, name in found.mutes),
            "check": sum(name is not None for _, name in found.mutes),
        },
    }


def _own(coordinator: IntegrationCoordinator) -> dict[str, int]:
    """Own checks by condition only: a name or a sensor of one names a
    device (#54)."""
    own = coordinator.devices.settings.own.values()
    return dict(sorted(Counter(c.rule.condition for c in own).items()))


def _messages(entry: IntegrationConfigEntry) -> dict[str, Any]:
    """Counts of what was sent; no target, device or tag (#52)."""
    notifier = entry.runtime_data.notifier
    state = notifier.state
    return {
        # Not `targets`: that key is redacted wherever it is.
        "target_count": len(notifier.targets),
        "on_phone": len(state.sent),
        "summarized": len(state.summarized),
        "summary_day": (
            None if state.summary_day is None else state.summary_day.isoformat()
        ),
    }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)
