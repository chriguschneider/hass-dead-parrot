"""The page in the sidebar: registers it, its name and symbol (ADR-0014
sections 2 and 13, #146).

The files of `frontend/panel/` are served below a path with a hash of their
content: the service worker answers from its cache first, and modules that
import each other do not pass a `?v=` on (`docs/upstream.md`, "Panels").

The panel is registered only if it is not there, and removed only when the
entry is disabled or deleted. When the open panel disappears, Home Assistant
sends everyone who has it open to the dashboard, and saving a message option
reloads the entry.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN

PANEL_PATH = DOMAIN
ELEMENT = "dead-parrot-panel"
MODULE = f"{ELEMENT}.js"
TITLE = "Dead Parrot"
# ADR-0014 section 13: until our symbols are proven on a test instance.
ICON = "mdi:bird"
PANEL_DIR = Path(__file__).parent / "frontend" / "panel"
URL_BASE = f"/{DOMAIN}/panel"

_SERVED = f"{DOMAIN}_panel_url"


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
    """Serve the files once per run of Home Assistant; the address of the
    module. A static path cannot be unregistered, and registering it twice
    raises."""
    if (url := hass.data.get(_SERVED)) is not None:
        return url
    found = await hass.async_add_executor_job(files_hash, PANEL_DIR)
    base = f"{URL_BASE}/{found}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(base, str(PANEL_DIR), cache_headers=True)]
    )
    url = hass.data[_SERVED] = f"{base}/{MODULE}"
    return url


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Put the page in the sidebar, unless it is there from before a reload."""
    module_url = await _async_serve(hass)
    if not frontend.async_panel_exists(hass, PANEL_PATH):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_PATH,
            webcomponent_name=ELEMENT,
            sidebar_title=TITLE,
            sidebar_icon=ICON,
            module_url=module_url,
            embed_iframe=False,
            require_admin=True,
            handle_safe_area=True,
        )

    @callback
    def _unload() -> None:
        # A reload keeps the panel; disabling sets `disabled_by` before it
        # unloads.
        if entry.disabled_by is not None:
            async_remove(hass)

    entry.async_on_unload(_unload)


@callback
def async_remove(hass: HomeAssistant) -> None:
    """Take the page out of the sidebar, if it is there."""
    frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
