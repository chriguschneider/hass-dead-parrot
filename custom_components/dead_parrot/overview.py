"""What the tab *Today* of the page says (ADR-0014 sections 3, 4, 5 and 13).

Pure Python on purpose: nothing here imports Home Assistant. From the checks
of every device and what else the coordinator knows, `overview` builds one
plain structure that can be sent as JSON; `attention` gives only the tone, the
number of *Needs you* and whether there is an `alarm`, from the same grouping,
and `sidebar` the name and
symbol of the entry in the sidebar made from them.

- A device is listed once, in the block of its highest problem that is not
  muted and not explained by a cause: the rule of `levels.house_entry`.
- Merged, first match wins: what hangs on a listed device is inside its entry;
  a shared incident is one entry; three or more of one model, then of one
  room, with the same check and reason; in *Good to know* two or more with
  the same check and reason. `critical` is never merged by model or room.
- An integration that is not loaded is one entry; its devices are not listed
  again, except with a `critical` problem.
- A `dropouts` problem that is over is in *Good to know* until 24 hours after
  its last dropout, or a sentence in the entry the device is in already.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import texts
from .batteries import Question
from .causes import CAUSING
from .checks import DROPOUTS, OFFLINE, OWN, SIGNAL
from .checks.fault import LOST
from .checks.signal import WEAKER
from .const import DOMAIN
from .incidents import Incident
from .levels import Answer, CheckResult, Level, device_level
from .messages import Problem

# The blocks, in the order of the page.
NOW = "now"
SOON = "soon"
KNOW = "know"
BLOCKS = (NOW, SOON, KNOW)
_BLOCK = {Level.CRITICAL: NOW, Level.DAILY: SOON, Level.INFO: KNOW}

# The state of the page and the tone of its status field and the sidebar.
STARTING = texts.STARTING
EMPTY = texts.EMPTY
UNKNOWN = texts.UNKNOWN
PROBLEMS = "problems"
FINE = texts.FINE
PROBLEM = "problem"
NOTICE = "notice"
OK = "ok"

# What a button does (ADR-0014 section 3).
MUTE = "mute"
ACCEPT = "accept"
YES = "yes"
NO = "no"

# ADR-0014 section 4, "Chosen by the author": from three devices on for model
# and room; two in *Good to know*.
MERGE_MIN = 3
KNOW_MIN = 2

# The entry in the sidebar (ADR-0014 section 13): the set `dead-parrot` of
# `frontend/panel/sidebar-icons.js`, and Home Assistant's bird while not known.
SIDEBAR_TITLE = "Dead Parrot"
SIDEBAR_BIRD = "mdi:bird"
# The key of `fault:<key>` for a sensor of the device class `moisture`.
MOISTURE = "moisture"
SIDEBAR_ICONS = {
    PROBLEM: "dead-parrot:problem",
    NOTICE: "dead-parrot:notice",
    OK: "dead-parrot:ok",
}
# With the setting `plain` (ADR-0014 section 10): symbols of Home Assistant in
# place of the parrot, also while not known.
SIDEBAR_PLAIN = {
    PROBLEM: "mdi:close-circle",
    NOTICE: "mdi:alert-circle",
    OK: "mdi:check-circle",
    UNKNOWN: "mdi:help-circle",
}

EMPTY_LINK = "/config/integrations/dashboard"
NOT_LOADED = "not_loaded"
NOT_LOADED_LINK = f"/config/integrations/integration/{DOMAIN}"

# docs/upstream.md, "Config entries that do not load": states of a config
# entry by their value. An entry already counted as not loaded that is in
# `setup_in_progress` is in an attempt.
_RETRYING = frozenset({"setup_retry", "setup_in_progress"})
_STUCK = frozenset({"failed_unload", "migration_error"})

# Kinds of entries.
_DEVICE = "device"
_BACK = "back"
_INCIDENT = "incident"
_MODEL = "model"
_ROOM = "room"
_SAME = "same"
_INTEGRATION = "integration"
_MISSING = "missing"
_QUESTION = "question"
_DROPPED = "dropped"
_MERGED = frozenset({_INCIDENT, _MODEL, _ROOM, _SAME, _MISSING})


@dataclass(frozen=True, slots=True)
class Device:
    """What the page shows of a device: its name, room and model."""

    name: str
    room: str | None = None
    model: str | None = None


@dataclass(frozen=True, slots=True)
class Integration:
    """An integration that is not loaded (ADR-0014 section 5).

    `listed` once it is in `integrations` of the house sensor; `state` one of
    `texts.INTEGRATION_STATES`; `reasons` as Home Assistant gives them.
    """

    domain: str
    name: str
    since: datetime
    listed: bool
    state: str
    reasons: tuple[str, ...] = ()
    devices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class House:
    """What the tab is built from.

    `health` are the checks of every device as the Health sensor has them,
    an own check without a device under its own key. `incidents` the open
    incidents; only shared ones merge. `missing` the devices that are not
    back since Home Assistant `started`. `grace` is True during the startup
    grace, which ends at `grace_end` when that is known. `dropouts_over`
    holds the start and the last dropout of each `dropouts` problem that is
    over, by device (ADR-0014 section 5).
    """

    health: Mapping[str, Mapping[str, CheckResult]]
    devices: Mapping[str, Device] = field(default_factory=dict)
    incidents: Sequence[Incident] = ()
    integrations: Sequence[Integration] = ()
    missing: Sequence[str] = ()
    started: datetime | None = None
    questions: Sequence[Question] = ()
    grace: bool = False
    grace_end: datetime | None = None
    dropouts_over: Mapping[str, tuple[datetime, datetime]] = field(
        default_factory=dict
    )
    # The setting `plain`: no expressions (ADR-0014 section 10).
    plain: bool = False


@dataclass(slots=True)
class _Entry:
    """One entry before it has words. `shown` maps each listed device to the
    check the entry is about; `dependents` hang on one of them."""

    kind: str
    id: str
    block: str
    level: Level | None = None
    shown: dict[str, str] = field(default_factory=dict)
    dependents: list[str] = field(default_factory=list)
    title: str | None = None
    integration: Integration | None = None
    question: Question | None = None
    others: list[str] = field(default_factory=list)

    @property
    def devices(self) -> list[str]:
        return [*self.shown, *self.others, *self.dependents]


@dataclass(slots=True)
class _Plan:
    entries: list[_Entry]
    listed: dict[str, Level]
    # Devices with a problem hidden by a mute, each once: the number on the
    # tab and in the sentence on top (#184, #201).
    muted: int
    unknown: int
    missing: int
    row: str
    # The last dropout of a `dropouts` problem that is over, by device.
    dropped: dict[str, datetime] = field(default_factory=dict)

    def block(self, name: str) -> list[_Entry]:
        return [e for e in self.entries if e.block == name]

    @property
    def state(self) -> str:
        return PROBLEMS if self.row in (texts.CRITICAL, texts.DAILY) else self.row

    @property
    def tone(self) -> str:
        if self.block(NOW):
            return PROBLEM
        if self.state in (STARTING, EMPTY, UNKNOWN):
            return UNKNOWN
        return NOTICE if self.block(SOON) else OK

    @property
    def needs_you(self) -> int:
        """Devices in *Now* and *Soon*, each once, plus one per integration that
        does not run; what the sentence on top says (ADR-0014, #184). What only
        hangs on another device, a question and "not back yet" are in *Good to
        know* and do not count."""
        return sum(
            1 if e.kind == _INTEGRATION else len(e.shown)
            for e in self.entries
            if e.block in (NOW, SOON)
        )


def _kind(check: str) -> str:
    """The check without a registry id: one fault or value key is one."""
    return texts.fault_key(check) or texts.value_key(check) or check


def _counted(result: CheckResult) -> bool:
    return result.level is not None and not result.muted and result.cause is None


def _main(results: Mapping[str, CheckResult]) -> tuple[str, Level] | None:
    """The highest problem that is neither muted nor explained by a cause."""
    found = None
    for name in sorted(results):
        result = results[name]
        if _counted(result) and result.level is not None:
            if found is None or result.level > found[1]:
                found = (name, result.level)
    return found


def _cause(results: Mapping[str, CheckResult]) -> str | None:
    return min(
        (
            r.cause
            for r in results.values()
            if r.cause is not None and r.level is not None and not r.muted
        ),
        default=None,
    )


def _has_cause_problem(results: Mapping[str, CheckResult]) -> bool:
    return any(
        r.answer is Answer.PROBLEM and (name in CAUSING or r.reason == LOST)
        for name, r in results.items()
    )


def _group(
    devices: Iterable[str], key: Any, minimum: int
) -> tuple[dict[Any, list[str]], list[str]]:
    """Devices with the same key, at least `minimum` of them; and the rest."""
    found: dict[Any, list[str]] = {}
    for device_id in devices:
        if (k := key(device_id)) is not None:
            found.setdefault(k, []).append(device_id)
    groups = {k: ids for k, ids in found.items() if len(ids) >= minimum}
    taken = {d for ids in groups.values() for d in ids}
    return groups, [d for d in devices if d not in taken]


def _plan(house: House) -> _Plan:
    health = house.health
    info = house.devices
    listed: dict[str, tuple[str, Level]] = {}
    affected: dict[str, str] = {}
    unknown = 0
    # One rule for both numbers: a device with a problem hidden by a mute is
    # muted, wherever else it is listed, and is then not "cannot be judged"
    # (#201).
    muted: set[str] = set()
    for device_id, results in health.items():
        if any(r.muted for r in results.values()):
            muted.add(device_id)
        elif device_level(results.values()) is Answer.UNKNOWN:
            unknown += 1
        if (main := _main(results)) is not None:
            listed[device_id] = main
        elif (cause := _cause(results)) is not None:
            affected[device_id] = cause

    entries: list[_Entry] = []
    entry_of: dict[str, _Entry] = {}

    def add(entry: _Entry) -> None:
        entries.append(entry)
        for device_id in entry.devices:
            entry_of.setdefault(device_id, entry)

    # An integration that is not loaded hides its devices but a critical one.
    hidden: set[str] = set()
    for integration in house.integrations:
        block = SOON if integration.listed else KNOW
        entry = _Entry(
            _INTEGRATION,
            f"{_INTEGRATION}:{integration.domain}",
            block,
            Level.DAILY if integration.listed else None,
            integration=integration,
        )
        for device_id in integration.devices:
            main = listed.get(device_id)
            if main is not None and main[1] is Level.CRITICAL:
                continue
            if device_id not in hidden:
                hidden.add(device_id)
                entry.others.append(device_id)
        add(entry)

    def sort_key(device_id: str) -> tuple[str, str]:
        found = info.get(device_id)
        return ((found.name if found else device_id).casefold(), device_id)

    rest = sorted((d for d in listed if d not in hidden), key=sort_key)

    def single(device_id: str) -> _Entry:
        check, level = listed[device_id]
        return _Entry(
            _DEVICE, f"{_DEVICE}:{device_id}", _BLOCK[level], level, {device_id: check}
        )

    def merged(kind: str, key: tuple[Any, ...], ids: list[str], title: str | None):
        level = listed[ids[0]][1]
        entry_id = ":".join(str(part) for part in (kind, *key))
        add(
            _Entry(
                kind,
                entry_id,
                _BLOCK[level],
                level,
                {d: listed[d][0] for d in ids},
                title=title,
            )
        )

    # A shared incident is one entry (ADR-0004); alone it is a device again.
    shared = {
        device_id: incident
        for incident in house.incidents
        if incident.shared
        for device_id in incident.open_devices()
    }

    def incident_key(device_id: str) -> tuple[str, str] | None:
        incident = shared.get(device_id)
        check, level = listed[device_id]
        if incident is None or check not in (SIGNAL, OFFLINE):
            return None
        return (incident.id, level.value)

    groups, rest = _group(rest, incident_key, 2)
    for (incident_id, level), ids in groups.items():
        merged(_INCIDENT, (incident_id, level), ids, None)

    def same(device_id: str, extra: str | None) -> tuple[str, ...] | None:
        check, level = listed[device_id]
        if extra is None or level is Level.CRITICAL:
            return None
        reason = health[device_id][check].reason
        return (level.value, _kind(check), reason or "", extra)

    def of(device_id: str, what: str) -> str | None:
        found = info.get(device_id)
        return None if found is None else getattr(found, what)

    groups, rest = _group(rest, lambda d: same(d, of(d, "model")), MERGE_MIN)
    for key, ids in groups.items():
        merged(_MODEL, key, ids, key[3])
    groups, rest = _group(rest, lambda d: same(d, of(d, "room")), MERGE_MIN)
    for key, ids in groups.items():
        merged(_ROOM, key, ids, key[3])
    groups, rest = _group(
        rest,
        lambda d: same(d, "") if listed[d][1] is Level.INFO else None,
        KNOW_MIN,
    )
    for key, ids in groups.items():
        merged(_SAME, key[:3], ids, None)
    for device_id in rest:
        add(single(device_id))

    # What hangs on a listed device is inside that device's entry; when its
    # cause is over it is "not back yet"; while its cause is muted or hidden it
    # follows the cause.
    for device_id in sorted(affected, key=sort_key):
        if device_id in hidden:
            continue
        cause, seen = affected[device_id], {device_id}
        while cause not in entry_of and cause in affected and cause not in seen:
            seen.add(cause)
            cause = affected[cause]
        if (entry := entry_of.get(cause)) is not None:
            entry.dependents.append(device_id)
            entry_of.setdefault(device_id, entry)
        elif not _has_cause_problem(health.get(cause, {})):
            add(_Entry(_BACK, f"{_DEVICE}:{device_id}", KNOW, others=[device_id]))

    missing = [
        d for d in dict.fromkeys(house.missing) if d not in hidden and d not in entry_of
    ]
    if missing and not house.grace:
        add(_Entry(_MISSING, _MISSING, KNOW, others=missing))
    for question in house.questions:
        add(
            _Entry(
                _QUESTION,
                f"{_QUESTION}:{question.id}",
                KNOW,
                question=question,
                others=[question.device],
            )
        )

    # A problem that is over has no level and nothing to mute; muting the
    # check silences it too (ADR-0014 section 5).
    dropped = {
        device_id: last
        for device_id, (_, last) in sorted(house.dropouts_over.items())
        if (result := health.get(device_id, {}).get(DROPOUTS)) is not None
        and result.muted_until is None
        and result.answer is not Answer.PROBLEM
    }
    for device_id in sorted(dropped, key=sort_key):
        if device_id not in entry_of:
            add(_Entry(_DROPPED, f"{_DROPPED}:{device_id}", KNOW, others=[device_id]))

    plan = _Plan(
        entries,
        {d: level for d, (_, level) in listed.items() if d not in hidden},
        len(muted),
        unknown,
        len(missing),
        "",
        dropped,
    )
    if not health:
        plan.row = texts.EMPTY
    elif plan.block(NOW):
        plan.row = texts.CRITICAL
    elif house.grace:
        plan.row = texts.STARTING
    elif unknown == len(health):
        plan.row = texts.UNKNOWN
    elif plan.block(SOON):
        plan.row = texts.DAILY
    else:
        plan.row = texts.FINE
    return plan


def integration_state(entries: Iterable[tuple[str, bool]]) -> str:
    """What Home Assistant does with an integration that is not loaded, from
    the state of each of its entries and whether it has an open `reauth` flow
    (docs/upstream.md, "Config entries that do not load"). Entries that
    differ: the first that fits of sign-in, retry, stuck, failed (#144)."""
    found = set()
    for state, reauth in entries:
        if reauth:
            found.add(texts.SIGN_IN)
        elif state in _RETRYING:
            found.add(texts.RETRY)
        elif state in _STUCK:
            found.add(texts.STUCK)
        else:
            found.add(texts.FAILED)
    return next(
        (s for s in (texts.SIGN_IN, texts.RETRY, texts.STUCK) if s in found),
        texts.FAILED,
    )


def not_loaded(lang: str) -> dict[str, Any]:
    """The content of every tab while Dead Parrot is not loaded (#144)."""
    title, subtitle = texts.not_loaded(lang)
    return {
        "state": NOT_LOADED,
        "tone": UNKNOWN,
        "title": title,
        "subtitle": subtitle,
        "needs_you": 0,
        "link": NOT_LOADED_LINK,
    }


# What one who may only read does not get (#224): what can be done, and the
# ways to a page of Home Assistant, which is not theirs.
_NOT_TO_READ = frozenset({"actions", "link"})


def for_reader(content: Any) -> Any:
    """A tab as one who is switched on but no administrator reads it: without
    `actions` and `link` at any depth. The reasons of integrations are left
    out before, where the house is built (ADR-0014 section 5)."""
    if isinstance(content, Mapping):
        return {
            key: for_reader(value)
            for key, value in content.items()
            if key not in _NOT_TO_READ
        }
    if isinstance(content, list | tuple):
        return [for_reader(value) for value in content]
    return content


def _alarm(house: House, plan: _Plan) -> bool:
    """One entry in *Now* or *Soon* with a `fault` that is critical, or from a
    moisture sensor at any level. Muted problems and those explained by a
    cause do not count, and neither does a lost connection (#210)."""
    for entry in plan.entries:
        if entry.block not in (NOW, SOON) or entry.kind == _INTEGRATION:
            continue
        for device_id in entry.shown:
            for name, result in house.health.get(device_id, {}).items():
                key = texts.fault_key(name)
                if key is None or not _counted(result) or result.reason == LOST:
                    continue
                if result.level is Level.CRITICAL or key == MOISTURE:
                    return True
    return False


def attention(house: House) -> dict[str, Any]:
    """The tone, the number of *Needs you* and whether there is an alarm,
    without any text: what the sidebar shows all the time (ADR-0014 section
    13)."""
    plan = _plan(house)
    return {
        "tone": plan.tone,
        "needs_you": plan.needs_you,
        "alarm": _alarm(house, plan),
    }


def sidebar(
    tone: str,
    needs_you: int,
    own_symbols: bool,
    plain: bool = False,
    alarm: bool = False,
    lang: str = texts.EN,
) -> tuple[str, str]:
    """Name and symbol of the entry in the sidebar, from `attention`
    (ADR-0014 section 13). Not known is never shown as in order: the question
    mark, or the number when there is something to look at, and the bird of
    Home Assistant. The name follows the tone in the language of Home
    Assistant, with the words of `QUIPS`; not with `plain`, not while not
    known and not with an alarm, where it stays "Dead Parrot". With `plain`
    the symbols are those of Home Assistant."""
    name = SIDEBAR_TITLE
    if not plain and not alarm:
        if tone == PROBLEM:
            name = texts.quip(texts.EX_PARROT, lang) or name
        elif tone == NOTICE:
            name = texts.quip(texts.STUNNED, lang) or name
    if tone == OK:
        title = name
    elif needs_you or tone != UNKNOWN:
        title = f"{name} ({needs_you})"
    else:
        title = f"{name} (?)"
    if plain:
        return title, SIDEBAR_PLAIN.get(tone, SIDEBAR_PLAIN[UNKNOWN])
    icon = SIDEBAR_ICONS.get(tone) if own_symbols else None
    return title, icon or SIDEBAR_BIRD


# --- words ------------------------------------------------------------------


def _call(action: str, data: Mapping[str, Any]) -> dict[str, Any]:
    return {"action": f"{DOMAIN}.{action}", "data": dict(data)}


def _action(
    kind: str, calls: list[dict[str, Any]], undo: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"kind": kind, "calls": calls, "undo": undo}


def _is_own(house: House, device_id: str) -> bool:
    """An own check without a device: listed under its own key (#54)."""
    return device_id.startswith(f"{OWN}:") and device_id in house.health.get(
        device_id, {}
    )


def _target(house: House, device_id: str, check: str) -> dict[str, Any]:
    if _is_own(house, device_id):
        return {"check": device_id}
    return {"device_id": device_id, "check": check}


def _mute(house: House, entry: _Entry) -> dict[str, Any]:
    targets = [_target(house, d, check) for d, check in entry.shown.items()]
    return _action(
        MUTE,
        [_call("mute", t) for t in targets],
        [_call("unmute", t) for t in targets],
    )


def _problem(device_id: str, check: str, result: CheckResult, affected: int) -> Problem:
    assert result.level is not None
    return Problem(
        device_id=device_id,
        check=check,
        level=result.level,
        reason=result.reason,
        since=result.since,
        value=result.value,
        urgent=result.urgent,
        affected=affected,
        entity=result.entity,
    )


class _Words:
    """Everything `overview` needs to put an entry into words."""

    def __init__(
        self,
        house: House,
        now: datetime,
        lang: str,
        names: texts.Names,
        dropped: Mapping[str, datetime],
    ) -> None:
        self.house, self.now, self.lang, self.names = house, now, lang, names
        self.dropped = dropped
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

    def room(self, device_id: str) -> str | None:
        found = self.house.devices.get(device_id)
        return None if found is None else found.room

    def problem(self, device_id: str, check: str) -> Problem:
        result = self.house.health[device_id][check]
        return _problem(device_id, check, result, self.affected.get(device_id, 0))

    def heading(self, device_id: str, check: str) -> str:
        return texts.heading(self.problem(device_id, check), self.lang, self.names)

    def sentences(self, device_id: str, first: str | None) -> list[str]:
        results = self.house.health.get(device_id, {})
        shown = [
            (name, r)
            for name, r in results.items()
            if r.level is not None and not r.muted
        ]
        shown.sort(
            key=lambda item: (
                item[0] != first,
                -(item[1].level.rank if item[1].level else 0),
                item[0],
            )
        )
        found = [
            texts.sentence(
                self.problem(device_id, name), self.lang, self.now, self.names
            )
            for name, _ in shown
        ]
        if (last := self.dropped.get(device_id)) is not None:
            found.append(
                texts.dropped_sentence(last, self.lang, self.now, self.names)
            )
        return found

    def device(
        self, device_id: str, first: str | None, level: Level | None
    ) -> dict[str, Any]:
        results = self.house.health.get(device_id, {})
        actions = []
        weaker = results.get(SIGNAL)
        if weaker is not None and _counted(weaker) and weaker.reason == WEAKER:
            actions.append(_action(ACCEPT, [_call("accept", {"device_id": device_id})]))
        return {
            "device_id": None if _is_own(self.house, device_id) else device_id,
            "name": self.name(device_id),
            "room": self.room(device_id),
            "level": None if level is None else level.value,
            "sentences": self.sentences(device_id, first),
            "actions": actions,
        }

    def entry_quip(self, entry: _Entry) -> str | None:
        """The expression of an entry: that of its listed devices when it is
        the same for all of them. None with `plain`. Muted problems are not in
        an entry; their rows have it in the tab *Setup*."""
        if self.house.plain:
            return None
        found = set()
        for device_id, check in entry.shown.items():
            result = self.house.health[device_id][check]
            found.add(texts.quip_key(check, result.level, result.reason))
        if len(found) != 1:
            return None
        return texts.quip(next(iter(found)), self.lang)

    def link(self, device_id: str) -> str | None:
        if _is_own(self.house, device_id) or device_id not in self.house.health:
            return None
        return f"/config/devices/device/{device_id}"


def _with_room(what: str, room: str | None) -> str:
    return f"{what} · {room}" if room else what


def _render(
    entry: _Entry, words: _Words, listed: Mapping[str, Level]
) -> dict[str, Any]:
    lang = words.lang
    devices = [
        words.device(d, check, listed.get(d)) for d, check in entry.shown.items()
    ]
    devices += [words.device(d, None, None) for d in entry.others]
    devices += [words.device(d, None, None) for d in entry.dependents]
    title = subtitle = text = ""
    actions: list[dict[str, Any]] = []
    link = history = None
    first = next(iter(entry.shown.items()), None)
    if entry.kind == _DEVICE and first is not None:
        device_id, check = first
        title = words.name(device_id)
        subtitle = _with_room(words.heading(device_id, check), words.room(device_id))
        link = words.link(device_id)
        if check == DROPOUTS or device_id in words.dropped:
            history = device_id
    elif entry.kind == _DROPPED:
        device_id = entry.others[0]
        title = words.name(device_id)
        subtitle = _with_room(
            texts.dropped_subtitle(
                words.dropped[device_id], lang, words.now, words.names
            ),
            words.room(device_id),
        )
        link = words.link(device_id)
        history = device_id
    elif entry.kind == _BACK:
        device_id = entry.others[0]
        title = words.name(device_id)
        subtitle = _with_room(texts.not_back(lang), words.room(device_id))
        link = words.link(device_id)
    elif entry.kind == _INCIDENT and first is not None:
        title = words.heading(*first)
        subtitle, text = texts.together(len(entry.shown), lang)
    elif entry.kind in (_MODEL, _ROOM) and first is not None:
        title = entry.title or ""
        subtitle = texts.with_devices(words.heading(*first), len(entry.shown), lang)
    elif entry.kind == _SAME and first is not None:
        title = words.heading(*first)
        subtitle = texts.with_devices("", len(entry.shown), lang)
    elif entry.kind == _INTEGRATION and entry.integration is not None:
        integration = entry.integration
        title = integration.name
        subtitle = texts.integration_subtitle(
            len(integration.devices), words.now - integration.since, lang
        )
        text = texts.integration_text(integration.state, integration.reasons, lang)
        link = f"/config/integrations/integration/{integration.domain}"
    elif entry.kind == _MISSING:
        title = texts.missing_title(len(entry.others), lang)
        if words.house.started is not None:
            subtitle = texts.started_at(
                words.house.started, lang, words.now, words.names
            )
    elif entry.kind == _QUESTION and entry.question is not None:
        question = entry.question
        title = words.name(question.device)
        subtitle, text = texts.question_texts(question, lang, words.now, words.names)
        actions = [
            _action(
                kind,
                [
                    _call(
                        "answer_battery_change",
                        {"device_id": question.device, "changed": changed},
                    )
                ],
            )
            for kind, changed in ((YES, True), (NO, False))
        ]
        link = words.link(question.device)
    if entry.shown:
        actions = [_mute(words.house, entry)]
    return {
        "id": entry.id,
        "level": None if entry.level is None else entry.level.value,
        "title": title,
        "subtitle": subtitle,
        "quip": words.entry_quip(entry),
        "text": text,
        "devices": devices,
        "actions": actions,
        "history": history,
        "link": link,
    }


def _newest(entry: _Entry, house: House) -> float:
    moments = [
        since.timestamp()
        for d, check in entry.shown.items()
        if (since := house.health[d][check].since) is not None
    ]
    return max(moments, default=float("-inf"))


def _order(entry: _Entry, rendered: Mapping[str, Any]) -> tuple[int, str, str]:
    rank = 0 if entry.kind == _INTEGRATION else 1 if entry.kind in _MERGED else 2
    return (rank, str(rendered["title"]).casefold(), entry.id)


def overview(
    house: House, now: datetime, lang: str, names: texts.Names
) -> dict[str, Any]:
    """The content of the tab *Today*, plain data for JSON (#143)."""
    plan = _plan(house)
    words = _Words(house, now, lang, names, plan.dropped)
    blocks: dict[str, list[dict[str, Any]]] = {}
    things: set[str] = set()
    for name in BLOCKS:
        found = [(e, _render(e, words, plan.listed)) for e in plan.block(name)]
        if not found:
            continue
        if name == NOW:
            found.sort(key=lambda item: (-_newest(item[0], house), _order(*item)))
        else:
            found.sort(key=lambda item: _order(*item))
        if name == KNOW:
            for entry, _ in found:
                if entry.kind == _INTEGRATION:
                    things.add(entry.id)
                else:
                    things.update(entry.devices)
        blocks[name] = [r for _, r in found]
    soon = plan.block(SOON)
    headline = texts.Headline(
        row=plan.row,
        critical=sum(level is Level.CRITICAL for level in plan.listed.values()),
        daily=sum(level is Level.DAILY for level in plan.listed.values()),
        integrations=sum(e.kind == _INTEGRATION for e in soon),
        judged_from=house.grace_end,
        missing=plan.missing,
        things=len(things),
        checked=len(house.health) - plan.unknown,
        unknown=plan.unknown,
        muted=plan.muted,
        quips=not house.plain,
        offline_only=all(
            check == OFFLINE for e in plan.block(NOW) for check in e.shown.values()
        ),
    )
    title, subtitle = texts.headline(headline, lang, names)
    return {
        "state": plan.state,
        "tone": plan.tone,
        "title": title,
        "subtitle": subtitle,
        "muted": plan.muted,
        "link": EMPTY_LINK if plan.state == EMPTY else None,
        "needs_you": plan.needs_you,
        "blocks": blocks,
    }
