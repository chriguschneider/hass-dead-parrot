"""Who sees the page (#224; ADR-0014 section 2, amendment 2027-01-02).

Administrators always see it; at first only they do. Others are switched on
one by one in the option `viewers`, and may only read. Home Assistant itself
knows only *administrators* or *everybody*, so two things are done here:

- **The lock.** `may_see_page` is asked anew for every message of the page,
  also for every later push of a subscription. Hiding alone protects nothing.
- **The entry.** While somebody who is no administrator is switched on, the
  panel is open to every user, and its address is put into `hiddenPanels` of
  each user who may not see the page: the list *Edit sidebar* writes too, in
  the frontend's user store (`docs/upstream.md`, "Panels"). It is no public
  interface, so a failure to write it is a warning only: the lock does not
  depend on it. Only our own address is taken out again, the order and the
  other hidden pages stay. It is hidden once, not at every start: the user can
  bring it back with *Edit sidebar*, and that stays.

What was done to a sidebar is kept in the store `dead_parrot.hidden_entries`,
`{user_id: {"ours": bool, "created": bool}}`. The sync makes the sidebars
match and can run any number of times, one at a time.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine, Iterable
from typing import Any

import voluptuous as vol
from homeassistant.auth import EVENT_USER_ADDED, EVENT_USER_REMOVED, EVENT_USER_UPDATED
from homeassistant.auth.models import User
from homeassistant.components import frontend, websocket_api
from homeassistant.components.frontend.storage import async_user_store
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import CONF_SHOW_IN_SIDEBAR, CONF_VIEWERS, DOMAIN, SIGNAL_VIEWERS

_LOGGER = logging.getLogger(__name__)

# The path of the page, and so its address in `hiddenPanels`.
PANEL_PATH = DOMAIN
VIEWERS = f"{DOMAIN}/viewers"
SAVE = f"{DOMAIN}/viewers/save"
ENTRY = f"{DOMAIN}/entry"
STORE_KEY = f"{DOMAIN}.hidden_entries"
STORE_VERSION = 1
# The key of the frontend's user store and the list in it
# (`docs/upstream.md`, "Panels").
SIDEBAR = "sidebar"
HIDDEN = "hiddenPanels"
OURS = "ours"
CREATED = "created"

_DATA = f"{DOMAIN}_viewers"

Marks = dict[str, dict[str, bool]]


@callback
def may_see_page(entry: ConfigEntry, user: User) -> bool:
    """Administrators always, others when they are switched on."""
    shown = entry.options.get(CONF_VIEWERS)
    return user.is_admin or (isinstance(shown, list) and user.id in shown)


@callback
def page_entry(hass: HomeAssistant) -> ConfigEntry | None:
    """The entry whose options say who sees the page, loaded or not."""
    return next(iter(hass.config_entries.async_entries(DOMAIN)), None)


@callback
def may_see(hass: HomeAssistant, user: User) -> bool:
    """`may_see_page` for the entry there is; without one, administrators."""
    entry = page_entry(hass)
    return user.is_admin if entry is None else may_see_page(entry, user)


@callback
def in_sidebar(entry: ConfigEntry) -> bool:
    return entry.options.get(CONF_SHOW_IN_SIDEBAR) is not False


async def _async_users(hass: HomeAssistant) -> list[User]:
    """People: no user Home Assistant made for itself."""
    return [u for u in await hass.auth.async_get_users() if not u.system_generated]


def _others(entry: ConfigEntry, users: Iterable[User]) -> bool:
    """Somebody is switched on who is no administrator."""
    return any(u.is_active and not u.is_admin and may_see_page(entry, u) for u in users)


class _Viewers:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.lock = asyncio.Lock()
        self.store: Store[Marks] = Store(hass, STORE_VERSION, STORE_KEY)
        self.marks: Marks | None = None

    async def async_marks(self) -> Marks:
        if self.marks is None:
            data = await self.store.async_load()
            self.marks = {
                uid: {OURS: bool(mark.get(OURS)), CREATED: bool(mark.get(CREATED))}
                for uid, mark in (data if isinstance(data, dict) else {}).items()
                if isinstance(uid, str) and isinstance(mark, dict)
            }
        return self.marks


def _viewers(hass: HomeAssistant) -> _Viewers:
    if (found := hass.data.get(_DATA)) is None:
        found = hass.data[_DATA] = _Viewers(hass)
    return found


async def _hide(
    hass: HomeAssistant, uid: str, marks: Marks, known: list[str] | None = None
) -> None:
    """Take our entry out of this user's sidebar, once."""
    if uid in marks:
        return  # done before; what the user did since is theirs
    store = await async_user_store(hass, uid)
    sidebar = dict(store.data.get(SIDEBAR) or {})
    old = sidebar.get(HIDDEN)
    if old is None and known is None:
        # Pending: the browser of this user may have a list of its own, and
        # one written here would bring its hidden pages back.
        return
    current = list(old if old is not None else known or [])
    if PANEL_PATH in current:
        marks[uid] = {OURS: False, CREATED: False}  # the user's own choice
        return
    sidebar[HIDDEN] = [*current, PANEL_PATH]
    await store.async_set_item(SIDEBAR, sidebar)
    marks[uid] = {OURS: True, CREATED: old is None}


async def _show(hass: HomeAssistant, uid: str, marks: Marks) -> None:
    """Undo `_hide`, and nothing else."""
    if (mark := marks.get(uid)) is None:
        return
    if mark[OURS]:
        store = await async_user_store(hass, uid)
        sidebar = dict(store.data.get(SIDEBAR) or {})
        if (old := sidebar.get(HIDDEN)) is not None:
            sidebar[HIDDEN] = [p for p in old if p != PANEL_PATH]
            # An empty list still covers the one in the browser.
            if mark[CREATED] and not sidebar[HIDDEN]:
                del sidebar[HIDDEN]
            await store.async_set_item(SIDEBAR, sidebar or None)
    del marks[uid]


@callback
def _set_panel(hass: HomeAssistant, require_admin: bool, show: bool) -> None:
    """Who gets the panel, and whether it is in the sidebar at all; at once,
    with the name and symbol it has."""
    panel = hass.data.get(frontend.DATA_PANELS, {}).get(PANEL_PATH)
    if panel is None or (panel.require_admin, panel.show_in_sidebar) == (
        require_admin,
        show,
    ):
        return
    frontend.async_register_built_in_panel(
        hass,
        panel.component_name,
        sidebar_title=panel.sidebar_title,
        sidebar_icon=panel.sidebar_icon,
        sidebar_default_visible=panel.sidebar_default_visible,
        frontend_url_path=panel.frontend_url_path,
        config=panel.config,
        require_admin=require_admin,
        update=True,
        config_panel_domain=panel.config_panel_domain,
        show_in_sidebar=show,
    )


async def _safely(job: Coroutine[Any, Any, None]) -> None:
    try:
        await job
    except Exception:  # noqa: BLE001 - the lock does not depend on it
        _LOGGER.warning(
            "The entry of Dead Parrot in a sidebar could not be changed",
            exc_info=True,
        )


async def async_sync(
    hass: HomeAssistant,
    known: tuple[str, list[str]] | None = None,
    *,
    off: bool = False,
) -> None:
    """Make the panel and the sidebars match the option `viewers`. `known` is
    the list of one user's browser; `off` shows all that was hidden, as when
    the integration is removed."""
    viewers = _viewers(hass)
    async with viewers.lock:
        entry = page_entry(hass)
        users = await _async_users(hass)
        marks = await viewers.async_marks()
        before = {uid: dict(mark) for uid, mark in marks.items()}
        others = (
            not off
            and entry is not None
            and entry.disabled_by is None
            and _others(entry, users)
        )
        if entry is not None:
            _set_panel(hass, not others, in_sidebar(entry))
        by_id = {u.id: u for u in users}
        for uid in list(marks):
            if (user := by_id.get(uid)) is None:
                del marks[uid]  # removed: there is no sidebar left to change
            elif not others or (entry is not None and may_see_page(entry, user)):
                await _safely(_show(hass, uid, marks))
        if others and entry is not None:
            for user in users:
                if not user.is_active or may_see_page(entry, user):
                    continue
                found = known[1] if known is not None and known[0] == user.id else None
                await _safely(_hide(hass, user.id, marks, found))
        if marks != before:
            await viewers.store.async_save(marks)
    async_dispatcher_send(hass, SIGNAL_VIEWERS)


async def async_remove(hass: HomeAssistant) -> None:
    """Show all that was hidden and forget it."""
    await async_sync(hass, off=True)
    await _viewers(hass).store.async_remove()
    hass.data.pop(_DATA, None)


@callback
def async_setup(hass: HomeAssistant) -> None:
    """The commands and the users followed, once per run of Home Assistant."""
    websocket_api.async_register_command(hass, ws_viewers)
    websocket_api.async_register_command(hass, ws_save)
    websocket_api.async_register_command(hass, ws_entry)

    @callback
    def _changed(_event: Event) -> None:
        if page_entry(hass) is not None:
            hass.async_create_task(async_sync(hass), f"{DOMAIN} viewers")

    @callback
    def _removed(event: Event) -> None:
        entry = page_entry(hass)
        uid = event.data.get("user_id")
        shown = None if entry is None else entry.options.get(CONF_VIEWERS)
        if entry is not None and isinstance(shown, list) and uid in shown:
            hass.config_entries.async_update_entry(
                entry,
                options={
                    **entry.options,
                    CONF_VIEWERS: [u for u in shown if u != uid],
                },
            )
        _changed(event)

    hass.bus.async_listen(EVENT_USER_ADDED, _changed)
    hass.bus.async_listen(EVENT_USER_UPDATED, _changed)
    hass.bus.async_listen(EVENT_USER_REMOVED, _removed)


async def _async_answer(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    users = [u for u in await _async_users(hass) if u.is_active]
    others = entry.disabled_by is None and _others(entry, users)
    marks = await _viewers(hass).async_marks()
    users.sort(key=lambda u: (not u.is_admin, (u.name or "").casefold(), u.id))
    return {
        "users": [
            {
                "id": u.id,
                "name": u.name or "",
                "admin": u.is_admin,
                "sees": (sees := may_see_page(entry, u)),
                # To be hidden, but its browser has not been seen yet.
                "pending": others and not sees and u.id not in marks,
            }
            for u in users
        ],
        "show_in_sidebar": in_sidebar(entry),
    }


def _not_loaded(connection: websocket_api.ActiveConnection, msg_id: int) -> None:
    connection.send_error(
        msg_id, websocket_api.ERR_NOT_FOUND, "Dead Parrot is not set up"
    )


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): VIEWERS})
@websocket_api.async_response
async def ws_viewers(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Every person with whether they see the page, and the entry."""
    if (entry := page_entry(hass)) is None:
        _not_loaded(connection, msg["id"])
        return
    connection.send_result(msg["id"], await _async_answer(hass, entry))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): SAVE,
        vol.Optional("changes"): [
            {vol.Required("user_id"): str, vol.Required("sees"): bool}
        ],
        vol.Optional(CONF_SHOW_IN_SIDEBAR): bool,
    }
)
@websocket_api.async_response
async def ws_save(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Switch people on or off, and the entry in the sidebar. All is checked
    first: one wrong change refuses the whole message."""
    if (entry := page_entry(hass)) is None:
        _not_loaded(connection, msg["id"])
        return
    by_id = {u.id: u for u in await _async_users(hass)}
    changes = msg.get("changes", [])
    for change in changes:
        user = by_id.get(change["user_id"])
        if user is None:
            connection.send_error(
                msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown user"
            )
            return
        if user.is_admin and not change["sees"]:
            connection.send_error(
                msg["id"],
                websocket_api.ERR_NOT_ALLOWED,
                "Administrators always see the page",
            )
            return
    options = dict(entry.options)
    shown = options.get(CONF_VIEWERS)
    found = list(shown) if isinstance(shown, list) else []
    for change in changes:
        uid = change["user_id"]
        if change["sees"] and not by_id[uid].is_admin and uid not in found:
            found.append(uid)
        elif not change["sees"] and uid in found:
            found.remove(uid)
    if found:
        options[CONF_VIEWERS] = found
    else:
        options.pop(CONF_VIEWERS, None)
    if CONF_SHOW_IN_SIDEBAR in msg:
        if msg[CONF_SHOW_IN_SIDEBAR]:
            options.pop(CONF_SHOW_IN_SIDEBAR, None)
        else:
            options[CONF_SHOW_IN_SIDEBAR] = False
    hass.config_entries.async_update_entry(entry, options=options)
    await async_sync(hass)
    connection.send_result(msg["id"], await _async_answer(hass, entry))


@websocket_api.websocket_command(
    {vol.Required("type"): ENTRY, vol.Required("known"): [str]}
)
@websocket_api.async_response
async def ws_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The browser of a user tells its own hidden pages; about this user
    only."""
    if page_entry(hass) is not None:
        await async_sync(hass, (connection.user.id, list(msg["known"])))
    connection.send_result(msg["id"])
