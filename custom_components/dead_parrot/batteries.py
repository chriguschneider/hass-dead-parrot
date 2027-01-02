"""Which battery a device needs and when it was changed (#74, ADR-0009).

Pure Python on purpose: nothing here imports Home Assistant. Kept by main
device registry id, like the settings, and moved with them (#59). Every change
is kept, newest last; nothing is thrown away when a new one is added.

The open questions about a detected change, the count of Yes answers and when
each device was last asked are kept here too (#94, ADR-0011); `questions.py`
decides what to do with them. So are the last new firmware of each device, the
moment of the last daily look and how the questions ended, as counts (#95).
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
LIBRARY = "library"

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

    `replaced` are the changes, oldest first; `detected` those of them that
    were entered without a question (ADR-0011). `deleted` is when its device
    left the registry; the data are dropped 30 days later unless it comes
    back.
    """

    type: str | None = None
    quantity: int | None = None
    note: str | None = None
    replaced: tuple[datetime, ...] = ()
    deleted: datetime | None = None
    detected: tuple[datetime, ...] = ()

    @property
    def last(self) -> datetime | None:
        return self.replaced[-1] if self.replaced else None

    def is_empty(self) -> bool:
        return (
            self.type is None
            and self.quantity is None
            and (self.note is None and not self.replaced)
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


@dataclass(frozen=True, slots=True)
class Question:
    """Was the battery of `device` changed at `moment`? (ADR-0011)

    `sure` is what the rule said; `start` when it was asked. `counts` is False
    for a device of a model of which three or more rose within 24 hours: its
    answer does not count towards learning. `before` and `level` are the
    percentages before and after the rise, for the text of the question (#96).
    """

    id: str
    device: str
    moment: datetime
    sure: bool
    start: datetime
    counts: bool = True
    before: float | None = None
    level: float | None = None


def with_change(battery: Battery, moment: datetime) -> Battery:
    """One more change, kept in order."""
    return replace(battery, replaced=tuple(sorted((*battery.replaced, moment))))


def with_last(battery: Battery, moment: datetime) -> Battery:
    """The newest change corrected, or the first one.

    Moments that are no longer changes leave `detected`, so an old moment
    cannot swallow a later press of the button (#194).
    """
    replaced = tuple(sorted({*battery.replaced[:-1], moment}))
    return replace(
        battery,
        replaced=replaced,
        detected=tuple(m for m in battery.detected if m in replaced),
    )


@dataclass
class Batteries:
    """The battery data of every device, by main device registry id."""

    devices: dict[str, Battery] = field(default_factory=dict)
    questions: dict[str, Question] = field(default_factory=dict)
    # Yes answers to `sure` questions in a row, over the whole house.
    streak: int = 0
    # When each device was last asked or had a change entered without asking.
    quiet: dict[str, datetime] = field(default_factory=dict)
    # When each device last reported a new firmware version, for 14 days (#95).
    firmware: dict[str, datetime] = field(default_factory=dict)
    # When the rule last ran over the house (#95).
    last_run: datetime | None = None
    # How the questions ended and what was entered without asking, as counts
    # for diagnostics: `sure_yes`, `unsure_none`, `entered`, `taken_back`.
    answers: dict[str, int] = field(default_factory=dict)

    def count(self, key: str) -> None:
        self.answers[key] = self.answers.get(key, 0) + 1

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
        and the changes of both are kept, as are its questions. True if any
        moved.
        """
        changed = False
        for key, question in list(self.questions.items()):
            if question.device == old:
                self.questions[key] = replace(question, device=new)
                changed = True
        for moments in (self.quiet, self.firmware):
            if (moment := moments.pop(old, None)) is not None:
                moments[new] = max(moment, moments.get(new, moment))
                changed = True
        moved = self.devices.pop(old, None)
        if moved is None:
            return changed
        kept = self.devices.get(new)
        if kept is None:
            self.devices[new] = replace(moved, deleted=None)
            return True
        self.devices[new] = Battery(
            type=moved.type if kept.type is None else kept.type,
            quantity=moved.quantity if kept.type is None else kept.quantity,
            note=moved.note if kept.note is None else kept.note,
            replaced=tuple(sorted(set(kept.replaced) | set(moved.replaced))),
            detected=tuple(sorted(set(kept.detected) | set(moved.detected))),
        )
        return True

    def close_questions(self, checked: Callable[[str], bool]) -> bool:
        """Drop the questions of devices that are no longer checked (deleted
        or left out); True if any closed. Nothing is counted: nobody answered."""
        closed = [k for k, q in self.questions.items() if not checked(q.device)]
        for key in closed:
            del self.questions[key]
        return bool(closed)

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
            # A detected change corrected by hand is no longer detected.
            if detected := [m for m in battery.detected if m in battery.replaced]:
                record["detected"] = [m.isoformat() for m in detected]
            devices[device_id] = record
        data: dict[str, Any] = {"devices": devices}
        # Only what there is, so the file stays small; `last_run` is written
        # after the first daily run in any house.
        if self.questions:
            data["questions"] = {
                key: _question_record(question)
                for key, question in sorted(self.questions.items())
            }
        if self.streak:
            data["streak"] = self.streak
        if self.quiet:
            data["quiet"] = {
                device_id: asked.isoformat()
                for device_id, asked in sorted(self.quiet.items())
            }
        if self.firmware:
            data["firmware"] = {
                device_id: moment.isoformat()
                for device_id, moment in sorted(self.firmware.items())
            }
        if self.last_run is not None:
            data["last_run"] = self.last_run.isoformat()
        if self.answers:
            data["answers"] = dict(sorted(self.answers.items()))
        return data


def _question_record(question: Question) -> dict[str, Any]:
    record: dict[str, Any] = {
        "device": question.device,
        "moment": question.moment.isoformat(),
        "sure": question.sure,
        "start": question.start.isoformat(),
    }
    if not question.counts:
        record["counts"] = False
    for key in ("before", "level"):
        if (value := getattr(question, key)) is not None:
            record[key] = value
    return record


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
    if not isinstance(data, Mapping):
        return found
    questions = data.get("questions")
    for key, record in questions.items() if isinstance(questions, Mapping) else ():
        try:
            found.questions[str(key)] = _question(str(key), record)
        except (TypeError, ValueError):
            _LOGGER.warning("Dropping an unreadable battery question")
    streak = data.get("streak", 0)
    if isinstance(streak, int) and not isinstance(streak, bool) and streak >= 0:
        found.streak = streak
    else:
        _LOGGER.warning("Dropping an unreadable count of answers")
    quiet = data.get("quiet")
    for device_id, asked in quiet.items() if isinstance(quiet, Mapping) else ():
        try:
            found.quiet[str(device_id)] = _moment(asked)
        except (TypeError, ValueError):
            _LOGGER.warning("Dropping an unreadable moment of a question")
    firmware = data.get("firmware")
    for device_id, moment in firmware.items() if isinstance(firmware, Mapping) else ():
        try:
            found.firmware[str(device_id)] = _moment(moment)
        except (TypeError, ValueError):
            _LOGGER.warning("Dropping an unreadable moment of new firmware")
    if (last_run := data.get("last_run")) is not None:
        try:
            found.last_run = _moment(last_run)
        except (TypeError, ValueError):
            _LOGGER.warning("Dropping an unreadable moment of the last run")
    answers = data.get("answers")
    for key, count in answers.items() if isinstance(answers, Mapping) else ():
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            found.answers[str(key)] = count
    return found


def _question(key: str, record: Any) -> Question:
    if not isinstance(record, Mapping):
        raise TypeError("not an object")
    device, sure = record.get("device"), record.get("sure")
    counts = record.get("counts", True)
    if not isinstance(device, str) or not isinstance(sure, bool):
        raise TypeError("device or sure")
    if not isinstance(counts, bool):
        raise TypeError("counts")
    levels = []
    for name in ("before", "level"):
        value = record.get(name)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int | float)
        ):
            raise TypeError(name)
        levels.append(value)
    return Question(
        id=key,
        device=device,
        moment=_moment(record.get("moment")),
        sure=sure,
        start=_moment(record.get("start")),
        counts=counts,
        before=levels[0],
        level=levels[1],
    )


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
    detected = record.get("detected", [])
    if not isinstance(detected, list):
        raise TypeError("detected")
    replaced = tuple(sorted(_moment(m) for m in moments))
    deleted = record.get("deleted")
    return Battery(
        type=kind,
        quantity=quantity,
        note=note,
        replaced=replaced,
        deleted=None if deleted is None else _moment(deleted),
        detected=tuple(sorted(m for m in map(_moment, detected) if m in replaced)),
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
    library: Kind | None = None,
) -> Kind | None:
    """The type of a device: entered, else the state of its own battery type
    sensor (with its quantity sensor), else that of another device of the same
    model, else that of the library (#102); None when unknown. A quantity
    entered without a type goes with the type found (#82)."""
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
    if found is None:
        found = library
    if found is not None and battery.quantity is not None:
        return replace(found, quantity=battery.quantity)
    return found


def options(types: Iterable[str]) -> list[str]:
    """The usual types, then every other type of this house by name."""
    usual = (*USUAL, RECHARGEABLE)
    others = {kind for kind in types if kind not in usual}
    return [*usual, *sorted(others, key=lambda kind: (kind.casefold(), kind))]
