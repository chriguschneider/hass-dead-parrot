"""The page subscribes to the content of a tab (ADR-0014 section 3, #144).

One command, `dead_parrot/subscribe` with `tab` and `language`, for
everybody who may see the page (`viewers.py`, #224): administrators get what
they always got, one switched on who is no administrator reads only, without
*Setup*, `actions`, links or the reasons of integrations. It is asked anew
before every push. It is internal: page and integration always come
together. The whole content is sent at once, then again only when it differs
from what was sent last, at most once a second; the last change is never
lost. Each tab is built once per language and kind of reader, whoever looks
at it, and not at all while nobody does.

The content is built again when the coordinator tells its listeners or sends
`SIGNAL_HEALTH`, when the state of a config entry, a device, an area or a
floor changes, and once a minute for the durations and new notify targets.
The tab `settings` changes its options by actions only, `set_messages` among
them; a change of the options reloads the entry, except `plain`, the one option
that does not (`set_page`). It outlives a reload of
the entry and follows the new coordinator; while the entry is not loaded
nothing is sent, and after 10 seconds, or at the start, `not_loaded`.

A second command, `dead_parrot/history` with `device_id` and `language`,
answers once with the dropouts of one piece of network equipment in the last
24 hours and what its uptime sensor proves (ADR-0014 section 6). The states
of that one entity are read from the recorder, in its own thread, and not
kept (ADR-0002, amendment 2027-01-01).

A third, `dead_parrot/devices`, answers once with every watched device, its
name, room and group, sorted by name, to choose the devices of a group of
one's own (#156).

The reason Home Assistant gives for an integration that does not load can
contain an address or an account: it goes to this command only, never to a
log line, a sensor, a message or the diagnostics (ADR-0014 section 5).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.auth.models import User
from homeassistant.components import websocket_api
from homeassistant.components.recorder import history
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_time_interval,
)
from homeassistant.helpers.recorder import get_instance
from homeassistant.helpers.translation import async_get_translations
from homeassistant.loader import Integration, async_get_integrations
from homeassistant.util import dt as dt_util

from . import (
    batteries,
    causes,
    groups,
    incidents,
    overview,
    questions,
    settings,
    texts,
    viewers,
)
from .checks import OFFLINE, UPDATE, dropouts
from .checks.offline import WAITING
from .const import (
    CONF_EXCLUDED_DEVICES,
    CONF_LANGUAGE,
    CONF_PLAIN,
    CONF_RADIOS_OFF,
    CONF_SAY_WHEN_OVER,
    CONF_SETUP_STEP,
    CONF_SUMMARY_TIME,
    CONF_TARGETS,
    CONF_URGENT_BREAKS_THROUGH,
    DOMAIN,
    LANGUAGE_AUTO,
    RADIOS,
    SIGNAL_HEALTH,
    SIGNAL_VIEWERS,
)
from .defaults import GROUP_KEYS
from .house import Area, Floor, Layout
from .house import house as house_content
from .levels import CheckResult
from .messages import Problem
from .notify import device_name_of, names_of, options_of, targets_offered
from .settings import GROUP, Key

if TYPE_CHECKING:
    from .coordinator import IntegrationCoordinator

_LOGGER = logging.getLogger(__name__)

SUBSCRIBE = f"{DOMAIN}/subscribe"
HISTORY = f"{DOMAIN}/history"
DEVICES = f"{DOMAIN}/devices"
# Far more than the 336 changes a day of the access point measured in #46
# (docs/upstream.md, "Dropouts"): the query stays bounded.
HISTORY_LIMIT = 5000
RECORDER = "recorder"
# ADR-0014 section 3: at most once a second; section 13: not running for more
# than ten seconds is not known.
THROTTLE = timedelta(seconds=1)
NOT_LOADED_AFTER = timedelta(seconds=10)
TICK = timedelta(minutes=1)

OVERVIEW = "overview"
HOUSE = "house"
SETTINGS = "settings"

# Why a group has no choice for *Updates* when none of its devices has an update.
NO_UPDATE_ENTITY = "none"

# The kinds of reader: an administrator, and one switched on who may only read.
ADMIN = "admin"
READER = "reader"

_HUB = f"{DOMAIN}_page"


@dataclass(frozen=True, slots=True)
class Page:
    """What every tab is built from; `hass` and `coordinator` for what only
    one tab needs."""

    house: overview.House
    now: datetime
    lang: str
    names: texts.Names
    hass: HomeAssistant
    coordinator: IntegrationCoordinator


def _overview(page: Page) -> dict[str, Any]:
    return overview.overview(page.house, page.now, page.lang, page.names)


def _house(page: Page) -> dict[str, Any]:
    layout = _layout(page.hass, page.coordinator, page.house.health)
    return house_content(page.house, layout, page.now, page.lang, page.names)


def _settings(page: Page) -> dict[str, Any]:
    """The tab *Setup*: the messages, the groups and the mutes, and a line on
    what is set in each (ADR-0014 section 8)."""
    hass, coordinator, lang = page.hass, page.coordinator, page.lang
    messages = _messages(hass, coordinator.config_entry)
    found_groups = _groups(hass, coordinator, lang)
    muted = _muted(hass, coordinator, page.now, lang, page.house.plain)
    summary = messages[CONF_SUMMARY_TIME][:5]
    chosen = sum(1 for target in messages[CONF_TARGETS] if target["chosen"])
    found_devices = _watching(hass, coordinator)
    found_batteries = _batteries(hass, coordinator)
    types_missing = sum(1 for b in found_batteries if b["type"] is None)
    step = coordinator.config_entry.data.get(CONF_SETUP_STEP)
    return {
        "messages": messages,
        "groups": found_groups,
        "muted": muted,
        "page": {CONF_PLAIN: page.house.plain},
        "devices": found_devices,
        "batteries": found_batteries,
        "battery_types": batteries.options(coordinator.devices.battery_types()),
        "setup": {"pending": step is not None, "step": step or 0},
        "areas": {
            "devices": texts.devices_line(
                found_devices["checked"], len(found_devices["left_out"]), lang
            ),
            "batteries": texts.batteries_line(types_missing, lang),
            "messages": texts.messages_line(chosen, summary, lang),
            "groups": texts.groups_line(
                len(found_groups), sum(1 for g in found_groups if g["own"]), lang
            ),
            "muted": texts.muted_line(len(muted), lang),
        },
    }


# From tab to the function that builds its content; a later tab is one more
# row (ADR-0014 section 10).
BUILDERS: dict[str, Callable[[Page], Mapping[str, Any]]] = {
    OVERVIEW: _overview,
    HOUSE: _house,
    SETTINGS: _settings,
}


@callback
def async_setup(hass: HomeAssistant) -> None:
    """Register the command, once per run of Home Assistant."""
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_history)
    websocket_api.async_register_command(hass, ws_devices)


@callback
def reader_kind(hass: HomeAssistant, user: User) -> str | None:
    """`admin`, `reader` for one switched on who may only read, or None for
    one who gets nothing (#224)."""
    if user.is_admin:
        return ADMIN
    return READER if viewers.may_see(hass, user) else None


def _unauthorized(connection: websocket_api.ActiveConnection, msg_id: int) -> None:
    connection.send_error(
        msg_id, websocket_api.ERR_UNAUTHORIZED, "Not allowed to see Dead Parrot"
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): SUBSCRIBE,
        vol.Required("tab"): str,
        vol.Required("language"): str,
    }
)
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the content of a tab now and whenever it changes, to everybody
    who may see the page; *Setup* to administrators only. Asked anew before
    every push: one switched off gets an error and nothing more."""
    tab = msg["tab"]
    msg_id = msg["id"]
    user = connection.user
    kind = reader_kind(hass, user)
    if kind is None or (tab == SETTINGS and kind != ADMIN):
        _unauthorized(connection, msg_id)
        return
    if tab not in BUILDERS:
        connection.send_error(
            msg_id, websocket_api.ERR_NOT_FOUND, f"Unknown tab: {tab}"
        )
        return

    @callback
    def _allowed() -> bool:
        if reader_kind(hass, user) == kind:
            return True
        if (unsubscribe := connection.subscriptions.pop(msg_id, None)) is not None:
            unsubscribe()
            # The frontend library ignores an error on a subscription that has
            # answered: the page is told as an event first.
            connection.send_message(
                websocket_api.event_message(msg_id, {"state": "revoked"})
            )
        _unauthorized(connection, msg_id)
        return False

    @callback
    def _send(content: Mapping[str, Any]) -> None:
        if _allowed():
            connection.send_message(websocket_api.event_message(msg_id, content))

    connection.send_result(msg_id)
    hub: _Hub | None = hass.data.get(_HUB)
    if hub is None:
        hub = hass.data[_HUB] = _Hub(hass)
    connection.subscriptions[msg_id] = hub.subscribe(
        tab, texts.language(msg["language"]), _send, kind, _allowed
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): HISTORY,
        vol.Required("device_id"): str,
        vol.Required("language"): str,
    }
)
@websocket_api.async_response
async def ws_history(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """The dropouts of the last 24 hours of one piece of network equipment,
    with or without a problem, and the hint (ADR-0014 section 6); for
    everybody who may see the page."""
    if reader_kind(hass, connection.user) is None:
        _unauthorized(connection, msg["id"])
        return
    coordinator = loaded_coordinator(hass)
    device = None
    if coordinator is not None:
        watcher = coordinator.devices
        device = watcher.devices.get(watcher.main_of(msg["device_id"]))
    if device is None or not device.has_dropouts or device.network_state is None:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_FOUND,
            "No network equipment with the check dropouts",
        )
        return
    now = dt_util.utcnow()
    states = await _async_states(hass, device.network_state, now)
    start, hours = dropouts.hourly(states, now)
    known = [h for h in hours if h is not None]
    hint = None
    if (started := _started(hass, device.members, now)) is not None:
        hint = texts.restart_hint(
            started,
            start,
            texts.language(msg["language"]),
            now,
            texts.Names(tz=dt_util.get_default_time_zone()),
        )
    connection.send_result(
        msg["id"],
        {
            "hours": hours,
            "start": start.isoformat(),
            "total": sum(known) if known else None,
            "hint": hint,
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): DEVICES})
@callback
def ws_devices(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Every watched device once, by its main id, with the subentry id of
    its group: what can be chosen for a group of one's own."""
    coordinator = loaded_coordinator(hass)
    if coordinator is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "Dead Parrot is not loaded"
        )
        return
    watcher = coordinator.devices
    devices = []
    for device_id in watcher.raw:
        if (found := device_name_of(hass, coordinator, device_id)) is None:
            continue
        devices.append(
            {
                "device_id": device_id,
                "name": found.name,
                "room": found.area,
                "group_id": watcher.group_id(device_id),
            }
        )
    devices.sort(key=lambda d: (d["name"].casefold(), d["device_id"]))
    connection.send_result(msg["id"], {"devices": devices})


async def _async_states(
    hass: HomeAssistant, entity_id: str, now: datetime
) -> list[tuple[datetime, str]]:
    """The states of one entity in the last 24 hours, the one in force at
    their start included; none without a recorder or when it leaves the
    entity out."""
    if RECORDER not in hass.config.components:
        return []
    instance = get_instance(hass)
    if instance.entity_filter is not None and not instance.entity_filter(entity_id):
        return []
    # One indexed query for one entity, without attributes, in the recorder's
    # own thread (ADR-0014 section 6).
    found = await instance.async_add_executor_job(
        partial(
            history.state_changes_during_period,
            hass,
            now - dropouts.SHOWN,
            now,
            entity_id,
            no_attributes=True,
            limit=HISTORY_LIMIT,
        )
    )
    return [(state.last_changed, state.state) for state in found.get(entity_id, [])]


@callback
def _started(
    hass: HomeAssistant, device_ids: Iterable[str], now: datetime
) -> datetime | None:
    """The last start from an enabled `uptime` sensor of the device; None
    without one or while it has no valid time (docs/upstream.md, "Panels")."""
    registry = er.async_get(hass)
    entries = sorted(
        (
            entry
            for device_id in device_ids
            for entry in er.async_entries_for_device(registry, device_id)
        ),
        key=lambda entry: entry.entity_id,
    )
    for entry in entries:
        if (
            entry.domain != "sensor"
            or entry.disabled_by is not None
            or (entry.device_class or entry.original_device_class)
            != SensorDeviceClass.UPTIME
        ):
            continue
        state = hass.states.get(entry.entity_id)
        started = None if state is None else dt_util.parse_datetime(state.state)
        if started is not None and started.tzinfo is not None and started <= now:
            return started
    return None


@callback
def loaded_coordinator(hass: HomeAssistant) -> IntegrationCoordinator | None:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data.coordinator
    return None


class _Feed:
    """One tab in one language for one kind of reader, with everyone who
    looks at it."""

    def __init__(self, hub: _Hub, tab: str, lang: str, kind: str) -> None:
        self._hub = hub
        self.tab = tab
        self.lang = lang
        self.kind = kind
        self.sends: list[Callable[[Mapping[str, Any]], None]] = []
        # Of each send: whether it may still be sent to, and when not it ends.
        self.allowed: dict[Callable[..., None], Callable[[], bool]] = {}
        self.sent: Mapping[str, Any] | None = None
        self._last: datetime | None = None
        self._dirty = False
        self._building = False
        self._unsub_timer: CALLBACK_TYPE | None = None

    @callback
    def schedule(self) -> None:
        """Build again now, or one second after the last build."""
        self._dirty = True
        if self._building or self._unsub_timer is not None:
            return
        now = dt_util.utcnow()
        if self._last is None or now - self._last >= THROTTLE:
            self._start()
        else:
            self._unsub_timer = async_call_later(
                self._hub.hass, self._last + THROTTLE - now, self._timer
            )

    @callback
    def _timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        self._start()

    @callback
    def _start(self) -> None:
        self._building = True
        self._dirty = False
        self._last = dt_util.utcnow()
        self._hub.hass.async_create_background_task(
            self._async_build(), f"{DOMAIN} page {self.tab}", eager_start=False
        )

    async def _async_build(self) -> None:
        try:
            content = await self._hub.async_build(self.tab, self.lang, self.kind)
        except Exception:
            _LOGGER.exception("The tab %s could not be built", self.tab)
            content = None
        finally:
            self._building = False
        if not self.sends:
            return
        if content is not None and content != self.sent:
            self.sent = content
            for send in list(self.sends):
                send(content)
        if self._dirty:
            self.schedule()

    @callback
    def cancel(self) -> None:
        self.sends.clear()
        self.allowed.clear()
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None


class _Hub:
    """The subscriptions of the page, and what they follow while there are
    any."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._feeds: dict[tuple[str, str, str], _Feed] = {}
        self._unsubs: list[CALLBACK_TYPE] = []
        self._coordinator: IntegrationCoordinator | None = None
        self._unsub_coordinator: CALLBACK_TYPE | None = None
        self._unsub_down: CALLBACK_TYPE | None = None
        self._unsub_grace: CALLBACK_TYPE | None = None
        self._grace_at: datetime | None = None
        # Not loaded for more than 10 seconds, or since the first subscriber.
        self._down = False

    @callback
    def subscribe(
        self,
        tab: str,
        lang: str,
        send: Callable[[Mapping[str, Any]], None],
        kind: str = ADMIN,
        allowed: Callable[[], bool] = lambda: True,
    ) -> CALLBACK_TYPE:
        if not self._feeds:
            self._start()
        key = (tab, lang, kind)
        feed = self._feeds.get(key)
        if feed is None:
            feed = self._feeds[key] = _Feed(self, tab, lang, kind)
            feed.sends.append(send)
            feed.allowed[send] = allowed
            feed.schedule()
        else:
            feed.sends.append(send)
            feed.allowed[send] = allowed
            if feed.sent is not None:
                send(feed.sent)

        @callback
        def _unsubscribe() -> None:
            feed.allowed.pop(send, None)
            if send in feed.sends:
                feed.sends.remove(send)
            if not feed.sends and self._feeds.get(key) is feed:
                feed.cancel()
                del self._feeds[key]
                if not self._feeds:
                    self._stop()

        return _unsubscribe

    @callback
    def _start(self) -> None:
        hass = self.hass
        self._unsubs = [
            async_dispatcher_connect(hass, SIGNAL_HEALTH, self._changed),
            async_dispatcher_connect(hass, SIGNAL_VIEWERS, self._ask_again),
            async_dispatcher_connect(
                hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._entry_changed
            ),
            hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._changed),
            hass.bus.async_listen(ar.EVENT_AREA_REGISTRY_UPDATED, self._changed),
            hass.bus.async_listen(fr.EVENT_FLOOR_REGISTRY_UPDATED, self._changed),
            async_track_time_interval(hass, self._changed, TICK),
        ]
        self._down = self._loaded() is None
        self._follow()

    @callback
    def _stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        self._set_coordinator(None)
        self._cancel_down()
        self._cancel_grace()
        self._down = False

    @callback
    def _loaded(self) -> IntegrationCoordinator | None:
        return loaded_coordinator(self.hass)

    @callback
    def _set_coordinator(self, coordinator: IntegrationCoordinator | None) -> None:
        if coordinator is self._coordinator:
            return
        if self._unsub_coordinator is not None:
            self._unsub_coordinator()
            self._unsub_coordinator = None
        self._coordinator = coordinator
        if coordinator is not None:
            self._unsub_coordinator = coordinator.async_add_listener(self._changed)
        self._watch_grace()

    @callback
    def _watch_grace(self) -> None:
        """Build once more at the end of the startup grace: the line about the
        start goes then, not with the next tick. The end moves when Home
        Assistant has started, so it is looked at with every change."""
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
                self.hass, self._grace_over, at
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
        self._changed()

    @callback
    def _cancel_down(self) -> None:
        if self._unsub_down is not None:
            self._unsub_down()
            self._unsub_down = None

    @callback
    def _follow(self) -> None:
        """Follow the coordinator of the loaded entry; a reload has a new one."""
        coordinator = self._loaded()
        self._set_coordinator(coordinator)
        if coordinator is not None:
            self._cancel_down()
            self._down = False
        elif not self._down and self._unsub_down is None:
            self._unsub_down = async_call_later(
                self.hass, NOT_LOADED_AFTER, self._went_down
            )
        self._changed()

    @callback
    def _went_down(self, _now: datetime) -> None:
        self._unsub_down = None
        self._down = True
        self._changed()

    @callback
    def _entry_changed(self, change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            self._ask_again()
            # The last subscriber may have been cut off: then it is stopped.
            if self._feeds:
                self._follow()
        else:
            self._changed()

    @callback
    def _ask_again(self, *_: Any) -> None:
        """Whether every subscriber may still see what it gets; one who may
        not gets an error and nothing more, also when nothing changed."""
        for feed in list(self._feeds.values()):
            for allowed in list(feed.allowed.values()):
                allowed()

    @callback
    def _changed(self, *_: Any) -> None:
        self._watch_grace()
        for feed in list(self._feeds.values()):
            feed.schedule()

    async def async_build(
        self, tab: str, lang: str, kind: str = ADMIN
    ) -> Mapping[str, Any] | None:
        """The content of a tab; None while nothing is to be sent."""
        coordinator = self._coordinator
        if coordinator is None:
            content = overview.not_loaded(lang) if self._down else None
        else:
            content = await async_content(
                self.hass, coordinator, tab, lang, reasons=kind == ADMIN
            )
        if content is not None and kind != ADMIN:
            content = overview.for_reader(content)
        return content


async def async_content(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    tab: str,
    lang: str,
    *,
    reasons: bool = True,
) -> dict[str, Any]:
    """The content of a tab as it is now; without `reasons` none of an
    integration is read (ADR-0014 section 5)."""
    now = dt_util.utcnow()
    house, names = await _async_house(hass, coordinator, lang, now, reasons)
    content = dict(BUILDERS[tab](Page(house, now, lang, names, hass, coordinator)))
    # The tab *Today* shows the number also while another tab is open.
    content["needs_you"] = overview.attention(house)["needs_you"]
    return content


async def async_attention(
    hass: HomeAssistant, coordinator: IntegrationCoordinator
) -> dict[str, Any]:
    """Tone and number of *Needs you* as they are now, from the same house
    as the tabs: what the sidebar shows (ADR-0014 section 13)."""
    house, _ = await _async_house(hass, coordinator, texts.EN, dt_util.utcnow())
    return overview.attention(house)


@callback
def _layout(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    health: Mapping[str, Mapping[str, CheckResult]],
) -> Layout:
    """Floors, rooms, and what the watcher knows, for the tab *House*."""
    watcher = coordinator.devices
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    rooms: dict[str, str | None] = {}
    for device_id, results in health.items():
        if device_id in results:
            # An own check without a device is in the room of its entity.
            entity_id = next(iter(watcher.own_entities(device_id)), None)
            entity = None if entity_id is None else ent_reg.async_get(entity_id)
            rooms[device_id] = None if entity is None else entity.area_id
        else:
            device = dev_reg.async_get(device_id)
            rooms[device_id] = None if device is None else device.area_id

    def name(device_id: str) -> str | None:
        found = device_name_of(hass, coordinator, device_id)
        return None if found is None else found.name

    unchecked = [
        (reason, found)
        for device_id, reason in watcher.unchecked().items()
        if device_id not in health and (found := name(device_id)) is not None
    ]
    unchecked += [
        (texts.LEFT_OUT, found)
        for device_id in sorted(watcher.excluded)
        if (found := name(device_id)) is not None
    ]
    # Phones, trackers, network clients, services without a check, devices
    # without an enabled entity: Home Assistant calls them devices.
    watched = (
        {m for d in watcher.raw.values() for m in d.members}
        | health.keys()
        | watcher.left_out
    )
    others = 0
    for device in dev_reg.devices:
        if device.disabled or device.id in watched:
            continue
        entry = hass.config_entries.async_get_entry(device.config_entry_id)
        if entry is not None and entry.domain != DOMAIN:
            others += 1
    return Layout(
        floors=[
            Floor(floor.floor_id, floor.name, floor.level)
            for floor in fr.async_get(hass).async_list_floors()
        ],
        areas=[
            Area(area.id, area.name, area.floor_id)
            for area in ar.async_get(hass).async_list_areas()
        ],
        rooms=rooms,
        facts={device_id: watcher.facts(device_id) for device_id in health},
        unchecked=unchecked,
        others=others,
    )


@callback
def _messages(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """The options of the messages as the gear shows them, with every target
    it offers."""
    chosen, options = options_of(entry)
    targets = []
    for target in targets_offered(hass, chosen):
        # A notify entity by its name; an action has none but its own.
        state = hass.states.get(target)
        targets.append(
            {
                "target": target,
                "name": target if state is None else state.name,
                "chosen": target in chosen,
            }
        )
    return {
        CONF_TARGETS: targets,
        CONF_SUMMARY_TIME: options.summary_time.isoformat(),
        CONF_URGENT_BREAKS_THROUGH: options.urgent,
        CONF_SAY_WHEN_OVER: options.over,
        CONF_LANGUAGE: entry.options.get(CONF_LANGUAGE, LANGUAGE_AUTO),
    }


@callback
def _watching(
    hass: HomeAssistant, coordinator: IntegrationCoordinator
) -> dict[str, Any]:
    """How many devices are checked, those left out that are still in the
    registry, and every radio with its switch."""
    options = coordinator.config_entry.options
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)
    left_out = []
    for device_id in options.get(CONF_EXCLUDED_DEVICES, ()):
        if (device := dev_reg.async_get(device_id)) is None:
            continue
        area = (
            None if device.area_id is None else area_reg.async_get_area(device.area_id)
        )
        left_out.append(
            {
                "device_id": device_id,
                "name": device.name_by_user or device.name or device_id,
                "room": None if area is None else area.name,
            }
        )
    left_out.sort(key=lambda d: (d["name"].casefold(), d["device_id"]))
    off = options.get(CONF_RADIOS_OFF, ())
    return {
        "checked": len(coordinator.devices.raw),
        "left_out": left_out,
        "radios": [{"radio": radio, "on": radio not in off} for radio in RADIOS],
    }


@callback
def _batteries(
    hass: HomeAssistant, coordinator: IntegrationCoordinator
) -> list[dict[str, Any]]:
    """Every checked device with a battery and the type it needs."""
    watcher = coordinator.devices
    result = []
    for device_id, device in watcher.raw.items():
        if (
            not device.battery
            or (found := device_name_of(hass, coordinator, device_id)) is None
        ):
            continue
        kind = watcher.battery_kind(device_id)
        result.append(
            {
                "device_id": device_id,
                "name": found.name,
                "room": found.area,
                "type": None if kind is None else kind.type,
                "quantity": None if kind is None else kind.quantity,
                # null when entered by hand, else where the type comes from.
                "source": None if kind is None else kind.source,
            }
        )
    result.sort(key=lambda b: (b["name"].casefold(), b["device_id"]))
    return result


def _minutes(after: timedelta) -> int:
    return int(after.total_seconds() // 60)


def _group_updates(
    found: settings.Settings, group_id: str, why: str | None
) -> dict[str, Any]:
    """*Updates* of a group (ADR-0013 section 1): what can be chosen and what
    applies, or why the group has no choice."""
    if why is not None:
        return {"can": False, "why": why}
    setting = found.checks.get(Key(UPDATE, GROUP, group_id))
    applies = settings.update_rule(found.resolve(UPDATE, None, group_id=group_id))
    default = settings.update_rule(found.resolve(UPDATE, None))
    return {
        "can": True,
        "install": applies.install,
        "install_set": setting is not None and setting.install is not None,
        "wait": applies.wait.days,
        "wait_set": setting is not None and setting.wait is not None,
        "waits": sorted({*settings.WAIT_CHOICES, applies.wait.days}),
        "default": {"install": default.install, "wait": default.wait.days},
    }


@callback
def _groups(
    hass: HomeAssistant, coordinator: IntegrationCoordinator, lang: str
) -> list[dict[str, Any]]:
    """Every group: the automatic ones in the order of the table, then those
    of one's own by name; the level and waiting time that apply, whether each
    is set, and the default (ADR-0010 sections 3 and 4)."""
    entry = coordinator.config_entry
    watcher = coordinator.devices
    found = watcher.settings
    dev_reg = dr.async_get(hass)
    counts: dict[str | None, int] = {}
    for device_id in watcher.raw:
        group_id = watcher.group_id(device_id)
        counts[group_id] = counts.get(group_id, 0) + 1
    reasons = watcher.rollout.group_reasons()
    result = []
    for group_id, subentry in entry.subentries.items():
        if (
            subentry.subentry_type != groups.SUBENTRY_TYPE
            or (row := groups.row(subentry.data)) is None
        ):
            continue
        own = row is groups.OWN
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, group_id), entry.entry_id
        )
        if device is not None and device.name_by_user:
            name = device.name_by_user
        elif own:
            name = subentry.title
        else:
            name = texts.group_title(row.key, subentry.title, lang)
        setting = found.checks.get(Key(OFFLINE, GROUP, group_id))
        applies = groups.offline_of(row, found, group_id)
        default = groups.offline_of(row, found, None)
        result.append(
            {
                "updates": _group_updates(
                    found, group_id, reasons.get(group_id, NO_UPDATE_ENTITY)
                ),
                "group_id": group_id,
                "key": None if own else row.key,
                "name": name,
                "own": own,
                "devices": counts.get(group_id, 0),
                "level": applies.level,
                "after": _minutes(applies.after),
                "level_set": setting is not None and setting.level is not None,
                "after_set": setting is not None and setting.after is not None,
                "default": {"level": default.level, "after": _minutes(default.after)},
            }
        )
    order = {key: n for n, key in enumerate(GROUP_KEYS)}
    result.sort(
        key=lambda g: (
            g["own"],
            order.get(g["key"], len(order)),
            g["name"].casefold(),
            g["group_id"],
        )
    )
    return result


@callback
def _muted(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    now: datetime,
    lang: str,
    plain: bool = False,
) -> list[dict[str, Any]]:
    """Every mute that is not over: of a check, of a whole device, of an own
    check without a device (by its check alone). Each is "only resting"
    unless the setting `plain` is on."""
    found = coordinator.devices.settings
    names = texts.Names(checks={key: check.name for key, check in found.own.items()})
    result = []
    for (device_id, check), until in found.mutes.items():
        if until <= now:
            continue
        device = device_name_of(hass, coordinator, device_id)
        alone = device_id in found.own
        result.append(
            {
                "device_id": None if alone else device_id,
                "check": device_id if alone else check,
                "name": None if device is None else device.name,
                "room": None if device is None else device.area,
                "about": texts.mute_about(device_id if alone else check, lang, names),
                "quip": None if plain else texts.quip(texts.RESTING, lang),
                "until": settings.until_to_json(until),
            }
        )
    result.sort(
        key=lambda m: (
            (m["name"] or "").casefold(),
            m["device_id"] or "",
            m["check"] or "",
        )
    )
    return result


def _incidents_for_page(
    coordinator: IntegrationCoordinator,
) -> list[incidents.Incident]:
    """The incidents with their open members by main device id (#193).

    The store keys a member by the entity registry id of its signal sensor,
    the page looks a device up by its main device id. Copies: the store keeps
    the registry ids. Two open sensors of one device become one key, as the
    page only asks which devices are open. A member that has ended keeps its
    registry id, so it cannot hide another open sensor of the same device.
    """
    checks = coordinator.data or {}
    main_of = coordinator.devices.main_of

    def key(registry_id: str, member: incidents.Member) -> str:
        if member.end is None and (check := checks.get(registry_id)) is not None:
            return main_of(check.device_id)
        return registry_id

    return [
        replace(
            incident,
            members={key(r, m): m for r, m in incident.members.items()},
        )
        for incident in coordinator.incidents.incidents
    ]


async def _async_house(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    lang: str,
    now: datetime,
    reasons: bool = True,
) -> tuple[overview.House, texts.Names]:
    """What the tabs are built from, and the names in it."""
    watcher = coordinator.devices
    health = coordinator.health
    grace_end = coordinator.grace_end
    grace = now < grace_end
    if grace:
        missing = sorted(watcher.pending & health.keys())
    else:
        # Waiting since the end of the grace: offline since the restart. One
        # that was offline before it has an older start.
        missing = sorted(
            device_id
            for device_id, results in health.items()
            if (found := results.get(OFFLINE)) is not None
            and found.reason == WAITING
            and found.since == grace_end
        )
    integrations = await _async_integrations(hass, coordinator, lang, reasons)
    open_questions = questions.open_questions(watcher.batteries, now)
    device_ids = (
        health.keys()
        | {d for i in integrations for d in i.devices}
        | set(missing)
        | {q.device for q in open_questions}
    )
    devices = {}
    for device_id in device_ids:
        if (found_name := device_name_of(hass, coordinator, device_id)) is not None:
            devices[device_id] = overview.Device(
                found_name.name, found_name.area, found_name.model
            )
    problems = [
        Problem(
            device_id=device_id,
            check=check,
            level=result.level,
            reason=result.reason,
            since=result.since,
            value=result.value,
            urgent=result.urgent,
            entity=result.entity,
        )
        for device_id, results in health.items()
        for check, result in results.items()
        if result.level is not None
    ]
    house = overview.House(
        health=health,
        devices=devices,
        incidents=_incidents_for_page(coordinator),
        integrations=integrations,
        missing=missing,
        started=coordinator.started,
        questions=open_questions,
        grace=grace,
        grace_end=None if coordinator.started is None else grace_end,
        dropouts_over=watcher.dropouts_over(now),
        plain=bool(coordinator.config_entry.options.get(CONF_PLAIN)),
    )
    return house, names_of(hass, coordinator, device_ids, problems)


async def _async_integrations(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    lang: str,
    reasons: bool = True,
) -> list[overview.Integration]:
    """Every integration with a checked device whose entry is not loaded,
    from the first minute (ADR-0014 section 5); without `reasons` for one who
    may only read: a reason can contain an address or an account."""
    down = coordinator.devices.not_running()
    if not down:
        return []
    found: list[tuple[causes.NotRunning, list[ConfigEntry]]] = []
    domains = set()
    for item in down:
        # The watcher looks once a minute; an entry may be loaded already.
        entries = [
            entry
            for entry_id in item.entries
            if (entry := hass.config_entries.async_get_entry(entry_id)) is not None
            and entry.disabled_by is None
            and causes.not_loaded(entry.state.value, item.since)
        ]
        if not entries:
            continue
        found.append((item, entries))
        domains.add(item.domain)
        domains.update(_translation_domain(e) for e in entries)
    if not found:
        return []
    loaded = await async_get_integrations(hass, domains)
    translations = await async_get_translations(hass, lang, "exceptions", domains)
    result = []
    for item, entries in found:
        integration = loaded.get(item.domain)
        result.append(
            overview.Integration(
                domain=item.domain,
                name=(
                    integration.name
                    if isinstance(integration, Integration)
                    else item.domain
                ),
                since=item.since,
                listed=item.listed,
                state=overview.integration_state(
                    (entry.state.value, _signing_in(hass, entry)) for entry in entries
                ),
                reasons=tuple(
                    reason
                    for entry in entries
                    if reasons and (reason := _reason(entry, translations)) is not None
                ),
                devices=tuple(coordinator.devices.devices_of(item.entries)),
            )
        )
    return result


def _signing_in(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Home Assistant itself asks for a new sign-in: a `reauth` flow is open."""
    flows = entry.async_get_active_flows(hass, {SOURCE_REAUTH})
    return next(iter(flows), None) is not None


def _translation_domain(entry: ConfigEntry) -> str:
    return entry.error_reason_translation_domain or entry.domain


def _reason(entry: ConfigEntry, translations: Mapping[str, str]) -> str | None:
    """The reason Home Assistant gives, translated where it can be."""
    if (key := entry.error_reason_translation_key) is not None:
        found = translations.get(
            f"component.{_translation_domain(entry)}.exceptions.{key}.message"
        )
        if found:
            placeholders = entry.error_reason_translation_placeholders or {}
            with suppress(KeyError, IndexError, ValueError):
                found = found.format(**placeholders)
            return found
    return entry.reason or None
