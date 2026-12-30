"""The Wireless Baseline integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import IntegrationConfigEntry, IntegrationCoordinator, IntegrationData
from .services import async_setup_services
from .sources import async_clear_measured
from .store import IncidentStore

PLATFORMS: list[Platform] = [Platform.BUTTON, Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, so they exist even while no entry is loaded."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: IntegrationConfigEntry) -> bool:
    """Set up Wireless Baseline from a config entry."""
    coordinator = IntegrationCoordinator(hass, entry)
    await coordinator.async_load_store()
    # A recorder that cannot answer at startup is a temporary problem: this
    # raises ConfigEntryNotReady and HA retries with back-off.
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = IntegrationData(coordinator=coordinator)
    coordinator.async_start_listening()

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
    return True


async def async_remove_entry(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> None:
    """Delete the stored incidents and measured statistics on removal."""
    await IncidentStore(hass).async_remove()
    await async_clear_measured(hass)


async def _async_update_listener(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> None:
    """Reload the entry so changed options take effect."""
    await hass.config_entries.async_reload(entry.entry_id)
