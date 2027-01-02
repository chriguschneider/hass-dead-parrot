"""What the tab *Setup* needs for devices, battery types and the steps of a new
installation: `set_watching`, `set_setup` and their content (ADR-0014
sections 8 and 9, #222)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant import config_entries
from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import texts, websocket
from custom_components.dead_parrot.const import (
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_PLAIN,
    CONF_RADIOS_OFF,
    CONF_SETUP_STEP,
    CONF_TARGETS,
    DOMAIN,
    RADIOS,
)
from custom_components.dead_parrot.diagnostics import async_get_config_entry_diagnostics

from .helpers import add_device
from .test_battery_library import CR2450, _of_model
from .test_battery_page import _enter, _with_battery
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _loaded,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, SMOKE, _phone, _sensor_of
from .test_panel import _call, _settle

LIGHT = ("light", None)


def _named(hass: HomeAssistant, device: dr.DeviceEntry, name: str, room: str | None):
    area_id = None if room is None else ar.async_get(hass).async_create(room).id
    return dr.async_get(hass).async_update_device(
        device.id, name_by_user=name, area_id=area_id
    )


async def _content(hass: HomeAssistant, entry: MockConfigEntry, lang: str = "en"):
    return await websocket.async_content(
        hass, entry.runtime_data.coordinator, "settings", lang
    )


async def _refused(hass: HomeAssistant, service: str, data: dict[str, Any]) -> str:
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, service, data, blocking=True)
    return err.value.translation_key


# --- the content --------------------------------------------------------------


def test_the_two_lines() -> None:
    assert texts.devices_line(42, 5, texts.EN) == "42 checked, 5 left out"
    assert texts.devices_line(42, 5, texts.DE) == "42 geprüft, 5 ausgelassen"
    for lang, expected in (
        (texts.EN, ["every type entered", "1 type missing", "3 types missing"]),
        (texts.DE, ["alle Typen eingetragen", "1 Typ fehlt", "3 Typen fehlen"]),
    ):
        assert [texts.batteries_line(n, lang) for n in (0, 1, 3)] == expected


async def test_devices_batteries_and_setup_in_the_tab(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    entered = _named(hass, _with_battery(hass, "50"), "Garden sensor", "Shed")
    library = _named(hass, _of_model(hass, CR2450), "Alex's remote", None)
    unknown = _named(hass, _with_battery(hass, "60"), "Hall sensor", None)
    lamp = _named(
        hass, _loaded(hass, add_device(hass, "hue", (LIGHT,))), "Porch lamp", "Porch"
    )
    gone = "removed_device_id"
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            CONF_EXCLUDED_DEVICES: [gone, lamp.id],
            CONF_RADIOS_OFF: ["zigbee"],
            CONF_PLAIN: True,
        },
    )
    await _setup(hass, config_entry)
    await _enter(hass, entered, "CR2032")
    await hass.async_block_till_done()

    content = await _content(hass, config_entry)
    watcher = config_entry.runtime_data.coordinator.devices
    assert content["devices"] == {
        "checked": len(watcher.raw),
        # What is no longer in the registry is not listed.
        "left_out": [{"device_id": lamp.id, "name": "Porch lamp", "room": "Porch"}],
        "radios": [{"radio": r, "on": r != "zigbee"} for r in RADIOS],
    }
    assert lamp.id not in watcher.raw
    by_name = {b["name"]: b for b in content["batteries"]}
    assert list(by_name) == sorted(by_name, key=str.casefold)
    assert (by_name["Garden sensor"]["type"], by_name["Garden sensor"]["source"]) == (
        "CR2032",
        None,
    )
    assert by_name["Garden sensor"]["room"] == "Shed"
    assert by_name["Garden sensor"]["device_id"] == entered.id
    assert by_name["Alex's remote"]["type"] == "CR2450"
    assert by_name["Alex's remote"]["source"] == "library"
    assert by_name["Alex's remote"]["device_id"] == library.id
    assert by_name["Hall sensor"] == {
        "device_id": unknown.id,
        "name": "Hall sensor",
        "room": None,
        "type": None,
        "quantity": None,
        "source": None,
    }
    assert "CR2032" in content["battery_types"]
    assert "CR2450" in content["battery_types"]
    assert content["setup"] == {"pending": False, "step": 0}
    assert content["areas"]["devices"] == f"{len(watcher.raw)} checked, 1 left out"
    assert content["areas"]["batteries"] == "1 type missing"
    # The keys of today stay.
    assert {"messages", "groups", "muted", "page"} <= content.keys()
    assert {"messages", "groups", "muted"} <= content["areas"].keys()

    german = await _content(hass, config_entry, "de")
    assert german["areas"]["batteries"] == "1 Typ fehlt"
    assert german["areas"]["devices"].endswith("geprüft, 1 ausgelassen")


# --- set_watching ---------------------------------------------------------------


async def _watching_entry(
    hass: HomeAssistant, entry: MockConfigEntry
) -> tuple[dr.DeviceEntry, dr.DeviceEntry]:
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    sensor = _with_battery(hass, "50")
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_EXCLUDED_DEVICES: [lamp.id],
            CONF_RADIOS_OFF: ["zigbee"],
            CONF_GONE_AFTER: 7,
            CONF_PLAIN: True,
        },
    )
    await _setup(hass, entry)
    return lamp, sensor


async def test_leave_out_and_check_again(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    lamp, sensor = await _watching_entry(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator
    before = dict(config_entry.options)

    await _call(hass, "set_watching", leave_out=[sensor.id])
    await hass.async_block_till_done()
    assert config_entry.options[CONF_EXCLUDED_DEVICES] == [lamp.id, sensor.id]
    # Every other option stays, and the entry reloaded as with the gear.
    assert dict(config_entry.options) == before | {
        CONF_EXCLUDED_DEVICES: [lamp.id, sensor.id]
    }
    reloaded = config_entry.runtime_data.coordinator
    assert reloaded is not coordinator
    assert sensor.id not in reloaded.devices.raw

    await _call(hass, "set_watching", check_again=[lamp.id])
    await hass.async_block_till_done()
    assert config_entry.options[CONF_EXCLUDED_DEVICES] == [sensor.id]
    assert config_entry.runtime_data.coordinator is not reloaded

    # The same values: no reload.
    again = config_entry.runtime_data.coordinator
    await _call(hass, "set_watching", check_again=[lamp.id])
    await hass.async_block_till_done()
    assert config_entry.runtime_data.coordinator is again
    assert config_entry.options[CONF_EXCLUDED_DEVICES] == [sensor.id]


async def test_check_again_takes_every_entry_of_the_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lamp, sensor = await _watching_entry(hass, config_entry)
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            **config_entry.options,
            CONF_EXCLUDED_DEVICES: [lamp.id, "lamp_part", sensor.id],
        },
    )
    await hass.async_block_till_done()
    watcher = config_entry.runtime_data.coordinator.devices
    # A second registry entry that belongs to the lamp.
    monkeypatch.setattr(
        watcher,
        "main_of",
        lambda device_id: lamp.id if device_id == "lamp_part" else device_id,
    )
    await _call(hass, "set_watching", check_again=[lamp.id])
    await hass.async_block_till_done()
    assert config_entry.options[CONF_EXCLUDED_DEVICES] == [sensor.id]


async def test_radios_are_the_ones_that_stay_on(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    lamp, _ = await _watching_entry(hass, config_entry)
    before = dict(config_entry.options)

    await _call(hass, "set_watching", radios=["wifi", "zigbee"])
    await hass.async_block_till_done()
    assert dict(config_entry.options) == before | {
        CONF_RADIOS_OFF: ["bluetooth", "zwave"]
    }
    assert config_entry.options[CONF_EXCLUDED_DEVICES] == [lamp.id]


async def test_each_refusal_writes_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    lamp, sensor = await _watching_entry(hass, config_entry)
    before = dict(config_entry.options)
    coordinator = config_entry.runtime_data.coordinator

    assert await _refused(hass, "set_watching", {}) == "no_watching_field"
    assert await _refused(hass, "set_watching", {"radios": []}) == "no_radio"
    # One good and one unknown id: none is written. A device left out is no
    # watched device either.
    for ids in (["nobody"], [sensor.id, "nobody"], [lamp.id]):
        assert (
            await _refused(hass, "set_watching", {"leave_out": ids, "radios": ["wifi"]})
            == "unknown_device"
        )
    with pytest.raises(Exception, match="radio"):
        await hass.services.async_call(
            DOMAIN, "set_watching", {"radios": ["lora"]}, blocking=True
        )
    await hass.async_block_till_done()
    assert dict(config_entry.options) == before
    assert config_entry.runtime_data.coordinator is coordinator


async def test_set_watching_is_for_administrators_only(
    hass: HomeAssistant, config_entry: MockConfigEntry, hass_read_only_user: User
) -> None:
    _, sensor = await _watching_entry(hass, config_entry)
    before = dict(config_entry.options)
    for service, data in (
        ("set_watching", {"leave_out": [sensor.id]}),
        ("set_setup", {"done": True}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                context=Context(user_id=hass_read_only_user.id),
            )
    assert dict(config_entry.options) == before


# --- the steps of a new installation ------------------------------------------


async def test_only_a_new_installation_is_pending(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["data"] == {CONF_SETUP_STEP: 1}
    await hass.async_block_till_done()
    entry = result["result"]
    content = await _content(hass, entry)
    assert content["setup"] == {"pending": True, "step": 1}


async def test_a_step_is_stored_and_does_not_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(config_entry, data={CONF_SETUP_STEP: 1})
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator

    await _call(hass, "set_setup", step=4)
    assert config_entry.data == {CONF_SETUP_STEP: 4}
    assert (await _content(hass, config_entry))["setup"] == {"pending": True, "step": 4}

    await _call(hass, "set_setup", done=True)
    await hass.async_block_till_done()
    assert CONF_SETUP_STEP not in config_entry.data
    assert config_entry.runtime_data.coordinator is coordinator
    assert (await _content(hass, config_entry))["setup"] == {
        "pending": False,
        "step": 0,
    }


async def test_set_setup_needs_exactly_one_field(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(config_entry, data={CONF_SETUP_STEP: 2})
    await _setup(hass, config_entry)
    for data in ({}, {"step": 1, "done": True}, {"step": 0}, {"step": 6}):
        with pytest.raises(Exception):  # noqa: B017  (the schema refuses)
            await hass.services.async_call(DOMAIN, "set_setup", data, blocking=True)
    assert config_entry.data == {CONF_SETUP_STEP: 2}


async def test_set_setup_does_nothing_once_set_up(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    await _call(hass, "set_setup", step=3)
    assert config_entry.data == {}
    await _call(hass, "set_setup", done=True)
    assert config_entry.data == {}


async def test_nothing_is_sent_until_the_setup_is_done(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    calls = _phone(hass)
    smoke = _loaded(hass, add_device(hass, "shelly", (SMOKE,), state="off"))
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_SETUP_STEP: 3}, options={CONF_TARGETS: [PHONE]}
    )
    await _setup(hass, config_entry)
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    for minutes in (1, 2, 30, 60):
        await _at(hass, freezer, timedelta(minutes=minutes))
    assert calls == []
    notifier = config_entry.runtime_data.notifier
    assert notifier.state.sent == {}

    # The steps do not start it, the end does, at once and once.
    await _call(hass, "set_setup", step=5)
    await _settle(hass)
    assert calls == []
    await _call(hass, "set_setup", done=True)
    await _settle(hass)
    # Looked at at once: the critical wait of 30 seconds starts now, not at
    # the first minute of the installation.
    assert calls == []
    assert notifier.state.sent == {}
    await _at(hass, freezer, timedelta(minutes=61))
    [call] = calls
    assert call.data["message"].startswith("Smoke detected")
    assert notifier.state.sent
    await _at(hass, freezer, timedelta(minutes=90))
    assert len(calls) == 1


async def test_the_gear_ends_the_setup(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(config_entry, data={CONF_SETUP_STEP: 2})
    await _setup(hass, config_entry)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"].value == "create_entry"
    await hass.async_block_till_done()
    assert CONF_SETUP_STEP not in config_entry.data


async def test_a_test_message_works_while_pending(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    calls = _phone(hass)
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_SETUP_STEP: 1}, options={CONF_TARGETS: [PHONE]}
    )
    await _setup(hass, config_entry)
    await hass.services.async_call(DOMAIN, "test_message", {}, blocking=True)
    assert len(calls) == 1


async def test_diagnostics_stay_without_names(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    lamp = _named(
        hass, _loaded(hass, add_device(hass, "hue", (LIGHT,))), "Garden lamp", "Porch"
    )
    sensor = _named(hass, _with_battery(hass, "50"), "Robin's sensor", None)
    hass.config_entries.async_update_entry(
        config_entry,
        data={CONF_SETUP_STEP: 2},
        options={CONF_EXCLUDED_DEVICES: [lamp.id]},
    )
    await _setup(hass, config_entry)
    await _call(hass, "set_watching", leave_out=[sensor.id])
    await hass.async_block_till_done()
    text = str(await async_get_config_entry_diagnostics(hass, config_entry))
    for name in ("Garden lamp", "Robin's sensor", "Porch", lamp.id, sensor.id):
        assert name not in text
