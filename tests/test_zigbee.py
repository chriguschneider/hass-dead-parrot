"""Zigbee link quality: learned and shown, never a problem yet (#87).

ADR-0003, amendment 2026-12-31. Zigbee history exists only since 2026-12-30,
too short for a fixture; the series here only prove what is read and shown,
not a rule. Time is frozen; every check is run by hand.
"""

from __future__ import annotations

import itertools
from datetime import datetime, timedelta

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import sources
from custom_components.dead_parrot.checks import signal
from custom_components.dead_parrot.const import DOMAIN, RADIO_ZIGBEE
from custom_components.dead_parrot.levels import Answer

from .helpers import add_signal_sensor, import_means, mark_loaded
from .test_health import (
    HOUSE,
    _check_at,
    _health_id,
    _setup,
    _unmark_sources,  # noqa: F401  (autouse fixture)
)

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())
_ieee = itertools.count(1)
INCIDENTS = "sensor.dead_parrot_incidents"
EVENT = "event.dead_parrot_incident"


def _zigbee_sensor(
    hass: HomeAssistant,
    name: str,
    usual: float,
    now: float,
    *,
    disabled_by: er.RegistryEntryDisabler | None = None,
) -> er.RegistryEntry:
    """The `lqi` sensor of a Zigbee2MQTT device (docs/upstream.md).

    30 days one below, at and above `usual` in turn, so the spread is not 0;
    today's hours and the value now at `now`.
    """
    entry = add_signal_sensor(
        hass,
        name,
        platform="mqtt",
        connection=None,
        unit="lqi",
        device_class=None,
        disabled_by=disabled_by,
        identifier=f"zigbee2mqtt_0x00158d00{next(_ieee):08x}",
    )
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, str(now))
    import_means(
        hass,
        entry.entity_id,
        [
            (T0.replace(hour=3) - timedelta(days=d), usual + d % 3 - 1)
            for d in range(1, 31)
        ]
        + [(T0.replace(hour=h), now) for h in range(T0.hour)],
        unit="lqi",
    )
    return entry


async def _get_devices(hass: HomeAssistant) -> list[dict]:
    response = await hass.services.async_call(
        DOMAIN, "get_devices", {}, blocking=True, return_response=True
    )
    return response["devices"]


def _no_dbm(hass: HomeAssistant, *entity_ids: str) -> None:
    for entity_id in entity_ids:
        assert "dBm" not in str(hass.states.get(entity_id).as_dict())


async def test_a_drop_opens_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _zigbee_sensor(hass, "zigbee_drop_1", 200.0, 10.0)
    events: list = []
    hass.bus.async_listen(f"{DOMAIN}_incident", events.append)
    coordinator = await _setup(hass, config_entry)
    for minutes in (5, 65, 125):
        await _check_at(hass, config_entry, freezer, minutes)

    check = coordinator.data[sensor.id]
    assert check.radio == RADIO_ZIGBEE
    assert sources.async_discover(hass)[sensor.id].statistic_id == sensor.entity_id
    # Usual level and spread as for the other radios: the median of the days,
    # 1.4826 x their median absolute deviation (ADR-0003).
    assert check.result.usual == 200.0
    assert check.result.spread == pytest.approx(1.4826)
    assert check.current == 10.0
    assert check.status == "learning"
    assert check.better_since is None
    assert coordinator.incidents.incidents == []
    assert events == []
    assert hass.states.get(EVENT).attributes.get("event_type") is None
    assert hass.states.get(INCIDENTS).state == "0"

    health = hass.states.get(_health_id(hass, sensor))
    assert health.attributes["checks"]["signal"] == {
        "answer": "unknown",
        "level": None,
        "reason": "learning_rule",
        "value": 10.0,
        "since": None,
    }
    # Its only unknown is the link quality: the device is still `ok`.
    assert health.state == "ok"
    assert hass.states.get(HOUSE).state == "ok"

    (device,) = await _get_devices(hass)
    assert device["health"] == "ok"
    assert device["signal"] == {
        "radio": "zigbee",
        "entity": sensor.entity_id,
        "usual": 200.0,
        "spread": 1.5,
        "current": 10.0,
        "unit": "lqi",
        "status": "learning",
    }
    _no_dbm(hass, health.entity_id, INCIDENTS, HOUSE)


async def test_no_better_than_usual(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _zigbee_sensor(hass, "zigbee_better_1", 10.0, 200.0)
    coordinator = await _setup(hass, config_entry)
    await _check_at(hass, config_entry, freezer, 5)

    assert coordinator.data[sensor.id].better_since is None
    assert hass.states.get(INCIDENTS).attributes["better"] == []


async def test_gone_opens_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _zigbee_sensor(hass, "zigbee_gone_1", 200.0, 200.0)
    coordinator = await _setup(hass, config_entry)
    await _check_at(hass, config_entry, freezer, 15)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    for minutes in (20, 30, 90):
        await _check_at(hass, config_entry, freezer, minutes)

    assert coordinator.data[sensor.id].status == "learning"
    assert coordinator.incidents.incidents == []


async def test_disabled_sensor_has_no_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Zigbee2MQTT ships the sensor disabled; nothing is enabled for it."""
    freezer.move_to(T0)
    sensor = _zigbee_sensor(
        hass,
        "zigbee_off_1",
        200.0,
        200.0,
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )
    coordinator = await _setup(hass, config_entry)

    assert sensor.id not in coordinator.data
    assert sensor.device_id not in coordinator.signal_devices
    assert er.async_get(hass).async_get(sensor.entity_id).disabled_by is not None


async def test_only_mqtt_in_lqi(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Told by platform and unit, never by the entity id."""
    freezer.move_to(T0)
    other_unit = add_signal_sensor(
        hass,
        "linkquality_1",
        platform="mqtt",
        connection=None,
        unit="%",
        device_class=None,
    )
    other_platform = add_signal_sensor(
        hass,
        "linkquality_2",
        platform="zha",
        connection=None,
        unit="lqi",
        device_class=None,
    )
    coordinator = await _setup(hass, config_entry)

    assert other_unit.id not in coordinator.data
    assert other_platform.id not in coordinator.data


async def test_group_and_other_mqtt_device_are_left_out(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """An `lqi` sensor counts on a `zigbee2mqtt_0x…` device only."""
    freezer.move_to(T0)
    ids = {
        "group": "zigbee2mqtt_garden_group_0x0001",
        "bridge": "zigbee2mqtt_bridge_0x00158d0001",
        "other": "tasmota_AABBCC",
        "plain": "zigbee2mqtt",
    }
    left_out = [
        add_signal_sensor(
            hass,
            f"lqi_{kind}",
            platform="mqtt",
            connection=None,
            unit="lqi",
            device_class=None,
            identifier=ident,
        )
        for kind, ident in ids.items()
    ]
    device = _zigbee_sensor(hass, "zigbee_ok_1", 200.0, 200.0)
    coordinator = await _setup(hass, config_entry)

    for entry in left_out:
        assert entry.id not in coordinator.data
        assert entry.device_id not in coordinator.signal_devices
    assert device.id in coordinator.data


def test_check_is_unknown_whatever_the_value() -> None:
    for value in (0.0, -90.0, 255.0, None):
        result = signal.check(
            learning=False,
            current=value,
            mean_24h=value,
            weaker_since=None,
            shared=False,
            rule_learning=True,
        )
        assert result.answer is Answer.UNKNOWN
        assert result.level is None
        assert result.reason == signal.LEARNING_RULE
        assert result.value == value
