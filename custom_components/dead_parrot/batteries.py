"""Which battery a device needs and when it was changed (#74, ADR-0009).

Pure Python on purpose: nothing here imports Home Assistant. Kept by main
device registry id, like the settings, and moved with them (#59). Every change
is kept, newest last; nothing is thrown away when a new one is added.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

# Home Assistant keeps the registry entry of a device whose config entry was
# removed for 30 days and gives it back with the same id when the integration
# is added again (docs/upstream.md, "Devices"): the data wait as long.
KEEP_DELETED = timedelta(days=30)

# Where a type that was not entered comes from.
SENSOR = "sensor"
SAME_MODEL = "same_model"

MAX_QUANTITY = 100
MAX_TEXT = 255

# The types the select offers in any house, as the owner listed them (#82,
# ADR-0009 amendment); every other type stored or named by a sensor follows.
USUAL = (
    "AAA",
    "AA",
    "C",
    "D",
    "9V",
    "CR2032",
    "CR2450",
    "CR2477",
    "CR123A",
    "CR2",
    "CR1632",
    "CR2430",
    "LR44",
    "18650",
)
RECHARGEABLE = "Rechargeable"

# `AAA`, `2x AAA`, `2 x AAA`, `2×AAA`: a number, an `x` or `×`, the type.
_WITH_QUANTITY = re.compile(r"^\s*(\d+)\s*[x×X]\s*(\S.*?)\s*$")


class Invalid(ValueError):
    """Refused data; `key` is a translation key."""

    def __init__(self, key: str, **placeholders: str) -> None:
        super().__init__(key)
        self.key = key
        self.placeholders = placeholders


@dataclass(frozen=True, slots=True)
class Battery:
    """What was entered for the battery of one device.

    `replaced` are the changes, oldest first. `deleted` is when its device
    left the registry; the data are dropped 30 days later unless it comes
    back.
    """

    type: str | None = None
    quantity: int | None = None
    note: str | None = None
    replaced: tuple[datetime, ...] = ()
    deleted: datetime | None = None

    @property
    def last(self) -> datetime | None:
        return self.replaced[-1] if self.replaced else None

    def is_empty(self) -> bool:
        return self.type is None and self.quantity is None and (
            self.note is None and not self.replaced
        )


@dataclass(frozen=True, slots=True)
class Kind:
    """A battery type as shown: `source` None when it was entered."""

    type: str
    quantity: int | None = None
    source: str | None = None

    @property
    def text(self) -> str:
        return text(self.quantity, self.type)


def parse(value: str | None) -> tuple[int | None, str | None]:
    """Quantity and type of a text such as `2x AAA`; other text is the type.

    An empty text is neither.
    """
    if value is None or not value.strip():
        return None, None
    if (found := _WITH_QUANTITY.match(value)) is not None:
        quantity = int(found.group(1))
        if 0 < quantity <= MAX_QUANTITY:
            return quantity, found.group(2)
    return None, value.strip()


def text(quantity: int | None, kind: str | None) -> str:
    """The type as shown: `2× AAA`, `CR2032`, or empty when unknown."""
    if kind is None:
        return ""
    return kind if quantity in (None, 1) else f"{quantity}× {kind}"


def with_change(battery: Battery, moment: datetime) -> Battery:
    """One more change, kept in order."""
    return replace(battery, replaced=tuple(sorted((*battery.replaced, moment))))


def with_last(battery: Battery, moment: datetime) -> Battery:
    """The newest change corrected, or the first one."""
    return replace(
        battery, replaced=tuple(sorted((*battery.replaced[:-1], moment)))
    )


@dataclass
class Batteries:
    """The battery data of every device, by main device registry id."""

    devices: dict[str, Battery] = field(default_factory=dict)

    def get(self, device_id: str) -> Battery:
        return self.devices.get(device_id, Battery())

    def set(self, device_id: str, battery: Battery) -> None:
        if battery.is_empty():
            self.devices.pop(device_id, None)
        else:
            self.devices[device_id] = replace(battery, deleted=None)

    def move(self, old: str, new: str) -> bool:
        """The data of a main entry are those of another now (#59).

        What the new entry has stays; what it lacks comes from the old one,
        and the changes of both are kept. True if any moved.
        """
        moved = self.devices.pop(old, None)
        if moved is None:
            return False
        kept = self.devices.get(new)
        if kept is None:
            self.devices[new] = replace(moved, deleted=None)
            return True
        self.devices[new] = Battery(
            type=moved.type if kept.type is None else kept.type,
            quantity=moved.quantity if kept.type is None else kept.quantity,
            note=moved.note if kept.note is None else kept.note,
            replaced=tuple(sorted(set(kept.replaced) | set(moved.replaced))),
        )
        return True

    def forget(self, exists: Callable[[str], bool], now: datetime) -> bool:
        """Mark the data of deleted devices, unmark those that came back,
        drop those deleted 30 days ago; True if any changed."""
        changed = False
        for device_id, battery in list(self.devices.items()):
            if exists(device_id):
                if battery.deleted is not None:
                    self.devices[device_id] = replace(battery, deleted=None)
                    changed = True
            elif battery.deleted is None:
                self.devices[device_id] = replace(battery, deleted=now)
                changed = True
            elif now - battery.deleted > KEEP_DELETED:
                del self.devices[device_id]
                changed = True
        return changed

    def to_json(self) -> dict[str, Any]:
        devices: dict[str, dict[str, Any]] = {}
        for device_id, battery in sorted(self.devices.items()):
            record: dict[str, Any] = {}
            if battery.type is not None:
                record["type"] = battery.type
            if battery.quantity is not None:
                record["quantity"] = battery.quantity
            if battery.note is not None:
                record["note"] = battery.note
            record["replaced"] = [m.isoformat() for m in battery.replaced]
            if battery.deleted is not None:
                record["deleted"] = battery.deleted.isoformat()
            devices[device_id] = record
        return {"devices": devices}


def from_json(data: Any) -> Batteries:
    """The stored data; unreadable parts are dropped one by one."""
    found = Batteries()
    devices = data.get("devices") if isinstance(data, Mapping) else None
    for device_id, record in devices.items() if isinstance(devices, Mapping) else ():
        try:
            battery = _from_record(record)
        except (TypeError, ValueError):
            _LOGGER.warning("Dropping unreadable battery data")
            continue
        if not battery.is_empty():
            found.devices[str(device_id)] = battery
    return found


def _from_record(record: Any) -> Battery:
    if not isinstance(record, Mapping):
        raise TypeError("not an object")
    kind, note = record.get("type"), record.get("note")
    quantity = record.get("quantity")
    if not (kind is None or isinstance(kind, str)) or not (
        note is None or isinstance(note, str)
    ):
        raise TypeError("text")
    if quantity is not None and (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or not 0 < quantity <= MAX_QUANTITY
    ):
        raise TypeError("quantity")
    moments = record.get("replaced", [])
    if not isinstance(moments, list):
        raise TypeError("replaced")
    deleted = record.get("deleted")
    return Battery(
        type=kind,
        quantity=quantity,
        note=note,
        replaced=tuple(sorted(_moment(m) for m in moments)),
        deleted=None if deleted is None else _moment(deleted),
    )


def _moment(value: Any) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("a moment without a time zone")
    return moment


def changes(values: Iterable[datetime], now: datetime) -> tuple[datetime, ...]:
    """Changes as given to an action: each with a time zone, none in the
    future; raises `Invalid`."""
    found = []
    for moment in values:
        if moment.tzinfo is None:
            raise Invalid("needs_time_zone", moment=moment.isoformat())
        if moment > now:
            raise Invalid("in_the_future", moment=moment.isoformat())
        found.append(moment)
    return tuple(sorted(set(found)))


def same_model(
    models: Mapping[str, tuple[str, str] | None], batteries: Batteries
) -> dict[tuple[str, str], Kind]:
    """The type entered for each manufacturer and model, from the devices of
    this house that have one; the one entered most often, then the first by
    text."""
    found: dict[tuple[str, str], Counter[tuple[int | None, str]]] = {}
    for device_id, battery in batteries.devices.items():
        model = models.get(device_id)
        if model is None or battery.type is None or battery.deleted is not None:
            continue
        found.setdefault(model, Counter())[(battery.quantity, battery.type)] += 1
    kinds = {}
    for model, counts in found.items():
        (quantity, kind), _ = min(
            counts.items(), key=lambda item: (-item[1], text(*item[0]))
        )
        kinds[model] = Kind(kind, quantity, SAME_MODEL)
    return kinds


def _whole(state: str | None) -> int | None:
    """A quantity sensor's state as a whole number from 1 up; else None
    (devices report 0 when it is not filled in)."""
    if state is None or not state.strip().isascii() or not state.strip().isdigit():
        return None
    quantity = int(state)
    return quantity if 0 < quantity <= MAX_QUANTITY else None


def kind_of(
    battery: Battery,
    sensor: str | None,
    model: tuple[str, str] | None,
    models: Mapping[tuple[str, str], Kind],
    sensor_quantity: str | None = None,
) -> Kind | None:
    """The type of a device: entered, else the state of its own battery type
    sensor (with its quantity sensor), else that of another device of the same
    model; None when unknown. A quantity entered without a type goes with the
    type found (#82)."""
    if battery.type is not None:
        return Kind(battery.type, battery.quantity)
    found: Kind | None = None
    if sensor is not None:
        quantity, kind = parse(sensor)
        if kind is not None:
            if quantity is None:
                quantity = _whole(sensor_quantity)
            found = Kind(kind, quantity, SENSOR)
    if found is None and model is not None:
        found = models.get(model)
    if found is not None and battery.quantity is not None:
        return replace(found, quantity=battery.quantity)
    return found


def options(types: Iterable[str]) -> list[str]:
    """The usual types, then every other type of this house by name."""
    usual = (*USUAL, RECHARGEABLE)
    others = {kind for kind in types if kind not in usual}
    return [*usual, *sorted(others, key=lambda kind: (kind.casefold(), kind))]
