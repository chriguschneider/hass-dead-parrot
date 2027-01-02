"""What the tab *House* of the page says (ADR-0014 sections 5 and 7, #152).

Pure Python on purpose: nothing here imports Home Assistant. From the checks
of every device, the floors and rooms in the order of their registries and
what the watcher knows, `house` builds one plain structure that can be sent
as JSON.

- A device counts once, by `levels.house_entry`; `affected` and `muted` are
  the devices it leaves out. A room's `total` is the sum of its counts.
- Only devices that are not simply ok are named, worst first, at most
  `MAX_UNKNOWN` unknown ones per room.
- `why` gives the one reason a device is `unknown`, the first that fits, from
  what the code knows and never from a guess. A device without any check is
  in `not_checked` by its reason instead.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import texts
from .causes import INTEGRATION
from .checks import OFFLINE, SIGNAL
from .checks.signal import LEARNING_RULE
from .levels import Answer, CheckResult, Level, house_entry, is_affected
from .messages import Problem
from .overview import House, _main

# The states of a device on the tab, worst first.
AFFECTED = "affected"
MUTED = "muted"
_ORDER = (
    Level.CRITICAL.value,
    Level.DAILY.value,
    Level.INFO.value,
    AFFECTED,
    MUTED,
    Answer.UNKNOWN.value,
    Answer.OK.value,
)
COUNTS = _ORDER

# The colour of a tile (ADR-0014 section 7); None for none.
PROBLEM = "problem"
NOTICE = "notice"
UNKNOWN = "unknown"

# ADR-0014 section 7, "Names are sent only for devices that have something to
# say": a house that cannot be judged yet would otherwise list every device.
# Set in #152, for the rooms and the box "Not checked".
MAX_UNKNOWN = 10
MAX_NAMES = 10

# The kind of group whose `offline` is off without a setting (ADR-0010).
OFTEN_OFF_GROUP = "often_off"


@dataclass(frozen=True, slots=True)
class Floor:
    """A floor of the floor registry."""

    id: str
    name: str
    level: int | None = None


def floors_top_down(floors: Iterable[Floor]) -> list[Floor]:
    """The highest floor first, by its level; floors without a level come after
    those with one, in the order given (the sort is stable)."""
    return sorted(
        floors,
        key=lambda floor: (floor.level is None, -(floor.level or 0)),
    )


@dataclass(frozen=True, slots=True)
class Area:
    """A room of the area registry, and its floor if it has one."""

    id: str
    name: str
    floor: str | None = None


@dataclass(frozen=True, slots=True)
class Facts:
    """What the watcher knows of a device beyond its checks (#152).

    `pending`: offline, but its outage is not judged yet. `silent`: no entity
    tells whether it is there. `controller_gone`: network equipment whose
    state is `unavailable`. `offline_off`: its `offline` is switched off.
    """

    pending: bool = False
    silent: bool = False
    never_unavailable: bool = False
    controller_gone: bool = False
    offline_off: bool = False


@dataclass(frozen=True, slots=True)
class Layout:
    """What the tab needs besides the checks.

    `floors` and `areas` in the order of their registries; `rooms` the area id
    of each device, an own check without a device by its entity. `facts` by
    device; `unchecked` the reason and name of every device without a check;
    `others` the devices of the registry that are none to watch.
    """

    floors: Sequence[Floor] = ()
    areas: Sequence[Area] = ()
    rooms: Mapping[str, str | None] = field(default_factory=dict)
    facts: Mapping[str, Facts] = field(default_factory=dict)
    unchecked: Sequence[tuple[str, str]] = ()
    others: int = 0


def why(results: Mapping[str, CheckResult], facts: Facts) -> str:
    """The one reason a device is `unknown`: the first row that fits."""
    offline = results.get(OFFLINE)
    if offline is not None and offline.reason == INTEGRATION:
        return texts.WHY_INTEGRATION
    if facts.pending:
        return texts.WHY_RESTART
    if facts.silent:
        return texts.WHY_SILENT
    signal = results.get(SIGNAL)
    # `signal` is unknown with a value only while its usual level, or the
    # rule of its radio, is still being learned (checks/signal.py).
    if (
        signal is not None
        and signal.answer is Answer.UNKNOWN
        and (signal.reason == LEARNING_RULE or signal.value is not None)
    ):
        return texts.WHY_LEARNING
    if facts.never_unavailable:
        return texts.WHY_NEVER_UNAVAILABLE
    if facts.controller_gone:
        return texts.WHY_CONTROLLER
    if facts.offline_off and any(r.reason == OFFLINE for r in results.values()):
        return texts.WHY_OFFLINE_OFF
    return texts.WHY_NO_STATE


def not_checked_reason(group: str, adjusted: bool) -> str:
    """Why a device that is found has no check: the kind is often off while
    no setting touches it, otherwise a setting or the library switched its
    checks off."""
    if group == OFTEN_OFF_GROUP and not adjusted:
        return texts.OFTEN_OFF
    return texts.SWITCHED_OFF


def state_of(results: Mapping[str, CheckResult]) -> str:
    """The one state of a device on the tab."""
    entry = house_entry(results.values())
    if entry is not None:
        return entry.value
    return AFFECTED if is_affected(results.values()) else MUTED


def _tone(counts: Mapping[str, int], total: int) -> str | None:
    if counts[Level.CRITICAL.value]:
        return PROBLEM
    if counts[Level.DAILY.value]:
        return NOTICE
    if counts[Answer.UNKNOWN.value] == total:
        return UNKNOWN
    return None


class _Words:
    def __init__(
        self,
        house: House,
        layout: Layout,
        now: datetime,
        lang: str,
        names: texts.Names,
    ) -> None:
        self.house, self.layout = house, layout
        self.now, self.lang, self.names = now, lang, names
        self.affected: dict[str, int] = {}
        for results in house.health.values():
            for cause in {
                r.cause for r in results.values() if r.cause is not None and not r.muted
            }:
                self.affected[cause] = self.affected.get(cause, 0) + 1

    def name(self, device_id: str) -> str:
        if (found := self.house.devices.get(device_id)) is not None:
            return found.name
        return self.names.checks.get(device_id, device_id)

    def is_own(self, device_id: str) -> bool:
        """An own check without a device: listed under its own key (#54)."""
        return device_id in self.house.health.get(device_id, {})

    def quip(self, device_id: str) -> str | None:
        """The expression of the device's main problem, by the table and the
        rules of the tab *Today*; None with `plain` and for a muted problem
        (ADR-0014 section 10)."""
        if self.house.plain:
            return None
        results = self.house.health[device_id]
        if (found := _main(results)) is None:
            return None
        result = results[found[0]]
        return texts.quip(
            texts.quip_key(found[0], result.level, result.reason), self.lang
        )

    def sentences(self, device_id: str, state: str) -> list[str]:
        results = self.house.health[device_id]
        if state == Answer.UNKNOWN.value:
            facts = self.layout.facts.get(device_id, Facts())
            return [texts.why(why(results, facts), self.lang)]
        shown = sorted(
            ((name, r) for name, r in results.items() if r.level is not None),
            key=lambda item: (
                item[1].muted,
                -(item[1].level.rank if item[1].level else 0),
                item[0],
            ),
        )
        found = []
        for name, result in shown:
            assert result.level is not None
            problem = Problem(
                device_id=device_id,
                check=name,
                level=result.level,
                reason=result.reason,
                since=result.since,
                value=result.value,
                urgent=result.urgent,
                affected=self.affected.get(device_id, 0),
                entity=result.entity,
            )
            text = texts.sentence(problem, self.lang, self.now, self.names)
            if result.muted:
                found.append(texts.muted_sentence(text, self.lang))
            else:
                found.append(texts.with_level(text, result.level.value, self.lang))
        return found

    def room(
        self, area_id: str | None, name: str, devices: Iterable[str]
    ) -> dict[str, Any]:
        states = {d: state_of(self.house.health[d]) for d in devices}
        counts = dict.fromkeys(COUNTS, 0)
        for state in states.values():
            counts[state] += 1
        total = len(states)
        named = sorted(
            (d for d, state in states.items() if state != Answer.OK.value),
            key=lambda d: (
                _ORDER.index(states[d]),
                self.name(d).casefold(),
                d,
            ),
        )
        unknown = [d for d in named if states[d] == Answer.UNKNOWN.value]
        left = set(unknown[MAX_UNKNOWN:])
        lang = self.lang
        return {
            "area_id": area_id,
            "name": name,
            "total": total,
            "counts": counts,
            "words": texts.room_words(
                counts[Level.CRITICAL.value],
                counts[Level.DAILY.value],
                counts[Level.INFO.value] + counts[AFFECTED],
                counts[Answer.OK.value],
                counts[Answer.UNKNOWN.value],
                lang,
            ),
            "tone": _tone(counts, total),
            "devices": [
                {
                    "device_id": None if self.is_own(d) else d,
                    "name": self.name(d),
                    "state": states[d],
                    "quip": self.quip(d),
                    "sentences": self.sentences(d, states[d]),
                }
                for d in named
                if d not in left
            ],
            "more_unknown": len(left),
        }


def _not_checked(unchecked: Iterable[tuple[str, str]], lang: str) -> list[dict]:
    by_reason: dict[str, list[str]] = {}
    for reason, name in unchecked:
        by_reason.setdefault(reason, []).append(name)
    found = []
    for reason in texts.NOT_CHECKED:
        if not (names := by_reason.get(reason)):
            continue
        names.sort(key=str.casefold)
        found.append(
            {
                "reason": reason,
                "title": texts.not_checked_title(reason, lang),
                "names": names[:MAX_NAMES],
                "more": max(0, len(names) - MAX_NAMES),
            }
        )
    return found


def house(
    found: House, layout: Layout, now: datetime, lang: str, names: texts.Names
) -> dict[str, Any]:
    """The content of the tab *House*, plain data for JSON (#152)."""
    words = _Words(found, layout, now, lang, names)
    areas = {area.id: area for area in layout.areas}
    in_area: dict[str, list[str]] = {}
    no_room: list[str] = []
    for device_id in found.health:
        area_id = layout.rooms.get(device_id)
        if area_id in areas:
            in_area.setdefault(area_id, []).append(device_id)
        else:
            no_room.append(device_id)

    floor_ids = {floor.id for floor in layout.floors}
    floors = []
    for floor_id, floor_name in [
        *((floor.id, floor.name) for floor in floors_top_down(layout.floors)),
        (None, None),
    ]:
        rooms = [
            words.room(area.id, area.name, in_area[area.id])
            for area in layout.areas
            if area.id in in_area
            and (area.floor if area.floor in floor_ids else None) == floor_id
        ]
        if rooms:
            floors.append({"floor_id": floor_id, "name": floor_name, "rooms": rooms})
    return {
        "has_rooms": bool(layout.areas),
        "floors": floors,
        "no_room": words.room(None, texts.no_room(lang), no_room) if no_room else None,
        "not_checked": _not_checked(layout.unchecked, lang),
        "others": layout.others,
    }
