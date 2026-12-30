"""`offline`: the device is gone (ADR-0003, ADR-0008 section 4)."""

from __future__ import annotations

from datetime import datetime

from ..levels import Answer, CheckResult, Level

# docs/upstream.md, "Never `unavailable`": BTHome entities of battery devices
# keep their last value and never become `unavailable`, so being available
# says nothing about them.
NEVER_UNAVAILABLE = frozenset({"bthome"})

GONE = "gone"


def check(
    *, gone_since: datetime | None, available: bool, platform: str | None
) -> CheckResult:
    """The `offline` result of one signal sensor.

    `gone_since` is the start of the open `gone` problem in an incident, None
    without one; `available` is True when the sensor has a state other than
    `unavailable`.
    """
    if gone_since is not None:
        return CheckResult(Answer.PROBLEM, Level.DAILY, GONE, since=gone_since)
    if platform in NEVER_UNAVAILABLE or not available:
        return CheckResult(Answer.UNKNOWN)
    return CheckResult(Answer.OK)
