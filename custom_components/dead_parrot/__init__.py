"""The Dead Parrot integration, with its own dashboard card."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, VERSION
from .coordinator import (
    IntegrationConfigEntry,
    IntegrationCoordinator,
    IntegrationData,
    async_note_start,
)
from .notify import Notifier, remove_issues
from .services import async_setup_services
from .sources import async_clear_measured
from .store import DeviceStore, IncidentStore, MessagesStore, SettingsStore

PLATFORMS: list[Platform] = [Platform.BUTTON, Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_FILENAME = "dead-parrot-card.js"
CARD_URL_BASE = f"/{DOMAIN}/frontend"
# The file is read from disk on every request; ?v= makes browsers fetch it
# again after an update instead of running a cached old card.
CARD_URL = f"{CARD_URL_BASE}/{CARD_FILENAME}?v={VERSION}"
_STATIC_PATH_REGISTERED = f"{DOMAIN}_card_static_path"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, so they exist even while no entry is loaded."""
    async_setup_services(hass)
    # The start is noted even when no entry is loaded at that moment, e.g.
    # one whose setup is retried later (#56).
    if hass.state is not CoreState.running:
        async_at_started(hass, async_note_start)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: IntegrationConfigEntry) -> bool:
    """Set up Dead Parrot from a config entry."""
    # Before the first refresh: while the recorder cannot answer the card still
    # loads and says so instead of "custom element doesn't exist".
    # async_on_unload also runs when setup is retried.
    await _async_register_card(hass)
    entry.async_on_unload(lambda: remove_extra_js_url(hass, CARD_URL))

    coordinator = IntegrationCoordinator(hass, entry)
    await coordinator.async_load_store()
    # A recorder that cannot answer at startup is a temporary problem: this
    # raises ConfigEntryNotReady and HA retries with back-off.
    await coordinator.async_config_entry_first_refresh()
    notifier = Notifier(hass, entry, coordinator)
    await notifier.async_load()
    entry.runtime_data = IntegrationData(coordinator=coordinator, notifier=notifier)
    coordinator.async_start_listening()
    notifier.async_start()

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # The steps of the first check wait until the event entity listens, and
    # during a restart until Home Assistant has started: it arms automation
    # triggers just before that, so an earlier event would reach none.
    entry.async_on_unload(async_at_started(hass, coordinator.async_release_steps))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> bool:
    """Unload a config entry."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    # A reload creates a new store object that would not see a pending save.
    await entry.runtime_data.coordinator.async_save_now()
    await entry.runtime_data.notifier.async_save_now()
    return True


async def async_remove_entry(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> None:
    """Delete the stored incidents, devices, settings, sent messages and
    measured statistics on removal, and the repair issues of targets."""
    await IncidentStore(hass).async_remove()
    await DeviceStore(hass).async_remove()
    await SettingsStore(hass).async_remove()
    await MessagesStore(hass).async_remove()
    remove_issues(hass)
    await async_clear_measured(hass)


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve frontend/ and load the card on every dashboard.

    HA cannot unregister a static path and registering one twice raises, so
    the path is added once per HA run. The module URL is added on every setup
    and removed on every unload, so a reload neither loses nor doubles it.
    """
    if not hass.data.get(_STATIC_PATH_REGISTERED):
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    CARD_URL_BASE,
                    str(Path(__file__).parent / "frontend"),
                    cache_headers=False,
                )
            ]
        )
        hass.data[_STATIC_PATH_REGISTERED] = True
    add_extra_js_url(hass, CARD_URL)


async def _async_update_listener(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> None:
    """Reload the entry so changed options take effect."""
    await hass.config_entries.async_reload(entry.entry_id)
