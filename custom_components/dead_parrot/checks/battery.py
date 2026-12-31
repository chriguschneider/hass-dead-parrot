"""`battery`: a battery to change soon (#48).

The limits were set by the owner in #48. One result per device, from the
first source it has (`devices.py`); with several sensors of that source the
lowest value counts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..levels import Answer, CheckResult, Level

# Highest first: below 10 % is `daily`, below 30 % `info`.
STEPS = ((10.0, Level.DAILY), (30.0, Level.INFO))
# A problem ends only this many points above its limit, so that a value going
# up and down around the limit does not come and go.
HYSTERESIS = 5.0

LOW = "low"


@dataclass(frozen=True, slots=True)
class Rule:
    """The steps `(percent, level)` of a numeric source, and the level of a
    binary one that is `on`; changed by a setting (#50)."""

    steps: tuple[tuple[float, Level], ...] = STEPS
    low: Level = Level.DAILY


def level(
    value: float, previous: Level | None, steps: tuple[tuple[float, Level], ...] = STEPS
) -> Level | None:
    """The level of a value, `previous` being the level it had until now.

    The highest step that applies counts.
    """
    found = [
        step
        for limit, step in steps
        if value < limit
        or (previous is not None and previous >= step and value < limit + HYSTERESIS)
    ]
    return max(found, default=None)


def check(
    *,
    value: float | None,
    low: bool | None,
    last: CheckResult | None,
    offline: bool,
    rule: Rule = Rule(),
) -> CheckResult:
    """The `battery` result of one device.

    `value` is the lowest percentage of a numeric source, `low` the state of
    a binary one; both None when no sensor has a value now. `last` is the
    last result that had one, kept over a restart. A low battery stays a
    problem while the device is offline: it is why it went away.
    """
    if value is None and low is None:
        if offline and last is not None and last.answer is Answer.PROBLEM:
            return last
        return CheckResult(Answer.UNKNOWN)
    if low is not None:
        if low:
            return CheckResult(Answer.PROBLEM, rule.low, LOW)
        return CheckResult(Answer.OK)
    assert value is not None
    found = level(value, None if last is None else last.level, rule.steps)
    if found is None:
        return CheckResult(Answer.OK, value=value)
    return CheckResult(Answer.PROBLEM, found, LOW, value)


def after_change(last: CheckResult | None, old: Rule, new: Rule) -> CheckResult | None:
    """The last result after the limits or levels changed (#60).

    A limit that stays keeps its hold, also with a new level; a new limit is
    judged afresh, without the hold of the old one.
    """
    if last is None or last.answer is not Answer.PROBLEM:
        return last
    if last.value is None:
        return CheckResult(Answer.PROBLEM, new.low, LOW)
    value = last.value
    held = {
        limit
        for limit, step in old.steps
        if level(value, last.level, ((limit, step),)) is not None
    }
    found = max(
        (
            step
            for limit, step in new.steps
            if value < limit or (limit in held and value < limit + HYSTERESIS)
        ),
        default=None,
    )
    if found is None:
        return CheckResult(Answer.OK, value=value)
    return CheckResult(Answer.PROBLEM, found, LOW, value)


def percent(state: str | None) -> float | None:
    """The value of a battery sensor's state; None without a number."""
    if state is None:
        return None
    try:
        value = float(state)
    except ValueError:
        return None
    return value if math.isfinite(value) else None
