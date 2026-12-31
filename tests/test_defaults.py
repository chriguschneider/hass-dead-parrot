"""Waiting time and level of `offline` by kind of device. Pure, no Home
Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot.checks import offline
from custom_components.dead_parrot.defaults import (
    NOT_CHECKED,
    OTHER,
    Default,
    Kind,
    offline_default,
)
from custom_components.dead_parrot.levels import Answer, CheckResult, Level

HOUR = timedelta(hours=1)
QUARTER = timedelta(minutes=15)
EQUIPMENT = frozenset({"device_state"})


@pytest.mark.parametrize("integration", sorted(NOT_CHECKED))
def test_switched_off_on_purpose_is_not_checked(integration: str) -> None:
    assert offline_default(Kind(integration)) is None
    # Not even with a lock.
    assert offline_default(Kind(integration, frozenset({"lock"}))) is None


@pytest.mark.parametrize(
    ("kind", "default"),
    [
        (Kind("surepetcare"), Default(HOUR, Level.DAILY)),
        (Kind("unifi", translation_keys=EQUIPMENT), Default(QUARTER, Level.CRITICAL)),
        (Kind("shelly", frozenset({"lock"})), Default(QUARTER, Level.CRITICAL)),
        (Kind("huawei_solar"), Default(timedelta(hours=20), Level.DAILY)),
        (Kind("smlight"), Default(HOUR, Level.DAILY)),
        (Kind("shelly", frozenset({"light"})), Default(12 * HOUR, Level.DAILY)),
        # A UniFi client: no network equipment.
        (Kind("unifi", frozenset({"sensor"})), OTHER),
    ],
)
def test_every_row(kind: Kind, default: Default) -> None:
    assert offline_default(kind) == default


def test_first_match_wins() -> None:
    # Sure Petcare before the lock.
    assert offline_default(Kind("surepetcare", frozenset({"lock"}))) == Default(
        HOUR, Level.DAILY
    )
    # A lock before the inverter and the radio.
    for integration in ("huawei_solar", "smlight"):
        assert offline_default(
            Kind(integration, frozenset({"lock"}))
        ) == Default(QUARTER, Level.CRITICAL)
    # Only the translation key of UniFi makes network equipment.
    assert offline_default(Kind("shelly", translation_keys=EQUIPMENT)) == OTHER


T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _check(is_offline: bool | None, since: datetime | None, minutes: int):
    return offline.device_check(
        offline=is_offline,
        since=since,
        now=T0 + timedelta(minutes=minutes),
        after=QUARTER,
        level=Level.CRITICAL,
    )


def test_waiting_time() -> None:
    assert _check(False, None, 0) == CheckResult(Answer.OK)
    assert _check(None, T0, 30) == CheckResult(Answer.UNKNOWN)
    # Offline, but not judged yet.
    assert _check(True, None, 30) == CheckResult(Answer.UNKNOWN)
    assert _check(True, T0, 14) == CheckResult(
        Answer.OK, reason=offline.WAITING, since=T0
    )
    assert _check(True, T0, 15) == CheckResult(
        Answer.PROBLEM, Level.CRITICAL, offline.GONE, since=T0
    )


def test_what_tells() -> None:
    assert offline.entities_offline(["unavailable", "unavailable"]) is True
    assert offline.entities_offline(["unavailable", "on"]) is False
    assert offline.entities_offline(["unavailable", None]) is True
    assert offline.entities_offline([None]) is None
    assert offline.entities_offline([]) is None
    # A connection sensor that is `off` counts like `unavailable` (#97).
    assert offline.entities_offline(["unavailable"], ["off"]) is True
    assert offline.entities_offline(["unavailable"], ["on"]) is False
    assert offline.entities_offline(["unavailable"], [None]) is True
    assert offline.entities_offline(["on"], ["off"]) is False
    assert offline.entities_offline([None], [None]) is None
    for state in ("disconnected", "heartbeat_missed", "isolated", "adoption_failed"):
        assert offline.network_offline(state) is True
    assert offline.network_offline("connected") is False
    # The controller is missing, not the equipment.
    assert offline.network_offline("unavailable") is None
    assert offline.network_offline(None) is None
