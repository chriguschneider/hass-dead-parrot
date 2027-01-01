"""Groups of devices: automatic ones and one's own (ADR-0010 sections 1 to 3).

Pure Python on purpose: nothing here imports Home Assistant. The table of the
groups is in `defaults.py`; here is what the page of a group shows, which
groups get a config subentry and which devices a group of one's own holds.
Level and waiting time of a group are settings of the scope `group` in
`settings.py`, keyed by the id of its subentry.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from .checks import OFFLINE
from .defaults import CRITICAL_AFTER, GROUP_BY_KEY, GROUP_KEYS, OTHER_GROUP, Group
from .settings import LEVEL, LEVELS, OFF, Setting, Settings

# The type of the config subentry of a group; an automatic one keeps its key,
# one of one's own the device registry ids chosen for it.
SUBENTRY_TYPE = "group"
KEY = "key"
DEVICES = "devices"

# A group of one's own without a level or waiting time of its own: as a
# device that fits no other row of the table. The flow sets both when the
# group is added, so this applies only once they were taken back.
OWN = Group("own", lambda _: False, OTHER_GROUP.level, OTHER_GROUP.after)

# The options of "When offline", on a page and in the form of a group. The
# default is an option of its own per level, so that it says what it means;
# only the one that applies is offered.
DEFAULT_PREFIX = "default_"
# Highest level first, as the issue (#73) lists them.
CHOICES = (*reversed(LEVELS), OFF)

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


def edit(
    current: Setting | None,
    shown: timedelta,
    level: str | None,
    after: timedelta,
) -> tuple[Setting, tuple[str, ...]]:
    """What the form of a group changes in its setting: the fields to set,
    and the names of those to take back.

    `level` None is the default option: it takes back the level of the group.
    A waiting time left as the form `shown` it is not set, so that a level
    `critical` chosen with it stays quick (ADR-0010 section 4).
    """
    given = Setting()
    taken_back: tuple[str, ...] = ()
    if level is None:
        if current is not None and current.level is not None:
            taken_back = (LEVEL,)
    elif current is None or current.level != level:
        given = replace(given, level=level)
    if after != shown:
        given = replace(given, after=after)
    return given, taken_back


def row(data: Mapping[str, object]) -> Group | None:
    """The row of a group by the data of its subentry: the table for an
    automatic group, `OWN` for one of one's own; None for neither."""
    key = data.get(KEY)
    if isinstance(key, str):
        return GROUP_BY_KEY.get(key)
    return OWN if DEVICES in data else None


def chosen(data: Mapping[str, object]) -> tuple[str, ...]:
    """The device ids a group of one's own holds; none for another group."""
    found = data.get(DEVICES)
    if not isinstance(found, list | tuple):
        return ()
    return tuple(d for d in found if isinstance(d, str))


def members(
    own: Mapping[str, Sequence[str]], main_of: Callable[[str], str]
) -> dict[str, str]:
    """The group of one's own of each device, by main id (#59): a device
    chosen by another of its registry entries is the same device. Should one
    be in two, the first group holds it; the flow never lets that happen."""
    found: dict[str, str] = {}
    for group_id, device_ids in own.items():
        for device_id in device_ids:
            found.setdefault(main_of(device_id), group_id)
    return found


def without(
    own: Mapping[str, Sequence[str]],
    taken: Collection[str],
    main_of: Callable[[str], str],
) -> dict[str, tuple[str, ...]]:
    """The groups of one's own that change when the devices `taken` move to
    another one: a device is in at most one (ADR-0010 section 1)."""
    mains = {main_of(device_id) for device_id in taken}
    changed = {}
    for group_id, device_ids in own.items():
        kept = tuple(d for d in device_ids if main_of(d) not in mains)
        if kept != tuple(device_ids):
            changed[group_id] = kept
    return changed


def follow(
    own: Mapping[str, Sequence[str]],
    moved: Mapping[str, str],
    exists: Callable[[str], bool],
) -> dict[str, tuple[str, ...]]:
    """The groups of one's own whose devices changed in the registry, as the
    settings do: a device whose main entry handed it on is chosen by the new
    one (#59), a deleted one leaves the group."""
    changed = {}
    for group_id, device_ids in own.items():
        kept: list[str] = []
        for device_id in device_ids:
            device_id = moved.get(device_id, device_id)
            if exists(device_id) and device_id not in kept:
                kept.append(device_id)
        if tuple(kept) != tuple(device_ids):
            changed[group_id] = tuple(kept)
    return changed
