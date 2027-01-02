"""`update`: an automatic update that failed or left its device away (#130).

One result per device, listed only while it is a problem, never as `ok` or
`unknown`: an `ok` would make a device look healthy of which nothing else is
known (ADR-0013 section 6). An update that waits, is due or is *Manual* is
never a problem. What a run and a queue say is `updates.py`'s; this only turns
it into a result.
"""

from __future__ import annotations

from datetime import datetime

from ..levels import Answer, CheckResult, Level
from ..updates import FAILED, HANGS, MAX_ATTEMPTS, NOT_BACK
from . import UPDATE

__all__ = ["FAILED", "HANGS", "NOT_BACK", "UPDATE", "check"]

_OFF = "off"


def check(
    *,
    reason: str,
    attempts: int,
    since: datetime | None,
    level: str,
    entity: str,
) -> CheckResult | None:
    """The problem of one update entity, None when there is none.

    `reason` is what stopped the queue: `failed`, `not_back` or `hangs`. One
    or two failed attempts stop the queue but are no problem yet. `level` is a
    level or `off`, which hides the problem and changes nothing else.
    """
    if level == _OFF:
        return None
    if reason in (NOT_BACK, HANGS):
        return CheckResult(
            Answer.PROBLEM, Level(level), reason, since=since, entity=entity
        )
    if reason == FAILED and attempts >= MAX_ATTEMPTS:
        return CheckResult(
            Answer.PROBLEM,
            Level(level),
            FAILED,
            value=float(attempts),
            since=since,
            entity=entity,
        )
    return None
