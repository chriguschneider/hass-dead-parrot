"""The page in the sidebar: registered, served, kept over a reload (#146)."""

from __future__ import annotations

import shutil
from http import HTTPStatus
from pathlib import Path

from homeassistant.components.frontend import DATA_PANELS, EVENT_PANELS_UPDATED
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.dead_parrot import panel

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
    assert found.sidebar_title == "Dead Parrot"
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
) -> None:
    await _setup(hass, config_entry)

    admin = await hass_ws_client(hass)
    assert panel.PANEL_PATH in await _panels(hass, admin)

    other = await hass_ws_client(hass, hass_read_only_access_token)
    assert panel.PANEL_PATH not in await _panels(hass, other)
