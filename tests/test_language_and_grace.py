"""The language of the messages, the startup grace over a reload, a battery
that does not know for a while, and an edited own check (#56).

Time is frozen; timers are fired by moving the clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import (
    CONF_LANGUAGE,
    CONF_SAY_WHEN_OVER,
    CONF_SUMMARY_TIME,
    CONF_TARGETS,
    CONF_URGENT_BREAKS_THROUGH,
    DOMAIN,
)
from custom_components.dead_parrot.store import DEVICES_KEY, MESSAGES_KEY

from .helpers import add_device
from .test_battery_fault import BATTERY, _ids
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _restart,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone, _sensor_of, _smoke, _with
from .test_own_checks import LIGHT, TEMPERATURE, _checks, _named, _own, _until

SECONDS_31 = timedelta(seconds=31)


@pytest.mark.parametrize(
    ("home", "chosen", "expected"),
    [
        ("de", None, "Rauch erkannt, seit 1 Minute."),
        ("en", None, "Smoke detected, for 1 minute."),
        ("en", "auto", "Smoke detected, for 1 minute."),
        ("en", "de", "Rauch erkannt, seit 1 Minute."),
        ("de", "en", "Smoke detected, for 1 minute."),
        # An unreadable stored value is `auto`.
        ("de", "fr", "Rauch erkannt, seit 1 Minute."),
    ],
)
async def test_language_of_the_messages(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    home: str,
    chosen: str | None,
    expected: str,
) -> None:
    freezer.move_to(T0)
    await hass.config.async_update(language=home)
    phone = _phone(hass)
    smoke = _smoke(hass)
    # None: the key is missing, which means `auto`.
    more = {} if chosen is None else {CONF_LANGUAGE: chosen}
    await _with(hass, config_entry, _options(PHONE, **more))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, SECONDS_31)
    [call] = phone
    assert call.data["message"] == expected


@pytest.mark.parametrize(
    ("home", "chosen", "title"),
    [
        ("de", None, "Dead Parrot: Testnachricht"),
        ("en", "de", "Dead Parrot: Testnachricht"),
        ("de", "en", "Dead Parrot: test message"),
    ],
)
async def test_language_of_the_test_message(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    home: str,
    chosen: str | None,
    title: str,
) -> None:
    await hass.config.async_update(language=home)
    phone = _phone(hass)
    more = {} if chosen is None else {CONF_LANGUAGE: chosen}
    await _with(hass, config_entry, _options(PHONE, **more))
    await hass.services.async_call(
        DOMAIN, "test_message", {}, blocking=True, return_response=True
    )
    [call] = phone
    assert call.data["title"] == title


async def _configure(
    hass: HomeAssistant, entry: MockConfigEntry, messages: dict[str, Any]
) -> None:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "messages": {
                CONF_TARGETS: [PHONE],
                CONF_SUMMARY_TIME: "08:00:00",
                CONF_URGENT_BREAKS_THROUGH: True,
                CONF_SAY_WHEN_OVER: True,
            }
            | messages
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


def _suggested_language(form: dict[str, Any]) -> Any:
    schema = form["data_schema"].schema
    inner = schema[next(k for k in schema if str(k) == "messages")].schema.schema
    key = next(k for k in inner if str(k) == CONF_LANGUAGE)
    return (key.description or {}).get("suggested_value"), key.default()


async def test_the_options_store_the_language(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    _phone(hass)
    # Without the field the form says `auto`, and `auto` is not stored.
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert _suggested_language(form) == (None, "auto")
    hass.config_entries.options.async_abort(form["flow_id"])
    await _configure(hass, config_entry, {})
    assert CONF_LANGUAGE not in config_entry.options

    await _configure(hass, config_entry, {CONF_LANGUAGE: "de"})
    assert config_entry.options[CONF_LANGUAGE] == "de"
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert _suggested_language(form)[0] == "de"
    hass.config_entries.options.async_abort(form["flow_id"])

    await _configure(hass, config_entry, {CONF_LANGUAGE: "auto"})
    assert CONF_LANGUAGE not in config_entry.options


async def test_a_reload_continues_the_startup_grace(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    # Home Assistant starts at T0, the smoke alarm goes off a minute later.
    await _restart(hass, config_entry, freezer, timedelta(0))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(minutes=1))

    # A changed option reloads the entry after 2 minutes.
    await _at(hass, freezer, timedelta(minutes=2))
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    for seconds in (2 * 60 + 31, 5 * 60, 9 * 60, 9 * 60 + 59):
        await _at(hass, freezer, timedelta(seconds=seconds))
    assert phone == []

    await _at(hass, freezer, timedelta(minutes=10, seconds=1))
    await _at(hass, freezer, timedelta(minutes=10, seconds=32))
    assert len(phone) == 1


async def test_a_reload_after_the_grace_judges_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _restart(hass, config_entry, freezer, timedelta(0))
    await _at(hass, freezer, timedelta(minutes=30))
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(minutes=30, seconds=1))
    await _at(hass, freezer, timedelta(minutes=30, seconds=32))
    assert len(phone) == 1


async def test_a_first_setup_on_a_running_system_judges_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    smoke = _smoke(hass)
    await _with(hass, config_entry, _options(PHONE))
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await _at(hass, freezer, timedelta(seconds=1))
    await _at(hass, freezer, SECONDS_31)
    assert len(phone) == 1


async def test_a_battery_unknown_after_a_restart_is_not_new(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    remote = _loaded(hass, add_device(hass, "zha", (BATTERY, LIGHT)))
    battery = _ids(hass, remote)[0]
    hass.states.async_set(battery, "8")
    # The summary 20 hours after T0, in the time zone of Home Assistant.
    at = (T0 + timedelta(hours=20)).astimezone(dt_util.get_default_time_zone())
    options = _options(PHONE, **{CONF_SUMMARY_TIME: at.time().isoformat()})
    await _with(hass, config_entry, options)
    assert _health(hass, remote).state == "daily"
    await _at(hass, freezer, timedelta(hours=20))
    [summary] = phone
    assert summary.data["title"] == "1 new problem"

    # A restart: the battery has no value for hours, then is low again.
    def meanwhile() -> None:
        hass.states.async_set(battery, "unknown")

    await _restart(hass, config_entry, freezer, timedelta(hours=21), meanwhile)
    assert hass_storage[MESSAGES_KEY]["data"]
    for hours in (22, 26, 30):
        await _at(hass, freezer, timedelta(hours=hours))
    assert _checks(hass, remote)["battery"]["answer"] == "unknown"
    hass.states.async_set(battery, "8")
    await _at(hass, freezer, timedelta(hours=31))
    assert _health(hass, remote).state == "daily"

    # The next summary has nothing new to say.
    await _at(hass, freezer, timedelta(hours=44))
    assert len(phone) == 1


async def _freezer_check(hass: HomeAssistant, freezer, **more: Any):
    """A freezer above -15 °C for 10 minutes: -14 at T0, -13 at minute 5."""
    freezer.move_to(T0)
    box = _named(
        hass, _loaded(hass, add_device(hass, "zha", (TEMPERATURE, LIGHT))), "Freezer"
    )
    sensor = _ids(hass, box)[0]
    hass.states.async_set(sensor, "-18")
    data = {
        "name": "Freezer too warm",
        "entity_id": sensor,
        "condition": "above",
        "value": -15,
        "level": "critical",
        "after": 10,
    }
    key = await _own(hass, **data)
    hass.states.async_set(sensor, "-14")
    await hass.async_block_till_done()
    await _until(hass, freezer, timedelta(minutes=5))
    hass.states.async_set(sensor, "-13")
    await _until(hass, freezer, timedelta(minutes=8))
    assert _checks(hass, box)[key]["reason"] == "waiting"
    await _own(hass, check=key, **(data | more))
    return box, key


async def test_a_new_value_starts_the_waiting_time_again(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    box, key = await _freezer_check(hass, freezer, value=-13.5)
    # Waiting time starts again at the change (minute 8): not due before minute 18.
    await _until(hass, freezer, timedelta(minutes=10))
    assert _checks(hass, box)[key]["reason"] == "waiting"
    await _until(hass, freezer, timedelta(minutes=17))
    assert _health(hass, box).state == "ok"
    await _until(hass, freezer, timedelta(minutes=18))
    assert _health(hass, box).state == "critical"
    since = datetime.fromisoformat(_checks(hass, box)[key]["since"])
    assert since == T0 + timedelta(minutes=8)
    stored = hass_storage[DEVICES_KEY]["data"]["values"][key]
    assert list(stored) == ["critical"]


async def test_a_new_sensor_starts_the_waiting_time_again(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    other = _loaded(hass, add_device(hass, "zha", (TEMPERATURE, LIGHT)))
    other_sensor = _ids(hass, other)[0]
    freezer.move_to(T0 + timedelta(minutes=-1))
    hass.states.async_set(other_sensor, "-18")
    box, key = await _freezer_check(hass, freezer)
    freezer.move_to(T0 + timedelta(minutes=8))
    hass.states.async_set(other_sensor, "-10")
    await _own(
        hass,
        check=key,
        name="Freezer too warm",
        entity_id=other_sensor,
        condition="above",
        value=-15,
        level="critical",
        after=10,
    )
    await _until(hass, freezer, timedelta(minutes=17))
    assert _checks(hass, other)[key]["reason"] == "waiting"
    await _until(hass, freezer, timedelta(minutes=18))
    assert _health(hass, other).state == "critical"


async def test_a_new_name_level_or_urgent_keeps_the_waiting_time(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    box, key = await _freezer_check(
        hass, freezer, name="Freezer warm", level="daily", urgent=True
    )
    await _until(hass, freezer, timedelta(minutes=9))
    assert _checks(hass, box)[key]["reason"] == "waiting"
    await _until(hass, freezer, timedelta(minutes=10))
    assert _health(hass, box).state == "daily"
    assert datetime.fromisoformat(_checks(hass, box)[key]["since"]) == T0
