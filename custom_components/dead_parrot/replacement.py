"""Was the battery of a device changed in the last 3 days? (#93, ADR-0011)

Pure Python on purpose: nothing here imports Home Assistant, so the rule is
tested without a running instance. `replacements.py` calls it once a day.

The rule, once a day, from the hourly means of one battery sensor:

- `profile` learns what is usual for the device from its last 60 days before
  the last 3: how much it moves from hour to hour, in which steps it reports,
  how far it rose on earlier days, and its highest level.
- `judge` takes the steepest rise within two hours in the last 3 days, at
  least 3 points, and adds the hints of ADR-0011 section 1 as log10 likelihood
  ratios to the prior. Their sum is the log10 odds of a change.
- `decide` turns that into `sure`, `unsure`, `wait` or `nothing`.

Every number is a field of `Assumptions` and comes from ADR-0011 or ADR-0003.
Where the ADR names a hint but not its arithmetic, the reading is written next
to the field; those readings are assumptions of this module, like the numbers.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median, quantiles

SURE = "sure"
UNSURE = "unsure"
# A rise that is too young to tell, but could still become a question.
WAIT = "wait"
NOTHING = "nothing"

HOURS_PER_DAY = 24
FULL = 100.0


@dataclass(frozen=True, slots=True)
class Assumptions:
    """The numbers of the rule. ADR-0011: all of them are assumptions."""

    # ADR-0011: compared with its own last 60 days (as ADR-0003).
    window_days: int = 60
    # ADR-0011: a change is looked for in the last 3 days.
    recent_days: int = 3
    # ADR-0011: the steepest rise within two hours, at least 3 points.
    rise_hours: int = 2
    min_rise: float = 3.0
    # ADR-0011: prior, one change per device in 500 days, log10 = -2.7.
    prior: float = -2.7
    # ADR-0011: new batteries report 100 in 60 %, 90 to 99 in 25 %, 70 to 89
    # in 10 %, less in 5 %. Spread evenly over the whole points of each band.
    new_full: float = 0.60
    new_high: float = 0.25
    new_high_from: float = 90.0
    new_mid: float = 0.10
    new_mid_from: float = 70.0
    new_low: float = 0.05
    # ADR-0011: 0.5 % a day for a lasting rise nobody can explain, 30 % of
    # those end at 100; the rest is spread evenly between the level before
    # and 99.
    lasting_per_day: float = 0.005
    lasting_full: float = 0.30
    # ADR-0003: spread = 1.4826 x median absolute deviation; ADR-0011: of at
    # least 1 point, or half of the 95th percentile when that is larger. Read
    # here as the spread of the hour-to-hour changes, which is the noise a
    # jump is compared with.
    mad_scale: float = 1.4826
    min_spread: float = 1.0
    spread_percentile_share: float = 0.5
    # How a device rises without a change by noise alone: falling off as
    # exp(-rise / spread), once per hour of the day. The ADR names only the
    # spread; the shape is this module's reading.
    # Earlier rises: the share of earlier days whose steepest rise came within
    # one spread of this one, spread over 2 spreads + 1 points.
    earlier_width_spreads: float = 2.0
    # ADR-0011, level before: +1.0 at 10 % and below, +0.3 at 50 %, -0.7 from
    # 75 %, straight lines between.
    level_points: tuple[tuple[float, float], ...] = (
        (10.0, 1.0),
        (50.0, 0.3),
        (75.0, -0.7),
    )
    # ADR-0011: at least +0.37 when it had sunk 10 points. Read as the
    # highest daily median of the profile against the median of the 24 hours
    # before the rise.
    sunk_points: float = 10.0
    sunk_min: float = 0.37
    # ADR-0011, return: -3 when the device was at the new level in the 3 days
    # before (a dip).
    dip: float = -3.0
    dip_days: int = 3
    # ADR-0011, return: -1.5 when it left that level within 2 days, up to 14
    # days ago (a cold spell).
    cold: float = -1.5
    cold_left_days: int = 2
    cold_days: int = 14
    # "At the new level": within 2 spreads, or one step of its rounding.
    level_spreads: float = 2.0
    # ADR-0011, holding: +1 per 24 hours at the new level, at most +1.5.
    holding_per_day: float = 1.0
    holding_max: float = 1.5
    # ADR-0011, sure: at least 99 %, 24 hours of values at the new level, new
    # level at least 90 %, at least 7 days of history, no new firmware version
    # within a day.
    sure_probability: float = 0.99
    sure_hours: int = 24
    sure_level: float = 90.0
    min_days: int = 7
    firmware_hours: int = 24
    # ADR-0011, unsure: at least 50 %, after 36 hours of values.
    unsure_probability: float = 0.50
    unsure_hours: int = 36


ASSUMPTIONS = Assumptions()


@dataclass(frozen=True, slots=True)
class Profile:
    """What is usual for one device, from the days before the last 3.

    `rises` is the steepest rise of each earlier day.
    """

    spread: float
    step: float
    rises: tuple[float, ...] = ()
    top: float | None = None

    @property
    def noise(self) -> float:
        """How far the device moves by itself: its spread or its step."""
        return max(self.spread, self.step)


@dataclass(frozen=True, slots=True)
class Judgement:
    """The steepest rise of the last 3 days and what speaks for a change.

    `start` is the first hour after the level before. `days` counts the days
    of history before the rise, at most 60, with at least one value. `hints`
    are log10 likelihood ratios by name, `prior` included; their sum is
    `log_odds`.
    """

    start: datetime
    before: float
    level: float
    days: int
    hours_after: int
    hours_at_level: int
    hints: dict[str, float] = field(default_factory=dict)

    @property
    def log_odds(self) -> float:
        return sum(self.hints.values())

    @property
    def probability(self) -> float:
        return _probability(self.log_odds)


def _probability(log_odds: float) -> float:
    odds = 10.0 ** max(-300.0, min(300.0, log_odds))
    return odds / (1.0 + odds)


def _values(hours: Sequence[float | None]) -> list[float]:
    return [v for v in hours if v is not None]


def _steepest(
    hours: Sequence[float | None], first: int, width: int
) -> tuple[float, int, int] | None:
    """Steepest rise ending at or after `first`: (rise, from, to) indices."""
    best: tuple[float, int, int] | None = None
    for end in range(max(first, 1), len(hours)):
        top = hours[end]
        if top is None:
            continue
        for back in range(1, width + 1):
            low_index = end - back
            if low_index < 0:
                break
            low = hours[low_index]
            if low is None:
                continue
            if best is None or top - low > best[0]:
                best = (top - low, low_index, end)
    return best


def profile(
    hours: Sequence[float | None], assumptions: Assumptions = ASSUMPTIONS
) -> Profile:
    """Learn what is usual for a device from its hourly means, oldest first.

    The last hour is the last finished one. Hours without a value are `None`.
    """
    a = assumptions
    window = list(hours[-a.window_days * HOURS_PER_DAY :])
    earlier = window[: max(0, len(window) - a.recent_days * HOURS_PER_DAY)]
    steps = [
        abs(later - first)
        for first, later in zip(earlier, earlier[1:], strict=False)
        if first is not None and later is not None
    ]
    spread = a.min_spread
    if steps:
        mid = median(steps)
        spread = max(spread, a.mad_scale * median(abs(s - mid) for s in steps))
    if len(steps) >= 2:
        p95 = quantiles(steps, n=20)[-1]
        spread = max(spread, a.spread_percentile_share * p95)

    # Its rounding: the most common change of whole points, if any.
    whole = Counter(round(s) for s in steps if round(s) > 0)
    step = float(whole.most_common(1)[0][0]) if whole else 1.0

    rises: list[float] = []
    medians: list[float] = []
    for start in range(0, len(earlier), HOURS_PER_DAY):
        day = earlier[start : start + HOURS_PER_DAY]
        if values := _values(day):
            medians.append(median(values))
        found = _steepest(day, 0, a.rise_hours)
        if found is not None:
            rises.append(max(0.0, found[0]))

    return Profile(
        spread=spread,
        step=step,
        rises=tuple(rises),
        top=max(medians) if medians else None,
    )


def _new_battery(level: float, a: Assumptions) -> float:
    """How likely a new battery reports this level, per whole point."""
    point = min(FULL, round(level))
    if point >= FULL:
        return a.new_full
    if point >= a.new_high_from:
        return a.new_high / (FULL - a.new_high_from)
    if point >= a.new_mid_from:
        return a.new_mid / (a.new_high_from - a.new_mid_from)
    return a.new_low / a.new_mid_from


def _no_change(
    rise: float, level: float, before: float, prof: Profile, a: Assumptions
) -> float:
    """How likely the device rises that far in a day without a change."""
    noise = prof.noise
    by_noise = min(1.0, HOURS_PER_DAY * math.exp(-rise / noise) / noise)

    earlier = 0.0
    if prof.rises:
        alike = sum(1 for r in prof.rises if r >= rise - noise)
        earlier = alike / len(prof.rises) / (a.earlier_width_spreads * noise + 1)

    if min(FULL, round(level)) >= FULL:
        lasting = a.lasting_per_day * a.lasting_full
    else:
        width = max(1.0, FULL - before)
        lasting = a.lasting_per_day * (1 - a.lasting_full) / width
    return by_noise + earlier + lasting


def _level_before(before: float, sunk: float, a: Assumptions) -> float:
    points = a.level_points
    if before <= points[0][0]:
        hint = points[0][1]
    elif before >= points[-1][0]:
        hint = points[-1][1]
    else:
        hint = points[-1][1]
        for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
            if x0 <= before <= x1:
                hint = y0 + (y1 - y0) * (before - x0) / (x1 - x0)
                break
    if sunk >= a.sunk_points:
        hint = max(hint, a.sunk_min)
    return hint


def _return(
    hours: Sequence[float | None],
    low: int,
    level: float,
    before: float,
    tolerance: float,
    a: Assumptions,
) -> float:
    """-3 for a dip, -1.5 for a cold spell, 0 otherwise."""
    dip_from = max(0, low - a.dip_days * HOURS_PER_DAY)
    if any(v is not None and v >= level - tolerance for v in hours[dip_from:low]):
        return a.dip
    cold_from = max(0, low - a.cold_days * HOURS_PER_DAY)
    last = None
    for index in range(cold_from, dip_from):
        value = hours[index]
        if value is not None and value >= level - tolerance:
            last = index
    if last is None:
        return 0.0
    left = hours[last + 1 : last + 1 + a.cold_left_days * HOURS_PER_DAY]
    if any(v is not None and v <= before + tolerance for v in left):
        return a.cold
    return 0.0


def judge(
    hours: Sequence[float | None],
    end: datetime,
    prof: Profile,
    assumptions: Assumptions = ASSUMPTIONS,
) -> Judgement | None:
    """The steepest rise of the last 3 days and its hints, or None.

    `hours` are hourly means, oldest first; the last one ends at `end`.
    None when there is no rise of at least 3 points, or the level after it is
    not 3 points above the level before.
    """
    a = assumptions
    first = max(0, len(hours) - a.recent_days * HOURS_PER_DAY)
    found = _steepest(hours, first, a.rise_hours)
    if found is None or found[0] < a.min_rise:
        return None
    _, low, top = found
    before = hours[low]
    assert before is not None

    after = _values(hours[top:])
    level = median(after)
    if level - before < a.min_rise:
        return None

    tolerance = max(a.level_spreads * prof.spread, prof.step)
    hours_after = len(_values(hours[low + 1 :]))
    hours_at_level = sum(1 for v in after if abs(v - level) <= tolerance)

    previous = _values(hours[max(0, low - HOURS_PER_DAY + 1) : low + 1])
    sunk = prof.top - median(previous) if prof.top is not None else 0.0

    rise = level - before
    hints = {
        "prior": a.prior,
        "jump": math.log10(
            _new_battery(level, a) / _no_change(rise, level, before, prof, a)
        ),
        "level_before": _level_before(before, sunk, a),
        "return": _return(hours, low, level, before, tolerance, a),
        "holding": min(
            a.holding_max, a.holding_per_day * hours_at_level / HOURS_PER_DAY
        ),
    }
    # Days are counted back from the level before, one block of 24 hours each.
    days = sum(
        1
        for stop in range(low + 1, 0, -HOURS_PER_DAY)
        if _values(hours[max(0, stop - HOURS_PER_DAY) : stop])
    )
    start = end - timedelta(hours=len(hours) - low - 1)
    return Judgement(
        start=start,
        before=before,
        level=level,
        days=min(days, a.window_days),
        hours_after=hours_after,
        hours_at_level=hours_at_level,
        hints=hints,
    )


def decide(
    judgement: Judgement | None,
    prof: Profile,
    firmware: datetime | None = None,
    assumptions: Assumptions = ASSUMPTIONS,
) -> str:
    """`sure`, `unsure`, `wait` or `nothing` (ADR-0011 section 1).

    `firmware` is when the device last reported a new firmware version.
    The 90 % for `sure` only holds back, it never makes a change.
    """
    a = assumptions
    if judgement is None:
        return NOTHING
    probability = judgement.probability
    firmware_near = firmware is not None and abs(
        firmware - judgement.start
    ) <= timedelta(hours=a.firmware_hours)
    if (
        probability >= a.sure_probability
        and judgement.hours_at_level >= a.sure_hours
        and judgement.level >= a.sure_level
        and judgement.days >= a.min_days
        and not firmware_near
    ):
        return SURE
    if probability >= a.unsure_probability and judgement.hours_after >= a.unsure_hours:
        return UNSURE

    holding = judgement.hints.get("holding", 0.0)
    still_growing = judgement.hours_after < a.unsure_hours or holding < a.holding_max
    best = _probability(judgement.log_odds - holding + a.holding_max)
    if still_growing and best >= a.unsure_probability:
        return WAIT
    return NOTHING
