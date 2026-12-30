"""`battery`: a battery to change soon (#48).

The limits were set by the owner in #48. One result per device, from the
first source it has (`devices.py`); with several sensors of that source the
lowest value counts.
"""

from __future__ import annotations

import math

from ..levels import Answer, CheckResult, Level

# Highest first: below 10 % is `daily`, below 30 % `info`.
STEPS = ((10.0, Level.DAILY), (30.0, Level.INFO))
# A problem ends only this many points above its limit, so that a value going
# up and down around the limit does not come and go.
HYSTERESIS = 5.0

LOW = "low"


def level(value: float, previous: Level | None) -> Level | None:
    """The level of a value, `previous` being the level it had until now."""
    for limit, step in STEPS:
        if value < limit:
            return step
        if previous is not None and previous >= step and value < limit + HYSTERESIS:
            return step
    return None


def check(
    *,
    value: float | None,
    low: bool | None,
    last: CheckResult | None,
    offline: bool,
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
            return CheckResult(Answer.PROBLEM, Level.DAILY, LOW)
        return CheckResult(Answer.OK)
    assert value is not None
    found = level(value, None if last is None else last.level)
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
