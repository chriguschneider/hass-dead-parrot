"""The page in the sidebar: registers it, its name and symbol (ADR-0014
sections 2 and 13, #146, #148).

The files of `frontend/panel/` are served below a path with a hash of their
content: the service worker answers from its cache first, and modules that
import each other do not pass a `?v=` on (`docs/upstream.md`, "Panels").

The panel is registered only if it is not there, and removed only when the
entry is disabled or deleted. When the open panel disappears, Home Assistant
sends everyone who has it open to the dashboard, and saving a message option
reloads the entry.

Name and symbol say whether something needs the user. They are worked out
whenever the coordinator tells its listeners or sends `SIGNAL_HEALTH`, also
while nobody has the page open, and changed only when they differ, at most
once in ten seconds: each change makes every browser fetch the panels, and
builds an open page anew. The last change is never lost; a change of the option
`plain` shows at once, not after ten seconds. The panel is
registered as not known, so a start never shows *in order*; not loaded for
more than ten seconds is not known again.

Who gets the panel, and whether it is in the sidebar at all, is for
`viewers.py` to say (#224); a change of name or symbol keeps both.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    HassJob,
    HomeAssistant,
    callback,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
)
from homeassistant.util import dt as dt_util

from . import overview, texts, viewers, websocket
from .const import CONF_PLAIN, DOMAIN, OWN_SYMBOLS, SIGNAL_HEALTH
from .viewers import PANEL_PATH

if TYPE_CHECKING:
    from .coordinator import IntegrationCoordinator

_LOGGER = logging.getLogger(__name__)

ELEMENT = "dead-parrot-panel"
MODULE = f"{ELEMENT}.js"
ICONS_MODULE = "sidebar-icons.js"
PANEL_DIR = Path(__file__).parent / "frontend" / "panel"
URL_BASE = f"/{DOMAIN}/panel"
# ADR-0014 section 13.
CHANGE_EVERY = timedelta(seconds=10)

_SERVED = f"{DOMAIN}_panel_url"
_SIDEBAR = f"{DOMAIN}_sidebar"


def files_hash(directory: Path) -> str:
    """A hash over the names and the content of every file in `directory`.

    Blocking: it reads the files.
    """
    digest = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        digest.update(path.relative_to(directory).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


async def _async_serve(hass: HomeAssistant) -> str:
    """Serve the files once per run of Home Assistant; the address they are
    below. A static path cannot be unregistered, and registering it twice
    raises."""
    if (base := hass.data.get(_SERVED)) is not None:
        return base
    found = await hass.async_add_executor_job(files_hash, PANEL_DIR)
    base = f"{URL_BASE}/{found}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(base, str(PANEL_DIR), cache_headers=True)]
    )
    hass.data[_SERVED] = base
    return base


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Put the page in the sidebar, unless it is there from before a reload,
    and follow the state for its name and symbol."""
    base = await _async_serve(hass)
    if not frontend.async_panel_exists(hass, PANEL_PATH):
        title, icon = overview.sidebar(
            overview.UNKNOWN, 0, OWN_SYMBOLS, _plain(hass, entry)
        )
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_PATH,
            webcomponent_name=ELEMENT,
            sidebar_title=title,
            sidebar_icon=icon,
            module_url=f"{base}/{MODULE}",
            embed_iframe=False,
            # Until `viewers` says that others see it too.
            require_admin=True,
        )
    if OWN_SYMBOLS:
        # On every dashboard, for every user: it has only drawings.
        icons_url = f"{base}/{ICONS_MODULE}"
        frontend.add_extra_js_url(hass, icons_url)
        entry.async_on_unload(lambda: frontend.remove_extra_js_url(hass, icons_url))
    sidebar: _Sidebar | None = hass.data.get(_SIDEBAR)
    if sidebar is None:
        sidebar = hass.data[_SIDEBAR] = _Sidebar(hass)
    sidebar.start()
    await viewers.async_sync(hass)

    @callback
    def _unload() -> None:
        # A reload keeps the panel; disabling sets `disabled_by` before it
        # unloads. The sidebars get back what was hidden.
        if entry.disabled_by is not None:
            async_remove(hass)
            hass.async_create_task(viewers.async_sync(hass), f"{DOMAIN} viewers")

    entry.async_on_unload(_unload)


def _plain(hass: HomeAssistant, entry: ConfigEntry | None = None) -> bool:
    """The setting `plain` of the entry, also while it is not loaded."""
    if entry is None:
        entry = next(iter(hass.config_entries.async_entries(DOMAIN)), None)
    return entry is not None and bool(entry.options.get(CONF_PLAIN))


@callback
def async_remove(hass: HomeAssistant) -> None:
    """Take the page out of the sidebar, if it is there."""
    if (sidebar := hass.data.get(_SIDEBAR)) is not None:
        sidebar.stop()
    frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)


class _Sidebar:
    """Name and symbol of the entry, while the panel is there."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._unsubs: list[CALLBACK_TYPE] = []
        self._coordinator: IntegrationCoordinator | None = None
        self._unsub_coordinator: CALLBACK_TYPE | None = None
        self._unsub_down: CALLBACK_TYPE | None = None
        self._unsub_due: CALLBACK_TYPE | None = None
        self._unsub_grace: CALLBACK_TYPE | None = None
        self._grace_at: datetime | None = None
        self._wanted: tuple[str, str] | None = None
        self._changed_at: datetime | None = None
        self._plain: bool | None = None
        self._found: dict[str, Any] | None = None
        self._building = False
        self._dirty = False
        # Home Assistant unloads the entry when it stops: nothing is left to
        # change then.
        self._went_down_job = HassJob(
            self._went_down, f"{DOMAIN} sidebar not loaded", cancel_on_shutdown=True
        )
        self._grace_job = HassJob(
            self._grace_over, f"{DOMAIN} sidebar grace", cancel_on_shutdown=True
        )
        self._due_job = HassJob(
            self._due, f"{DOMAIN} sidebar change", cancel_on_shutdown=True
        )

    @callback
    def start(self) -> None:
        if self._unsubs:
            return
        self._unsubs = [
            async_dispatcher_connect(self.hass, SIGNAL_HEALTH, self._refresh),
            async_dispatcher_connect(
                self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._entry_changed
            ),
            self.hass.bus.async_listen(
                EVENT_CORE_CONFIG_UPDATE, self._language_changed
            ),
        ]
        self._follow()

    @callback
    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        self._set_coordinator(None)
        for unsub in (self._unsub_down, self._unsub_due):
            if unsub is not None:
                unsub()
        self._unsub_down = self._unsub_due = None
        self._cancel_grace()
        self._wanted = None
        self._found = None
        self._dirty = False

    @callback
    def _set_coordinator(self, coordinator: IntegrationCoordinator | None) -> None:
        if coordinator is self._coordinator:
            return
        if self._unsub_coordinator is not None:
            self._unsub_coordinator()
            self._unsub_coordinator = None
        self._coordinator = coordinator
        if coordinator is not None:
            self._unsub_coordinator = coordinator.async_add_listener(self._refresh)
        self._watch_grace()

    @callback
    def _watch_grace(self) -> None:
        """Work the state out once more at the end of the startup grace, not
        with the next tick. The end moves when Home Assistant has started, so
        it is looked at with every refresh."""
        coordinator = self._coordinator
        at = None
        if coordinator is not None and dt_util.utcnow() < coordinator.grace_end:
            at = coordinator.grace_end
        if at == self._grace_at:
            return
        self._cancel_grace()
        if at is not None:
            self._grace_at = at
            self._unsub_grace = async_track_point_in_utc_time(
                self.hass, self._grace_job, at
            )

    @callback
    def _cancel_grace(self) -> None:
        if self._unsub_grace is not None:
            self._unsub_grace()
        self._unsub_grace = None
        self._grace_at = None

    @callback
    def _grace_over(self, _now: datetime) -> None:
        self._unsub_grace = None
        self._grace_at = None
        self._refresh()

    @callback
    def _entry_changed(self, change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            self._follow()

    @callback
    def _follow(self) -> None:
        """Follow the coordinator of the loaded entry; a reload has a new one,
        and changes nothing unless it takes longer than the page waits."""
        coordinator = websocket.loaded_coordinator(self.hass)
        self._set_coordinator(coordinator)
        if coordinator is not None:
            if self._unsub_down is not None:
                self._unsub_down()
                self._unsub_down = None
            self._refresh()
        elif self._unsub_down is None:
            self._unsub_down = async_call_later(
                self.hass, websocket.NOT_LOADED_AFTER, self._went_down_job
            )

    @callback
    def _went_down(self, _now: datetime) -> None:
        self._unsub_down = None
        if self._coordinator is None:
            self._found = None
            self._show(
                overview.sidebar(
                    overview.UNKNOWN, 0, OWN_SYMBOLS, _plain(self.hass)
                )
            )

    @callback
    def _refresh(self, *_: Any) -> None:
        """Work the state out again; one build at a time, the last one is
        never lost."""
        if self._coordinator is None:
            return
        self._watch_grace()
        self._dirty = True
        if self._building:
            return
        self._building = True
        self._dirty = False
        self.hass.async_create_background_task(
            self._async_build(self._coordinator),
            f"{DOMAIN} sidebar",
            eager_start=False,
        )

    async def _async_build(self, coordinator: IntegrationCoordinator) -> None:
        try:
            found = await websocket.async_attention(self.hass, coordinator)
        except Exception:
            _LOGGER.exception("The state for the sidebar could not be worked out")
            found = None
        finally:
            self._building = False
        if found is not None and coordinator is self._coordinator:
            self._found = found
            plain = _plain(self.hass, coordinator.config_entry)
            self._show(self._name_and_symbol(found, plain), plain)
        if self._dirty:
            self._refresh()

    def _name_and_symbol(self, found: dict[str, Any], plain: bool) -> tuple[str, str]:
        # The name is the same for every user: the language of Home Assistant,
        # not the one of a user (#210).
        return overview.sidebar(
            found["tone"],
            found["needs_you"],
            OWN_SYMBOLS,
            plain,
            found["alarm"],
            texts.language(self.hass.config.language),
        )

    @callback
    def _language_changed(self, _event: Event) -> None:
        """Home Assistant's language may have changed: the name is worked out
        again from the last state, without reading the house."""
        if self._found is not None and self._coordinator is not None:
            self._show(
                self._name_and_symbol(
                    self._found, _plain(self.hass, self._coordinator.config_entry)
                )
            )

    @callback
    def _show(self, wanted: tuple[str, str], plain: bool | None = None) -> None:
        self._wanted = wanted
        if plain is not None and plain != self._plain:
            # A change of the setting shows at once, not after the ten
            # seconds that protect from a device flapping (#185). The first
            # look is no change.
            if self._plain is not None:
                self._changed_at = None
                if self._unsub_due is not None:
                    self._unsub_due()
                    self._unsub_due = None
            self._plain = plain
        self._apply()

    @callback
    def _due(self, _now: datetime) -> None:
        self._unsub_due = None
        self._apply()

    @callback
    def _apply(self) -> None:
        """Change the entry if it differs, at most once in ten seconds."""
        if self._wanted is None or self._unsub_due is not None:
            return
        # Never when the panel is not there: that would bring back one that
        # was removed.
        panel = self.hass.data.get(frontend.DATA_PANELS, {}).get(PANEL_PATH)
        if panel is None:
            return
        title, icon = self._wanted
        if (panel.sidebar_title, panel.sidebar_icon) == (title, icon):
            return
        now = dt_util.utcnow()
        if self._changed_at is not None and now - self._changed_at < CHANGE_EVERY:
            self._unsub_due = async_call_later(
                self.hass, self._changed_at + CHANGE_EVERY - now, self._due_job
            )
            return
        self._changed_at = now
        # The configuration of the panel that is registered, not built again.
        frontend.async_register_built_in_panel(
            self.hass,
            panel.component_name,
            sidebar_title=title,
            sidebar_icon=icon,
            sidebar_default_visible=panel.sidebar_default_visible,
            frontend_url_path=panel.frontend_url_path,
            config=panel.config,
            # Who gets it is for `viewers` to say.
            require_admin=panel.require_admin,
            update=True,
            config_panel_domain=panel.config_panel_domain,
            show_in_sidebar=panel.show_in_sidebar,
        )
