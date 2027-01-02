"""Damaged stored files: setup works, only the bad entry is left out (#63).

Every store is fed what a damaged or hand-edited file can hold: data that is
no object, values of the wrong type, a time without a zone and a level that
does not exist. Each case also has a good entry next to the bad one, which
must survive.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import incidents
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.settings import ALL, Key, Setting
from custom_components.dead_parrot.store import (
    DEVICES_KEY,
    MESSAGES_KEY,
    SETTINGS_KEY,
    STORAGE_KEY,
    DeviceStore,
    IncidentStore,
    MessagesStore,
    SettingsStore,
)

from .helpers import add_signal_sensor

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())
AWARE = T0.isoformat()
NAIVE = "2026-12-10T12:00:00"


def _incident(id_: str, device: str, start: Any = AWARE) -> dict[str, Any]:
    return {
        "id": id_,
        "radio": "wifi",
        "start": start,
        "shared": False,
        "last_joined": None,
        "last_grown": None,
        "grown_pending": False,
        "members": {
            device: {
                "kind": incidents.GONE,
                "start": start,
                "end": None,
                "normal_since": None,
            }
        },
    }


def _incidents(*stored: Any) -> dict[str, Any]:
    return {
        "version": incidents.STORAGE_VERSION,
        "next_id": 3,
        "incidents": list(stored),
    }


def _problem(device: str, **more: Any) -> dict[str, Any]:
    return {"device": device, "check": "offline", "level": "critical"} | more


async def _incident_ids(hass: HomeAssistant) -> Any:
    state, accepted = await IncidentStore(hass).async_load()
    return [i.id for i in state.incidents], sorted(accepted)


async def _device_records(hass: HomeAssistant) -> Any:
    records = await DeviceStore(hass).async_load()
    return (
        records.first_run,
        sorted(records.offline_since),
        records.battery,
        sorted(records.access_point),
    )


async def _settings(hass: HomeAssistant) -> Any:
    found = await SettingsStore(hass).async_load()
    return found.checks, sorted(found.mutes)


async def _messages(hass: HomeAssistant) -> Any:
    state = await MessagesStore(hass).async_load()
    return sorted(state.sent), sorted(state.summarized), state.summary_day


Read = Callable[[HomeAssistant], Awaitable[Any]]

CASES: list[Any] = [
    # The incidents and accepted moments.
    pytest.param(
        STORAGE_KEY,
        ["not", "an", "object"],
        _incident_ids,
        ([], []),
        id="incidents-not-a-dict",
    ),
    pytest.param(
        STORAGE_KEY,
        {
            "incidents": _incidents(
                _incident("1", "good"),
                _incident("2", "bad") | {"members": ["bad"]},
            ),
            "accepted": {"good": AWARE, "bad": 3},
        },
        _incident_ids,
        (["1"], ["good"]),
        id="incidents-wrong-types",
    ),
    pytest.param(
        STORAGE_KEY,
        {
            "incidents": _incidents(
                _incident("1", "good"), _incident("2", "bad", NAIVE)
            ),
            "accepted": {"good": AWARE, "bad": NAIVE},
        },
        _incident_ids,
        (["1"], ["good"]),
        id="incidents-time-without-zone",
    ),
    pytest.param(
        STORAGE_KEY,
        {"incidents": "not a state", "accepted": ["good"]},
        _incident_ids,
        ([], []),
        id="incidents-parts-not-objects",
    ),
    # The devices: outages, battery, access points.
    pytest.param(
        DEVICES_KEY,
        "not an object",
        _device_records,
        (True, [], {}, []),
        id="devices-not-a-dict",
    ),
    pytest.param(
        DEVICES_KEY,
        {
            "devices": {
                "good": {"offline_since": AWARE, "access_point": "ap"},
                "bad": {"offline_since": 5, "access_point": 3, "members": [1]},
                "worse": "not a record",
            }
        },
        _device_records,
        (False, ["good"], {}, ["good"]),
        id="devices-wrong-types",
    ),
    pytest.param(
        DEVICES_KEY,
        {
            "devices": {
                "good": {"offline_since": AWARE},
                "bad": {"offline_since": NAIVE, "dropouts": [NAIVE]},
            }
        },
        _device_records,
        (False, ["good"], {}, []),
        id="devices-time-without-zone",
    ),
    pytest.param(
        DEVICES_KEY,
        {
            "devices": {
                "good": {"battery": {"level": "daily", "value": 8}},
                "bad": {"battery": {"level": "empty", "value": 8}},
                "worse": {"battery": {"level": "daily", "value": "8"}},
            }
        },
        _device_records,
        (
            False,
            [],
            {"good": CheckResult(Answer.PROBLEM, Level.DAILY, "low", 8)},
            [],
        ),
        id="devices-invalid-battery-level",
    ),
    # The settings and mutes.
    pytest.param(
        SETTINGS_KEY,
        ["not", "an", "object"],
        _settings,
        ({}, []),
        id="settings-not-a-dict",
    ),
    pytest.param(
        SETTINGS_KEY,
        {
            "checks": [
                {"check": "offline", "scope": ALL, "id": None, "level": "info"},
                {"check": "battery", "scope": ALL, "id": None, "after": "soon"},
                "not a setting",
            ],
            "mutes": [
                {"device": "good", "check": None, "until": AWARE},
                {"device": 3, "check": None, "until": AWARE},
            ],
        },
        _settings,
        ({Key("offline", ALL): Setting(level="info")}, [("good", None)]),
        id="settings-wrong-types",
    ),
    pytest.param(
        SETTINGS_KEY,
        {
            "checks": [],
            "mutes": [
                {"device": "good", "check": None, "until": AWARE},
                {"device": "bad", "check": None, "until": NAIVE},
            ],
        },
        _settings,
        ({}, [("good", None)]),
        id="settings-time-without-zone",
    ),
    pytest.param(
        SETTINGS_KEY,
        {
            "checks": [
                {"check": "offline", "scope": ALL, "id": None, "level": "info"},
                {"check": "battery", "scope": ALL, "id": None, "level": "loud"},
            ],
            "mutes": [],
        },
        _settings,
        ({Key("offline", ALL): Setting(level="info")}, []),
        id="settings-invalid-level",
    ),
    # What was sent.
    pytest.param(
        MESSAGES_KEY,
        "not an object",
        _messages,
        ([], [], None),
        id="messages-not-a-dict",
    ),
    pytest.param(
        MESSAGES_KEY,
        {
            "sent": {"good": [_problem("good")], "bad": "nothing", "worse": [3]},
            "summarized": [
                {"device": "good", "check": "offline", "since": AWARE},
                {"device": 3, "check": "offline", "since": AWARE},
            ],
            "summary_day": 20261210,
        },
        _messages,
        (["good"], [("good", "offline")], None),
        id="messages-wrong-types",
    ),
    pytest.param(
        MESSAGES_KEY,
        {
            "sent": {
                "good": [_problem("good", since=AWARE)],
                "bad": [_problem("bad", since=NAIVE)],
            },
            "summarized": [
                {"device": "good", "check": "offline", "since": AWARE},
                {"device": "bad", "check": "offline", "since": NAIVE},
            ],
        },
        _messages,
        (["good"], [("good", "offline")], None),
        id="messages-time-without-zone",
    ),
    pytest.param(
        MESSAGES_KEY,
        {"sent": {"good": [_problem("good")], "bad": [_problem("bad", level="loud")]}},
        _messages,
        (["good"], [], None),
        id="messages-invalid-level",
    ),
]


@pytest.mark.parametrize(("key", "data", "read", "expected"), CASES)
async def test_a_damaged_file_leaves_out_only_the_bad_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    key: str,
    data: Any,
    read: Read,
    expected: Any,
) -> None:
    freezer.move_to(T0 + timedelta(hours=1))
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": data}

    assert await read(hass) == expected

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    # The first check ran on what was left.
    assert config_entry.runtime_data.coordinator.last_update_success


async def test_an_incident_without_a_zone_of_a_real_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    """Only the good incident is kept, and the check runs with it."""
    freezer.move_to(T0 + timedelta(hours=1))
    good = add_signal_sensor(hass, "wifi_good_1")
    bad = add_signal_sensor(hass, "wifi_bad_1")
    for sensor in (good, bad):
        hass.states.async_set(sensor.entity_id, "unavailable")
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "key": STORAGE_KEY,
        "data": {
            "incidents": _incidents(
                _incident("1", good.id), _incident("2", bad.id, NAIVE)
            ),
            "accepted": {},
        },
    }

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = config_entry.runtime_data.coordinator
    assert coordinator.last_update_success
    assert [list(i.members) for i in coordinator.incidents.incidents] == [[good.id]]
