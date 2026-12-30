"""Waiting time and level of `offline` by kind of device (ADR-0008, #44).

Pure Python on purpose: nothing here imports Home Assistant. A default is
chosen by integration, entity domain or translation key, never by an entity id
or a name (ADR-0008). The table and its numbers were set by the owner in #44;
the measurements behind them are in docs/upstream.md, "Devices".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from .levels import Level


@dataclass(frozen=True, slots=True)
class Kind:
    """What a default may look at: never an entity id or a name.

    `domains` and `translation_keys` are those of the enabled entities of the
    device's own integration.
    """

    integration: str
    domains: frozenset[str] = frozenset()
    translation_keys: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Default:
    """How long a device may be offline before it is a problem, and how bad."""

    after: timedelta
    level: Level


# Switched off on purpose most of the day: offline says nothing about them.
NOT_CHECKED = frozenset(
    {
        "androidtv_remote",
        "cast",
        "music_assistant",
        "prusalink",
        "samsungtv",
        "samsungtv_smart",
        "wake_on_lan",
    }
)

# The UniFi integration gives each piece of network equipment (router, switch,
# access point) a sensor with this translation key; network clients have none.
UNIFI = "unifi"
NETWORK_EQUIPMENT_KEY = "device_state"

# With one hour, 6 of 10 days had something new, mostly lamps without power
# for a while; with 12 hours two real outages were left in 10 days (#44).
OTHER = Default(timedelta(hours=12), Level.DAILY)


def is_network_equipment(kind: Kind) -> bool:
    """A router, switch or access point of UniFi, not one of its clients."""
    return kind.integration == UNIFI and NETWORK_EQUIPMENT_KEY in kind.translation_keys


# First match wins; None means the check is not there at all.
RULES: tuple[tuple[Callable[[Kind], bool], Default | None], ...] = (
    (lambda k: k.integration in NOT_CHECKED, None),
    (
        lambda k: k.integration == "surepetcare",
        Default(timedelta(hours=1), Level.DAILY),
    ),
    (is_network_equipment, Default(timedelta(minutes=15), Level.CRITICAL)),
    (lambda k: "lock" in k.domains, Default(timedelta(minutes=15), Level.CRITICAL)),
    # The inverter's modules sleep at night: measured up to 16.2 hours (#44).
    (
        lambda k: k.integration == "huawei_solar",
        Default(timedelta(hours=20), Level.DAILY),
    ),
    (lambda k: k.integration == "smlight", Default(timedelta(hours=1), Level.DAILY)),
)


def offline_default(kind: Kind) -> Default | None:
    """The default of `offline` for a device; None when it is not checked."""
    for matches, default in RULES:
        if matches(kind):
            return default
    return OTHER
