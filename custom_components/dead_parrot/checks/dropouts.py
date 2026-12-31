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
from .offline import network_offline

LIMIT = 5
WINDOW = timedelta(hours=1)
QUIET = timedelta(hours=3)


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
