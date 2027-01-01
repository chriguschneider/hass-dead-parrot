"""Automatic groups of devices (ADR-0010 sections 1 to 3).

Pure Python on purpose: nothing here imports Home Assistant. The table of the
groups is in `defaults.py`; here is what the page of a group shows and which
groups get a config subentry. Level and waiting time of a group are settings
of the scope `group` in `settings.py`, keyed by the id of its subentry.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta

from .checks import OFFLINE
from .defaults import CRITICAL_AFTER, GROUP_KEYS, Group
from .settings import Settings

# The type of the config subentry of a group, and where it keeps its key.
SUBENTRY_TYPE = "group"
KEY = "key"

# The title a new subentry gets; the device below Dead Parrot is named after
# it. In English like the entity ids (#62): the user may rename the device.
TITLES: Mapping[str, str] = {
    "pets": "Pets",
    "often_off": "Often off",
    "network": "Network",
    "locks": "Locks",
    "solar": "Solar",
    "bluetooth": "Bluetooth",
    "matter": "Matter",
    "zwave": "Z-Wave",
    "zigbee": "Zigbee",
    "wifi": "Wi-Fi",
    "other": "Other devices",
}


@dataclass(frozen=True, slots=True)
class Offline:
    """Level (or `off`) and waiting time of `offline` for a device of the
    group that has no setting of its own."""

    level: str
    after: timedelta


def offline_of(group: Group, found: Settings, group_id: str | None) -> Offline:
    """What applies to the devices of a group: its setting, then the one for
    all devices, then the table. Without `group_id` the group's own setting
    is left out: that is what its default option names."""
    setting = found.resolve(OFFLINE, None, group_id=group_id)
    level = group.level if setting.level is None else setting.level
    after = group.after if setting.after is None else setting.after
    if found.quick(OFFLINE, None, group_id=group_id):
        after = min(after, CRITICAL_AFTER)
    return Offline(str(level), after)


def missing(used: Iterable[str], existing: Collection[str]) -> list[str]:
    """The keys of the groups that have a device but no subentry yet, in the
    order of the table."""
    wanted = set(used) - set(existing)
    return [key for key in GROUP_KEYS if key in wanted]
