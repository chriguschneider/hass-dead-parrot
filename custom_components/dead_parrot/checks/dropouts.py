"""`dropouts`: network equipment that keeps dropping out for a moment (#46).

Measured on one system in 10 days: one access point was `disconnected` 1,718
times for 63 seconds on average, about 7 times an hour, while six others had
no dropout at all (docs/upstream.md, "Dropouts"). A waiting time of 15 minutes
never sees that. The limits below were set by the owner in #46 from that
measurement (ADR-0008, amendment of the third step).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..levels import Answer, CheckResult, Level
from . import DROPOUTS
from .offline import UNAVAILABLE, UNKNOWN, network_offline

LIMIT = 5
WINDOW = timedelta(hours=1)
QUIET = timedelta(hours=3)

# ADR-0014 sections 5 and 6: the page shows the last 24 hours, one bar an
# hour, and a problem that is over until 24 hours after its last dropout.
HOURS = 24
HOUR = timedelta(hours=1)
SHOWN = HOURS * HOUR


@dataclass(frozen=True, slots=True)
class Rule:
    """Dropouts within one hour that are a problem, and its level (#50)."""

    limit: int = LIMIT
    level: Level = Level.CRITICAL


def is_dropout(last_known: str | None, new: str | None) -> bool:
    """One change from an online state to an offline one.

    `last_known` is the last state other than `unavailable` and `unknown`:
    those are no dropout and do not end one.
    """
    return network_offline(last_known) is False and network_offline(new) is True


def recent(moments: Sequence[datetime], now: datetime) -> list[datetime]:
    """The moments that still matter: those of the last 3 hours, in order."""
    return sorted(m for m in moments if now - m < QUIET)


def problem_since(
    moments: Sequence[datetime],
    since: datetime | None,
    now: datetime,
    limit: int = LIMIT,
) -> datetime | None:
    """The start of the problem after the moments of the last 3 hours.

    `since` is the start of a running problem, None without one. It ends when
    there was no dropout for 3 hours, also when fewer than `limit` are left in
    the hour; a new one starts with the first of `limit` dropouts within one
    hour.
    """
    moments = recent(moments, now)
    if since is not None:
        return since if moments else None
    for first, last in zip(moments, moments[limit - 1 :], strict=False):
        if last - first <= WINDOW:
            return first
    return None


def since_after_change(
    moments: Sequence[datetime], since: datetime | None, now: datetime, limit: int
) -> datetime | None:
    """The start of a running problem after its number changed (#60).

    Judged afresh with the new number: the problem goes on with its old start
    when the moments are enough for it, else it ends.
    """
    if since is None or problem_since(moments, None, now, limit) is None:
        return None
    return since


def hourly(
    states: Sequence[tuple[datetime, str]], now: datetime
) -> tuple[datetime, list[int | None]]:
    """The start of the last 24 hours and the dropouts in each of them.

    `states` are the states of the entity with the moment each began, in
    order, the one in force at the start included. The last hour ends `now`.
    An hour is None when no state other than `unavailable` and `unknown` was
    in force in any part of it: nobody knows, which is not 0 (ADR-0014
    section 6). Hours are 60 minutes, also over a change of summer time.
    """
    start = now - SHOWN
    hours: list[int | None] = [None] * HOURS
    last_known: str | None = None
    for i, (moment, state) in enumerate(states):
        end = states[i + 1][0] if i + 1 < len(states) else now
        known = state not in (UNAVAILABLE, UNKNOWN)
        if known and end > start and moment < now:
            first = max(0, int((moment - start) / HOUR))
            last = int((min(end, now) - start) / HOUR)
            if min(end, now) - start == last * HOUR:
                # The hour in which it ended is not touched by it, unless it
                # began there as well.
                last = max(first, last - 1)
            for hour in range(first, min(last, HOURS - 1) + 1):
                if hours[hour] is None:
                    hours[hour] = 0
            if is_dropout(last_known, state) and moment >= start:
                hour = int((moment - start) / HOUR)
                hours[hour] = (hours[hour] or 0) + 1
        if known:
            last_known = state
    return start, hours


def check(
    *,
    moments: Sequence[datetime],
    since: datetime | None,
    now: datetime,
    available: bool,
    level: Level = Level.CRITICAL,
) -> CheckResult:
    """The `dropouts` result of one piece of network equipment.

    `value` is the number of dropouts in the last hour. `available` is False
    while the state entity is `unavailable`: the controller is missing.
    """
    if since is not None:
        value = sum(now - m < WINDOW for m in moments)
        return CheckResult(Answer.PROBLEM, level, DROPOUTS, value, since)
    if not available:
        return CheckResult(Answer.UNKNOWN)
    return CheckResult(Answer.OK)
