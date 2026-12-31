"""Options: radios, devices to leave out, waiting time, shared incidents."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import config_flow, incidents
from custom_components.dead_parrot import coordinator as coordinator_module
from custom_components.dead_parrot.const import (
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_RADIOS,
    CONF_RADIOS_OFF,
    CONF_SHARED_MIN_DEVICES,
    DEFAULT_SHARED_MIN_DEVICES,
    DOMAIN,
    GONE_AFTER,
    RADIO_BLUETOOTH,
    RADIO_WIFI,
    RADIO_ZIGBEE,
    RADIO_ZWAVE,
    SIGNAL_STEP,
)

from .helpers import BLUETOOTH, add_signal_sensor, mark_loaded

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())

ALL = {
    CONF_RADIOS_OFF: [],
    CONF_GONE_AFTER: 5,
    CONF_SHARED_MIN_DEVICES: 5,
}


@pytest.fixture(autouse=True)
async def _unmark_sources(hass: HomeAssistant):
    """Sources marked as loaded would be unloaded, and imported, at teardown."""
    yield
    for entry in hass.config_entries.async_entries():
        if entry.domain != DOMAIN and entry.state is ConfigEntryState.LOADED:
            entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


def _sensor(
    hass: HomeAssistant, name: str, connection=None, value: str = "-50"
) -> er.RegistryEntry:
    kwargs = {} if connection is None else {"connection": connection}
    entry = add_signal_sensor(hass, name, **kwargs)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, value)
    return entry


def _steps(hass: HomeAssistant) -> list[incidents.Step]:
    steps: list[incidents.Step] = []

    # A plain `steps.append` would run in the executor, after the assertions.
    @callback
    def _add(step: incidents.Step, *_: object) -> None:
        steps.append(step)

    async_dispatcher_connect(hass, SIGNAL_STEP, _add)
    return steps


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, options: dict[str, Any] | None = None
):
    if options is not None:
        hass.config_entries.async_update_entry(entry, options=options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def _configure(
    hass: HomeAssistant, entry: MockConfigEntry, user_input: dict[str, Any]
):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )
    await hass.async_block_till_done()
    return result


async def _check_at(hass: HomeAssistant, freezer, minutes: float):
    freezer.move_to(T0 + timedelta(minutes=minutes))
    coordinator = next(
        iter(hass.config_entries.async_loaded_entries(DOMAIN))
    ).runtime_data.coordinator
    await coordinator.async_refresh()
    return coordinator.data


def test_default_matches_the_rule() -> None:
    assert DEFAULT_SHARED_MIN_DEVICES == incidents.SHARED_MIN_DEVICES


# --- the flow ---------------------------------------------------------------


async def test_flow_offers_the_defaults(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    # Submitting the form as it is shown stores the defaults.
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        **ALL,
        CONF_EXCLUDED_DEVICES: [],
        # The messages (#52): no target, so nothing is sent.
        "targets": [],
        "summary_time": "08:00:00",
        "urgent_breaks_through": True,
        "say_when_over": True,
    }
    assert GONE_AFTER == timedelta(minutes=ALL[CONF_GONE_AFTER])


async def test_radios_can_be_chosen(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    result = await _configure(hass, config_entry, {CONF_RADIOS: [RADIO_WIFI]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # What is off is stored, not what is on (#62).
    assert config_entry.options[CONF_RADIOS_OFF] == [
        RADIO_BLUETOOTH,
        RADIO_ZWAVE,
        RADIO_ZIGBEE,
    ]
    assert CONF_RADIOS not in config_entry.options

    # The form shows the radios that are on.
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert _suggested(form)[CONF_RADIOS] == [RADIO_WIFI]


async def test_zwave_can_be_switched_off(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    result = await _configure(
        hass,
        config_entry,
        {CONF_RADIOS: [RADIO_WIFI, RADIO_BLUETOOTH, RADIO_ZIGBEE]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options[CONF_RADIOS_OFF] == [RADIO_ZWAVE]

    coordinator = await _setup(hass, config_entry)
    assert coordinator._radios == {RADIO_WIFI, RADIO_BLUETOOTH, RADIO_ZIGBEE}


async def test_zigbee_can_be_switched_off(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    result = await _configure(
        hass, config_entry, {CONF_RADIOS: [RADIO_WIFI, RADIO_BLUETOOTH, RADIO_ZWAVE]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options[CONF_RADIOS_OFF] == [RADIO_ZIGBEE]

    coordinator = await _setup(hass, config_entry)
    assert coordinator._radios == {RADIO_WIFI, RADIO_BLUETOOTH, RADIO_ZWAVE}


async def test_beta_2_options_get_zwave(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """An entry saved by 0.1.0-beta.2 knew only Wi-Fi and Bluetooth; Z-Wave and
    Zigbee are on without a change by the user (#86, #87)."""
    hass.config_entries.async_update_entry(
        config_entry, options={**ALL, CONF_RADIOS_OFF: [RADIO_BLUETOOTH]}
    )
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert _suggested(form)[CONF_RADIOS] == [RADIO_WIFI, RADIO_ZWAVE, RADIO_ZIGBEE]

    coordinator = await _setup(hass, config_entry)
    assert coordinator._radios == {RADIO_WIFI, RADIO_ZWAVE, RADIO_ZIGBEE}


def _suggested(form: dict[str, Any]) -> dict[str, Any]:
    return {
        str(k): k.description["suggested_value"]
        for k in form["data_schema"].schema
        if k.description and "suggested_value" in k.description
    }


async def test_a_later_radio_is_on(
    hass: HomeAssistant, config_entry: MockConfigEntry, monkeypatch
) -> None:
    """Options saved before a radio existed leave it on, in the form and in
    the check; a stored list of the radios that are on is not read (#62)."""
    later = (RADIO_WIFI, RADIO_BLUETOOTH, "thread")
    monkeypatch.setattr(config_flow, "RADIOS", later)
    monkeypatch.setattr(coordinator_module, "RADIOS", later)
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            **ALL,
            CONF_RADIOS: [RADIO_WIFI, RADIO_BLUETOOTH],
            CONF_RADIOS_OFF: [RADIO_BLUETOOTH],
        },
    )
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert _suggested(form)[CONF_RADIOS] == [RADIO_WIFI, "thread"]

    coordinator = await _setup(hass, config_entry)
    assert coordinator._radios == {RADIO_WIFI, "thread"}


async def test_at_least_one_radio(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    result = await _configure(hass, config_entry, {CONF_RADIOS: []})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_RADIOS: "no_radio"}


async def test_unknown_radio_is_refused(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    with pytest.raises(vol.Invalid):
        await _configure(hass, config_entry, {CONF_RADIOS: ["thread"]})


@pytest.mark.parametrize(
    ("key", "low", "high"),
    [(CONF_GONE_AFTER, 1, 1440), (CONF_SHARED_MIN_DEVICES, 2, 50)],
)
async def test_numbers_have_limits(
    hass: HomeAssistant, config_entry: MockConfigEntry, key: str, low: int, high: int
) -> None:
    for outside in (low - 1, high + 1):
        with pytest.raises(vol.Invalid):
            await _configure(hass, config_entry, {key: outside})
    for inside in (low, high):
        result = await _configure(hass, config_entry, {key: inside})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert config_entry.options[key] == inside
        assert isinstance(config_entry.options[key], int)


async def test_excluded_devices_can_be_emptied_again(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    sensor = add_signal_sensor(hass, "wifi_drop_1")
    result = await _configure(
        hass, config_entry, {CONF_EXCLUDED_DEVICES: [sensor.device_id]}
    )
    assert result["data"][CONF_EXCLUDED_DEVICES] == [sensor.device_id]

    # The form suggests the stored value ...
    form = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert _suggested(form)[CONF_EXCLUDED_DEVICES] == [sensor.device_id]
    # ... and a form with the field cleared stores an empty list.
    result = await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert result["data"][CONF_EXCLUDED_DEVICES] == []


# --- the effect -------------------------------------------------------------


async def test_radio_left_out_is_not_watched(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    wifi = _sensor(hass, "wifi_drop_1")
    bluetooth = _sensor(hass, "ble_drop_1", BLUETOOTH)
    coordinator = await _setup(
        hass, config_entry, {**ALL, CONF_RADIOS_OFF: [RADIO_WIFI]}
    )
    assert set(coordinator.data) == {bluetooth.id}
    assert wifi.id not in coordinator.data


async def test_excluded_device_is_not_watched(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    kept = _sensor(hass, "wifi_drop_1")
    left_out = _sensor(hass, "wifi_drop_2")
    coordinator = await _setup(
        hass, config_entry, {**ALL, CONF_EXCLUDED_DEVICES: [left_out.device_id]}
    )
    assert set(coordinator.data) == {kept.id}


async def test_waiting_time_for_gone(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    steps = _steps(hass)
    await _setup(hass, config_entry, {**ALL, CONF_GONE_AFTER: 20})
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)

    data = await _check_at(hass, freezer, 6)
    assert data[sensor.id].status != incidents.GONE
    assert steps == []
    data = await _check_at(hass, freezer, 21)
    assert data[sensor.id].status == incidents.GONE
    assert [s.kind for s in steps] == [incidents.OPENED]


def _weaker(*names: str) -> dict[str, incidents.Device]:
    return {n: incidents.Device(RADIO_WIFI, incidents.WEAKER) for n in names}


def test_shared_incident_from_the_set_number() -> None:
    state = incidents.State()
    steps = incidents.update(state, T0, _weaker("a", "b"), 2)
    assert [s.kind for s in steps] == [incidents.OPENED]
    assert steps[0].incident.shared
    assert len(steps[0].incident.members) == 2


def test_default_number_keeps_two_devices_apart() -> None:
    state = incidents.State()
    steps = incidents.update(state, T0, _weaker("a", "b"))
    assert [s.kind for s in steps] == [incidents.OPENED, incidents.OPENED]
    assert not any(s.incident.shared for s in steps)


async def test_shared_number_reaches_the_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    first = _sensor(hass, "wifi_drop_1")
    second = _sensor(hass, "wifi_drop_2")
    steps = _steps(hass)
    await _setup(hass, config_entry, {**ALL, CONF_SHARED_MIN_DEVICES: 2})
    for sensor in (first, second):
        hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)
    assert [s.kind for s in steps] == [incidents.OPENED]
    assert steps[0].incident.shared


# --- applying without a restart ----------------------------------------------


async def test_changed_options_apply_and_keep_open_incidents(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    other = _sensor(hass, "wifi_drop_2")
    steps = _steps(hass)
    await _setup(hass, config_entry)
    hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, freezer, 6)
    assert [s.kind for s in steps] == [incidents.OPENED]
    opened = steps[0].incident.id

    result = await _configure(hass, config_entry, {CONF_SHARED_MIN_DEVICES: 3})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.state is ConfigEntryState.LOADED
    coordinator = config_entry.runtime_data.coordinator
    assert coordinator._shared_min == 3
    assert [i.id for i in coordinator.incidents.incidents] == [opened]
    assert sensor.id in coordinator.data and other.id in coordinator.data
    assert [s.kind for s in steps] == [incidents.OPENED]

    # Leaving the device out ends its problem, and with it the incident.
    await _configure(hass, config_entry, {CONF_EXCLUDED_DEVICES: [sensor.device_id]})
    coordinator = config_entry.runtime_data.coordinator
    assert sensor.id not in coordinator.data
    assert coordinator.incidents.incidents == []
    assert [s.kind for s in steps] == [incidents.OPENED, incidents.CLOSED]
