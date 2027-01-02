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
  comes back is new again. A battery change entered without asking is one
  line of the next summary that is sent anyway; it never causes one (#96).
- **A question** about a battery change (#96, ADR-0011 section 4): each open
  question once, as a notification of its own. At most three a day; more on
  one day are a single notification that names the first three devices. When
  a question closes, answered anywhere or after 14 days, its notification is
  cleared.

The numbers were set by the owner in #52 and #96.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any

from .batteries import Question
from .levels import Answer, CheckResult, Level

_LOGGER = logging.getLogger(__name__)

# Problems that come up within this time are one message.
BATCH = timedelta(seconds=30)
# A summary missed at its time (Home Assistant was not running) is still sent
# until this long after it: 08:00 until 12:00.
SUMMARY_LATE = timedelta(hours=4)
SUMMARY_TIME = time(8, 0)
# A problem whose check was switched off is remembered this long (#200).
SILENCED_FOR = timedelta(days=30)

CRITICAL = "critical"
OVER = "over"
CLEAR = "clear"
SUMMARY = "summary"
QUESTION = "question"

# ADR-0011 section 4, set by the owner in #96: at most three questions a day,
# each with its own buttons.
QUESTIONS_A_DAY = 3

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
class Silenced:
    """A problem that was sent or summarized and whose check is switched off.

    Nothing is said about it (#200). `since` is its start, `sent` whether a
    critical message had named it, `at` when its check went away. When the
    check is on again and the same problem is there, it is not new.
    """

    since: datetime | None
    sent: bool
    at: datetime


@dataclass(frozen=True, slots=True)
class Message:
    """One message to every target.

    `critical` carries the new problems, `over` those that ended, `clear`
    nothing; all three replace the notification with the same `tag`. A
    `summary` carries the new problems, the number of known ones that are
    still open and the integrations that are not loaded, `(domain, since)`,
    and the battery changes entered without asking, `(device, moment)`. A
    `question` carries one question, answered with its buttons, or the
    first three of four or more, without buttons; `total` is how many.
    """

    kind: str
    tag: str | None = None
    problems: tuple[Problem, ...] = ()
    ended: tuple[Ended, ...] = ()
    known: int = 0
    integrations: tuple[tuple[str, datetime], ...] = ()
    urgent: bool = False
    entered: tuple[tuple[str, datetime], ...] = ()
    questions: tuple[Question, ...] = ()
    total: int = 0

    @property
    def buttons(self) -> bool:
        """A question with Yes and No on the companion app."""
        return self.kind == QUESTION and self.total == 1


@dataclass
class State:
    """What was sent before, kept in `.storage/dead_parrot.messages`.

    `sent` are the open problems of every critical message on the phone, by
    tag; `ended` those of them that are over while others are not.
    `summarized` the problems a summary has named, with their start;
    `summary_day` the last local day whose summary time was handled.
    `pending` are new critical problems waiting for the 30 seconds, with the
    moment each was first seen; they are not kept over a restart.
    `asked` are the ids of the questions of each question notification on the
    phone, by tag; `asked_day` the local day of the last one and
    `asked_today` how many questions had buttons that day. `told` are the
    changes entered without asking that a summary has named (#96).
    `silenced` are the problems named before whose check is switched off
    for now (#200).
    """

    sent: dict[str, dict[Key, Problem]] = field(default_factory=dict)
    ended: dict[str, list[Ended]] = field(default_factory=dict)
    summarized: dict[Key, datetime | None] = field(default_factory=dict)
    summary_day: date | None = None
    pending: dict[Key, datetime] = field(default_factory=dict)
    asked: dict[str, tuple[str, ...]] = field(default_factory=dict)
    asked_day: date | None = None
    asked_today: int = 0
    told: set[tuple[str, datetime]] = field(default_factory=set)
    silenced: dict[Key, Silenced] = field(default_factory=dict)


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
    state.told = {key(k) for k in state.told}
    state.silenced = {key(k): v for k, v in state.silenced.items()}


def forget(state: State, exists: Callable[[str], bool]) -> None:
    """Drop what is remembered of a device that is gone (#200)."""
    state.silenced = {
        k: v for k, v in state.silenced.items() if k[0] == INTEGRATION or exists(k[0])
    }


def _silence(
    state: State,
    health: Mapping[str, Mapping[str, CheckResult]],
    found: Mapping[Key, Problem],
    now: datetime,
) -> None:
    """Remember the problems whose check went away, and take back those whose
    check is on again with the same problem (#200).

    A switched-off check ends nothing: it is not reported as over, and when
    it is on again within the same problem, that problem is not new.
    """
    for members in state.sent.values():
        for key, problem in members.items():
            if key not in state.silenced and _gone(health, key):
                state.silenced[key] = Silenced(problem.since, True, now)
    for key, since in state.summarized.items():
        if key[0] != INTEGRATION and _gone(health, key):
            old = state.silenced.get(key)
            state.silenced[key] = old or Silenced(since, False, now)
    on_phone = {key for members in state.sent.values() for key in members}
    back: dict[Key, Problem] = {}
    for key, kept in list(state.silenced.items()):
        if now - kept.at >= SILENCED_FOR:
            del state.silenced[key]
        elif not _gone(health, key):
            del state.silenced[key]
            problem = found.get(key)
            if (
                kept.sent
                and problem is not None
                and problem.level is Level.CRITICAL
                and problem.since == kept.since
                and key not in on_phone
            ):
                back[key] = problem
    if back:
        first = min(back.values(), key=lambda p: p.key)
        state.sent[_tag(first, now)] = back


def _gone(health: Mapping[str, Mapping[str, CheckResult]], key: Key) -> bool:
    return key[1] not in health.get(key[0], {})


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


def last_due(now: datetime, at: time, tz: tzinfo) -> datetime:
    """The latest summary moment at or before `now`."""
    local = now.astimezone(tz)
    moment = summary_moment(local.date(), at, tz)
    if moment > now:
        moment = summary_moment(local.date() - timedelta(days=1), at, tz)
    return moment


def decide(
    state: State,
    health: Mapping[str, Mapping[str, CheckResult]],
    integrations: Iterable[tuple[str, datetime]],
    now: datetime,
    tz: tzinfo,
    options: Options = Options(),
    *,
    questions: Iterable[Question] = (),
    entered: Iterable[tuple[str, datetime]] = (),
) -> Decision:
    """The messages to send now; `state` is updated as if they were sent.

    Called after the startup grace only, and only with a target: without
    one nothing is decided and nothing is remembered. `questions` are the
    open questions about battery changes, `entered` the changes entered
    without asking that can still be taken back (#96).
    """
    found = problems(health)
    _silence(state, health, found, now)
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
    messages += _summary(
        state, found, unknown, integrations, tuple(entered), now, tz, options
    )
    messages += _questions(state, tuple(questions), now, tz)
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
    entered: tuple[tuple[str, datetime], ...],
    now: datetime,
    tz: tzinfo,
    options: Options,
) -> list[Message]:
    # A change taken back, or older than 30 days, is forgotten.
    state.told &= set(entered)
    current: dict[Key, datetime | None] = {k: p.since for k, p in found.items()}
    current |= {(INTEGRATION, domain): since for domain, since in integrations}
    # A problem that ended and comes back counts as new. One that answers
    # `unknown` for a while, as a battery does after a restart, has not ended,
    # and an integration gets a new start with every restart.
    state.summarized = {
        k: s
        for k, s in state.summarized.items()
        if k in unknown
        or k in state.silenced
        or (k in current and (k[0] == INTEGRATION or current[k] == s))
    }
    # The last due time may be yesterday's: a summary at 22:00 is still due at
    # 00:30, after midnight.
    moment = last_due(now, options.summary_time, tz)
    day = moment.astimezone(tz).date()
    if state.summary_day == day or not now < moment + SUMMARY_LATE:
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
    # An entered change waits for a summary that is sent anyway.
    if not new and not new_integrations:
        return []
    told = tuple(sorted(set(entered) - state.told))
    state.told |= set(told)
    new.sort(key=lambda p: (-p.level.rank, p.key))
    return [
        Message(
            SUMMARY,
            problems=tuple(new),
            known=known,
            integrations=integrations,
            entered=told,
        )
    ]


def question_tag(question: Question) -> str:
    return f"dead_parrot_question_{question.id}"


def _questions(
    state: State, questions: tuple[Question, ...], now: datetime, tz: tzinfo
) -> list[Message]:
    """A notification per new question, or one for four or more; a
    notification whose questions are all closed is cleared."""
    open_ids = {q.id for q in questions}
    messages = []
    for tag, ids in list(state.asked.items()):
        if not open_ids & set(ids):
            del state.asked[tag]
            messages.append(Message(CLEAR, tag))
    on_phone = {key for ids in state.asked.values() for key in ids}
    new = [q for q in questions if q.id not in on_phone]
    if not new:
        return messages
    day = now.astimezone(tz).date()
    if state.asked_day != day:
        state.asked_day, state.asked_today = day, 0
    if state.asked_today + len(new) <= QUESTIONS_A_DAY:
        state.asked_today += len(new)
        for question in new:
            tag = question_tag(question)
            state.asked[tag] = (question.id,)
            messages.append(Message(QUESTION, tag, questions=(question,), total=1))
        return messages
    # Unique and stable over a restart, as the tag of a critical message.
    tag = f"dead_parrot_questions_{int(now.timestamp())}"
    state.asked[tag] = tuple(q.id for q in new)
    state.asked_today = QUESTIONS_A_DAY
    shown = tuple(new[:QUESTIONS_A_DAY])
    messages.append(Message(QUESTION, tag, questions=shown, total=len(new)))
    return messages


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
        "asked": {tag: list(ids) for tag, ids in sorted(state.asked.items())},
        "asked_day": (
            None if state.asked_day is None else state.asked_day.isoformat()
        ),
        "asked_today": state.asked_today,
        "told": [
            {"device": device_id, "moment": moment.isoformat()}
            for device_id, moment in sorted(state.told)
        ],
        "silenced": [
            {
                "device": device_id,
                "check": name,
                "since": None if kept.since is None else kept.since.isoformat(),
                "sent": kept.sent,
                "at": kept.at.isoformat(),
            }
            for (device_id, name), kept in sorted(state.silenced.items())
        ],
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
    asked = data.get("asked")
    for tag, ids in asked.items() if isinstance(asked, Mapping) else ():
        if isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids):
            state.asked[str(tag)] = tuple(ids)
        else:
            _LOGGER.warning("Dropping an unreadable question on the phone")
    try:
        day = data.get("asked_day")
        state.asked_day = None if day is None else date.fromisoformat(day)
        count = data.get("asked_today", 0)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise TypeError("asked_today")
        state.asked_today = count
    except _UNREADABLE:
        _LOGGER.warning("Dropping an unreadable count of questions")
        state.asked_day, state.asked_today = None, 0
    told = data.get("told")
    for item in told if isinstance(told, list) else ():
        try:
            device_id = item["device"]
            if not isinstance(device_id, str):
                raise TypeError("device")
            state.told.add((device_id, _require(_moment(item["moment"]))))
        except _UNREADABLE:
            _LOGGER.warning("Dropping an unreadable entered change")
    silenced = data.get("silenced")
    for item in silenced if isinstance(silenced, list) else ():
        try:
            device_id, name = item["device"], item["check"]
            if not isinstance(device_id, str) or not isinstance(name, str):
                raise TypeError("key")
            state.silenced[(device_id, name)] = Silenced(
                _moment(item.get("since")),
                item.get("sent") is True,
                _require(_moment(item["at"])),
            )
        except _UNREADABLE:
            _LOGGER.warning("Dropping an unreadable silenced problem")
    return state


def _require(moment: datetime | None) -> datetime:
    if moment is None:
        raise ValueError("missing moment")
    return moment
