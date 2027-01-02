"""The Dead Parrot integration, with its own dashboard card."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from . import groups, panel, viewers, websocket
from .const import DOMAIN, PAGE_OPTIONS, SIGNAL_HEALTH, VERSION
from .coordinator import (
    IntegrationConfigEntry,
    IntegrationCoordinator,
    IntegrationData,
    group_ids,
)
from .notify import Notifier, remove_issues
from .services import async_setup_services
from .sources import async_clear_measured
from .store import (
    BatteryStore,
    DeviceStore,
    IncidentStore,
    MessagesStore,
    SettingsStore,
    UpdatesStore,
)

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.DATE,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_FILENAME = "dead-parrot-card.js"
CARD_URL_BASE = f"/{DOMAIN}/frontend"
# The file is read from disk on every request; ?v= makes browsers fetch it
# again after an update instead of running a cached old card.
CARD_URL = f"{CARD_URL_BASE}/{CARD_FILENAME}?v={VERSION}"
_STATIC_PATH_REGISTERED = f"{DOMAIN}_card_static_path"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions and the command of the page, so they exist even
    while no entry is loaded."""
    async_setup_services(hass)
    websocket.async_setup(hass)
    viewers.async_setup(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: IntegrationConfigEntry) -> bool:
    """Set up Dead Parrot from a config entry."""
    # Before the first refresh: while the recorder cannot answer the card still
    # loads and says so instead of "custom element doesn't exist".
    # async_on_unload also runs when setup is retried.
    await _async_register_card(hass)
    entry.async_on_unload(lambda: remove_extra_js_url(hass, CARD_URL))
    # Also before it: the page says that Dead Parrot is not running.
    await panel.async_setup_entry(hass, entry)

    coordinator = IntegrationCoordinator(hass, entry)
    await coordinator.async_load_store()
    # A recorder that cannot answer at startup is a temporary problem: this
    # raises ConfigEntryNotReady and HA retries with back-off.
    await coordinator.async_config_entry_first_refresh()
    notifier = Notifier(hass, entry, coordinator)
    await notifier.async_load()
    entry.runtime_data = IntegrationData(
        coordinator=coordinator, notifier=notifier, options=dict(entry.options)
    )
    coordinator.async_start_listening()
    notifier.async_start()

    # The groups hang below the Dead Parrot device: it is there before them.
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        entry_type=dr.DeviceEntryType.SERVICE,
        name="Dead Parrot",
    )
    # Before the update listener: adding a subentry calls it.
    _async_follow_groups(entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _remove_battery_type_texts(hass, entry)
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
    """Delete the stored incidents, devices, settings, battery data, sent
    messages and measured statistics on removal, the repair issues of
    targets and the page in the sidebar; the sidebars get back what was
    hidden."""
    panel.async_remove(hass)
    await viewers.async_remove(hass)
    await IncidentStore(hass).async_remove()
    await DeviceStore(hass).async_remove()
    await SettingsStore(hass).async_remove()
    await BatteryStore(hass).async_remove()
    await MessagesStore(hass).async_remove()
    await UpdatesStore(hass).async_remove()
    remove_issues(hass)
    await async_clear_measured(hass)


def _remove_battery_type_texts(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> None:
    """The text "Battery type" of 0.1.0-beta.2 is a select and a number now
    (#82); the stored data did not change."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == Platform.TEXT:
            registry.async_remove(entity.entity_id)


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


@callback
def _async_follow_groups(
    entry: IntegrationConfigEntry, coordinator: IntegrationCoordinator
) -> None:
    """A subentry for every automatic group that has a device (ADR-0010); a
    device in a group of one's own is not in one.

    One the user deleted comes back at the next setup only: a key seen in
    this setup is not added again.
    """
    hass = coordinator.hass
    seen = set(group_ids(entry))

    @callback
    def _add() -> None:
        watcher = coordinator.devices
        used = {
            group.key
            for device_id in watcher.raw
            if (group := watcher.group_of(device_id)[1]) is not groups.OWN
        }
        for key in groups.missing(used, seen):
            seen.add(key)
            hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType({groups.KEY: key}),
                    subentry_type=groups.SUBENTRY_TYPE,
                    title=groups.TITLES[key],
                    unique_id=key,
                ),
            )

    _add()
    # At setup no update listener is there yet to tell the devices; later
    # it is (`_async_update_listener`).
    coordinator.devices.group_ids = group_ids(entry)
    entry.async_on_unload(coordinator.async_add_listener(_add))


def _without_plain(options: Mapping[str, Any]) -> dict[str, Any]:
    """The options without those of the page alone: `plain`, `viewers` and
    `show_in_sidebar`."""
    return {
        key: value for key, value in options.items() if key not in PAGE_OPTIONS
    }


async def _async_update_listener(
    hass: HomeAssistant, entry: IntegrationConfigEntry
) -> None:
    """Reload the entry so changed options take effect. A group subentry
    added or deleted does not reload it: that would start the quiet 10
    minutes again (ADR-0010 section 3)."""
    data = entry.runtime_data
    if dict(entry.options) == data.options:
        data.coordinator.async_groups_changed()
        return
    if _without_plain(entry.options) == _without_plain(data.options):
        # Only the options of the page: it and the sidebar work their content
        # and who sees it out anew, nothing else (ADR-0014 section 10).
        # Reloading would stop the page for seconds. Changed together with
        # another option it reloads, once.
        data.options = dict(entry.options)
        async_dispatcher_send(hass, SIGNAL_HEALTH)
        await viewers.async_sync(hass)
        return
    await hass.config_entries.async_reload(entry.entry_id)
