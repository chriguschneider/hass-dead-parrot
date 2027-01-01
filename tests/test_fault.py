"""`fault` and its table in `defaults.py`, pure (#48): one test per row."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot.checks import fault
from custom_components.dead_parrot.defaults import UNSET, Entity, fault_default
from custom_components.dead_parrot.levels import Answer, CheckResult, Level

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
AT_ONCE = timedelta(0)
MINUTE = timedelta(minutes=1)
FIVE_MINUTES = timedelta(minutes=5)
HOUR = timedelta(hours=1)
ENTITY = "binary_sensor.garden_sensor_problem"


def _binary(integration: str, device_class=None, key=None) -> Entity:
    return Entity(integration, "binary_sensor", device_class, key)


# (entity, level, holds for, urgent, a problem state, a fine state)
ROWS = [
    # any: a connection sensor (#98); `critical` for a bridge is the watcher's
    *(
        (entity, Level.DAILY, timedelta(minutes=15), False, "off", "on")
        for entity in (
            _binary("esphome", "connectivity"),
            _binary("mqtt", "connectivity"),
            _binary("smlight", "connectivity", "ethernet"),
            _binary("smlight", "connectivity", "wifi"),
            _binary("home_connect", "connectivity"),
            _binary("surepetcare", "connectivity"),
        )
    ),
    # hassio: an app that has stopped (#99)
    (
        _binary("hassio", "running"),
        Level.DAILY,
        timedelta(minutes=15),
        False,
        "off",
        "on",
    ),
    # any: smoke, gas, carbon monoxide, heat
    (_binary("zha", "smoke"), Level.CRITICAL, AT_ONCE, True, "on", "off"),
    (_binary("zha", "gas"), Level.CRITICAL, AT_ONCE, True, "on", "off"),
    (_binary("zha", "carbon_monoxide"), Level.CRITICAL, AT_ONCE, True, "on", "off"),
    (_binary("zha", "heat"), Level.CRITICAL, AT_ONCE, False, "on", "off"),
    # unifiprotect alarms
    (
        _binary("unifiprotect", None, "smoke_alarm_detected"),
        Level.CRITICAL,
        AT_ONCE,
        True,
        "on",
        "off",
    ),
    (
        _binary("unifiprotect", None, "co_alarm_detected"),
        Level.CRITICAL,
        AT_ONCE,
        True,
        "on",
        "off",
    ),
    # shelly protections
    *(
        (
            _binary("shelly", "problem", key),
            Level.CRITICAL,
            AT_ONCE,
            urgent,
            "on",
            "off",
        )
        for base, urgent in (
            ("overheating", True),
            ("overpowering", True),
            ("overcurrent", False),
            ("overvoltage", False),
        )
        for key in (base, f"{base}_with_channel_name")
    ),
    (
        _binary("shelly", "problem", "restart_required"),
        Level.INFO,
        HOUR,
        False,
        "on",
        "off",
    ),
    # any lock
    (Entity("zwave_js", "lock"), Level.CRITICAL, MINUTE, False, "jammed", "locked"),
    # synology_dsm
    (
        _binary("synology_dsm", "problem", "disk_exceed_bad_sector_thr"),
        Level.CRITICAL,
        FIVE_MINUTES,
        False,
        "on",
        "off",
    ),
    (
        _binary("synology_dsm", "problem", "disk_below_remain_life_thr"),
        Level.CRITICAL,
        FIVE_MINUTES,
        False,
        "on",
        "off",
    ),
    (_binary("synology_dsm", "safety", "status"), Level.INFO, HOUR, False, "on", "off"),
    # brother: all
    (_binary("brother", "problem"), Level.INFO, HOUR, False, "on", "off"),
    # class problem of the listed integrations
    *(
        (_binary(integration, "problem"), Level.DAILY, FIVE_MINUTES, False, "on", "off")
        for integration in (
            "miele",
            "vzug",
            "bright_side",
            "bora_dryer",
            "rpi_power",
            "aquaforte_dm_vario_local",
            "unifiprotect",
        )
    ),
    # error sensors of vacuums and mowers
    (
        Entity("dreame_vacuum", "sensor", None, "error"),
        Level.DAILY,
        FIVE_MINUTES,
        False,
        "washboard_level",
        "no_error",
    ),
    (
        Entity("husqvarna_automower", "sensor", None, "error"),
        Level.DAILY,
        FIVE_MINUTES,
        False,
        "blade_blocked",
        "wait_updating",
    ),
    # huawei_solar alarms
    *(
        (
            Entity("huawei_solar", "sensor", None, key),
            Level.DAILY,
            FIVE_MINUTES,
            False,
            "Grid Loss",
            "None",
        )
        for key in ("alarm", "alarms")
    ),
]


@pytest.mark.parametrize(
    ("entity", "level", "after", "urgent", "problem", "fine"), ROWS
)
def test_row(
    entity: Entity,
    level: Level,
    after: timedelta,
    urgent: bool,
    problem: str,
    fine: str,
) -> None:
    default = fault_default(entity)
    assert default is not None
    assert (default.level, default.after, default.urgent) == (level, after, urgent)
    assert default.is_problem(problem)
    assert not default.is_problem(fine)

    def check(state: str, since: datetime | None, now: datetime) -> CheckResult:
        return fault.check(
            fault=default, state=state, since=since, now=now, entity=ENTITY
        )

    assert check(fine, None, T0) == CheckResult(Answer.OK, entity=ENTITY)
    reason = fault.LOST if default.connection else "fault"
    expected = CheckResult(Answer.PROBLEM, level, reason, since=T0, entity=ENTITY)
    assert check(problem, T0, T0 + after) == expected
    if after:
        assert check(problem, T0, T0 + after - timedelta(seconds=1)) == CheckResult(
            Answer.OK, reason="waiting", since=T0, entity=ENTITY
        )


def test_the_dreame_vacuum_has_no_waiting_state() -> None:
    default = fault_default(Entity("dreame_vacuum", "sensor", None, "error"))
    assert default.is_problem("wait_updating")


def test_miele_notification_is_not_watched() -> None:
    entity = _binary("miele", "problem", "notification_active")
    assert fault_default(entity) is None


@pytest.mark.parametrize(
    "entity",
    [
        _binary("zha", "moisture"),
        # moisture comes before the integrations' class problem
        _binary("miele", "moisture"),
        _binary("zha", "problem"),
        _binary("zha", "safety"),
        _binary("synology_dsm", "problem", "other_key"),
        _binary("shelly", "problem", "other_key"),
    ],
)
def test_no_default_is_unset(entity: Entity) -> None:
    default = fault_default(entity)
    assert default is UNSET
    for state in ("on", "off", "unavailable"):
        result = fault.check(
            fault=default, state=state, since=T0, now=T0 + HOUR, entity=ENTITY
        )
        assert result == CheckResult(Answer.UNSET, entity=ENTITY)


@pytest.mark.parametrize(
    "entity",
    [
        _binary("zha", "motion"),
        _binary("zha", None),
        _binary("zha", "battery"),
        Entity("zha", "sensor", "problem"),
        Entity("dreame_vacuum", "sensor", None, "status"),
        Entity("huawei_solar", "sensor", None, "device_status"),
        Entity("shelly", "sensor", None, "overheating"),
        # Connections that are not watched (#98).
        _binary("aiper", "connectivity"),
        _binary("shelly", "connectivity", "cloud"),
        _binary("smlight", "connectivity", "internet"),
        _binary("smlight", "connectivity", "vpn"),
        Entity("zha", "sensor", "connectivity"),
        # Running is watched only for an app (#99).
        _binary("esphome", "running"),
        Entity("hassio", "sensor", "running"),
    ],
)
def test_no_fault_sensor(entity: Entity) -> None:
    assert fault_default(entity) is None


def test_a_lost_connection_has_its_own_reason() -> None:
    default = fault_default(_binary("esphome", "connectivity"))
    assert default is not None and default.connection
    result = fault.check(
        fault=default, state="off", since=T0, now=T0 + HOUR, entity=ENTITY
    )
    assert (result.answer, result.reason) == (Answer.PROBLEM, fault.LOST)
    smoke = fault_default(_binary("zha", "smoke"))
    assert not smoke.connection


def test_a_stopped_app_is_learned_but_no_lost_connection() -> None:
    """Its check is there after 7 days `on`, like a connection's (#99)."""
    default = fault_default(_binary("hassio", "running"))
    assert default is not None and default.learned and not default.connection
    assert fault_default(_binary("esphome", "connectivity")).learned
    assert not fault_default(_binary("zha", "smoke")).learned
    result = fault.check(
        fault=default, state="off", since=T0, now=T0 + HOUR, entity=ENTITY
    )
    assert (result.answer, result.reason) == (Answer.PROBLEM, "fault")
    unknown = fault.check(
        fault=default, state="unavailable", since=None, now=T0, entity=ENTITY
    )
    assert unknown.answer is Answer.UNKNOWN


def test_first_match_wins() -> None:
    # A smoke class wins over the integration's own key and class rows ...
    assert fault_default(_binary("unifiprotect", "smoke", "smoke_alarm_detected")) == (
        fault_default(_binary("zha", "smoke"))
    )
    assert fault_default(_binary("brother", "smoke")).level is Level.CRITICAL
    # ... a named key wins over the class of its integration ...
    assert fault_default(_binary("shelly", "problem", "overheating")).urgent
    assert fault_default(_binary("synology_dsm", "safety", "status")).level is (
        Level.INFO
    )
    # ... and the miele key wins over miele's class problem.
    assert fault_default(_binary("miele", "problem", "notification_active")) is None
    assert fault_default(_binary("miele", "problem")).level is Level.DAILY


@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
def test_no_state_is_unknown(state: str | None) -> None:
    default = fault_default(_binary("zha", "smoke"))
    assert fault.check(
        fault=default, state=state, since=T0, now=T0, entity=ENTITY
    ) == CheckResult(Answer.UNKNOWN, entity=ENTITY)


def test_lock_two_seconds_are_nothing_one_minute_is_critical() -> None:
    default = fault_default(Entity("zwave_js", "lock"))

    def at(seconds: float) -> CheckResult:
        return fault.check(
            fault=default,
            state="jammed",
            since=T0,
            now=T0 + timedelta(seconds=seconds),
            entity="lock.front_door",
        )

    assert at(2).answer is Answer.OK
    assert at(2).reason == "waiting"
    assert at(59).answer is Answer.OK
    assert at(60).level is Level.CRITICAL
