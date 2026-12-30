"""How one device compares with its own usual level.

Pure Python on purpose: nothing here imports Home Assistant, so the rules are
tested without a running instance. All numbers come from ADR-0003.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

# ADR-0003: usual level = median of the last 60 days, without today.
WINDOW_DAYS = 60
# ADR-0003: at least 7 days with a value, otherwise the device is `learning`.
MIN_DAYS = 7
# ADR-0003: usual spread = 1.4826 x median absolute deviation.
MAD_SCALE = 1.4826
# ADR-0003: limit = max(10 dB, 3 x spread).
MIN_LIMIT_DB = 10.0
SPREAD_FACTOR = 3.0
# ADR-0003: the floor only suppresses a warning, it never raises one.
FLOOR_DBM = -65.0
# ADR-0003: recovered when back within half of the distance.
RECOVERY_FRACTION = 0.5

LEARNING = "learning"
NORMAL = "normal"
WEAKER = "weaker"
# Never an outcome of `evaluate`: a remark on top of `normal` (ADR-0003).
BETTER = "better"


@dataclass(frozen=True, slots=True)
class BaselineResult:
    """Outcome for one device; numbers are None while `learning`."""

    status: str
    usual: float | None = None
    spread: float | None = None
    distance: float | None = None
    limit: float | None = None


def _window(
    daily_means: Sequence[float | None], problem_start: int | None
) -> list[float]:
    """Values of the last 60 days, ending before today or the open problem."""
    days = daily_means if problem_start is None else daily_means[:problem_start]
    return [v for v in days[-WINDOW_DAYS:] if v is not None]


def evaluate(
    daily_means: Sequence[float | None],
    mean_24h: float | None,
    current: float | None,
    problem_start: int | None = None,
) -> BaselineResult:
    """Compare a device with its own usual level.

    `daily_means` are the finished days before today, oldest first, `None`
    for a day without data. `problem_start` is the index in `daily_means` of
    the day an open problem began; the usual level then ends before that day
    (ADR-0003, frozen).
    """
    values = _window(daily_means, problem_start)
    if len(values) < MIN_DAYS:
        return BaselineResult(LEARNING)

    usual = median(values)
    spread = MAD_SCALE * median(abs(v - usual) for v in values)
    limit = max(MIN_LIMIT_DB, SPREAD_FACTOR * spread)
    if mean_24h is None:
        return BaselineResult(NORMAL, usual, spread, None, limit)

    distance = usual - mean_24h
    weaker = (
        distance >= limit
        and current is not None
        and usual - current >= limit
        and mean_24h <= FLOOR_DBM
    )
    return BaselineResult(WEAKER if weaker else NORMAL, usual, spread, distance, limit)


def _above_limit(result: BaselineResult, value: float | None) -> bool:
    if value is None or result.usual is None or result.limit is None:
        return False
    return value - result.usual >= result.limit


def is_better(
    result: BaselineResult, mean_24h: float | None, current: float | None
) -> bool:
    """Both values at least the limit above the usual level (ADR-0003).

    No floor: unlike a warning, better than usual asks for nothing.
    """
    if result.status == LEARNING:
        return False
    return _above_limit(result, mean_24h) and _above_limit(result, current)


def better_days(daily_means: Sequence[float | None], result: BaselineResult) -> int:
    """Finished days at the end of the series, unbroken, above the limit.

    A day without a value ends the run.
    """
    if result.status == LEARNING:
        return 0
    days = 0
    for value in reversed(daily_means):
        if not _above_limit(result, value):
            break
        days += 1
    return days


def is_recovered(result: BaselineResult, current: float | None) -> bool:
    """True when `current` is within half of the limit below the usual level.

    The one-hour wait of ADR-0003 is the caller's job.
    """
    if current is None or result.usual is None or result.limit is None:
        return False
    return result.usual - current <= RECOVERY_FRACTION * result.limit
