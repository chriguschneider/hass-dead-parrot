"""`signal`: weaker than its own usual level, or weak all the time."""

from __future__ import annotations

from datetime import datetime

from ..levels import Answer, CheckResult, Level

# A fixed limit on purpose: it says that coverage is thin there, not that
# something changed, so it is only `info` and never an incident or an event
# (ADR-0008, amendment). Set by the owner in #42; ADR-0003 "Measured" counts
# the devices below it.
WEAK_DBM = -75.0

WEAKER = "weaker"
WEAK = "weak"
# The usual level is learned, but the rule for this radio is not there yet
# (ADR-0003, amendment 2026-12-31: Zigbee link quality).
LEARNING_RULE = "learning_rule"


def check(
    *,
    learning: bool,
    current: float | None,
    mean_24h: float | None,
    weaker_since: datetime | None,
    shared: bool,
    rule_learning: bool = False,
) -> CheckResult:
    """The `signal` result of one signal sensor.

    `weaker_since` is the start of the open `weaker` problem in an incident,
    None without one; `shared` tells whether that incident is shared.
    `rule_learning` is a radio without a rule yet: `unknown`, whatever the
    value.
    """
    if rule_learning:
        return CheckResult(Answer.UNKNOWN, reason=LEARNING_RULE, value=current)
    if weaker_since is not None:
        return CheckResult(
            Answer.PROBLEM,
            Level.DAILY if shared else Level.INFO,
            WEAKER,
            current,
            weaker_since,
        )
    # Needs no usual level: a learning device can be weak.
    if mean_24h is not None and mean_24h <= WEAK_DBM:
        return CheckResult(Answer.PROBLEM, Level.INFO, WEAK, round(mean_24h, 1))
    if learning or current is None:
        return CheckResult(Answer.UNKNOWN, value=current)
    return CheckResult(Answer.OK, value=current)
