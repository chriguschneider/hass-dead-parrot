"""Settings per sensor, device and all, and mutes (#50). Pure Python."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from custom_components.dead_parrot import settings
from custom_components.dead_parrot.checks import battery, dropouts
from custom_components.dead_parrot.defaults import OTHER_GROUP, UNSET, Default, Fault
from custom_components.dead_parrot.levels import (
    Answer,
    CheckResult,
    Level,
    house_entry,
    is_affected,
    is_muted,
)
from custom_components.dead_parrot.settings import (
    ALL,
    DEVICE,
    OFF,
    SENSOR,
    Invalid,
    Key,
    Setting,
    Settings,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
FAULT = "fault:problem"

# One value per scope for every field: (all, device, sensor).
VALUES = {
    "level": ("info", "daily", "critical"),
    "after": (timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=3)),
    "limits": (
        ((40.0, Level.INFO),),
        ((20.0, Level.DAILY),),
        ((5.0, Level.CRITICAL),),
    ),
    "count": (2, 3, 4),
    "urgent": (False, True, False),
}


def test_move_hands_settings_and_mutes_to_the_new_main_id() -> None:
    """#59: a setting the new id already has stays."""
    found = Settings(
        checks={
            Key("offline", DEVICE, "old"): Setting(level="info"),
            Key("battery", DEVICE, "old"): Setting(level="daily"),
            Key("battery", DEVICE, "new"): Setting(level="critical"),
            Key("offline", ALL): Setting(level="daily"),
        },
        mutes={("old", None): NOW, ("old", FAULT): NOW, ("other", None): NOW},
    )
    assert found.move("old", "new") is True
    assert found.checks == {
        Key("offline", DEVICE, "new"): Setting(level="info"),
        Key("battery", DEVICE, "new"): Setting(level="critical"),
        Key("offline", ALL): Setting(level="daily"),
    }
    assert set(found.mutes) == {("new", None), ("new", FAULT), ("other", None)}
    assert found.move("old", "new") is False


def _settings(name: str, scopes: str) -> Settings:
    """`name` set on the scopes in `scopes` (`a`, `d`, `s`)."""
    found = Settings()
    for letter, scope, key_id, value in zip(
        "ads", (ALL, DEVICE, SENSOR), (None, "dev", "sen"), VALUES[name], strict=True
    ):
        if letter in scopes:
            found.checks[Key(FAULT, scope, key_id)] = Setting(**{name: value})
    return found


@pytest.mark.parametrize("name", list(VALUES))
def test_order_per_field(name: str) -> None:
    on_all, on_device, on_sensor = VALUES[name]
    for scopes, expected in (
        ("", None),
        ("a", on_all),
        ("ad", on_device),
        ("ds", on_sensor),
        ("ads", on_sensor),
        ("as", on_sensor),
    ):
        found = _settings(name, scopes)
        assert getattr(found.resolve(FAULT, "dev", "sen"), name) == expected
        # Another device and its sensor see only what is set for all.
        assert getattr(found.resolve(FAULT, "other", "x"), name) == (
            on_all if "a" in scopes else None
        )
        assert found.adjusted(FAULT, "dev", "sen") is bool(scopes)


def test_each_field_on_its_own() -> None:
    found = Settings(
        {
            Key("offline", ALL): Setting(level="critical"),
            Key("offline", DEVICE, "dev"): Setting(after=timedelta(days=2)),
        }
    )
    resolved = found.resolve("offline", "dev")
    assert resolved == Setting(level="critical", after=timedelta(days=2))
    rule = settings.offline_rule(OTHER_GROUP.default, resolved)
    assert rule == Default(timedelta(days=2), Level.CRITICAL)


@pytest.mark.parametrize("off_at", [ALL, DEVICE, SENSOR])
def test_off_on_each_scope_and_on_again_below_it(off_at: str) -> None:
    ids = {ALL: None, DEVICE: "dev", SENSOR: "sen"}
    found = Settings({Key(FAULT, off_at, ids[off_at]): Setting(level=OFF)})
    default = Fault(Level.DAILY, timedelta(minutes=5))
    assert settings.fault_rule(default, found.resolve(FAULT, "dev", "sen")) is None
    # A more specific scope switches it on again.
    more = {ALL: DEVICE, DEVICE: SENSOR}.get(off_at)
    if more is None:
        return
    found.checks[Key(FAULT, more, ids[more])] = Setting(level="info")
    rule = settings.fault_rule(default, found.resolve(FAULT, "dev", "sen"))
    assert rule is not None
    assert rule.level is Level.INFO
    assert rule.after == timedelta(minutes=5)


def test_offline_off_and_on_for_a_device_not_checked_by_default() -> None:
    assert settings.offline_rule(OTHER_GROUP.default, Setting(level=OFF)) is None
    assert settings.offline_rule(None, Setting()) is None
    assert settings.offline_rule(None, Setting(after=timedelta(hours=1))) is None
    assert settings.offline_rule(None, Setting(level="info")) == Default(
        timedelta(hours=12), Level.INFO
    )
    assert settings.offline_rule(
        None, Setting(level="critical", after=timedelta(0))
    ) == Default(timedelta(0), Level.CRITICAL)


def _offline(found: Settings, default: Default | None) -> Default | None:
    return settings.offline_rule(
        default,
        found.resolve("offline", "dev"),
        quick=found.quick("offline", "dev"),
    )


@pytest.mark.parametrize(
    ("default_after", "expected"),
    [
        (timedelta(hours=12), timedelta(minutes=15)),
        (timedelta(hours=1), timedelta(minutes=15)),
        (timedelta(minutes=5), timedelta(minutes=5)),
    ],
)
@pytest.mark.parametrize("scope", [DEVICE, ALL])
def test_critical_is_quick(
    scope: str, default_after: timedelta, expected: timedelta
) -> None:
    """ADR-0010 section 4: at most 15 minutes, never longer than before."""
    key_id = None if scope == ALL else "dev"
    found = Settings({Key("offline", scope, key_id): Setting(level="critical")})
    default = Default(default_after, Level.DAILY)
    assert _offline(found, default) == Default(expected, Level.CRITICAL)
    # Not checked by default: 12 hours, made quick too.
    assert _offline(found, None) == Default(timedelta(minutes=15), Level.CRITICAL)


def test_a_waiting_time_of_its_own_wins() -> None:
    other = Default(timedelta(hours=12), Level.DAILY)
    own = Setting(level="critical", after=timedelta(hours=2))
    found = Settings({Key("offline", DEVICE, "dev"): own})
    assert _offline(found, other) == Default(timedelta(hours=2), Level.CRITICAL)
    # A waiting time on the device wins over `critical` for all.
    found = Settings(
        {
            Key("offline", ALL): Setting(level="critical"),
            Key("offline", DEVICE, "dev"): Setting(after=timedelta(hours=3)),
        }
    )
    assert _offline(found, other) == Default(timedelta(hours=3), Level.CRITICAL)
    # One for all below `critical` on the device is capped.
    found = Settings(
        {
            Key("offline", ALL): Setting(after=timedelta(hours=3)),
            Key("offline", DEVICE, "dev"): Setting(level="critical"),
        }
    )
    assert _offline(found, other) == Default(timedelta(minutes=15), Level.CRITICAL)
    found.checks[Key("offline", ALL)] = Setting(after=timedelta(minutes=4))
    assert _offline(found, other) == Default(timedelta(minutes=4), Level.CRITICAL)


def test_another_level_on_the_device_is_not_quick() -> None:
    """The cap belongs to the level that applies."""
    found = Settings(
        {
            Key("offline", ALL): Setting(level="critical"),
            Key("offline", DEVICE, "dev"): Setting(level="daily"),
        }
    )
    other = Default(timedelta(hours=12), Level.DAILY)
    assert _offline(found, other) == other
    # A default that is critical already keeps its own time.
    network = Default(timedelta(minutes=15), Level.CRITICAL)
    assert _offline(Settings(), network) == network
    assert _offline(found, Default(timedelta(hours=1), Level.CRITICAL)) == Default(
        timedelta(hours=1), Level.DAILY
    )


def test_reset_fields_keeps_the_others() -> None:
    key = Key("offline", DEVICE, "dev")
    found = Settings(
        {key: Setting(level="critical", after=timedelta(hours=1), urgent=True)}
    )
    assert found.reset_fields(key, "level", "after") is True
    assert found.checks[key] == Setting(urgent=True)
    assert found.reset_fields(key, "level", "after") is False
    assert found.reset_fields(key, "urgent") is True
    assert key not in found.checks


def test_unset_fault_that_gets_a_level() -> None:
    assert settings.fault_rule(UNSET, Setting()) is UNSET
    assert settings.fault_rule(UNSET, Setting(after=timedelta(hours=1))) is UNSET
    rule = settings.fault_rule(UNSET, Setting(level="daily"))
    assert rule == Fault(Level.DAILY, timedelta(minutes=5))
    rule = settings.fault_rule(UNSET, Setting(level="critical", urgent=True))
    assert rule is not None and rule.urgent
    rule = settings.fault_rule(UNSET, Setting(level="info", after=timedelta(0)))
    assert rule is not None and rule.after == timedelta(0)


def test_battery_rules() -> None:
    assert settings.battery_rule(Setting()) == battery.Rule()
    assert settings.battery_rule(Setting(level=OFF)) is None
    limits = settings.limits_from({"info": 40, "daily": 20})
    rule = settings.battery_rule(Setting(limits=limits))
    assert rule is not None
    assert [battery.level(v, None, rule.steps) for v in (50, 39, 19, 5)] == [
        None,
        Level.INFO,
        Level.DAILY,
        Level.DAILY,
    ]
    # A level that is missing is not used.
    rule = settings.battery_rule(Setting(limits=settings.limits_from({"daily": 20})))
    assert rule is not None
    assert battery.level(25, None, rule.steps) is None
    # `level` sets the level of every step, also of a binary source.
    rule = settings.battery_rule(Setting(level="critical"))
    assert rule is not None
    assert battery.level(25, None, rule.steps) is Level.CRITICAL
    assert battery.check(value=None, low=True, last=None, offline=False, rule=rule) == (
        CheckResult(Answer.PROBLEM, Level.CRITICAL, battery.LOW)
    )


def test_dropouts_rules() -> None:
    assert settings.dropouts_rule(Setting()) == dropouts.Rule()
    assert settings.dropouts_rule(Setting(level=OFF)) is None
    rule = settings.dropouts_rule(Setting(count=2, level="daily"))
    assert rule == dropouts.Rule(2, Level.DAILY)
    moments = [NOW - timedelta(minutes=30), NOW]
    assert dropouts.problem_since(moments, None, NOW) is None
    assert dropouts.problem_since(moments, None, NOW, 2) == moments[0]


@pytest.mark.parametrize(
    ("check", "scope", "setting", "key"),
    [
        ("silent", ALL, Setting(level="daily"), "unknown_check"),
        ("fault:", ALL, Setting(level="daily"), "unknown_check"),
        ("fault:a:b", ALL, Setting(level="daily"), "unknown_check"),
        ("offline", SENSOR, Setting(level="daily"), "sensor_only_for_fault"),
        ("battery", ALL, Setting(after=timedelta(0)), "field_not_for_check"),
        ("offline", ALL, Setting(count=3), "field_not_for_check"),
        ("dropouts", ALL, Setting(after=timedelta(0)), "field_not_for_check"),
        ("signal", ALL, Setting(level="info"), "signal_only_off"),
        ("signal", ALL, Setting(urgent=True), "field_not_for_check"),
        ("offline", ALL, Setting(level="soon"), "unknown_level"),
        ("offline", ALL, Setting(after=timedelta(days=15)), "after_out_of_range"),
        ("dropouts", ALL, Setting(count=1), "count_out_of_range"),
        ("battery", ALL, Setting(limits=((0.0, Level.INFO),)), "limits_out_of_range"),
        ("battery", ALL, Setting(limits=()), "limits_out_of_range"),
        (
            "battery",
            ALL,
            Setting(level="daily", limits=((20.0, Level.INFO),)),
            "limits_and_level",
        ),
    ],
)
def test_refused(check: str, scope: str, setting: Setting, key: str) -> None:
    with pytest.raises(Invalid) as err:
        settings.validate(check, scope, setting)
    assert err.value.key == key


def test_allowed() -> None:
    settings.validate("signal", DEVICE, Setting(level=OFF))
    settings.validate("battery", ALL, Setting(level=OFF, limits=((20.0, Level.INFO),)))
    settings.validate(FAULT, SENSOR, Setting(level="info", after=timedelta(days=14)))
    settings.validate("dropouts", ALL, Setting(count=100, urgent=True))


def test_with_fields_replaces_only_the_fields_given() -> None:
    key = Key("offline", DEVICE, "dev")
    found = Settings({key: Setting(level="info", after=timedelta(hours=1))})
    changed = found.with_fields(key, Setting(after=timedelta(hours=2)))
    assert changed.checks[key] == Setting(level="info", after=timedelta(hours=2))
    # The original is left as it was until the change is taken.
    assert found.checks[key].after == timedelta(hours=1)
    with pytest.raises(Invalid):
        found.with_fields(key, Setting(count=3))
    assert changed.reset(key)
    assert not changed.reset(key)


def test_mutes() -> None:
    found = Settings()
    with pytest.raises(Invalid) as err:
        found.mute("dev", None, NOW, NOW)
    assert err.value.key == "in_the_past"
    found.mute("dev", "battery", NOW + timedelta(days=2), NOW)
    found.mute("dev", None, NOW + timedelta(days=1), NOW)
    assert found.muted_until("dev", "battery", NOW) == NOW + timedelta(days=2)
    assert found.muted_until("dev", "offline", NOW) == NOW + timedelta(days=1)
    assert found.muted_until("dev", None, NOW) == NOW + timedelta(days=1)
    assert found.muted_until("other", None, NOW) is None
    later = NOW + timedelta(days=1)
    assert found.muted_until("dev", "offline", later) is None
    assert found.expire(later) == {"dev"}
    assert list(found.mutes) == [("dev", "battery")]
    assert found.unmute("dev", None)
    assert not found.mutes


def test_forget_deleted_devices_and_sensors() -> None:
    found = Settings(
        {
            Key("offline", ALL): Setting(level="info"),
            Key("offline", DEVICE, "gone"): Setting(level="info"),
            Key("offline", DEVICE, "kept"): Setting(level="info"),
            Key(FAULT, SENSOR, "gone_sensor"): Setting(level="info"),
        },
        {("gone", None): NOW, ("kept", None): NOW},
    )
    assert found.forget(lambda d: d == "kept", lambda s: False)
    assert set(found.checks) == {
        Key("offline", ALL),
        Key("offline", DEVICE, "kept"),
    }
    assert list(found.mutes) == [("kept", None)]
    assert not found.forget(lambda d: d == "kept", lambda s: False)


def test_json_round_trip() -> None:
    found = Settings(
        {
            Key("battery", ALL): Setting(
                limits=settings.limits_from({"daily": 20, "info": 40})
            ),
            Key("offline", DEVICE, "dev"): Setting(
                level="info", after=timedelta(days=2), urgent=True
            ),
            Key(FAULT, SENSOR, "sen"): Setting(level="daily"),
            Key("dropouts", ALL): Setting(count=3),
        },
        {("dev", None): NOW, ("dev", "battery"): NOW + timedelta(days=1)},
    )
    data = found.to_json()
    assert {"check": "battery", "scope": "all", "id": None} | {
        "limits": {"daily": 20.0, "info": 40.0}
    } in data["checks"]
    assert settings.from_json(data) == found


def test_unreadable_parts_are_dropped_one_by_one(caplog) -> None:
    good = {"check": "offline", "scope": "all", "id": None, "level": "info"}
    data = {
        "checks": [
            good,
            "not a setting",
            {"check": "offline", "scope": "all", "id": None},
            {"check": "offline", "scope": "device", "id": None, "level": "info"},
            {"check": "offline", "scope": "all", "id": "x", "level": "info"},
            {"check": "battery", "scope": "all", "id": None, "after": 5},
            {"check": "battery", "scope": "all", "id": None, "limits": {"x": 1}},
            {"check": "offline", "scope": "all", "id": None, "after": "soon"},
            {"check": "offline", "scope": "all", "id": None, "after": 10**15},
            {
                "check": "value:backup",
                "scope": "all",
                "id": None,
                "limits": {"daily": 1e11},
            },
            {
                "check": "value:disk",
                "scope": "all",
                "id": None,
                "limits": {"daily": 10**400},
            },
            {"check": "offline", "scope": "planet", "id": None, "level": "info"},
            {"scope": "all", "level": "info"},
        ],
        "mutes": [
            {"device": "dev", "check": None, "until": NOW.isoformat()},
            {"device": "dev", "check": None, "until": "tomorrow"},
            {"device": "dev", "check": None, "until": "2026-12-10T12:00:00"},
            {"device": 3, "check": None, "until": NOW.isoformat()},
        ],
    }
    with caplog.at_level(logging.WARNING):
        found = settings.from_json(data)
    assert found.checks == {Key("offline", ALL): Setting(level="info")}
    assert found.mutes == {("dev", None): NOW}
    assert caplog.text.count("Dropping an unreadable") == 15
    assert settings.from_json(None) == Settings()
    assert settings.from_json({"checks": "x", "mutes": 3}) == Settings()


def test_setting_from_json_refuses_overflow() -> None:
    """#197: huge stored numbers raise `Invalid`, never `OverflowError`."""
    for raw in (
        {"after": 10**15},
        {"after": -(10**15)},
        {"limits": {"daily": 10**400}},
    ):
        with pytest.raises(Invalid) as err:
            settings.setting_from_json(raw)
        assert err.value.key == "unreadable"


def test_imports_nothing_from_home_assistant() -> None:
    assert "homeassistant" not in Path(settings.__file__).read_text(encoding="utf-8")


def _problem(level: Level, **kwargs) -> CheckResult:
    return CheckResult(Answer.PROBLEM, level, "x", **kwargs)


def test_muted_problems_count_in_no_level() -> None:
    critical = _problem(Level.CRITICAL)
    muted = _problem(Level.CRITICAL, muted_until=NOW)
    ok = CheckResult(Answer.OK)
    assert house_entry([critical, ok]) is Level.CRITICAL
    # All problems muted: counted in `muted`, under no level.
    assert house_entry([muted, ok]) is None
    assert is_muted([muted, ok])
    assert not is_affected([muted, ok])
    # One check muted, the other still counts.
    assert house_entry([muted, _problem(Level.INFO)]) is Level.INFO
    # A muted check without a problem changes nothing.
    assert house_entry([CheckResult(Answer.OK, muted_until=NOW)]) is Answer.OK
    assert not is_muted([CheckResult(Answer.OK, muted_until=NOW)])
    explained = _problem(Level.INFO, cause="ap")
    assert house_entry([explained, muted]) is None
    assert is_affected([explained, muted])


def test_an_edited_own_check_keeps_its_starts_only_for_the_same_measure() -> None:
    steps = [
        {"value": 5, "level": "daily", "after": 10},
        {"value": 10, "level": "critical", "after": 0},
    ]
    old = settings.own_check("Too warm", ["a"], "above", steps)
    starts = {Level.DAILY: NOW, Level.CRITICAL: NOW + timedelta(minutes=1)}

    def edited(
        at: datetime = NOW, fresh: dict[Level, datetime] | None = None, **more
    ) -> dict[Level, datetime]:
        given = {"name": "Too warm", "sensors": ["a"], "condition": "above"}
        given |= {"steps": steps} | more
        new = settings.own_check(
            given["name"],
            given["sensors"],
            given["condition"],
            given["steps"],
            given.get("urgent", False),
        )
        return settings.starts_after_edit(old, new, starts, fresh or {}, at)

    assert edited(name="Warm", urgent=True) == starts
    # A step's level and waiting time change, its start stays with it.
    assert edited(
        steps=[
            {"value": 5, "level": "info", "after": 30},
            {"value": 10, "level": "critical", "after": 0},
        ]
    ) == {Level.INFO: NOW, Level.CRITICAL: NOW + timedelta(minutes=1)}
    assert edited(sensors=["b"]) == {}
    assert edited(condition="older_than") == {}
    # A new value while only waiting: that step starts again at the change
    # (#56, #197), the others keep their start.
    eleven = [steps[0], {**steps[1], "value": 11}]
    assert edited(steps=eleven, fresh={Level.CRITICAL: NOW}) == {
        Level.DAILY: NOW,
        Level.CRITICAL: NOW,
    }
    assert edited(steps=steps[:1]) == {Level.DAILY: NOW}
    # A new value while the problem runs: it goes on with its old start when
    # the value is beyond the new one too, else it is over (#60).
    later = NOW + timedelta(minutes=2)
    assert edited(later, {Level.CRITICAL: later}, steps=eleven) == starts
    assert edited(later, steps=eleven) == {Level.DAILY: NOW}
