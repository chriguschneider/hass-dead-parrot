"""`offline`: the device is gone (ADR-0003, ADR-0008 section 4)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from ..levels import Answer, CheckResult, Level

# docs/upstream.md, "Never `unavailable`": BTHome entities of battery devices
# keep their last value and never become `unavailable`, so being available
# says nothing about them.
NEVER_UNAVAILABLE = frozenset({"bthome"})

GONE = "gone"
WAITING = "waiting"

UNAVAILABLE = "unavailable"
UNKNOWN = "unknown"
CONNECTION_LOST = "off"

# States of the UniFi `device_state` sensor that mean the equipment is away;
# it stays available itself (ADR-0008 section 4, #44).
NETWORK_OFFLINE = frozenset(
    {"disconnected", "heartbeat_missed", "isolated", "adoption_failed"}
)


def check(
    *,
    gone_since: datetime | None,
    shared: bool,
    available: bool,
    platform: str | None,
) -> CheckResult:
    """The `offline` result of one signal sensor.

    `gone_since` is the start of the open `gone` problem in an incident, None
    without one; `shared` tells whether that incident is shared; `available`
    is True when the sensor has a state other than `unavailable`.

    `gone_after` belongs to the incidents: a single `gone` says nothing here,
    the waiting time of `defaults.py` decides alone. Many devices of one radio
    that vanish together are worth knowing at once (#46).
    """
    if gone_since is not None and shared:
        return CheckResult(Answer.PROBLEM, Level.DAILY, GONE, since=gone_since)
    if platform in NEVER_UNAVAILABLE or not available:
        return CheckResult(Answer.UNKNOWN)
    return CheckResult(Answer.OK)


def entities_offline(
    states: Iterable[str | None], connections: Iterable[str | None] = ()
) -> bool | None:
    """True when every entity is `unavailable`; None when none has a state.

    `connections` are the states of connection sensors that stay available
    while the device is gone (docs/upstream.md, "Connection sensors"): `off`
    counts like `unavailable` (ADR-0008, amendment 2026-12-31, section 1).
    """
    lost = (UNAVAILABLE if s == CONNECTION_LOST else s for s in connections)
    known = [s for s in (*states, *lost) if s is not None]
    if not known:
        return None
    return all(s == UNAVAILABLE for s in known)


def network_offline(state: str | None) -> bool | None:
    """Offline from the state of network equipment.

    `unavailable` is the controller that is missing, not the equipment.
    """
    if state is None or state in (UNAVAILABLE, UNKNOWN):
        return None
    return state in NETWORK_OFFLINE


def device_check(
    *,
    offline: bool | None,
    since: datetime | None,
    now: datetime,
    after: timedelta,
    level: Level,
) -> CheckResult:
    """The `offline` result of a whole device.

    `offline` is None when nothing tells; `since` is the start of the outage,
    None while there is none or it is not judged (startup, integration not
    loaded). While the waiting time runs the answer is `ok`, with `since`.
    """
    if offline is None:
        return CheckResult(Answer.UNKNOWN)
    if not offline:
        return CheckResult(Answer.OK)
    if since is None:
        return CheckResult(Answer.UNKNOWN)
    if now - since >= after:
        return CheckResult(Answer.PROBLEM, level, GONE, since=since)
    return CheckResult(Answer.OK, reason=WAITING, since=since)
