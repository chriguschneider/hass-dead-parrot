"""Answers, levels and the state of a device and of the house (ADR-0008).

Pure Python on purpose: nothing here imports Home Assistant, so the rules are
tested without a running instance.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Answer(StrEnum):
    """What a check found. What cannot be measured is `unknown`, never `ok`.

    `unset` is a fault sensor without a default: listed as open work, no
    level, and it never changes the state of a device (#48).
    """

    PROBLEM = "problem"
    OK = "ok"
    UNKNOWN = "unknown"
    UNSET = "unset"


class Level(StrEnum):
    """How urgent a problem is, ordered `info` < `daily` < `critical`.

    "Not watched" is no level: such a check is simply not there.
    """

    INFO = "info"
    DAILY = "daily"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return _ORDER.index(self)

    # A StrEnum would otherwise compare alphabetically.
    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Level):
            return NotImplemented
        return self.rank < other.rank

    def __le__(self, other: object) -> bool:
        if not isinstance(other, Level):
            return NotImplemented
        return self.rank <= other.rank

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, Level):
            return NotImplemented
        return self.rank > other.rank

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, Level):
            return NotImplemented
        return self.rank >= other.rank


_ORDER = (Level.INFO, Level.DAILY, Level.CRITICAL)

# Every state a device or the house can have; None stands for unknown.
STATES = (Answer.OK.value, *(level.value for level in _ORDER))


@dataclass(frozen=True, slots=True)
class CheckResult:
    """The answer of one check for one device.

    `level` exists only with a problem. `reason` is a short stable key,
    `since` the start of the problem if it has a known one. `cause` is the
    device registry id of what the device hangs on when that explains the
    problem (ADR-0008 section 5). `entity` is the entity id behind a check
    that has one per sensor, such as `fault:<key>` (#48).

    `adjusted` is True when a setting applies, `urgent` when a critical
    problem should break through a silent phone, `muted_until` the end of a
    mute that covers the check (#50).
    """

    answer: Answer
    level: Level | None = None
    reason: str | None = None
    value: float | None = None
    since: datetime | None = None
    cause: str | None = None
    entity: str | None = None
    adjusted: bool = False
    urgent: bool = False
    muted_until: datetime | None = None

    def __post_init__(self) -> None:
        if (self.level is None) == (self.answer is Answer.PROBLEM):
            raise ValueError("a level goes with a problem and only with one")

    @property
    def muted(self) -> bool:
        """A problem that is muted: it stays visible and does not count."""
        return self.level is not None and self.muted_until is not None


def _severity(result: CheckResult) -> int:
    # A problem outranks not knowing, and not knowing outranks `ok`.
    if result.level is not None:
        return 2 + result.level.rank
    return 1 if result.answer is Answer.UNKNOWN else 0


def worse(a: CheckResult, b: CheckResult) -> CheckResult:
    """The worse of two results of the same check, `a` on a tie."""
    return b if _severity(b) > _severity(a) else a


def device_level(results: Iterable[CheckResult]) -> Level | Answer:
    """Highest level of the checks with a problem; else `ok` or `unknown`.

    `ok` needs at least one check that answered `ok`; `unset` counts for
    nothing.
    """
    levels = []
    answered = False
    for result in results:
        if result.level is not None:
            levels.append(result.level)
        elif result.answer is Answer.OK:
            answered = True
    if levels:
        return max(levels)
    return Answer.OK if answered else Answer.UNKNOWN


def house_entry(results: Iterable[CheckResult]) -> Level | Answer | None:
    """What a device adds to the house; None when it only counts as affected
    or muted.

    Problems explained by a cause, and muted problems, do not count under a
    level; the device's other checks count as usual (ADR-0008 section 5,
    #50).
    """
    results = list(results)
    counted = [r for r in results if not r.muted]
    state = device_level(r for r in counted if r.cause is None)
    if isinstance(state, Level) or (
        len(counted) == len(results) and all(r.cause is None for r in results)
    ):
        return state
    return None


def is_affected(results: Iterable[CheckResult]) -> bool:
    """Only problems explained by a cause, or muted ones, and one of the
    first kind (ADR-0008 section 5)."""
    results = list(results)
    return house_entry(results) is None and any(
        r.cause is not None and not r.muted for r in results
    )


def is_muted(results: Iterable[CheckResult]) -> bool:
    """At least one muted problem (#50)."""
    return any(r.muted for r in results)


def house_level(states: Iterable[Level | Answer]) -> Level | Answer:
    """Highest level of all devices; `ok` if one is ok, else `unknown`."""
    levels = []
    answered = False
    for state in states:
        if isinstance(state, Level):
            levels.append(state)
        elif state is Answer.OK:
            answered = True
    if levels:
        return max(levels)
    return Answer.OK if answered else Answer.UNKNOWN


def house_counts(states: Iterable[Level | Answer]) -> dict[str, int]:
    """Devices per state, one state per device: `critical` ... `unknown`."""
    counts = {level.value: 0 for level in reversed(_ORDER)}
    counts |= {Answer.OK.value: 0, Answer.UNKNOWN.value: 0}
    for state in states:
        counts[state.value] += 1
    return counts


def count_unset(health: Iterable[Mapping[str, CheckResult]]) -> int:
    """Fault sensors without a default, over the checks of every device."""
    return sum(
        result.answer is Answer.UNSET
        for results in health
        for result in results.values()
    )
