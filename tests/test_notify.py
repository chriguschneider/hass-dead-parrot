"""Messages sent to the chosen targets, in a running Home Assistant (#52).

Time is frozen; timers are fired by moving the clock.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dead_parrot.const import (
    CONF_SAY_WHEN_OVER,
    CONF_SUMMARY_TIME,
    CONF_TARGETS,
    CONF_URGENT_BREAKS_THROUGH,
    DOMAIN,
)
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.notify import CHANNEL_CRITICAL, CHANNEL_URGENT

from .helpers import add_device
from .test_battery_fault import _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _loaded,
    _restart,
    _setup,
    _unmark_sources,
)

PHONE = "notify.mobile_app_test_phone"
MAIL = "notify.test_mail"
TV = "notify.test_tv"
SMOKE = ("binary_sensor", None, "smoke")
PROBLEM = ("binary_sensor", None, "problem")
SECONDS_30 = timedelta(seconds=30)


def _options(*targets: str, **more: Any) -> dict[str, Any]:
    return {CONF_TARGETS: list(targets), **more}


def _smoke(hass: HomeAssistant, name: str = "Hall Smoke Alarm") -> dr.DeviceEntry:
    device = _loaded(hass, add_device(hass, "shelly", (SMOKE,), state="off"))
    return dr.async_get(hass).async_update_device(device.id, name_by_user=name)


def _sensor_of(hass: HomeAssistant, device: dr.DeviceEntry) -> str:
    return _ids(hass, device)[0]


async def _with(
    hass: HomeAssistant, entry: MockConfigEntry, options: dict[str, Any]
) -> None:
    hass.config_entries.async_update_entry(entry, options=options)
    await _setup(hass, entry)


def _phone(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", "mobile_app_test_phone")


async def test_without_a_target_nothing_is_called(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    calls = _phone(hass)
    mail = async_mock_service(hass, "notify", "test_mail")
    smoke = _smoke(hass)
    lock = _loaded(
        hass, add_device(hass, "zwave_js", (("lock", None),), state="locked")
    )
    await _setup(hass, config_entry)
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    hass.states.async_set(_sensor_of(hass, lock), "unavailable")
    for minutes in (1, 2, 30, 60, 24 * 60):
        await _at(hass, freezer, timedelta(minutes=minutes))
    assert calls == []
    assert mail == []
    assert config_entry.runtime_data.notifier.state.sent == {}


async def test_critical_goes_to_every_target_with_its_own_data(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    mail = async_mock_service(hass, "notify", "test_mail")
    tv = async_mock_service(hass, "notify", "send_message")
    hass.states.async_set(TV, "unknown")
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE, MAIL, TV))

    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=1))
    assert phone == []
    await _at(hass, freezer, timedelta(seconds=31))

    [call] = phone
    assert call.data["title"] == "Hall Smoke Alarm"
    assert call.data["message"].startswith("Smoke detected")
    data = call.data["data"]
    page = f"/config/devices/device/{smoke.id}"
    assert data["tag"].startswith(f"dead_parrot_{smoke.id}_fault:smoke")
    assert data | {"tag": None} == {
        "tag": None,
        "group": "dead_parrot",
        "clickAction": page,
        "url": page,
        "ttl": 0,
        "priority": "high",
        "importance": "high",
        "channel": CHANNEL_URGENT,
        "push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}},
    }
    # The plain targets get title and message only.
    [plain] = mail
    assert set(plain.data) == {"title", "message"}
    [entity] = tv
    assert entity.data == {
        "entity_id": TV,
        "title": "Hall Smoke Alarm",
        "message": plain.data["message"],
    }

    # Not repeated.
    await _at(hass, freezer, timedelta(minutes=10))
    assert len(phone) == len(mail) == len(tv) == 1

    # Over: the same notification is replaced.
    hass.states.async_set(_sensor_of(hass, smoke), "off")
    await _at(hass, freezer, timedelta(hours=2))
    over = phone[-1]
    assert over.data["title"] == "OK again: Hall Smoke Alarm"
    assert over.data["data"]["tag"] == data["tag"]
    assert over.data["data"]["channel"] == CHANNEL_CRITICAL
    assert "ttl" not in over.data["data"]
    assert mail[-1].data["title"] == "OK again: Hall Smoke Alarm"


@pytest.mark.parametrize(
    ("manufacturer", "model", "expected"),
    [
        ("Acme", "SD-1", "Acme SD-1"),
        ("Acme", None, "Acme"),
        # Its integration, not loaded here: the domain stands for its name.
        (None, None, "shelly device"),
    ],
)
async def test_a_device_without_a_name_is_named_by_its_make(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    manufacturer: str | None,
    model: str | None,
    expected: str,
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _loaded(hass, add_device(hass, "shelly", (SMOKE,), state="off"))
    smoke = dr.async_get(hass).async_update_device(
        smoke.id, name=None, manufacturer=manufacturer, model=model
    )
    await _with(hass, config_entry, _options(PHONE))

    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=1))
    await _at(hass, freezer, timedelta(seconds=31))

    [call] = phone
    # The registry id is never shown (#201).
    assert call.data["title"] == expected
    assert smoke.id not in call.data["message"]


async def test_urgent_off_uses_the_channel_of_critical_messages(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    await _with(
        hass, config_entry, _options(PHONE, **{CONF_URGENT_BREAKS_THROUGH: False})
    )
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    data = phone[0].data["data"]
    assert data["channel"] == CHANNEL_CRITICAL
    assert (data["ttl"], data["priority"]) == (0, "high")
    assert "push" not in data


async def test_a_problem_that_is_not_urgent_is_not_loud(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    lock = _loaded(
        hass, add_device(hass, "zwave_js", (("lock", None),), state="locked")
    )
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(_sensor_of(hass, lock), "unavailable")
    # A lock is critical after 15 minutes offline; sent 30 seconds after it
    # was first seen.
    await _at(hass, freezer, timedelta(minutes=16))
    await _at(hass, freezer, timedelta(minutes=17))
    [call] = phone
    assert call.data["message"] == "Offline for 17 minutes."
    assert call.data["data"]["channel"] == CHANNEL_CRITICAL
    assert "push" not in call.data["data"]


async def test_muted_is_only_cleared(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE, **{CONF_SAY_WHEN_OVER: True}))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    tag = phone[0].data["data"]["tag"]
    await hass.services.async_call(
        DOMAIN,
        "mute",
        {"device_id": smoke.id, "until": (T0 + timedelta(days=2)).isoformat()},
        blocking=True,
    )
    await _at(hass, freezer, timedelta(minutes=2))
    assert phone[-1].data == {"message": "clear_notification", "data": {"tag": tag}}


async def test_a_clear_waits_for_the_companion_action_to_come_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE, **{CONF_SAY_WHEN_OVER: True}))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    tag = phone[0].data["data"]["tag"]

    # `mobile_app` reloads: the action is gone for a moment.
    hass.services.async_remove("notify", "mobile_app_test_phone")
    await hass.services.async_call(
        DOMAIN,
        "mute",
        {"device_id": smoke.id, "until": (T0 + timedelta(days=2)).isoformat()},
        blocking=True,
    )
    await _at(hass, freezer, timedelta(minutes=2))
    back = _phone(hass)
    assert back == []
    await _at(hass, freezer, timedelta(minutes=4))
    assert [c.data for c in back] == [
        {"message": "clear_notification", "data": {"tag": tag}}
    ]


# What a notify action raises when it fails: its own error, or data it
# refuses (#63).
FAILURES = [
    pytest.param(HomeAssistantError("mail server down"), id="HomeAssistantError"),
    pytest.param(vol.Invalid("extra keys not allowed"), id="vol.Invalid"),
    pytest.param(ValueError("no such channel"), id="ValueError"),
]


def _failing_mail(hass: HomeAssistant, error: Exception) -> list[ServiceCall]:
    tries: list[ServiceCall] = []

    async def _fail(call: ServiceCall) -> None:
        tries.append(call)
        raise error

    hass.services.async_register("notify", "test_mail", _fail)
    return tries


@pytest.mark.parametrize("error", FAILURES)
async def test_a_failing_target_does_not_stop_the_others(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    caplog,
    error: Exception,
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    tries = _failing_mail(hass, error)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(MAIL, PHONE))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    assert len(phone) == 1
    assert len(tries) == 1

    # Tried again every minute for 30 minutes, then one warning.
    caplog.set_level(logging.WARNING)
    for minute in range(1, 40):
        await _at(hass, freezer, timedelta(minutes=minute, seconds=31))
    assert 29 <= len(tries) <= 32
    assert len(phone) == 1
    warnings = [r for r in caplog.records if "giving up" in r.getMessage()]
    assert len(warnings) == 1
    assert MAIL in warnings[0].getMessage()


@pytest.mark.parametrize("error", FAILURES)
async def test_a_failing_summary_is_tried_again_for_an_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    caplog,
    error: Exception,
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    tries = _failing_mail(hass, error)
    washer = _loaded(hass, add_device(hass, "miele", (PROBLEM,), state="off"))
    at = (T0 + timedelta(hours=2)).astimezone(dt_util.get_default_time_zone())
    options = _options(MAIL, PHONE, **{CONF_SUMMARY_TIME: at.time().isoformat()})
    await _with(hass, config_entry, options)
    hass.states.async_set(_sensor_of(hass, washer), "on")
    await _at(hass, freezer, timedelta(hours=1))
    await _at(hass, freezer, timedelta(hours=2))
    assert len(phone) == 1
    assert len(tries) == 1
    assert tries[0].data["title"] == phone[0].data["title"]

    # Tried again every minute for an hour, then one warning.
    caplog.set_level(logging.WARNING)
    for minute in range(1, 80):
        await _at(hass, freezer, timedelta(hours=2, minutes=minute, seconds=1))
    assert 59 <= len(tries) <= 62
    assert len(phone) == 1
    warnings = [r for r in caplog.records if "giving up" in r.getMessage()]
    assert len(warnings) == 1
    assert MAIL in warnings[0].getMessage()


async def test_a_missing_target_is_a_repair_issue(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    await _with(hass, config_entry, _options(PHONE, MAIL))
    await _at(hass, freezer, timedelta(minutes=1))
    issues = ir.async_get(hass)
    issue = issues.async_get_issue(DOMAIN, f"missing_target_{MAIL}")
    assert issue is not None
    assert issue.translation_placeholders == {"target": MAIL}
    assert issues.async_get_issue(DOMAIN, f"missing_target_{PHONE}") is None

    # Back: the issue goes.
    async_mock_service(hass, "notify", "test_mail")
    await _at(hass, freezer, timedelta(minutes=2))
    assert issues.async_get_issue(DOMAIN, f"missing_target_{MAIL}") is None

    # Gone again, then no longer chosen: the issue goes with it.
    hass.services.async_remove("notify", "test_mail")
    await _at(hass, freezer, timedelta(minutes=3))
    assert issues.async_get_issue(DOMAIN, f"missing_target_{MAIL}") is not None
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, f"missing_target_{MAIL}") is None
    assert phone == []


async def test_a_restart_sends_nothing_twice_and_still_says_over(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    assert len(phone) == 1
    tag = phone[0].data["data"]["tag"]

    await _restart(hass, config_entry, freezer, timedelta(minutes=5))
    # Nothing during the startup grace, nothing twice after it.
    for minutes in (6, 10, 16, 20):
        await _at(hass, freezer, timedelta(minutes=minutes))
    assert len(phone) == 1

    hass.states.async_set(_sensor_of(hass, smoke), "off")
    await _at(hass, freezer, timedelta(minutes=21))
    assert len(phone) == 2
    assert phone[1].data["data"]["tag"] == tag
    assert phone[1].data["title"] == "OK again: Hall Smoke Alarm"


async def test_nothing_during_the_startup_grace(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _restart(hass, config_entry, freezer, timedelta(0))
    for seconds in (31, 120, 9 * 60):
        await _at(hass, freezer, timedelta(seconds=seconds))
    assert phone == []
    await _at(hass, freezer, timedelta(minutes=10, seconds=1))
    await _at(hass, freezer, timedelta(minutes=10, seconds=32))
    assert len(phone) == 1


async def test_the_daily_summary(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    washer = _loaded(hass, add_device(hass, "miele", (PROBLEM,), state="off"))
    dr.async_get(hass).async_update_device(washer.id, name_by_user="Laundry Washer")
    # The summary 20 hours after T0, in the time zone of Home Assistant.
    at = (T0 + timedelta(hours=20)).astimezone(dt_util.get_default_time_zone())
    options = _options(PHONE, **{CONF_SUMMARY_TIME: at.time().isoformat()})
    await _with(hass, config_entry, options)
    hass.states.async_set(_sensor_of(hass, washer), "on")
    # Daily: nothing at once ...
    for hours in (1, 6, 12):
        await _at(hass, freezer, timedelta(hours=hours))
    assert phone == []
    # ... and one summary at its time.
    await _at(hass, freezer, timedelta(hours=20))
    [summary] = phone
    assert summary.data["title"] == "1 new problem"
    assert summary.data["message"] == (
        "Laundry Washer: reports a problem, for 20 hours"
    )
    assert summary.data["data"]["channel"] == "dead_parrot_summary"
    assert summary.data["data"]["tag"] == "dead_parrot_summary"
    # Not again the day after.
    await _at(hass, freezer, timedelta(hours=44))
    assert len(phone) == 1


async def test_german_texts(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await hass.config.async_update(language="de")
    phone = _phone(hass)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    assert phone[0].data["message"] == "Rauch erkannt, seit 1 Minute."


async def test_test_message(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    await _with(hass, config_entry, _options(PHONE, MAIL))
    response = await hass.services.async_call(
        DOMAIN, "test_message", {"urgent": True}, blocking=True, return_response=True
    )
    assert response == {"failed": [MAIL]}
    [call] = phone
    assert call.data["title"] == "Dead Parrot: test message"
    assert call.data["data"]["channel"] == CHANNEL_URGENT
    assert call.data["data"]["tag"] == "dead_parrot_test"


async def test_test_message_without_a_target(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    with pytest.raises(Exception, match="No message target"):
        await hass.services.async_call(
            DOMAIN, "test_message", {}, blocking=True, return_response=True
        )


async def test_options_store_the_messages(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    _phone(hass)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "messages": {
                CONF_TARGETS: [PHONE],
                CONF_SUMMARY_TIME: "07:30:00",
                CONF_URGENT_BREAKS_THROUGH: False,
                CONF_SAY_WHEN_OVER: False,
            }
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        "radios_off": [],
        "excluded_devices": [],
        "gone_after": 5,
        "shared_min_devices": 5,
        CONF_TARGETS: [PHONE],
        CONF_SUMMARY_TIME: "07:30:00",
        CONF_URGENT_BREAKS_THROUGH: False,
        CONF_SAY_WHEN_OVER: False,
    }
    # The form suggests them again.
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    schema = form["data_schema"].schema
    inner = schema[next(k for k in schema if str(k) == "messages")].schema.schema
    suggested = {
        str(k): k.description["suggested_value"]
        for k in inner
        if k.description and "suggested_value" in k.description
    }
    assert suggested == {
        CONF_TARGETS: [PHONE],
        CONF_SUMMARY_TIME: "07:30:00",
        CONF_URGENT_BREAKS_THROUGH: False,
        CONF_SAY_WHEN_OVER: False,
    }


async def test_diagnostics_have_no_targets(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _phone(hass)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=31))
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    text = json.dumps(diagnostics)
    assert "mobile_app" not in text
    assert "test_phone" not in text
    assert "Hall Smoke" not in text
    assert smoke.id not in text
    assert diagnostics["messages"] == {
        "target_count": 1,
        "on_phone": 1,
        "summarized": 0,
        "summary_day": None,
    }
