"""`checks/value.py`, the value table in `defaults.py` and the validation of
own checks, pure (#54)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot import settings
from custom_components.dead_parrot.checks import value
from custom_components.dead_parrot.checks.value import Rule, Step, evaluate
from custom_components.dead_parrot.defaults import Entity, value_default
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.settings import Invalid, Setting

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
ENTITY = "sensor.freezer_temperature"

DAILY, CRITICAL, INFO = Level.DAILY, Level.CRITICAL, Level.INFO


class Run:
    """Evaluates one rule again and again, keeping the starts in between, as
    the watcher and its store do."""

    def __init__(self, rule: Rule) -> None:
        self.rule = rule
        self.since: dict[Level, datetime] = {}

    def __call__(
        self,
        state: str | None,
        now: datetime = T0,
        changed: datetime | None = None,
        last_report: datetime | None = None,
    ) -> CheckResult:
        result, self.since = evaluate(
            self.rule,
            state=state,
            changed=changed or now,
            now=now,
            since=self.since,
            last_report=last_report,
            entity=ENTITY,
        )
        return result

    def level(self, state: str, now: datetime = T0) -> Level | None:
        return self(state, now).level


def _rule(condition: str, *steps: tuple[object, Level, int]) -> Rule:
    return Rule(
        condition,
        tuple(Step(level, v, timedelta(minutes=after)) for v, level, after in steps),
    )


# --- conditions ---------------------------------------------------------------


@pytest.mark.parametrize("condition", ["on", "off"])
def test_on_and_off(condition: str) -> None:
    run = Run(_rule(condition, (None, DAILY, 0)))
    other = "off" if condition == "on" else "on"
    assert run(other) == CheckResult(Answer.OK, entity=ENTITY)
    assert run(condition) == CheckResult(
        Answer.PROBLEM, DAILY, condition, since=T0, entity=ENTITY
    )
    assert run(other).answer is Answer.OK


def test_equal_and_not_equal() -> None:
    equal = Run(_rule("equal", (("low_detergent", "empty"), DAILY, 0)))
    assert equal("normal").answer is Answer.OK
    assert equal("low_detergent").level is DAILY
    assert equal("empty").level is DAILY
    assert equal("normal").answer is Answer.OK

    # An error text that is not "no_error" (README example).
    not_equal = Run(_rule("not_equal", (("no_error",), DAILY, 0)))
    assert not_equal("no_error").answer is Answer.OK
    assert not_equal("brush_stuck").level is DAILY
    assert not_equal("no_error").answer is Answer.OK


def test_above_edges_and_the_way_back() -> None:
    # A disk above 80 %: it ends 2 % of 80 = 1.6 below the limit.
    run = Run(_rule("above", (80, DAILY, 0)))
    assert run.level("80") is None
    assert run.level("80.01") is DAILY
    assert run.level("79") is DAILY
    assert run.level("78.5") is DAILY
    assert run.level("78.4") is None
    # Back up to the limit is no problem yet.
    assert run.level("80") is None
    assert run("81").value == 81.0


def test_below_edges_and_the_way_back() -> None:
    # A freezer warmer than -15 °C is `above`; colder than 2 °C is `below`.
    run = Run(_rule("below", (2, DAILY, 0)))
    assert run.level("2") is None
    assert run.level("1.9") is DAILY
    # 2 % of 2 is 0.04: at least 0.1.
    assert run.level("2.09") is DAILY
    assert run.level("2.1") is None


def test_the_margin_is_two_percent_and_at_least_a_tenth() -> None:
    assert value.margin(80) == pytest.approx(1.6)
    assert value.margin(-15) == pytest.approx(0.3)
    assert value.margin(1) == pytest.approx(0.1)
    assert value.margin(0) == pytest.approx(0.1)


def test_older_than() -> None:
    run = Run(_rule("older_than", (36, DAILY, 0), (72, CRITICAL, 0)))
    made = T0 - timedelta(hours=36)
    state = made.isoformat()
    assert run(state).answer is Answer.OK
    result = run(state, T0 + MINUTE)
    assert result.level is DAILY
    # Since when the backup was made, and its age in hours.
    assert result.since == made
    assert result.value == 36.0
    assert run(state, made + timedelta(hours=72, minutes=1)).level is CRITICAL
    # A new backup ends it.
    assert run(T0.isoformat(), T0 + timedelta(hours=1)).answer is Answer.OK
    # No point in time: unknown.
    assert run("yesterday").answer is Answer.UNKNOWN
    assert run("2026-12-10T12:00:00").answer is Answer.UNKNOWN


def test_not_reported() -> None:
    run = Run(_rule("not_reported", (30, DAILY, 0), (120, CRITICAL, 0)))
    last = T0
    assert run(None, T0 + timedelta(minutes=29), last_report=last).answer is Answer.OK
    result = run(None, T0 + timedelta(minutes=30), last_report=last)
    assert (result.level, result.reason, result.since) == (DAILY, "not_reported", T0)
    assert run(None, T0 + timedelta(hours=2), last_report=last).level is CRITICAL
    # A report ends it.
    later = T0 + timedelta(hours=2, minutes=1)
    assert run(None, later, last_report=later).answer is Answer.OK
    assert run.since == {}


# --- steps, waiting times, restart ------------------------------------------


def test_the_highest_step_that_holds_counts_and_each_waits() -> None:
    # The disk of the table: above 85 daily, above 90 critical, 5 minutes.
    run = Run(_rule("above", (85, DAILY, 5), (90, CRITICAL, 5)))
    assert run("86", T0) == CheckResult(
        Answer.OK, reason="waiting", value=86.0, since=T0, entity=ENTITY
    )
    assert run("91", T0 + timedelta(minutes=3)).reason == "waiting"
    result = run("91", T0 + timedelta(minutes=5))
    # The daily step has waited, the critical one not yet.
    assert (result.level, result.since) == (DAILY, T0)
    assert run("91", T0 + timedelta(minutes=8)).level is CRITICAL
    # Down again: 88.3 is still 90 minus less than 1.8, then the daily step.
    assert run("88.3", T0 + timedelta(minutes=9)).level is CRITICAL
    assert run("88", T0 + timedelta(minutes=10)).level is DAILY
    assert run("80", T0 + timedelta(minutes=11)).answer is Answer.OK


def test_a_value_that_falls_back_while_waiting_starts_again() -> None:
    run = Run(_rule("above", (85, DAILY, 5)))
    run("86", T0)
    run("70", T0 + timedelta(minutes=4))
    assert run("86", T0 + timedelta(minutes=6)).reason == "waiting"
    assert run("86", T0 + timedelta(minutes=11)).level is DAILY


def test_a_waiting_time_survives_a_restart() -> None:
    rule = _rule("on", (None, CRITICAL, 10))
    _, kept = evaluate(rule, state="on", changed=T0, now=T0, since={}, entity=ENTITY)
    assert kept == {CRITICAL: T0}
    # Restarted: unavailable for a moment says nothing and keeps the start.
    result, kept = evaluate(
        rule,
        state="unavailable",
        changed=T0 + timedelta(minutes=4),
        now=T0 + timedelta(minutes=4),
        since=kept,
    )
    assert result.answer is Answer.UNKNOWN
    assert kept == {CRITICAL: T0}
    # The state is restored with a new last_changed; the start stays.
    result, kept = evaluate(
        rule,
        state="on",
        changed=T0 + timedelta(minutes=5),
        now=T0 + timedelta(minutes=10),
        since=kept,
    )
    assert (result.level, result.since) == (CRITICAL, T0)


@pytest.mark.parametrize("state", ["unavailable", "unknown", None, "warm"])
def test_no_number_is_unknown(state: str | None) -> None:
    run = Run(_rule("above", (80, DAILY, 0)))
    run("90")
    assert run(state) == CheckResult(Answer.UNKNOWN, entity=ENTITY)
    # It neither starts nor ends the problem.
    assert run.since == {DAILY: T0}


@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
def test_no_state_is_unknown_for_texts(state: str | None) -> None:
    assert Run(_rule("not_equal", (("no_error",), DAILY, 0)))(state).answer is (
        Answer.UNKNOWN
    )


# --- the table ----------------------------------------------------------------


def _sensor(integration: str, key: str) -> Entity:
    return Entity(integration, "sensor", None, key)


FIVE, TEN, HOUR = 5, 10, 60
SYSTEM = "systemmonitor"


def _two(daily: float, critical: float, minutes: int) -> tuple[tuple, ...]:
    return ((daily, DAILY, minutes), (critical, CRITICAL, minutes))


# (integration, translation key, check key, condition, steps as
# (value, level, minutes), a fine state, a problem state)
ROWS = [
    (SYSTEM, "disk_use_percent", "disk", "above", _two(85, 90, FIVE), "50", "91"),
    (SYSTEM, "memory_use_percent", "memory", "above", _two(90, 95, FIVE), "50", "96"),
    (
        SYSTEM,
        "processor_temperature",
        "temperature",
        "above",
        _two(75, 82, FIVE),
        "50",
        "83",
    ),
    (
        SYSTEM,
        "memory_pressure_some_avg60",
        "memory_pressure",
        "above",
        _two(10, 20, FIVE),
        "1",
        "21",
    ),
    (
        SYSTEM,
        "io_pressure_some_avg60",
        "io_pressure",
        "above",
        _two(30, 50, TEN),
        "1",
        "51",
    ),
    (
        SYSTEM,
        "cpu_pressure_some_avg60",
        "cpu_pressure",
        "above",
        _two(30, 50, TEN),
        "1",
        "51",
    ),
    (
        "smlight",
        "zigbee_temperature",
        "chip_temperature",
        "above",
        _two(75, 85, FIVE),
        "50",
        "86",
    ),
    *(
        ("dreame_vacuum", key, key, "below", ((1, DAILY, HOUR),), "50", "0")
        for key in (
            "main_brush_left",
            "side_brush_left",
            "filter_left",
            "sensor_dirty_left",
            "wheel_dirty_left",
        )
    ),
    (
        "dreame_vacuum",
        "detergent_status",
        "detergent",
        "equal",
        ((("low_detergent",), DAILY, HOUR),),
        "normal",
        "low_detergent",
    ),
]


@pytest.mark.parametrize(
    ("integration", "translation_key", "key", "condition", "steps", "fine", "bad"),
    ROWS,
)
def test_row(
    integration: str,
    translation_key: str,
    key: str,
    condition: str,
    steps: tuple[tuple[object, Level, int], ...],
    fine: str,
    bad: str,
) -> None:
    found = value_default(_sensor(integration, translation_key))
    assert found is not None
    assert found == (key, _rule(condition, *steps))
    highest = max(level for _, level, _ in steps)
    after = timedelta(minutes=max(minutes for *_, minutes in steps))
    run = Run(found[1])
    assert run(fine).answer is Answer.OK
    assert run(bad, T0).reason == "waiting"
    assert run(bad, T0 + after - MINUTE).reason == "waiting"
    assert run(bad, T0 + after).level is highest


def test_row_backup() -> None:
    found = value_default(_sensor("backup", "last_successful_automatic_backup"))
    assert found == ("backup", _rule("older_than", (36, DAILY, 0), (72, CRITICAL, 0)))
    run = Run(found[1])
    assert run((T0 - timedelta(hours=35)).isoformat()).answer is Answer.OK
    assert run((T0 - timedelta(hours=40)).isoformat()).level is DAILY
    assert run((T0 - timedelta(hours=73)).isoformat()).level is CRITICAL


@pytest.mark.parametrize(
    "entity",
    [
        # Same key, other integration: glances has a disk_use_percent too.
        _sensor("glances", "disk_use_percent"),
        Entity("systemmonitor", "binary_sensor", None, "disk_use_percent"),
        _sensor("systemmonitor", "disk_free"),
        _sensor("systemmonitor", None),  # type: ignore[arg-type]
        _sensor("backup", "next_scheduled_automatic_backup"),
    ],
)
def test_no_row(entity: Entity) -> None:
    assert value_default(entity) is None


# --- settings of the built-in checks ----------------------------------------


def test_value_settings() -> None:
    _, disk = value_default(_sensor("systemmonitor", "disk_use_percent"))
    assert settings.value_rule(disk, Setting()) == disk
    assert settings.value_rule(disk, Setting(level="off")) is None
    # A disk above 80 % is critical: the waiting time of the critical step.
    limits = settings.limits_from({"daily": 70, "critical": 80})
    rule = settings.value_rule(disk, Setting(limits=limits))
    assert rule == _rule("above", (70, DAILY, 5), (80, CRITICAL, 5))
    # A level alone: one step, the one that holds first.
    rule = settings.value_rule(disk, Setting(level="info", urgent=True))
    assert rule == Rule("above", (Step(INFO, 85, timedelta(minutes=5)),), True)
    _, brush = value_default(_sensor("dreame_vacuum", "main_brush_left"))
    rule = settings.value_rule(
        brush, Setting(limits=settings.limits_from({"daily": 10, "critical": 2}))
    )
    assert rule == _rule("below", (10, DAILY, 60), (2, CRITICAL, 60))


@pytest.mark.parametrize(
    ("check", "setting", "key"),
    [
        ("value:nothing", Setting(level="info"), "unknown_check"),
        ("value:disk", Setting(after=timedelta(minutes=5)), "field_not_for_check"),
        ("value:disk", Setting(count=5), "field_not_for_check"),
        (
            "value:detergent",
            Setting(limits=((5.0, DAILY),)),
            "limits_not_for_check",
        ),
        (
            "value:disk",
            Setting(limits=((90.0, DAILY), (80.0, CRITICAL))),
            "steps_out_of_order",
        ),
        (
            "value:main_brush_left",
            Setting(limits=((1.0, DAILY), (5.0, CRITICAL))),
            "steps_out_of_order",
        ),
        ("value:backup", Setting(limits=((0.0, DAILY),)), "value_needs_positive"),
        ("value:backup", Setting(limits=((87601.0, DAILY),)), "value_needs_positive"),
        ("value:backup", Setting(limits=((1e11, DAILY),)), "value_needs_positive"),
        ("value:disk", Setting(limits=((float("nan"), DAILY),)), "value_needs_number"),
        ("value:disk", Setting(limits=()), "value_needs_number"),
        (
            "value:disk",
            Setting(level="daily", limits=((80.0, DAILY),)),
            "limits_and_level",
        ),
    ],
)
def test_value_settings_refused(check: str, setting: Setting, key: str) -> None:
    with pytest.raises(Invalid) as err:
        settings.validate(check, settings.SENSOR, setting)
    assert err.value.key == key


def test_value_settings_allowed() -> None:
    settings.validate("value:disk", settings.SENSOR, Setting(level="off"))
    # Hours of a backup may be more than 100 (up to 10 years), a temperature below 0.
    settings.validate(
        "value:backup",
        settings.ALL,
        Setting(limits=((48.0, DAILY), (87600.0, CRITICAL))),
    )
    settings.validate(
        "value:temperature", settings.ALL, Setting(limits=((-5.0, INFO),))
    )
    assert settings.kind("value:disk") == "value"


# --- own checks --------------------------------------------------------------


def _own(
    condition: object = "above",
    steps: list[Mapping[str, object]] | None = None,
    sensors: tuple[str, ...] = ("abc",),
    name: object = "Freezer too warm",
) -> settings.OwnCheck:
    if steps is None:
        steps = [{"value": -15, "level": "daily", "after": 10}]
    return settings.own_check(name, sensors, condition, steps)


def test_an_own_check() -> None:
    check = _own(
        steps=[
            {"value": "-10", "level": "critical", "after": 10},
            {"value": -15, "level": "daily"},
        ]
    )
    assert check == settings.OwnCheck(
        "Freezer too warm",
        ("abc",),
        _rule("above", (-15, DAILY, 0), (-10, CRITICAL, 10)),
    )
    stored = settings.own_to_json(check)
    assert stored == {
        "name": "Freezer too warm",
        "sensors": ["abc"],
        "condition": "above",
        "steps": [
            {"value": -15.0, "level": "daily", "after": 0},
            {"value": -10.0, "level": "critical", "after": 10},
        ],
        "urgent": False,
    }
    assert settings.own_from_json(stored) == check
    texts = _own("equal", [{"value": "low", "level": "info"}])
    assert texts.rule.steps == (Step(INFO, ("low",)),)
    assert settings.own_from_json(settings.own_to_json(texts)) == texts
    silent = _own(
        "not_reported",
        [{"value": 30, "level": "daily"}],
        sensors=tuple(f"s{i}" for i in range(10)),
    )
    assert len(silent.sensors) == 10


@pytest.mark.parametrize(
    ("kwargs", "key"),
    [
        ({"name": " "}, "no_name"),
        ({"name": None}, "no_name"),
        ({"condition": "between"}, "unknown_condition"),
        ({"sensors": ()}, "no_sensor"),
        ({"sensors": ("a", "b")}, "one_sensor_only"),
        (
            {
                "condition": "not_reported",
                "sensors": tuple(f"s{i}" for i in range(11)),
                "steps": [{"value": 30, "level": "daily"}],
            },
            "too_many_sensors",
        ),
        ({"steps": []}, "no_step"),
        ({"steps": ["daily"]}, "unreadable"),
        (
            {
                "condition": "on",
                "steps": [{"level": "daily"}, {"level": "critical"}],
            },
            "one_step_only",
        ),
        (
            {
                "condition": "equal",
                "steps": [
                    {"value": "a", "level": "daily"},
                    {"value": "b", "level": "critical"},
                ],
            },
            "one_step_only",
        ),
        ({"steps": [{"value": 5}]}, "step_needs_level"),
        ({"steps": [{"value": 5, "level": "off"}]}, "step_needs_level"),
        ({"steps": [{"value": 5, "level": "loud"}]}, "step_needs_level"),
        ({"steps": [{"value": 5, "level": "info", "after": -1}]}, "after_out_of_range"),
        (
            {"steps": [{"value": 5, "level": "info", "after": 20161}]},
            "after_out_of_range",
        ),
        (
            {"steps": [{"value": 5, "level": "info", "after": 10**15}]},
            "after_out_of_range",
        ),
        (
            {"steps": [{"value": 5, "level": "info", "after": -(10**15)}]},
            "after_out_of_range",
        ),
        (
            {"steps": [{"value": 5, "level": "info", "after": "5"}]},
            "after_out_of_range",
        ),
        (
            {"condition": "on", "steps": [{"value": 1, "level": "daily"}]},
            "value_not_for_condition",
        ),
        (
            {"condition": "equal", "steps": [{"level": "daily"}]},
            "value_needs_texts",
        ),
        (
            {"condition": "not_equal", "steps": [{"value": [], "level": "daily"}]},
            "value_needs_texts",
        ),
        (
            {"condition": "equal", "steps": [{"value": [1], "level": "daily"}]},
            "value_needs_texts",
        ),
        ({"steps": [{"level": "daily"}]}, "value_needs_number"),
        ({"steps": [{"value": "warm", "level": "daily"}]}, "value_needs_number"),
        ({"steps": [{"value": True, "level": "daily"}]}, "value_needs_number"),
        ({"steps": [{"value": "inf", "level": "daily"}]}, "value_needs_number"),
        ({"steps": [{"value": 10**400, "level": "daily"}]}, "value_needs_number"),
        (
            {"condition": "older_than", "steps": [{"value": 0, "level": "daily"}]},
            "value_needs_positive",
        ),
        (
            {"condition": "older_than", "steps": [{"value": 87601, "level": "daily"}]},
            "value_needs_positive",
        ),
        (
            {"condition": "older_than", "steps": [{"value": 1e11, "level": "daily"}]},
            "value_needs_positive",
        ),
        (
            {"condition": "not_reported", "steps": [{"value": -5, "level": "daily"}]},
            "value_needs_positive",
        ),
        (
            {
                "condition": "not_reported",
                "steps": [{"value": 20161, "level": "daily"}],
            },
            "value_needs_positive",
        ),
        (
            {
                "steps": [
                    {"value": 5, "level": "daily"},
                    {"value": 8, "level": "daily"},
                ]
            },
            "same_level_twice",
        ),
        (
            {
                "steps": [
                    {"value": 90, "level": "daily"},
                    {"value": 80, "level": "critical"},
                ]
            },
            "steps_out_of_order",
        ),
        (
            {
                "condition": "below",
                "steps": [
                    {"value": 1, "level": "daily"},
                    {"value": 5, "level": "critical"},
                ],
            },
            "steps_out_of_order",
        ),
        (
            {
                "condition": "older_than",
                "steps": [
                    {"value": 72, "level": "daily"},
                    {"value": 72, "level": "critical"},
                ],
            },
            "steps_out_of_order",
        ),
    ],
)
def test_own_refused(kwargs: dict[str, object], key: str) -> None:
    with pytest.raises(Invalid) as err:
        _own(**kwargs)  # type: ignore[arg-type]
    assert err.value.key == key


def test_own_checks_are_stored_and_read_back() -> None:
    found = settings.Settings()
    key = settings.own_key(found.own)
    assert settings.is_own(key)
    found.own[key] = _own()
    found.mutes[(key, None)] = T0
    data = found.to_json()
    assert data["own"][0]["check"] == key
    assert settings.from_json(data) == found
    # Unreadable ones are dropped one by one.
    data["own"].append({"check": "own:zz", "name": "x", "condition": "above"})
    data["own"].append({"check": "fault:x"} | data["own"][0] | {"check": "fault:x"})
    assert settings.from_json(data).own == found.own
    # A file without own checks stays as it was.
    assert "own" not in settings.Settings().to_json()


def test_own_checks_stay_when_their_sensor_is_deleted() -> None:
    found = settings.Settings()
    found.own["own:a1"] = _own()
    found.mutes[("own:a1", None)] = T0
    found.mutes[("dev", "own:a1")] = T0
    assert not found.forget(lambda _: True, lambda _: False)
    assert set(found.own) == {"own:a1"}
    assert found.remove_own("own:a1")
    assert found.mutes == {}
    assert not found.remove_own("own:a1")


# --- starts_after_change (#197) ---------------------------------------------


def test_newly_reached_critical_waits_full_time_after_rule_change() -> None:
    """#197: daily runs since 10:00, value rises to 92 at 10:19, critical set
    to 91 (5 min) at 10:20: no critical before 10:25."""
    t1000 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    t1019 = t1000 + timedelta(minutes=19)
    t1020 = t1000 + timedelta(minutes=20)
    t1024 = t1000 + timedelta(minutes=24)
    t1025 = t1000 + timedelta(minutes=25)

    old = _rule("above", (85, DAILY, 5))
    new = _rule("above", (85, DAILY, 5), (91, CRITICAL, 5))

    run = Run(old)
    assert run("86", t1000).reason == "waiting"
    assert run("86", t1000 + timedelta(minutes=5)).level is DAILY
    assert run("92", t1019, changed=t1019).level is DAILY

    _, fresh = evaluate(new, state="92", changed=t1019, now=t1020, since={})
    run.since = value.starts_after_change(old, new, run.since, fresh, t1020)
    run.rule = new
    assert run.since == {DAILY: t1000, CRITICAL: t1020}

    # Daily stays due with its old start; critical waits until 10:25.
    res = run("92", t1020, changed=t1019)
    assert (res.level, res.since) == (DAILY, t1000)
    assert run("92", t1024, changed=t1019).level is DAILY
    assert run("92", t1025, changed=t1019).level is CRITICAL


def test_changed_waiting_step_restarts_at_change() -> None:
    """#197: value 88 since 10:00, `above 85, after 10m` changed at 10:04 to
    `above 86, after 4m`: due at 10:08, not at 10:04."""
    t1000 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    t1004 = t1000 + timedelta(minutes=4)
    t1007 = t1000 + timedelta(minutes=7)
    t1008 = t1000 + timedelta(minutes=8)

    old = _rule("above", (85, DAILY, 10))
    new = _rule("above", (86, DAILY, 4))

    run = Run(old)
    assert run("88", t1000).reason == "waiting"

    _, fresh = evaluate(new, state="88", changed=t1000, now=t1004, since={})
    run.since = value.starts_after_change(old, new, run.since, fresh, t1004)
    run.rule = new
    assert run.since == {DAILY: t1004}

    assert run("88", t1004, changed=t1000).reason == "waiting"
    assert run("88", t1007, changed=t1000).reason == "waiting"
    res = run("88", t1008, changed=t1000)
    assert (res.level, res.since) == (DAILY, t1004)


def test_due_level_stays_due_when_another_step_changes() -> None:
    """#197: a level that is already due keeps its start when another step is
    added or changed, or when its own limit changes while still holding."""
    t1000 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    t1010 = t1000 + timedelta(minutes=10)
    old = _rule("above", (85, DAILY, 5), (90, CRITICAL, 5))

    # Both due; changing daily keeps critical due with its old start, and
    # daily keeps its old start too when still beyond 80.
    starts = {DAILY: t1000, CRITICAL: t1000 + timedelta(minutes=2)}
    new = _rule("above", (80, DAILY, 5), (90, CRITICAL, 5))
    fresh = {DAILY: t1000, CRITICAL: t1000}
    assert value.starts_after_change(old, new, starts, fresh, t1010) == starts

    # When nothing held before (`starts == {}`), a newly reached step starts
    # waiting at `now`, not at `state.last_changed`.
    assert value.starts_after_change(old, new, {}, {DAILY: t1000}, t1010) == {
        DAILY: t1010
    }

    # Changing condition starts any newly holding step at `now`, and drops
    # steps that do not hold.
    below = _rule("below", (95, DAILY, 5))
    assert value.starts_after_change(old, below, starts, {DAILY: t1000}, t1010) == {
        DAILY: t1010
    }
    assert value.starts_after_change(old, below, starts, {}, t1010) == {}
