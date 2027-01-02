"""Ask about a battery change, take the answer, stop asking once learned
(#94, ADR-0011 sections 2 and 3).

Pure Python on purpose: nothing here imports Home Assistant. The rule of
`replacement.py` gives the changes once a day (`replacements.py`, #95), the
questions are kept in `batteries.Batteries`.

- Every change found is a question; Yes enters it at the detected moment, No
  enters nothing. A question closes by itself after 14 days.
- Learned when the last 5 answered `sure` questions in a row were Yes; from
  then on a `sure` change is entered without asking. A No to a `sure`
  question or a detected entry taken back starts again at 0.
- Three or more devices of one model that rise within 24 hours are asked,
  never entered, and do not count.
- A change entered by hand within 3 days of the detected moment is the same
  change. After a question or an entry the device is left alone for 14 days.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .batteries import Batteries, Battery, Question, with_change

# ADR-0011 section 2: a question closes after 14 days.
OPEN = timedelta(days=14)
# ADR-0011 section 2: 5 Yes in a row to `sure` questions, an assumption.
LEARNED = 5
# ADR-0011 section 2: three or more devices of one model within 24 hours.
ROUND_DEVICES = 3
ROUND_WITHIN = timedelta(hours=24)
# ADR-0011 section 3: within 3 days it is the same change.
SAME_CHANGE = timedelta(days=3)
# ADR-0011 section 3: left alone for 14 days after a question or an entry.
LEAVE_ALONE = timedelta(days=14)
# ADR-0011 section 4: an entry made without a question is taken back for 30
# days.
TAKE_BACK = timedelta(days=30)
# ADR-0011 section 1: no new firmware within a day; the moment is kept 14 days.
FIRMWARE_KEPT = timedelta(days=14)


@dataclass(frozen=True, slots=True)
class Change:
    """A change the rule found on one device: `sure` or `unsure`, and the
    percentages before and after it."""

    device: str
    moment: datetime
    sure: bool
    before: float | None = None
    level: float | None = None


@dataclass
class Outcome:
    """What `detect` did: the questions asked, the changes entered."""

    asked: list[Question] = field(default_factory=list)
    entered: list[tuple[str, datetime]] = field(default_factory=list)


def _new_id() -> str:
    return secrets.token_hex(8)


def learned(data: Batteries) -> bool:
    """A `sure` change is entered without asking."""
    return data.streak >= LEARNED


def expire(data: Batteries, now: datetime) -> bool:
    """Close the questions nobody answered in 14 days and forget when devices
    were asked longer ago; True if any changed. An unanswered question does
    not touch the count."""
    changed = False
    for key, question in list(data.questions.items()):
        if now - question.start >= OPEN:
            del data.questions[key]
            data.count(f"{_kind(question)}_none")
            changed = True
    for device_id, asked in list(data.quiet.items()):
        if now - asked >= LEAVE_ALONE:
            del data.quiet[device_id]
            changed = True
    for device_id, moment in list(data.firmware.items()):
        if now - moment >= FIRMWARE_KEPT:
            del data.firmware[device_id]
            changed = True
    return changed


def _kind(question: Question) -> str:
    return "sure" if question.sure else "unsure"


def _near(moments: Iterable[datetime], moment: datetime) -> bool:
    return any(abs(m - moment) <= SAME_CHANGE for m in moments)


def _rounds(
    found: Iterable[tuple[str, datetime]],
    models: Mapping[str, tuple[str, str] | None],
) -> set[str]:
    """The devices of a model of which three or more rose within 24 hours."""
    items = list(found)
    rounds = set()
    for device_id, moment in items:
        if (model := models.get(device_id)) is None:
            continue
        together = {
            other
            for other, when in items
            if models.get(other) == model and abs(when - moment) <= ROUND_WITHIN
        }
        if len(together) >= ROUND_DEVICES:
            rounds.add(device_id)
    return rounds


def detect(
    data: Batteries,
    found: Iterable[Change],
    models: Mapping[str, tuple[str, str] | None],
    now: datetime,
    new_id: Callable[[], str] = _new_id,
) -> Outcome:
    """Ask about each change found, or enter it when learned.

    `models` is the manufacturer and model of each device. A device asked in
    the last 14 days, or with a change within 3 days of the found one, is
    left alone.
    """
    expire(data, now)
    changes = sorted(found, key=lambda change: (change.device, change.moment))
    rounds = _rounds(
        [(c.device, c.moment) for c in changes]
        + [(q.device, q.moment) for q in data.questions.values()],
        models,
    )
    # An open question can turn out to be part of a round only now.
    for key, question in list(data.questions.items()):
        if question.device in rounds and question.counts:
            data.questions[key] = replace(question, counts=False)
    outcome = Outcome()
    for change in changes:
        device_id = change.device
        if device_id in data.quiet or any(
            q.device == device_id for q in data.questions.values()
        ):
            continue
        battery = data.get(device_id)
        if _near(battery.replaced, change.moment):
            continue
        counts = device_id not in rounds
        data.quiet[device_id] = now
        if change.sure and counts and learned(data):
            data.set(device_id, _detected(battery, change.moment))
            data.count("entered")
            outcome.entered.append((device_id, change.moment))
            continue
        question = Question(
            id=new_id(),
            device=device_id,
            moment=change.moment,
            sure=change.sure,
            start=now,
            counts=counts,
            before=change.before,
            level=change.level,
        )
        data.questions[question.id] = question
        outcome.asked.append(question)
    return outcome


def _detected(battery: Battery, moment: datetime) -> Battery:
    changed = with_change(battery, moment)
    return replace(changed, detected=tuple(sorted((*battery.detected, moment))))


def open_question(data: Batteries, device_id: str, now: datetime) -> Question | None:
    """The question open about a device, if any."""
    for question in data.questions.values():
        if question.device == device_id and now - question.start < OPEN:
            return question
    return None


def open_questions(data: Batteries, now: datetime) -> list[Question]:
    """Every question still open, oldest first."""
    return sorted(
        (q for q in data.questions.values() if now - q.start < OPEN),
        key=lambda q: (q.start, q.device, q.id),
    )


def entered(data: Batteries, now: datetime) -> list[tuple[str, datetime]]:
    """The changes entered without asking that can still be taken back, by
    device: each is one line of a summary (#96)."""
    return sorted(
        (device_id, moment)
        for device_id, battery in data.devices.items()
        for moment in _taken_back(battery, now)
    )


def answer(data: Batteries, key: str, yes: bool, now: datetime) -> bool:
    """Yes enters the change at the detected moment, No enters nothing; False
    when there is no such open question."""
    question = data.questions.pop(key, None)
    if question is None or now - question.start >= OPEN:
        return False
    if yes:
        battery = data.get(question.device)
        # Entered by hand meanwhile: the same change, not a second one.
        if not _near(battery.replaced, question.moment):
            data.set(question.device, with_change(battery, question.moment))
    if question.sure and question.counts:
        data.streak = data.streak + 1 if yes else 0
    data.count(f"{_kind(question)}_{'yes' if yes else 'no'}")
    return True


def by_hand(data: Batteries, device_id: str, moment: datetime, now: datetime) -> None:
    """A change entered by hand: the button, the date or an action.

    Within 3 days of an open question's moment it is that change: the
    question closes as Yes and the detected moment is kept. Further away it is
    a change of its own, and the open question closes without counting.
    Within 3 days of a change entered without asking it is that change.
    """
    if (question := open_question(data, device_id, now)) is not None:
        if abs(moment - question.moment) <= SAME_CHANGE:
            answer(data, question.id, True, now)
            return
        del data.questions[question.id]
    battery = data.get(device_id)
    if _near(battery.detected, moment):
        return
    data.set(device_id, with_change(battery, moment))


def _taken_back(battery: Battery, now: datetime) -> list[datetime]:
    return [
        m for m in battery.detected if m in battery.replaced and now - m <= TAKE_BACK
    ]


def can_take_back(data: Batteries, device_id: str, now: datetime) -> bool:
    """A change entered without asking, of the last 30 days, can be taken back."""
    return bool(_taken_back(data.get(device_id), now))


def take_back(data: Batteries, device_id: str, now: datetime) -> bool:
    """Remove the last change entered without asking, of the last 30 days;
    learning starts again at 0. False when there is none."""
    battery = data.get(device_id)
    recent = _taken_back(battery, now)
    if not recent:
        return False
    last = max(recent)
    data.set(
        device_id,
        replace(
            battery,
            replaced=tuple(m for m in battery.replaced if m != last),
            detected=tuple(m for m in battery.detected if m != last),
        ),
    )
    data.streak = 0
    data.count("taken_back")
    return True


def replaced_by_hand(
    data: Batteries, device_id: str, replaced: tuple[datetime, ...], now: datetime
) -> None:
    """Every change of a device given at once, as `set_battery` does.

    A change entered without asking that is no longer among them was taken
    back: learning starts again at 0 (#95).
    """
    battery = data.get(device_id)
    removed = [m for m in _taken_back(battery, now) if m not in replaced]
    data.set(
        device_id,
        replace(
            battery,
            replaced=replaced,
            detected=tuple(m for m in battery.detected if m in replaced),
        ),
    )
    if removed:
        data.streak = 0
        data.count("taken_back")


def new_firmware(data: Batteries, device_id: str, now: datetime) -> None:
    """The device reported a new firmware version (#95)."""
    data.firmware[device_id] = now
