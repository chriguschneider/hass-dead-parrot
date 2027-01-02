"""The setting `plain` of the page, its action and what it does to the sidebar
and the tab *Setup* (ADR-0014 sections 10 and 13, #185)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import websocket
from custom_components.dead_parrot.const import (
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_PLAIN,
    CONF_RADIOS_OFF,
    CONF_SHARED_MIN_DEVICES,
    DOMAIN,
)
from custom_components.dead_parrot.diagnostics import async_get_config_entry_diagnostics

from .test_battery_page import _with_battery
from .test_devices import _unmark_sources  # noqa: F401  (a fixture)
from .test_options import _configure
from .test_panel import Clock, _call, _settle, _setup, _shown

# Options that are not about the page, set in the gear.
OTHERS = {
    CONF_RADIOS_OFF: ["zigbee"],
    CONF_EXCLUDED_DEVICES: ["garden_device"],
    CONF_GONE_AFTER: 7,
    CONF_SHARED_MIN_DEVICES: 4,
}


async def _with_options(
    hass: HomeAssistant, entry: MockConfigEntry, **options: Any
) -> Any:
    hass.config_entries.async_update_entry(entry, options={**OTHERS, **options})
    await _setup(hass, entry)
    return entry.runtime_data.coordinator


# --- the action ------------------------------------------------------------------


async def test_set_page_changes_only_its_option(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    coordinator = await _with_options(hass, config_entry, language="de")
    before = dict(config_entry.options)

    await _call(hass, "set_page", plain=True)
    assert dict(config_entry.options) == before | {CONF_PLAIN: True}
    # No reload: the page and the sidebar work their content out anew.
    assert config_entry.runtime_data.coordinator is coordinator

    # Off is a missing key, as for a new entry.
    await _call(hass, "set_page", plain=False)
    assert dict(config_entry.options) == before


async def test_another_option_still_reloads_once_also_with_plain(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    coordinator = await _with_options(hass, config_entry)
    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, CONF_GONE_AFTER: 9}
    )
    await hass.async_block_till_done()
    reloaded = config_entry.runtime_data.coordinator
    assert reloaded is not coordinator

    # Together with `plain`: one reload, and the next `plain` alone none.
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, CONF_GONE_AFTER: 11, CONF_PLAIN: True},
    )
    await hass.async_block_till_done()
    again = config_entry.runtime_data.coordinator
    assert again is not reloaded
    await _call(hass, "set_page", plain=False)
    assert config_entry.runtime_data.coordinator is again
    assert config_entry.options[CONF_GONE_AFTER] == 11


async def test_the_same_value_does_not_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    coordinator = await _with_options(hass, config_entry)
    await _call(hass, "set_page", plain=False)
    assert config_entry.runtime_data.coordinator is coordinator
    await _call(hass, "set_page", plain=True)
    coordinator = config_entry.runtime_data.coordinator
    await _call(hass, "set_page", plain=True)
    assert config_entry.runtime_data.coordinator is coordinator


async def test_set_page_is_for_administrators_only(
    hass: HomeAssistant, config_entry: MockConfigEntry, hass_read_only_user: User
) -> None:
    await _with_options(hass, config_entry)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "set_page",
            {"plain": True},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    with pytest.raises(Exception, match="plain"):
        await hass.services.async_call(DOMAIN, "set_page", {}, blocking=True)
    assert CONF_PLAIN not in config_entry.options


async def test_an_update_has_it_off(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    # An entry of an earlier version has no such key.
    await _with_options(hass, config_entry)
    content = await _settings(hass, config_entry)
    assert content["page"] == {CONF_PLAIN: False}


# --- the gear keeps it -----------------------------------------------------------


@pytest.mark.parametrize("plain", [True, False])
async def test_the_gear_keeps_the_option(
    hass: HomeAssistant, config_entry: MockConfigEntry, plain: bool
) -> None:
    await _with_options(hass, config_entry, **({CONF_PLAIN: True} if plain else {}))
    result = await _configure(hass, config_entry, {})
    assert (CONF_PLAIN in result["data"]) is plain
    assert result["data"].get(CONF_PLAIN, False) is plain
    assert (CONF_PLAIN in config_entry.options) is plain


# --- the tab Setup ---------------------------------------------------------------


async def _settings(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    return await websocket.async_content(
        hass, entry.runtime_data.coordinator, websocket.SETTINGS, "en"
    )


async def test_the_setup_tab_has_its_value_and_the_mutes_their_expression(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    sensor = _with_battery(hass, "50")
    await _with_options(hass, config_entry)
    await hass.services.async_call(
        DOMAIN, "mute", {"device_id": sensor.id, "check": "battery"}, blocking=True
    )
    content = await _settings(hass, config_entry)
    assert content["page"] == {CONF_PLAIN: False}
    assert [m["quip"] for m in content["muted"]] == ["Only resting"]
    de = await websocket.async_content(
        hass, config_entry.runtime_data.coordinator, websocket.SETTINGS, "de"
    )
    assert [m["quip"] for m in de["muted"]] == ["Ruht sich nur aus"]

    await _call(hass, "set_page", plain=True)
    content = await _settings(hass, config_entry)
    assert content["page"] == {CONF_PLAIN: True}
    assert [m["quip"] for m in content["muted"]] == [None]
    assert content["muted"][0]["check"] == "battery"


# --- the sidebar -----------------------------------------------------------------


async def test_the_sidebar_follows_the_setting_at_once_and_keeps_the_number(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")

    # A second later, not ten: no wait for the end of the quiet time between
    # two changes.
    await clock.at(timedelta(seconds=2))
    await _call(hass, "set_page", plain=True)
    assert _shown(hass) == ("Dead Parrot (1)", "mdi:alert-circle")

    await clock.at(timedelta(seconds=3))
    await _call(hass, "set_page", plain=False)
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")


@pytest.mark.parametrize(
    ("value", "plain", "icon"),
    [
        ("80", True, "mdi:check-circle"),
        ("80", False, "dead-parrot:ok"),
        ("5", True, "mdi:alert-circle"),
    ],
)
async def test_the_symbols_from_the_start(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    value: str,
    plain: bool,
    icon: str,
) -> None:
    clock = Clock(hass, freezer)
    _with_battery(hass, value)
    await _with_options(hass, config_entry, **({CONF_PLAIN: True} if plain else {}))
    await clock.at(timedelta(seconds=1))
    assert _shown(hass)[1] == icon


async def test_not_known_is_a_question_mark_with_plain(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _with_options(hass, config_entry, **{CONF_PLAIN: True})
    await _settle(hass)
    assert _shown(hass) == ("Dead Parrot (?)", "mdi:help-circle")


# --- what stays plain ------------------------------------------------------------


def _snapshot(
    hass: HomeAssistant, entry: MockConfigEntry
) -> dict[str, tuple[str, dict[str, Any]]]:
    registry = er.async_get(hass)
    return {
        entity.entity_id: (state.state, dict(state.attributes))
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if (state := hass.states.get(entity.entity_id)) is not None
    }


async def test_entities_and_diagnostics_are_the_same_with_plain_on_and_off(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    device = _with_battery(hass, "5")
    await _with_options(hass, config_entry)
    before = _snapshot(hass, config_entry)
    device_entities = {
        entity.entity_id
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), config_entry.entry_id
        )
        if entity.device_id == device.id
    }
    assert device_entities & set(before)
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)

    await _call(hass, "set_page", plain=True)
    await hass.async_block_till_done()
    assert _snapshot(hass, config_entry) == before
    after = await async_get_config_entry_diagnostics(hass, config_entry)
    # The option itself is the only difference.
    assert after["entry"]["options"] == diagnostics["entry"]["options"] | {
        CONF_PLAIN: True
    }
    for found in (diagnostics, after):
        found["entry"].pop("options")
    assert after == diagnostics
