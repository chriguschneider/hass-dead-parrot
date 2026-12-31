"""The scope `group` and what the page of a group shows (ADR-0010 section 3).
Pure, no Home Assistant."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.dead_parrot import groups, settings
from custom_components.dead_parrot.defaults import GROUP_BY_KEY
from custom_components.dead_parrot.settings import (
    ALL,
    DEVICE,
    GROUP,
    OFF,
    SENSOR,
    Invalid,
    Key,
    Setting,
    Settings,
)

MINUTES = timedelta(minutes=1)


def test_sensor_device_group_all_each_field_on_its_own() -> None:
    found = Settings(
        {
            Key("offline", ALL): Setting(level="info", after=300 * MINUTES),
            Key("offline", GROUP, "g"): Setting(level="critical"),
            Key("offline", DEVICE, "dev"): Setting(after=30 * MINUTES),
        }
    )
    assert found.resolve("offline", "dev", group_id="g") == Setting(
        level="critical", after=30 * MINUTES
    )
    # Another group: all devices.
    assert found.resolve("offline", "dev", group_id="h") == Setting(
        level="info", after=30 * MINUTES
    )
    # The group alone, as its page shows it.
    assert found.resolve("offline", None, group_id="g") == Setting(
        level="critical", after=300 * MINUTES
    )
    assert found.adjusted("offline", "other", group_id="g")
    assert not Settings().adjusted("offline", "other", group_id="g")


def test_critical_for_a_group_is_quick() -> None:
    found = Settings({Key("offline", GROUP, "g"): Setting(level="critical")})
    assert found.quick("offline", "dev", group_id="g")
    # An `after` of the device, or of the group, wins.
    found.checks[Key("offline", DEVICE, "dev")] = Setting(after=60 * MINUTES)
    assert not found.quick("offline", "dev", group_id="g")
    found = Settings(
        {Key("offline", GROUP, "g"): Setting(level="critical", after=60 * MINUTES)}
    )
    assert not found.quick("offline", "dev", group_id="g")
    # Critical for all, an `after` of the group: the group wins.
    found = Settings(
        {
            Key("offline", ALL): Setting(level="critical"),
            Key("offline", GROUP, "g"): Setting(after=60 * MINUTES),
        }
    )
    assert not found.quick("offline", "dev", group_id="g")
    assert found.quick("offline", "dev", group_id="h")


def test_only_offline_for_a_group() -> None:
    settings.validate("offline", GROUP, Setting(level="info", after=MINUTES))
    for check in ("battery", "dropouts", "signal"):
        with pytest.raises(Invalid) as err:
            settings.validate(check, GROUP, Setting(level=OFF))
        assert err.value.key == "group_only_for_offline"


def test_stored_and_read_again_and_forgotten_with_the_group() -> None:
    found = Settings(
        {
            Key("offline", GROUP, "g"): Setting(level="critical"),
            Key("offline", GROUP, "gone"): Setting(after=MINUTES),
            Key("offline", DEVICE, "dev"): Setting(level="info"),
        }
    )
    data = found.to_json()
    assert {"check": "offline", "scope": "group", "id": "g", "level": "critical"} in (
        data["checks"]
    )
    assert settings.from_json(data) == found
    # A group needs an id, and only `offline`.
    broken = {
        "checks": [
            {"check": "offline", "scope": "group", "id": None, "level": "info"},
            {"check": "battery", "scope": "group", "id": "g", "level": "info"},
        ]
    }
    assert settings.from_json(broken).checks == {}

    # Without a way to tell, groups stay; with one, the deleted one goes.
    assert not found.forget(lambda _: True, lambda _: True)
    assert found.forget(lambda _: True, lambda _: True, lambda g: g == "g")
    assert set(found.checks) == {
        Key("offline", GROUP, "g"),
        Key("offline", DEVICE, "dev"),
    }


def test_the_default_of_a_device_is_the_level_of_its_group() -> None:
    often_off = GROUP_BY_KEY["often_off"]
    locks = GROUP_BY_KEY["locks"]
    found = Settings()
    assert found.offline_default(locks.default, "g", locks.after) == "critical"
    assert found.offline_default(often_off.default, "g", often_off.after) == OFF
    found.checks[Key("offline", GROUP, "g")] = Setting(level="daily")
    assert found.offline_default(often_off.default, "g", often_off.after) == "daily"
    assert found.offline_default(locks.default, "h", locks.after) == "critical"
    # A device not checked by default waits as long as its group once on.
    assert settings.offline_rule(
        None, Setting(level="info"), after=GROUP_BY_KEY["pets"].after
    ) == settings.Default(timedelta(hours=1), settings.Level.INFO)


def test_the_page_of_a_group() -> None:
    locks = GROUP_BY_KEY["locks"]
    other = GROUP_BY_KEY["other"]
    found = Settings()
    offline = groups.Offline
    assert groups.offline_of(locks, found, "g") == offline("critical", 15 * MINUTES)
    assert groups.offline_of(other, found, "g") == offline("daily", 720 * MINUTES)
    # Critical for all devices: quick for every group without a time of its own.
    found.checks[Key("offline", ALL)] = Setting(level="critical")
    assert groups.offline_of(other, found, "g") == groups.Offline(
        "critical", 15 * MINUTES
    )
    found.checks[Key("offline", GROUP, "g")] = Setting(level="info", after=MINUTES)
    assert groups.offline_of(other, found, "g") == groups.Offline("info", MINUTES)
    # Without its own setting: what the default option names.
    assert groups.offline_of(other, found, None).level == "critical"
    # A sensor scope never reaches a group.
    found.checks[Key("fault:problem", SENSOR, "s")] = Setting(level=OFF)
    assert groups.offline_of(other, found, "g").level == "info"


def test_which_groups_get_a_subentry() -> None:
    assert groups.missing(["other", "locks", "locks", "pets"], ["locks"]) == [
        "pets",
        "other",
    ]
    assert groups.missing([], []) == []
    assert set(groups.TITLES) == set(GROUP_BY_KEY)
