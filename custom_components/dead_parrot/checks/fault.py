"""`fault`: a sensor of the device that reports a fault (#48).

One result per fault sensor, named `fault:<translation key or device class>`;
which sensors those are, and their levels and holding times, is the table in
`defaults.py`.
"""

from __future__ import annotations

from datetime import datetime

from ..defaults import Fault
from ..levels import Answer, CheckResult
from . import FAULT
from .offline import UNAVAILABLE, UNKNOWN, WAITING

# The reason of a connection sensor's problem, so that its message says that
# the connection is lost (#98).
LOST = "connection_lost"


def name(key: str) -> str:
    """The name of the result of a fault sensor with this key."""
    return f"{FAULT}:{key}"


def known(state: str | None) -> bool:
    """A state that says something: not missing, `unavailable` or `unknown`."""
    return state is not None and state not in (UNAVAILABLE, UNKNOWN)


def check(
    *,
    fault: Fault,
    state: str | None,
    since: datetime | None,
    now: datetime,
    entity: str,
) -> CheckResult:
    """The result of one fault sensor.

    `since` is the start of its problem state, None without one. While the
    holding time runs the answer is `ok` with `reason: waiting`.
    """
    if fault.level is None:
        return CheckResult(Answer.UNSET, entity=entity)
    if not known(state):
        return CheckResult(Answer.UNKNOWN, entity=entity)
    assert state is not None
    if not fault.is_problem(state):
        return CheckResult(Answer.OK, entity=entity)
    if since is None or now - since >= fault.after:
        reason = LOST if fault.connection else FAULT
        return CheckResult(
            Answer.PROBLEM, fault.level, reason, since=since, entity=entity
        )
    return CheckResult(Answer.OK, reason=WAITING, since=since, entity=entity)
