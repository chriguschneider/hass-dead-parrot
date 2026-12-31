"""Waiting time and level of `offline` by kind of device. Pure, no Home
Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot.checks import offline
from custom_components.dead_parrot.defaults import (
    GROUP_KEYS,
    GROUPS,
    OFF,
    Default,
    Kind,
    group_of,
    offline_default,
)
from custom_components.dead_parrot.levels import Answer, CheckResult, Level

HOUR = timedelta(hours=1)
QUARTER = timedelta(minutes=15)
HALF_DAY = timedelta(hours=12)
EQUIPMENT = frozenset({"device_state"})
LOCK = frozenset({"lock"})
# docs/upstream.md, "Zigbee2MQTT device identifier": invented IEEE addresses.
Z2M_DEVICE = frozenset({("mqtt", "zigbee2mqtt_0x00124b0000000001")})
Z2M_GROUP = frozenset({("mqtt", "zigbee2mqtt_zigbee2mqtt_garden_lights")})
Z2M_BRIDGE = frozenset({("mqtt", "zigbee2mqtt_bridge_0x00124b0000000002")})

# One invented device per row of ADR-0010 section 1, and the level and
# waiting time it gets without a setting.
ROWS = [
    ("pets", Kind("surepetcare", frozenset({"sensor"})), "daily", HOUR),
    ("often_off", Kind("cast", frozenset({"media_player"})), OFF, HALF_DAY),
    ("network", Kind("unifi", translation_keys=EQUIPMENT), "critical", QUARTER),
    ("locks", Kind("nuki", LOCK), "critical", QUARTER),
    ("solar", Kind("huawei_solar"), "daily", timedelta(hours=20)),
    ("bluetooth", Kind("bthome"), "daily", HALF_DAY),
    ("matter", Kind("matter"), "daily", HALF_DAY),
    ("zwave", Kind("zwave_js"), "daily", HALF_DAY),
    ("zigbee", Kind("zha"), "daily", HALF_DAY),
    ("wifi", Kind("shelly", frozenset({"light"})), "daily", HALF_DAY),
    ("other", Kind("hue", frozenset({"light"})), "daily", HALF_DAY),
]


def test_the_table_is_the_one_of_adr_0010() -> None:
    assert GROUP_KEYS == tuple(row[0] for row in ROWS)
    assert len(set(GROUP_KEYS)) == len(GROUPS)


@pytest.mark.parametrize(("key", "kind", "level", "after"), ROWS, ids=GROUP_KEYS)
def test_every_row(key: str, kind: Kind, level: str, after: timedelta) -> None:
    group = group_of(kind)
    assert (group.key, group.level, group.after) == (key, level, after)
    expected = None if level == OFF else Default(after, Level(level))
    assert offline_default(kind) == expected


@pytest.mark.parametrize(
    ("kind", "key"),
    [
        # A cat flap with a lock entity is a pet's device.
        (Kind("surepetcare", LOCK), "pets"),
        # Switched off on purpose, even with a lock.
        (Kind("cast", LOCK), "often_off"),
        (Kind("samsungtv", LOCK), "often_off"),
        # A Zigbee radio with a lock is still network equipment.
        (Kind("smlight", LOCK), "network"),
        # A lock before the inverter, Matter, Zigbee and Wi-Fi.
        (Kind("huawei_solar", LOCK), "locks"),
        (Kind("matter", LOCK), "locks"),
        (Kind("zha", LOCK), "locks"),
        (Kind("esphome", LOCK), "locks"),
        # Only the translation key of UniFi makes network equipment; a UniFi
        # client is none.
        (Kind("shelly", translation_keys=EQUIPMENT), "wifi"),
        (Kind("unifi", frozenset({"sensor"})), "other"),
    ],
)
def test_first_match_wins(kind: Kind, key: str) -> None:
    assert group_of(kind).key == key


@pytest.mark.parametrize(
    ("identifiers", "key"),
    [
        (Z2M_DEVICE, "zigbee"),
        # The groups and the bridge of Zigbee2MQTT are no Zigbee device.
        (Z2M_GROUP, "other"),
        (Z2M_BRIDGE, "other"),
        (frozenset(), "other"),
    ],
)
def test_zigbee2mqtt_by_its_identifier(
    identifiers: frozenset[tuple[str, str]], key: str
) -> None:
    assert group_of(Kind("mqtt", identifiers=identifiers)).key == key
    # Another integration with the same identifier is not Zigbee2MQTT.
    assert group_of(Kind("hue", identifiers=identifiers)).key == "other"


# What ADR-0008 and #44 gave each kind before the groups: None is not checked.
BEFORE = [
    (Kind("surepetcare", LOCK), Default(HOUR, Level.DAILY)),
    (Kind("cast"), None),
    (Kind("wake_on_lan", LOCK), None),
    (Kind("unifi", translation_keys=EQUIPMENT), Default(QUARTER, Level.CRITICAL)),
    (Kind("shelly", LOCK), Default(QUARTER, Level.CRITICAL)),
    (Kind("huawei_solar"), Default(timedelta(hours=20), Level.DAILY)),
    (Kind("bthome"), Default(HALF_DAY, Level.DAILY)),
    (Kind("matter"), Default(HALF_DAY, Level.DAILY)),
    (Kind("zwave_js"), Default(HALF_DAY, Level.DAILY)),
    (Kind("zha"), Default(HALF_DAY, Level.DAILY)),
    (Kind("mqtt", identifiers=Z2M_DEVICE), Default(HALF_DAY, Level.DAILY)),
    (Kind("shelly", frozenset({"light"})), Default(HALF_DAY, Level.DAILY)),
    (Kind("unifi", frozenset({"sensor"})), Default(HALF_DAY, Level.DAILY)),
]


@pytest.mark.parametrize(("kind", "before"), BEFORE)
def test_without_a_setting_nothing_changes(kind: Kind, before: Default | None) -> None:
    assert offline_default(kind) == before


def test_but_a_zigbee_radio_is_network_equipment_now() -> None:
    # ADR-0010: `smlight` was daily after one hour.
    assert offline_default(Kind("smlight")) == Default(QUARTER, Level.CRITICAL)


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
