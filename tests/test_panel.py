"""The page in the sidebar: registered, served, kept over a reload (#146),
with its number and state (#148)."""

from __future__ import annotations

import copy
import shutil
from datetime import timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components.frontend import (
    DATA_EXTRA_MODULE_URL,
    DATA_PANELS,
    EVENT_PANELS_UPDATED,
)
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.dead_parrot import panel, websocket
from custom_components.dead_parrot.const import CONF_PLAIN, CONF_SUMMARY_TIME, DOMAIN
from custom_components.dead_parrot.coordinator import IntegrationCoordinator

from .helpers import add_device
from .test_battery_page import _ids, _with_battery
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    _loaded,
    _unmark_sources,
)

LIGHT = ("light", None)
ICONS = "sidebar-icons.js"

ROOT = Path(__file__).resolve().parent.parent


def _panel(hass: HomeAssistant):
    return hass.data.get(DATA_PANELS, {}).get(panel.PANEL_PATH)


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_registered_as_the_adr_says(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    found = _panel(hass)
    assert found is not None
    assert found.component_name == "custom"
    # Nothing to watch yet is not known.
    assert found.sidebar_title == "Dead Parrot (?)"
    assert found.sidebar_icon == "mdi:bird"
    assert found.require_admin is True
    assert found.config_panel_domain is None
    custom = found.config["_panel_custom"]
    assert custom["name"] == "dead-parrot-panel"
    assert custom["embed_iframe"] is False
    # Without it `ha-panel-custom` pads the page with the safe areas itself.
    assert not custom.get("handle_safe_area")
    adr = (ROOT / "docs/adr/0014-a-page-of-its-own.md").read_text()
    upstream = (ROOT / "docs/upstream.md").read_text()
    assert "`handle_safe_area` is on" not in adr
    assert "We leave it off" in upstream
    assert "`handle_safe_area` is off" in adr
    assert "js_url" not in custom
    assert custom["module_url"].startswith(f"{panel.URL_BASE}/")
    assert custom["module_url"].endswith("/dead-parrot-panel.js")


async def test_files_are_served_as_javascript(
    hass: HomeAssistant, hass_client, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    module_url = _panel(hass).config["_panel_custom"]["module_url"]
    base = module_url.rsplit("/", 1)[0]
    client = await hass_client()
    for name in (
        "dead-parrot-panel.js",
        "tabs.js",
        "overview.js",
        "ui.js",
        "texts.js",
        "state.js",
        "sidebar-icons.js",
    ):
        response = await client.get(f"{base}/{name}")
        assert response.status == HTTPStatus.OK, name
        assert response.content_type in (
            "text/javascript",
            "application/javascript",
        ), name
    # The address changes with the content, so the files may be cached.
    response = await client.get(module_url)
    assert "max-age" in response.headers.get("Cache-Control", "")
    response = await client.get(f"{base}/icon.svg")
    assert response.status == HTTPStatus.OK
    assert response.content_type == "image/svg+xml"


def test_one_byte_in_any_file_changes_the_address(tmp_path: Path) -> None:
    copy = tmp_path / "panel"
    shutil.copytree(panel.PANEL_DIR, copy)
    before = panel.files_hash(copy)
    assert before == panel.files_hash(panel.PANEL_DIR)
    files = sorted(p for p in copy.rglob("*") if p.is_file())
    assert {p.name for p in files} >= {
        "dead-parrot-panel.js",
        "tabs.js",
        "overview.js",
        "ui.js",
        "texts.js",
        "state.js",
        "sidebar-icons.js",
        "icon.svg",
    }
    for path in files:
        data = path.read_bytes()
        path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        assert panel.files_hash(copy) != before, path.name
        path.write_bytes(data)
        assert panel.files_hash(copy) == before


def test_icon_is_the_icon_of_the_repo() -> None:
    assert (panel.PANEL_DIR / "icon.svg").read_bytes() == (
        ROOT / "docs" / "images" / "icon.svg"
    ).read_bytes()


async def test_reload_keeps_the_panel(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    before = _panel(hass)
    events = async_capture_events(hass, EVENT_PANELS_UPDATED)

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert _panel(hass) is before
    assert events == []


async def test_disable_enable_and_delete(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    module_url = _panel(hass).config["_panel_custom"]["module_url"]

    assert await hass.config_entries.async_set_disabled_by(
        config_entry.entry_id, ConfigEntryDisabler.USER
    )
    await hass.async_block_till_done()
    assert _panel(hass) is None

    assert await hass.config_entries.async_set_disabled_by(config_entry.entry_id, None)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    # The files are served once per run: the same address again.
    assert _panel(hass).config["_panel_custom"]["module_url"] == module_url

    assert await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _panel(hass) is None


async def test_delete_a_disabled_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_set_disabled_by(
        config_entry.entry_id, ConfigEntryDisabler.USER
    )
    await hass.async_block_till_done()
    events = async_capture_events(hass, EVENT_PANELS_UPDATED)
    assert await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _panel(hass) is None
    assert events == []


async def _panels(hass: HomeAssistant, client) -> dict:
    await client.send_json_auto_id({"type": "get_panels"})
    msg = await client.receive_json()
    assert msg["success"], msg
    return msg["result"]


async def test_shown_to_administrators_only(
    hass: HomeAssistant,
    hass_ws_client,
    hass_read_only_access_token: str,
    config_entry: MockConfigEntry,
    freezer,
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))

    admin = await hass_ws_client(hass)
    assert panel.PANEL_PATH in await _panels(hass, admin)

    other = await hass_ws_client(hass, hass_read_only_access_token)
    assert panel.PANEL_PATH not in await _panels(hass, other)

    # Nor after a change of name and symbol.
    await clock.at(timedelta(seconds=20))
    await _battery(hass, sensor, "5")
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")
    assert panel.PANEL_PATH not in await _panels(hass, other)
    assert panel.PANEL_PATH in await _panels(hass, admin)


# --- name and symbol (ADR-0014 section 13, #148) ------------------------------


class Clock:
    """The frozen clock, from the real now: the access token of the test
    client is not valid before the moment it was made."""

    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass = hass
        self.freezer = freezer
        self.start = dt_util.utcnow().replace(microsecond=0)
        freezer.move_to(self.start)

    async def at(self, delta: timedelta) -> None:
        await _settle(self.hass)
        self.freezer.move_to(self.start + delta)
        async_fire_time_changed(self.hass)
        await _settle(self.hass)


async def _settle(hass: HomeAssistant) -> None:
    # The state for the sidebar is worked out in a background task.
    await hass.async_block_till_done(wait_background_tasks=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def _battery(hass: HomeAssistant, device: dr.DeviceEntry, value: str) -> None:
    hass.states.async_set(_ids(hass, device)[1], value)
    await _settle(hass)


async def _call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    await _settle(hass)


def _shown(hass: HomeAssistant) -> tuple[str, str]:
    found = _panel(hass)
    return found.sidebar_title, found.sidebar_icon


def _coordinator(entry: MockConfigEntry):
    return entry.runtime_data.coordinator


@pytest.mark.parametrize("own", [True, False])
async def test_the_rows_of_the_table(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
    own: bool,
) -> None:
    monkeypatch.setattr(panel, "OWN_SYMBOLS", own)
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))

    def icon(name: str) -> str:
        return f"dead-parrot:{name}" if own else "mdi:bird"

    assert _shown(hass) == ("Just stunned (1)", icon("notice"))

    await clock.at(timedelta(seconds=20))
    await _call(
        hass, "set_check", device_id=sensor.id, check="battery", level="critical"
    )
    assert _shown(hass) == ("Ex-parrot (1)", icon("problem"))

    await clock.at(timedelta(seconds=40))
    await _battery(hass, sensor, "80")
    assert _shown(hass) == ("Dead Parrot", icon("ok"))

    # The module with the symbols only when they are on.
    icons = [u for u in hass.data[DATA_EXTRA_MODULE_URL].urls if ICONS in u]
    assert len(icons) == (1 if own else 0)


async def test_the_module_with_the_symbols_follows_setup_and_unload(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    def icons() -> list[str]:
        return [u for u in hass.data[DATA_EXTRA_MODULE_URL].urls if ICONS in u]

    await _setup(hass, config_entry)
    (url,) = icons()
    base = _panel(hass).config["_panel_custom"]["module_url"].rsplit("/", 1)[0]
    assert url == f"{base}/{ICONS}"
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert icons() == [url]
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert icons() == []


async def test_after_a_start_not_known_until_the_quiet_ten_minutes_are_over(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    hass.set_state(CoreState.starting)
    await _setup(hass, config_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle(hass)
    seen = [_shown(hass)]

    def changed(_event) -> None:
        seen.append(_shown(hass))

    hass.bus.async_listen(EVENT_PANELS_UPDATED, changed)
    for minute in range(1, 10):
        await clock.at(timedelta(minutes=minute))
        await _coordinator(config_entry).async_refresh()
    await _settle(hass)
    assert set(seen) == {("Dead Parrot (?)", "mdi:bird")}

    await clock.at(timedelta(minutes=10, seconds=30))
    await _coordinator(config_entry).async_refresh()
    await _settle(hass)
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")
    assert seen == [("Dead Parrot (?)", "mdi:bird"), ("Dead Parrot", "dead-parrot:ok")]


async def test_the_sidebar_changes_at_the_end_of_the_grace_not_a_minute_later(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    hass.set_state(CoreState.starting)
    await _setup(hass, config_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle(hass)
    assert _shown(hass) == ("Dead Parrot (?)", "mdi:bird")

    # No refresh of the coordinator: only the timer of the sidebar.
    end = _coordinator(config_entry).grace_end
    sidebar = hass.data[panel._SIDEBAR]
    assert sidebar._unsub_grace is not None
    await clock.at(end - clock.start - timedelta(seconds=1))
    assert _shown(hass) == ("Dead Parrot (?)", "mdi:bird")
    await clock.at(end - clock.start)
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")
    assert sidebar._unsub_grace is None


async def test_no_timer_for_the_grace_is_left_after_an_unload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    Clock(hass, freezer)
    _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    hass.set_state(CoreState.starting)
    await _setup(hass, config_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle(hass)
    sidebar = hass.data[panel._SIDEBAR]
    assert sidebar._unsub_grace is not None
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert sidebar._unsub_grace is None
    assert sidebar._grace_at is None


async def test_a_critical_problem_in_the_quiet_ten_minutes(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    hass.set_state(CoreState.starting)
    await _setup(hass, config_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await clock.at(timedelta(minutes=1))
    assert _shown(hass) == ("Dead Parrot (?)", "mdi:bird")

    # Daily is not enough: the start is not over.
    await _battery(hass, sensor, "5")
    assert _shown(hass) == ("Dead Parrot (1)", "mdi:bird")

    await clock.at(timedelta(minutes=2))
    await _call(
        hass, "set_check", device_id=sensor.id, check="battery", level="critical"
    )
    assert _shown(hass) == ("Ex-parrot (1)", "dead-parrot:problem")


async def test_one_entry_for_four_of_a_model_and_muting_it(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    dev_reg = dr.async_get(hass)
    sensors = [_with_battery(hass, "5") for _ in range(4)]
    for sensor in sensors:
        dev_reg.async_update_device(sensor.id, model="Acme TH1")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Just stunned (4)", "dead-parrot:notice")

    content = await websocket.async_content(
        hass, _coordinator(config_entry), "overview", "en"
    )
    (entry,) = content["blocks"]["soon"]
    (mute,) = entry["actions"]
    await clock.at(timedelta(seconds=20))
    for call in mute["calls"]:
        await _call(hass, call["action"].split(".")[1], **call["data"])
    # One device after the other: the last state, ten seconds after the first.
    await clock.at(timedelta(seconds=31))
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")

    # Undo.
    await clock.at(timedelta(seconds=50))
    for call in mute["undo"]:
        await _call(hass, call["action"].split(".")[1], **call["data"])
    await clock.at(timedelta(seconds=61))
    assert _shown(hass) == ("Just stunned (4)", "dead-parrot:notice")


async def test_the_number_is_that_of_the_subscription(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    one, two, _ = (_with_battery(hass, value) for value in ("5", "6", "50"))
    dr.async_get(hass).async_update_device(one.id, model="Acme TH1")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    for tab in ("overview", "house"):
        content = await websocket.async_content(
            hass, _coordinator(config_entry), tab, "en"
        )
        assert content["needs_you"] == 2
    assert _shown(hass)[0] == "Just stunned (2)"
    await clock.at(timedelta(seconds=20))
    await _battery(hass, two, "60")
    assert _shown(hass)[0] == "Just stunned (1)"


async def test_a_burst_is_at_most_two_changes_and_ends_right(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")
    events = async_capture_events(hass, EVENT_PANELS_UPDATED)

    # Neither name nor symbol changes: none.
    await clock.at(timedelta(seconds=20))
    await _battery(hass, sensor, "60")
    await clock.at(timedelta(seconds=40))
    assert events == []

    # Twenty changes in one second, the last one back to in order.
    for n in range(20):
        freezer.tick(0.04)
        await _battery(hass, sensor, "5" if n % 2 == 0 else "50")
    assert 1 <= len(events) <= 2
    await clock.at(timedelta(seconds=52))
    assert 1 <= len(events) <= 2
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")
    assert len(events) == 2

    # The last change is never lost.
    await clock.at(timedelta(minutes=2))
    await _battery(hass, sensor, "5")
    assert len(events) == 3
    freezer.tick(1)
    await _battery(hass, sensor, "50")
    freezer.tick(1)
    await _battery(hass, sensor, "60")
    assert len(events) == 3
    await clock.at(timedelta(minutes=2, seconds=11))
    assert len(events) == 4
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")

    # Back to what is shown before the change is due: none.
    await clock.at(timedelta(minutes=3))
    await _battery(hass, sensor, "5")
    freezer.tick(1)
    await _battery(hass, sensor, "50")
    freezer.tick(1)
    await _battery(hass, sensor, "5")
    await clock.at(timedelta(minutes=3, seconds=30))
    assert len(events) == 5
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")


async def test_a_change_keeps_the_panel_as_it_was_registered(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_client
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    before = _panel(hass)
    config = copy.deepcopy(before.config)
    await clock.at(timedelta(seconds=20))
    await _battery(hass, sensor, "5")
    after = _panel(hass)
    assert after is not before
    assert after.sidebar_title == "Just stunned (1)"
    assert after.config == config
    assert after.require_admin is True
    assert after.frontend_url_path == before.frontend_url_path == panel.PANEL_PATH
    assert after.component_name == "custom"
    assert after.config_panel_domain is None
    assert after.show_in_sidebar is before.show_in_sidebar
    assert after.sidebar_default_visible is before.sidebar_default_visible
    client = await hass_client()
    response = await client.get(config["_panel_custom"]["module_url"])
    assert response.status == HTTPStatus.OK


async def test_a_reload_changes_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")
    events = async_capture_events(hass, EVENT_PANELS_UPDATED)

    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, CONF_SUMMARY_TIME: "07:30"}
    )
    await _settle(hass)
    assert config_entry.state is ConfigEntryState.LOADED
    await clock.at(timedelta(seconds=30))
    assert events == []
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")


async def test_a_setup_that_fails_for_more_than_ten_seconds_is_not_known(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")

    with patch.object(
        IntegrationCoordinator,
        "async_config_entry_first_refresh",
        side_effect=ConfigEntryNotReady,
    ):
        await hass.config_entries.async_reload(config_entry.entry_id)
        await _settle(hass)
        assert config_entry.state is ConfigEntryState.SETUP_RETRY
        await clock.at(timedelta(seconds=10))
        assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")
        await clock.at(timedelta(seconds=12))
        assert _shown(hass) == ("Dead Parrot (?)", "mdi:bird")

    # Loaded again, it says so at once.
    await clock.at(timedelta(minutes=5))
    assert config_entry.state is ConfigEntryState.LOADED
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")


async def test_a_disabled_entry_is_gone_and_does_not_come_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    # A change that is due in ten seconds.
    await _battery(hass, sensor, "50")
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")

    assert await hass.config_entries.async_set_disabled_by(
        config_entry.entry_id, ConfigEntryDisabler.USER
    )
    await _settle(hass)
    assert _panel(hass) is None
    await clock.at(timedelta(seconds=30))
    await clock.at(timedelta(minutes=2))
    assert _panel(hass) is None

    # Enabled again, it starts as not known.
    events = async_capture_events(hass, EVENT_PANELS_UPDATED)
    assert await hass.config_entries.async_set_disabled_by(config_entry.entry_id, None)
    await _settle(hass)
    assert _shown(hass) == ("Dead Parrot", "dead-parrot:ok")
    assert len(events) == 2


async def test_a_name_of_the_user_stays(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    admin = await hass_ws_client(hass)
    await admin.send_json_auto_id(
        {
            "type": "frontend/update_panel",
            "url_path": panel.PANEL_PATH,
            "title": "Birds",
        }
    )
    assert (await admin.receive_json())["success"]

    await clock.at(timedelta(seconds=20))
    await _battery(hass, sensor, "5")
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")
    found = (await _panels(hass, admin))[panel.PANEL_PATH]
    assert found["title"] == "Birds"
    assert found["icon"] == "dead-parrot:notice"


# --- the name follows the state (#210) ---------------------------------------


async def test_the_name_is_in_the_language_of_home_assistant(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")

    await hass.config.async_update(language="de")
    await _settle(hass)
    await clock.at(timedelta(seconds=20))
    assert _shown(hass) == ("Nur betäubt (1)", "dead-parrot:notice")

    await clock.at(timedelta(seconds=40))
    await _call(
        hass, "set_check", device_id=sensor.id, check="battery", level="critical"
    )
    assert _shown(hass) == ("Ex-Papagei (1)", "dead-parrot:problem")

    # A user with another language gets the name of Home Assistant.
    await clock.at(timedelta(seconds=60))
    await hass.config.async_update(language="en")
    await _settle(hass)
    assert _shown(hass) == ("Ex-parrot (1)", "dead-parrot:problem")


async def test_nothing_is_left_subscribed_after_the_entry_is_disabled(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry)
    before = hass.bus.async_listeners().get(EVENT_CORE_CONFIG_UPDATE, 0)
    await hass.config_entries.async_set_disabled_by(
        config_entry.entry_id, ConfigEntryDisabler.USER
    )
    await hass.async_block_till_done()
    after = hass.bus.async_listeners().get(EVENT_CORE_CONFIG_UPDATE, 0)
    assert before - after == 1


async def test_plain_changes_the_name_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    clock = Clock(hass, freezer)
    _with_battery(hass, "5")
    await _setup(hass, config_entry)
    await clock.at(timedelta(seconds=1))
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")

    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, CONF_PLAIN: True}
    )
    await _settle(hass)
    assert _shown(hass) == ("Dead Parrot (1)", "mdi:alert-circle")

    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, CONF_PLAIN: False}
    )
    await _settle(hass)
    assert _shown(hass) == ("Just stunned (1)", "dead-parrot:notice")
