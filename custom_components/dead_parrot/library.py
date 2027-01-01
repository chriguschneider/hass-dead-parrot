"""The library of devices: what is known about one model (#101, ADR-0012).

Pure Python on purpose: nothing here imports Home Assistant. The battery type
is taken up by #102, `offline` by #103.

`library/devices.json` is a list of entries. `check` is the schema: the test
suite runs it over every shipped entry, so a wrong one fails CI, while `load`
in a running system skips it with a warning. `Library.find` answers one field
for one device: the most specific matching entry that has the field wins, and
two equally specific ones that differ give no answer.

`library/battery_notes.json` is an unchanged copy of the library of Battery
Notes (#102, ADR-0012 section 4); `check_notes` turns one of its devices into
an entry. `Known` holds both, filtered to the models of one house, and answers
the battery type: `devices.json` first, then Battery Notes.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from .batteries import MAX_QUANTITY, MAX_TEXT, RECHARGEABLE, USUAL
from .settings import LEVELS, MAX_AFTER, OFF

_LOGGER = logging.getLogger(__name__)

FILE = Path(__file__).parent / "library" / "devices.json"
NOTES_FILE = FILE.parent / "battery_notes.json"
NOTES_LICENSE = FILE.parent / "battery_notes.LICENSE"
# The upstream of the copy (docs/upstream.md, "Library of Battery Notes"): the
# source of every entry read from it.
NOTES_SOURCE = "https://github.com/andrew-codechimp/HA-Battery-Notes"
# Battery Notes' word for a type left open on purpose, in any case
# (docs/upstream.md: `MANUAL` 58 times, `Manual` once). No answer.
MANUAL = "MANUAL"

MATCH = "match"
SOURCE = "source"
BATTERY = "battery"
OFFLINE = "offline"
FIELDS = (BATTERY, OFFLINE)

MANUFACTURER = "manufacturer"
MODEL = "model"
INTEGRATION = "integration"
MODEL_ID = "model_id"
HW_VERSION = "hw_version"
MODEL_MATCH_METHOD = "model_match_method"
# The three methods of Battery Notes' library, which ADR-0012 takes over.
STARTSWITH = "startswith"
ENDSWITH = "endswith"
CONTAINS = "contains"
METHODS = (STARTSWITH, ENDSWITH, CONTAINS)

TYPE = "type"
QUANTITY = "quantity"
LEVEL = "level"
AFTER = "after"

_ENTRY_KEYS = frozenset((MATCH, SOURCE, *FIELDS))
_MATCH_KEYS = frozenset(
    (MANUFACTURER, MODEL, INTEGRATION, MODEL_ID, HW_VERSION, MODEL_MATCH_METHOD)
)
_BATTERY_KEYS = frozenset((TYPE, QUANTITY))
_OFFLINE_KEYS = frozenset((LEVEL, AFTER))
# One device of Battery Notes (`library/schema.json` upstream).
NOTES_TYPE = "battery_type"
NOTES_QUANTITY = "battery_quantity"
_NOTES_KEYS = frozenset(
    (
        MANUFACTURER,
        MODEL,
        MODEL_ID,
        HW_VERSION,
        MODEL_MATCH_METHOD,
        NOTES_TYPE,
        NOTES_QUANTITY,
    )
)
# A type that differs from one of these only in upper and lower case is that
# one (#102): `9v` is `9V`, `CR123a` is `CR123A`.
_SPELLED = {kind.casefold(): kind for kind in (*USUAL, RECHARGEABLE)}
# The limits of `set_check` (services.py), so the library never holds what a
# user could not set.
_OFFLINE_LEVELS = (*LEVELS, OFF)
_MAX_AFTER_MINUTES = int(MAX_AFTER.total_seconds() // 60)
# ADR-0012: every entry names its source, a URL or an issue of this repo.
_SOURCE = re.compile(r"^(https?://\S+|#\d+)$")


class Invalid(ValueError):
    """An entry that does not follow the format; the text says why."""


@dataclass(frozen=True, slots=True)
class Model:
    """What the library may look at of a device: never a name or entity id."""

    manufacturer: str | None
    model: str | None
    model_id: str | None = None
    hw_version: str | None = None
    integrations: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Match:
    manufacturer: str
    model: str
    integration: str | None = None
    model_id: str | None = None
    hw_version: str | None = None
    method: str | None = None

    @property
    def specificity(self) -> int:
        """One point per extra condition, one for an exact model."""
        return (
            (self.integration is not None)
            + (self.model_id is not None)
            + (self.hw_version is not None)
            + (self.method is None)
        )

    def matches(self, device: Model) -> bool:
        if not device.manufacturer or not device.model:
            return False
        if _fold(device.manufacturer) != self.manufacturer:
            return False
        if not _model_matches(_fold(device.model), self.model, self.method):
            return False
        if self.integration is not None and self.integration not in {
            _fold(domain) for domain in device.integrations
        }:
            return False
        if self.model_id is not None and _fold(device.model_id) != self.model_id:
            return False
        return self.hw_version is None or _fold(device.hw_version) == self.hw_version


@dataclass(frozen=True, slots=True)
class Battery:
    type: str
    quantity: int | None = None


@dataclass(frozen=True, slots=True)
class Offline:
    level: str | None = None
    after: timedelta | None = None


@dataclass(frozen=True, slots=True)
class Entry:
    match: Match
    source: str
    battery: Battery | None = None
    offline: Offline | None = None


@dataclass(frozen=True, slots=True)
class Library:
    entries: tuple[Entry, ...] = ()

    def find(self, device: Model, name: str) -> Entry | None:
        """The entry that answers field `name` for the device, if one does."""
        if name not in FIELDS:
            raise KeyError(name)
        found = [
            entry
            for entry in self.entries
            if getattr(entry, name) is not None and entry.match.matches(device)
        ]
        if not found:
            return None
        best = max(entry.match.specificity for entry in found)
        found = [entry for entry in found if entry.match.specificity == best]
        if len({getattr(entry, name) for entry in found}) > 1:
            return None
        return found[0]

    def battery(self, device: Model) -> Battery | None:
        entry = self.find(device, BATTERY)
        return None if entry is None else entry.battery

    def offline(self, device: Model) -> Offline | None:
        entry = self.find(device, OFFLINE)
        return None if entry is None else entry.offline

    def only(self, devices: Iterable[Model]) -> Library:
        """The entries that match one of `devices`, in their order."""
        by_maker: dict[str, list[Model]] = {}
        for device in devices:
            if device.manufacturer:
                by_maker.setdefault(_fold(device.manufacturer), []).append(device)
        return Library(
            tuple(
                entry
                for entry in self.entries
                if any(
                    entry.match.matches(device)
                    for device in by_maker.get(entry.match.manufacturer, ())
                )
            )
        )


@dataclass(frozen=True, slots=True)
class Known:
    """Both libraries (ADR-0012 sections 3 and 4).

    `ignored` are the `ignored_domains` of Battery Notes: it gives no answer
    for a device of one of them.
    """

    own: Library = Library()
    notes: Library = Library()
    ignored: frozenset[str] = frozenset()

    def battery(self, device: Model) -> Battery | None:
        """The type from `devices.json`, else from Battery Notes; `MANUAL`
        is no answer."""
        found = self.own.battery(device)
        if found is None and not device.integrations & self.ignored:
            found = self.notes.battery(device)
        return None if found is None or found.type == MANUAL else found

    def only(self, devices: Iterable[Model]) -> Known:
        """What matches one of `devices`: all that stays in memory."""
        devices = tuple(devices)
        return Known(self.own.only(devices), self.notes.only(devices), self.ignored)


def check(raw: Any) -> Entry:
    """One entry of the file, or `Invalid`."""
    if not isinstance(raw, Mapping):
        raise Invalid("an entry is an object")
    _known(raw, _ENTRY_KEYS, "entry")
    source = raw.get(SOURCE)
    if not isinstance(source, str) or not _SOURCE.match(source.strip()):
        raise Invalid("source must be a URL or an issue (#123)")
    if not any(name in raw for name in FIELDS):
        raise Invalid(f"an entry needs at least one of {', '.join(FIELDS)}")
    return Entry(
        match=_match(raw.get(MATCH)),
        source=source.strip(),
        battery=_battery(raw[BATTERY]) if BATTERY in raw else None,
        offline=_offline(raw[OFFLINE]) if OFFLINE in raw else None,
    )


def load(text: str, origin: str = "devices.json") -> Library:
    """The library in `text`; what cannot be read is a warning, never an error."""
    try:
        raw = json.loads(text)
    except ValueError as err:
        _LOGGER.warning("The device library %s is not valid JSON: %s", origin, err)
        return Library()
    if not isinstance(raw, list):
        _LOGGER.warning("The device library %s is not a list", origin)
        return Library()
    entries = []
    for index, item in enumerate(raw):
        try:
            entries.append(check(item))
        except Invalid as err:
            _LOGGER.warning(
                "Entry %d of the device library %s is skipped: %s", index, origin, err
            )
    return Library(tuple(entries))


def read(path: Path = FILE) -> Library:
    """The library in a file. Blocking: call it in the executor."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        _LOGGER.warning("The device library %s cannot be read: %s", path.name, err)
        return Library()
    return load(text, path.name)


def check_notes(raw: Any) -> Entry:
    """One device of Battery Notes as an entry, or `Invalid`.

    An empty `model_id` or `hw_version` is none. No `battery_quantity` means
    one battery; `MANUAL` stays, so that it wins over a less specific entry
    and contradicts an equally specific one, and `Known` makes it no answer.
    """
    if not isinstance(raw, Mapping):
        raise Invalid("a device is an object")
    _known(raw, _NOTES_KEYS, "device")
    match = {
        key: raw[key]
        for key in (MANUFACTURER, MODEL, MODEL_ID, HW_VERSION, MODEL_MATCH_METHOD)
        if key in raw
        and not (key in (MODEL_ID, HW_VERSION) and raw[key] in ("", None))
    }
    kind = raw.get(NOTES_TYPE)
    if isinstance(kind, str) and kind.strip().casefold() == MANUAL.casefold():
        kind = MANUAL
    quantity = raw.get(NOTES_QUANTITY)
    battery = {TYPE: kind, QUANTITY: 1 if quantity is None else quantity}
    return Entry(match=_match(match), source=NOTES_SOURCE, battery=_battery(battery))


def load_notes(text: str, origin: str = NOTES_FILE.name) -> Known:
    """The library of Battery Notes in `text`, as `Known.notes` and
    `Known.ignored`; what cannot be read is a warning, never an error."""
    try:
        raw = json.loads(text)
    except ValueError as err:
        _LOGGER.warning("The battery library %s is not valid JSON: %s", origin, err)
        return Known()
    devices = raw.get("devices") if isinstance(raw, Mapping) else None
    if not isinstance(devices, list):
        _LOGGER.warning("The battery library %s has no list of devices", origin)
        return Known()
    ignored = raw.get("ignored_domains", [])
    if not isinstance(ignored, list) or not all(isinstance(d, str) for d in ignored):
        _LOGGER.warning("The ignored domains of %s are not a list of texts", origin)
        ignored = []
    entries = []
    for index, item in enumerate(devices):
        try:
            entries.append(check_notes(item))
        except Invalid as err:
            _LOGGER.warning(
                "Device %d of the battery library %s is skipped: %s",
                index,
                origin,
                err,
            )
    return Known(
        notes=Library(tuple(entries)),
        ignored=frozenset(domain.strip().casefold() for domain in ignored),
    )


def read_all(
    devices: Iterable[Model], own: Path = FILE, notes: Path = NOTES_FILE
) -> Known:
    """Both libraries, only what matches one of `devices`. Blocking: call it
    in the executor."""
    try:
        found = load_notes(notes.read_text(encoding="utf-8"), notes.name)
    except (OSError, UnicodeDecodeError) as err:
        _LOGGER.warning("The battery library %s cannot be read: %s", notes.name, err)
        found = Known()
    return Known(read(own), found.notes, found.ignored).only(devices)


def _match(raw: Any) -> Match:
    if not isinstance(raw, Mapping):
        raise Invalid("match is an object")
    _known(raw, _MATCH_KEYS, MATCH)
    values = {}
    for key in _MATCH_KEYS:
        if key not in raw:
            continue
        value = raw[key]
        if not isinstance(value, str) or not value.strip():
            raise Invalid(f"match.{key} is a text that is not empty")
        values[key] = _fold(value)
    for key in (MANUFACTURER, MODEL):
        if key not in values:
            raise Invalid(f"match.{key} is required")
    method = values.get(MODEL_MATCH_METHOD)
    if method is not None and method not in METHODS:
        raise Invalid(f"match.{MODEL_MATCH_METHOD} is one of {', '.join(METHODS)}")
    return Match(
        manufacturer=values[MANUFACTURER],
        model=values[MODEL],
        integration=values.get(INTEGRATION),
        model_id=values.get(MODEL_ID),
        hw_version=values.get(HW_VERSION),
        method=method,
    )


def _battery(raw: Any) -> Battery:
    if not isinstance(raw, Mapping):
        raise Invalid("battery is an object")
    _known(raw, _BATTERY_KEYS, BATTERY)
    kind = raw.get(TYPE)
    if not isinstance(kind, str) or not kind.strip() or len(kind) > MAX_TEXT:
        raise Invalid(f"battery.type is a text of 1 to {MAX_TEXT} characters")
    quantity = raw.get(QUANTITY)
    if quantity is not None and (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or not 0 < quantity <= MAX_QUANTITY
    ):
        raise Invalid(f"battery.quantity is a whole number from 1 to {MAX_QUANTITY}")
    kind = kind.strip()
    return Battery(type=_SPELLED.get(kind.casefold(), kind), quantity=quantity)


def _offline(raw: Any) -> Offline:
    if not isinstance(raw, Mapping):
        raise Invalid("offline is an object")
    _known(raw, _OFFLINE_KEYS, OFFLINE)
    if not raw:
        raise Invalid("offline needs level, after or both")
    level = raw.get(LEVEL)
    if level is not None and level not in _OFFLINE_LEVELS:
        raise Invalid(f"offline.level is one of {', '.join(_OFFLINE_LEVELS)}")
    after = raw.get(AFTER)
    if after is not None and (
        isinstance(after, bool)
        or not isinstance(after, int)
        or not 0 <= after <= _MAX_AFTER_MINUTES
    ):
        raise Invalid(f"offline.after is whole minutes from 0 to {_MAX_AFTER_MINUTES}")
    return Offline(
        level=level, after=None if after is None else timedelta(minutes=after)
    )


def _known(raw: Mapping[str, Any], keys: Iterable[str], where: str) -> None:
    unknown = sorted(set(raw) - set(keys), key=str)
    if unknown:
        raise Invalid(f"unknown key in {where}: {', '.join(map(str, unknown))}")


def _fold(value: str | None) -> str | None:
    return None if value is None else value.strip().casefold()


def _model_matches(model: str, wanted: str, method: str | None) -> bool:
    if method == STARTSWITH:
        return model.startswith(wanted)
    if method == ENDSWITH:
        return model.endswith(wanted)
    if method == CONTAINS:
        return wanted in model
    return model == wanted
