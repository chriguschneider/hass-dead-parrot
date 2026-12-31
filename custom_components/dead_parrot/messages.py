"""What to send to the phone, and when (ADR-0008 section 7, #52).

Pure Python on purpose: nothing here imports Home Assistant. Given the checks
of every device, the moment and what was sent before, `decide` says which
messages go out. Messages are built from the checks of the devices, not from
the incidents: a problem is one check of one device.

- **At once:** a `critical` problem that is not muted and not explained by a
  cause, once. Problems that come up within 30 seconds are one message. When
  all problems of a message are over, the same notification (its `tag`) is
  replaced by one that says so; a problem that is muted, switched off or whose
  device is gone is only cleared.
- **Once a day:** at the time of the summary, only if a `daily` or `critical`
  problem is there that no summary has named yet. A problem that ended and
  comes back is new again.

The numbers were set by the owner in #52.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any

from .levels import Answer, CheckResult, Level

_LOGGER = logging.getLogger(__name__)

# Problems that come up within this time are one message.
BATCH = timedelta(seconds=30)
# A summary missed at its time (Home Assistant was not running) is still sent
# until this long after it: 08:00 until 12:00.
SUMMARY_LATE = timedelta(hours=4)
SUMMARY_TIME = time(8, 0)

CRITICAL = "critical"
OVER = "over"
CLEAR = "clear"
SUMMARY = "summary"

# The key of a problem in the summary that is no check of a device: an
# integration that is not loaded, by domain.
INTEGRATION = "integration"

type Key = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Problem:
    """One problem: a check of a device, as the Health sensor shows it.

    `affected` is the number of devices whose problem this one explains
    (ADR-0008 section 5); `entity` the sensor behind a `fault:<key>` check.
    """

    device_id: str
    check: str
    level: Level
    reason: str | None = None
    since: datetime | None = None
    value: float | None = None
    urgent: bool = False
    affected: int = 0
    entity: str | None = None

    @property
    def key(self) -> Key:
        return (self.device_id, self.check)


@dataclass(frozen=True, slots=True)
class Ended:
    """A problem of a sent message that is over, and when."""

    problem: Problem
    end: datetime


@dataclass(frozen=True, slots=True)
class Message:
    """One message to every target.

    `critical` carries the new problems, `over` those that ended, `clear`
    nothing; all three replace the notification with the same `tag`. A
    `summary` carries the new problems, the number of known ones that are
    still open and the integrations that are not loaded, `(domain, since)`.
    """

    kind: str
    tag: str | None = None
    problems: tuple[Problem, ...] = ()
    ended: tuple[Ended, ...] = ()
    known: int = 0
    integrations: tuple[tuple[str, datetime], ...] = ()
    urgent: bool = False


@dataclass
class State:
    """What was sent before, kept in `.storage/dead_parrot.messages`.

    `sent` are the open problems of every critical message on the phone, by
    tag; `ended` those of them that are over while others are not.
    `summarized` the problems a summary has named, with their start;
    `summary_day` the last local day whose summary time was handled.
    `pending` are new critical problems waiting for the 30 seconds, with the
    moment each was first seen; they are not kept over a restart.
    """

    sent: dict[str, dict[Key, Problem]] = field(default_factory=dict)
    ended: dict[str, list[Ended]] = field(default_factory=dict)
    summarized: dict[Key, datetime | None] = field(default_factory=dict)
    summary_day: date | None = None
    pending: dict[Key, datetime] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Options:
    """The options of the messages: summary time, `urgent` breaks through a
    silent phone, say when it is over."""

    summary_time: time = SUMMARY_TIME
    urgent: bool = True
    over: bool = True


@dataclass(frozen=True, slots=True)
class Decision:
    """The messages to send, and when to look again at the latest."""

    messages: list[Message]
    wake_at: datetime | None


def move(state: State, old: str, new: str) -> None:
    """What was sent about one main device id is about another now (#59):
    the same device, so nothing is sent again."""

    def key(found: Key) -> Key:
        return (new, found[1]) if found[0] == old else found

    def problem(found: Problem) -> Problem:
        return replace(found, device_id=new) if found.device_id == old else found

    state.sent = {
        tag: {key(k): problem(p) for k, p in sent.items()}
        for tag, sent in state.sent.items()
    }
    state.ended = {
        tag: [replace(e, problem=problem(e.problem)) for e in ended]
        for tag, ended in state.ended.items()
    }
    state.summarized = {key(k): since for k, since in state.summarized.items()}
    state.pending = {key(k): since for k, since in state.pending.items()}


def _counted(result: CheckResult) -> bool:
    return (
        result.answer is Answer.PROBLEM
        and result.level is not None
        and result.level >= Level.DAILY
        and not result.muted
        and result.cause is None
    )


def problems(health: Mapping[str, Mapping[str, CheckResult]]) -> dict[Key, Problem]:
    """The problems that may be sent: `daily` or `critical`, not muted, not
    explained by a cause."""
    affected: dict[str, int] = {}
    for results in health.values():
        causes = {
            r.cause for r in results.values() if r.cause is not None and not r.muted
        }
        for cause in causes:
            affected[cause] = affected.get(cause, 0) + 1
    found: dict[Key, Problem] = {}
    for device_id, results in health.items():
        for name, result in results.items():
            if not _counted(result):
                continue
            assert result.level is not None
            found[(device_id, name)] = Problem(
                device_id=device_id,
                check=name,
                level=result.level,
                reason=result.reason,
                since=result.since,
                value=result.value,
                urgent=result.urgent,
                affected=affected.get(device_id, 0),
                entity=result.entity,
            )
    return found


def _is_over(health: Mapping[str, Mapping[str, CheckResult]], key: Key) -> bool | None:
    """True when a sent problem is over, False when it is only to be cleared
    (muted, explained, switched off, device gone), None while it is open.

    Not knowing is no all-clear: a relay that overheats and then goes offline
    answers `unknown`, and its problem stays open until it answers `ok`.
    """
    device_id, name = key
    result = health.get(device_id, {}).get(name)
    if result is None or result.muted or result.cause is not None:
        return False
    return True if result.answer is Answer.OK else None


def _tag(problem: Problem, now: datetime) -> str:
    # Unique and stable over a restart: the tag is kept with the message.
    return f"dead_parrot_{problem.device_id}_{problem.check}_{int(now.timestamp())}"


def summary_moment(day: date, at: time, tz: tzinfo) -> datetime:
    """The moment of the summary on a local day."""
    return datetime.combine(day, at, tzinfo=tz)


def decide(
    state: State,
    health: Mapping[str, Mapping[str, CheckResult]],
    integrations: Iterable[tuple[str, datetime]],
    now: datetime,
    tz: tzinfo,
    options: Options = Options(),
) -> Decision:
    """The messages to send now; `state` is updated as if they were sent.

    Called after the startup grace only, and only with a target: without
    one nothing is decided and nothing is remembered.
    """
    found = problems(health)
    messages = _ended(state, health, now, options)
    critical = {k: p for k, p in found.items() if p.level is Level.CRITICAL}
    messages += _critical(state, critical, now, options)
    integrations = tuple(sorted(integrations))
    unknown = {
        (device_id, name)
        for device_id, results in health.items()
        for name, result in results.items()
        if result.answer is Answer.UNKNOWN
    }
    messages += _summary(state, found, unknown, integrations, now, tz, options)
    wake_at = min(state.pending.values()) + BATCH if state.pending else None
    return Decision(messages, wake_at)


def _ended(
    state: State,
    health: Mapping[str, Mapping[str, CheckResult]],
    now: datetime,
    options: Options,
) -> list[Message]:
    messages = []
    for tag in list(state.sent):
        members = state.sent[tag]
        for key in list(members):
            over = _is_over(health, key)
            if over is None:
                continue
            problem = members.pop(key)
            if over:
                state.ended.setdefault(tag, []).append(Ended(problem, now))
        if members:
            continue
        del state.sent[tag]
        ended = tuple(state.ended.pop(tag, ()))
        if ended and options.over:
            messages.append(Message(OVER, tag, ended=ended))
        else:
            messages.append(Message(CLEAR, tag))
    return messages


def _critical(
    state: State, critical: Mapping[Key, Problem], now: datetime, options: Options
) -> list[Message]:
    on_phone = {key for members in state.sent.values() for key in members}
    state.pending = {k: t for k, t in state.pending.items() if k in critical}
    for key in critical.keys() - on_phone:
        state.pending.setdefault(key, now)
    if not state.pending or now < min(state.pending.values()) + BATCH:
        return []
    batch = tuple(sorted((critical[k] for k in state.pending), key=lambda p: p.key))
    state.pending = {}
    tag = _tag(batch[0], now)
    state.sent[tag] = {p.key: p for p in batch}
    urgent = options.urgent and any(p.urgent for p in batch)
    return [Message(CRITICAL, tag, batch, urgent=urgent)]


def _summary(
    state: State,
    found: Mapping[Key, Problem],
    unknown: set[Key],
    integrations: tuple[tuple[str, datetime], ...],
    now: datetime,
    tz: tzinfo,
    options: Options,
) -> list[Message]:
    current: dict[Key, datetime | None] = {k: p.since for k, p in found.items()}
    current |= {(INTEGRATION, domain): since for domain, since in integrations}
    # A problem that ended and comes back counts as new. One that answers
    # `unknown` for a while, as a battery does after a restart, has not ended,
    # and an integration gets a new start with every restart.
    state.summarized = {
        k: s
        for k, s in state.summarized.items()
        if k in unknown or (k in current and (k[0] == INTEGRATION or current[k] == s))
    }
    local = now.astimezone(tz)
    day = local.date()
    moment = summary_moment(day, options.summary_time, tz)
    if state.summary_day == day or not moment <= now < moment + SUMMARY_LATE:
        return []
    state.summary_day = day
    new = [p for k, p in found.items() if k not in state.summarized]
    new_integrations = [
        (domain, since)
        for domain, since in integrations
        if (INTEGRATION, domain) not in state.summarized
    ]
    known = sum(k in state.summarized for k in found)
    state.summarized |= current
    if not new and not new_integrations:
        return []
    new.sort(key=lambda p: (-p.level.rank, p.key))
    return [
        Message(
            SUMMARY,
            problems=tuple(new),
            known=known,
            integrations=integrations,
        )
    ]


# --- stored -----------------------------------------------------------------


def _problem_to_json(problem: Problem) -> dict[str, Any]:
    return {
        "device": problem.device_id,
        "check": problem.check,
        "level": problem.level.value,
        "reason": problem.reason,
        "since": None if problem.since is None else problem.since.isoformat(),
        "value": problem.value,
        "urgent": problem.urgent,
        "affected": problem.affected,
        "entity": problem.entity,
    }


def to_json(state: State) -> dict[str, Any]:
    """What is kept over a restart; `pending` is not."""
    return {
        "sent": {
            tag: [_problem_to_json(p) for _, p in sorted(members.items())]
            for tag, members in sorted(state.sent.items())
        },
        "ended": {
            tag: [
                _problem_to_json(e.problem) | {"end": e.end.isoformat()} for e in ended
            ]
            for tag, ended in sorted(state.ended.items())
        },
        "summarized": [
            {
                "device": device_id,
                "check": name,
                "since": None if since is None else since.isoformat(),
            }
            for (device_id, name), since in sorted(state.summarized.items())
        ],
        "summary_day": (
            None if state.summary_day is None else state.summary_day.isoformat()
        ),
    }


def _moment(value: Any) -> datetime | None:
    if value is None:
        return None
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("a moment without a time zone")
    return moment


def _problem_from_json(data: Any) -> Problem:
    if not isinstance(data, Mapping):
        raise TypeError("not an object")
    value = data.get("value")
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int | float)
    ):
        raise TypeError("value")
    device_id, name = data["device"], data["check"]
    if not isinstance(device_id, str) or not isinstance(name, str):
        raise TypeError("key")
    reason, entity = data.get("reason"), data.get("entity")
    if not (reason is None or isinstance(reason, str)) or not (
        entity is None or isinstance(entity, str)
    ):
        raise TypeError("reason")
    affected = data.get("affected", 0)
    if isinstance(affected, bool) or not isinstance(affected, int):
        raise TypeError("affected")
    return Problem(
        device_id=device_id,
        check=name,
        level=Level(data["level"]),
        reason=reason,
        since=_moment(data.get("since")),
        value=value,
        urgent=data.get("urgent") is True,
        affected=affected,
        entity=entity,
    )


_UNREADABLE = (KeyError, TypeError, ValueError)


def from_json(data: Any) -> State:
    """The stored state; unreadable parts are dropped one by one."""
    state = State()
    if not isinstance(data, Mapping):
        return state
    sent = data.get("sent")
    for tag, members in sent.items() if isinstance(sent, Mapping) else ():
        try:
            problems = [_problem_from_json(m) for m in members]
        except _UNREADABLE:
            _LOGGER.warning("Dropping an unreadable sent message")
            continue
        if problems:
            state.sent[str(tag)] = {p.key: p for p in problems}
    ended = data.get("ended")
    for tag, items in ended.items() if isinstance(ended, Mapping) else ():
        if str(tag) not in state.sent:
            continue
        try:
            state.ended[str(tag)] = [
                Ended(_problem_from_json(i), _require(_moment(i["end"]))) for i in items
            ]
        except _UNREADABLE:
            _LOGGER.warning("Dropping an unreadable message that is over")
    summarized = data.get("summarized")
    for item in summarized if isinstance(summarized, list) else ():
        try:
            device_id, name = item["device"], item["check"]
            if not isinstance(device_id, str) or not isinstance(name, str):
                raise TypeError("key")
            state.summarized[(device_id, name)] = _moment(item.get("since"))
        except _UNREADABLE:
            _LOGGER.warning("Dropping an unreadable summarized problem")
    try:
        day = data.get("summary_day")
        state.summary_day = None if day is None else date.fromisoformat(day)
    except _UNREADABLE:
        _LOGGER.warning("Dropping an unreadable summary day")
    return state


def _require(moment: datetime | None) -> datetime:
    if moment is None:
        raise ValueError("missing moment")
    return moment
