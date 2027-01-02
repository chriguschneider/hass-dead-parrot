"""`value:<key>` and `own:<id>`: a condition on the state of a sensor (#54).

One evaluation for the built-in value checks (the table in `defaults.py`) and
the checks the user makes. A check has one or more steps, each a value, a
level and a waiting time; the highest step that holds counts. The rules here
were set by the owner in #54.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..levels import Answer, CheckResult, Level
from .offline import UNAVAILABLE, UNKNOWN, WAITING

ON = "on"
OFF = "off"
ABOVE = "above"
BELOW = "below"
EQUAL = "equal"
NOT_EQUAL = "not_equal"
OLDER_THAN = "older_than"
NOT_REPORTED = "not_reported"
CONDITIONS = (ON, OFF, ABOVE, BELOW, EQUAL, NOT_EQUAL, OLDER_THAN, NOT_REPORTED)

# Conditions with exactly one step; the others take a number per step.
ONE_STEP = frozenset({ON, OFF, EQUAL, NOT_EQUAL})
TEXTS = frozenset({EQUAL, NOT_EQUAL})
NUMBERS = frozenset({ABOVE, BELOW, OLDER_THAN, NOT_REPORTED})

# The sensors a `not_reported` check may take: some networks leave the last
# values of dead devices in place, and a sensor that reports every few
# seconds is then the only sign (#54).
MAX_SENSORS = 10

# `above` and `below` end this share of the limit on the other side, at least
# 0.1, so that a value around the limit does not come and go (#54).
MARGIN = 0.02
MIN_MARGIN = 0.1

# The reason of a check whose sensor no longer exists.
MISSING = "missing"


@dataclass(frozen=True, slots=True)
class Step:
    """One step: the value it compares with, its level and waiting time.

    `value` is None for `on` and `off`, the texts for `equal` and
    `not_equal`, hours for `older_than`, minutes for `not_reported`, else the
    number in the unit of the sensor.
    """

    level: Level
    value: float | tuple[str, ...] | None = None
    after: timedelta = timedelta(0)


@dataclass(frozen=True, slots=True)
class Rule:
    """A condition and its steps, each with a level of its own."""

    condition: str
    steps: tuple[Step, ...]
    urgent: bool = False

    def first_to_hold(self) -> Step:
        """The step that holds first as the value gets worse."""
        if self.condition not in NUMBERS:
            return self.steps[0]
        if self.condition == BELOW:
            return max(self.steps, key=lambda s: _number_of(s))
        return min(self.steps, key=lambda s: _number_of(s))


def _number_of(step: Step) -> float:
    assert isinstance(step.value, int | float)
    return float(step.value)


def known(state: str | None) -> bool:
    """A state that says something: not missing, `unavailable` or `unknown`."""
    return state is not None and state not in (UNAVAILABLE, UNKNOWN)


def number(state: str | None) -> float | None:
    """The state as a finite number; None without one."""
    if state is None:
        return None
    try:
        value = float(state)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def moment(state: str | None) -> datetime | None:
    """The state as a point in time with a time zone; None without one."""
    if state is None:
        return None
    try:
        found = datetime.fromisoformat(state)
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


def margin(limit: float) -> float:
    """How far a value must go back past its limit to end the problem."""
    return max(abs(limit) * MARGIN, MIN_MARGIN)


def _beyond(condition: str, value: float, limit: float, was: bool) -> bool:
    if condition == ABOVE:
        return value > limit or (was and value > limit - margin(limit))
    return value < limit or (was and value < limit + margin(limit))


def evaluate(
    rule: Rule,
    *,
    state: str | None,
    changed: datetime | None,
    now: datetime,
    since: Mapping[Level, datetime],
    last_report: datetime | None = None,
    entity: str | None = None,
) -> tuple[CheckResult, dict[Level, datetime]]:
    """The result of a check, and the start of each step that holds.

    `since` is what the last evaluation returned, kept over a restart, so a
    running waiting time goes on. `changed` is when the state last changed.
    For `not_reported`, `last_report` is the latest report of any of its
    sensors and `state` is not looked at. A state that says nothing is
    `unknown` and neither starts nor ends a step.
    """
    held: dict[Level, datetime] = {}
    shown: datetime | None = None
    value: float | None = None
    condition = rule.condition
    if condition == NOT_REPORTED:
        assert last_report is not None
        shown = last_report
        for step in rule.steps:
            after = timedelta(minutes=_number_of(step))
            if now - last_report >= after:
                held[step.level] = last_report + after
    elif not known(state):
        return CheckResult(Answer.UNKNOWN, entity=entity), dict(since)
    elif condition in (ON, OFF):
        if state == condition:
            held[rule.steps[0].level] = changed or now
    elif condition in TEXTS:
        step = rule.steps[0]
        assert isinstance(step.value, tuple)
        if (state in step.value) == (condition == EQUAL):
            held[step.level] = changed or now
    elif condition in (ABOVE, BELOW):
        value = number(state)
        if value is None:
            return CheckResult(Answer.UNKNOWN, entity=entity), dict(since)
        for step in rule.steps:
            if _beyond(condition, value, _number_of(step), step.level in since):
                held[step.level] = changed or now
    else:
        when = moment(state)
        if when is None:
            return CheckResult(Answer.UNKNOWN, entity=entity), dict(since)
        shown = when
        value = round((now - when).total_seconds() / 3600, 1)
        for step in rule.steps:
            after = timedelta(hours=_number_of(step))
            if now - when > after:
                held[step.level] = when + after

    starts = {level: since.get(level, min(start, now)) for level, start in held.items()}
    after_of = {step.level: step.after for step in rule.steps}
    due = [level for level, start in starts.items() if now - start >= after_of[level]]
    if due:
        level = max(due)
        return (
            CheckResult(
                Answer.PROBLEM,
                level,
                condition,
                value,
                shown if shown is not None else min(starts[d] for d in due),
                entity=entity,
            ),
            starts,
        )
    if starts:
        return (
            CheckResult(
                Answer.OK,
                reason=WAITING,
                value=value,
                since=min(starts.values()),
                entity=entity,
            ),
            starts,
        )
    return CheckResult(Answer.OK, value=value, entity=entity), starts


def starts_after_change(
    old: Rule,
    new: Rule,
    starts: Mapping[Level, datetime],
    fresh: Mapping[Level, datetime],
    now: datetime,
) -> dict[Level, datetime]:
    """Since when the steps of a changed rule hold (#56, #60, #197).

    A step whose value stays keeps its start, also with a new level, waiting
    time or `urgent`, so a running problem neither ends nor waits again. A
    step with a new value is judged afresh, without the hold of the old one:
    `fresh` are the steps of `new` that hold now when judged without any
    start. A level that was already due under `old` keeps its old start when
    it holds under `new` too; every other step that holds now (a newly reached
    level, a changed step that was only waiting, or a new condition) starts
    its waiting time again at `now`.
    """
    if old.condition != new.condition:
        return {step.level: now for step in new.steps if step.level in fresh}
    after_of = {step.level: step.after for step in old.steps}
    due = {
        level
        for level, start in starts.items()
        if level in after_of and now - start >= after_of[level]
    }
    by_value = {step.value: step.level for step in old.steps}
    found: dict[Level, datetime] = {}
    for step in new.steps:
        was = by_value.get(step.value)
        if was is not None and was in starts:
            found[step.level] = starts[was]
        elif step.level in fresh:
            found[step.level] = starts[step.level] if step.level in due else now
    return found
