"""Sending the messages to the chosen targets (ADR-0008 section 7, #52).

The only file that calls an action of another integration (ADR-0002,
amendment): `notify.<name>` actions and `notify.send_message` for notify
entities. Without a target nothing is decided, remembered or sent.

What is sent comes from `messages.py`, the words from `texts.py`. A target
that fails does not stop the others: a critical message is tried again every
minute for 30 minutes, a summary or a question for one hour, then a warning
in the log, once. A chosen target that does not exist is a repair issue.

A question about a battery change has Yes and No on the companion app; the
answer comes back as the event `mobile_app_notification_action` (ADR-0002,
amendment of 2026-12-31). Only the id of an open question is accepted; whoever
pressed it, the first answer counts (owner, #96).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT as UNIT
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_time_interval,
)
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration
from homeassistant.util import dt as dt_util

from . import messages, questions, texts
from .checks import BATTERY
from .const import (
    CONF_LANGUAGE,
    CONF_SAY_WHEN_OVER,
    CONF_SETUP_STEP,
    CONF_SUMMARY_TIME,
    CONF_TARGETS,
    CONF_URGENT_BREAKS_THROUGH,
    DOMAIN,
    LANGUAGE_AUTO,
    SIGNAL_HEALTH,
)
from .messages import CLEAR, CRITICAL, OVER, QUESTION, SUMMARY, Message, Problem
from .store import MessagesStore

if TYPE_CHECKING:
    from .coordinator import IntegrationCoordinator

_LOGGER = logging.getLogger(__name__)

NOTIFY = "notify"
SEND_MESSAGE = "send_message"
# The notify actions of the companion app are named after the phone (#52).
MOBILE_APP = "mobile_app_"
TICK = timedelta(minutes=1)
# Set by the owner in #52.
RETRY_CRITICAL_FOR = timedelta(minutes=30)
RETRY_SUMMARY_FOR = timedelta(hours=1)

ISSUE_MISSING = "missing_target"

# Data of the companion app; the source is in docs/upstream.md, "Messages to
# the companion app". `alarm_stream` is the Android channel that sounds on a
# silent phone; the other two are this integration's own channels, so that
# both can be changed on the phone.
GROUP = "dead_parrot"
CHANNEL_CRITICAL = "dead_parrot_critical"
CHANNEL_SUMMARY = "dead_parrot_summary"
CHANNEL_URGENT = "alarm_stream"
SUMMARY_TAG = "dead_parrot_summary"
TEST_TAG = "dead_parrot_test"
CLEAR_NOTIFICATION = "clear_notification"
# A button of the companion app fires this event with its `action`; iOS does
# not send the rest of `data` back, so the action alone names the question
# (docs/upstream.md, "Buttons").
EVENT_ACTION = "mobile_app_notification_action"
ACTION_YES = "dead_parrot_yes_"
ACTION_NO = "dead_parrot_no_"


def options_of(entry: ConfigEntry) -> tuple[tuple[str, ...], messages.Options]:
    """The targets and options of the messages; stored options without them
    stay valid."""
    options = entry.options
    summary_time = messages.SUMMARY_TIME
    if (value := options.get(CONF_SUMMARY_TIME)) is not None:
        try:
            summary_time = time.fromisoformat(value)
        except (TypeError, ValueError):
            _LOGGER.warning("Unreadable time of the summary, using 08:00")
    return tuple(options.get(CONF_TARGETS, ())), messages.Options(
        summary_time=summary_time,
        urgent=bool(options.get(CONF_URGENT_BREAKS_THROUGH, True)),
        over=bool(options.get(CONF_SAY_WHEN_OVER, True)),
    )


@callback
def targets_offered(hass: HomeAssistant, chosen: Iterable[str]) -> list[str]:
    """The notify actions and entities there are, plus those `chosen`: what
    the options and the page offer."""
    actions = {
        f"{NOTIFY}.{name}"
        for name in hass.services.async_services_for_domain(NOTIFY)
        # These need an entity or are no phone: not a target of their own.
        if name not in (SEND_MESSAGE, "persistent_notification")
    }
    entities = set(hass.states.async_entity_ids(NOTIFY))
    return sorted(actions | entities | set(chosen))


def language_of(entry: ConfigEntry, hass: HomeAssistant) -> str:
    """The language of the messages: chosen, or Home Assistant's (#56)."""
    chosen = entry.options.get(CONF_LANGUAGE, LANGUAGE_AUTO)
    if chosen in (texts.DE, texts.EN):
        return chosen
    return texts.language(hass.config.language)


def companion_data(
    kind: str, *, tag: str | None, urgent: bool, device_id: str | None
) -> dict[str, Any]:
    """The `data` of a message to the companion app.

    Android and iOS read their own keys and ignore the others, so one set
    serves both.
    """
    data: dict[str, Any] = {"group": GROUP}
    if tag is not None:
        data["tag"] = tag
    if device_id is not None:
        page = f"/config/devices/device/{device_id}"
        data |= {"clickAction": page, "url": page}
    if kind == CRITICAL:
        # `importance` counts only when the phone creates the channel; after
        # that the user's own choice on the phone stays.
        data |= {
            "ttl": 0,
            "priority": "high",
            "channel": CHANNEL_CRITICAL,
            "importance": "high",
        }
        if urgent:
            data["channel"] = CHANNEL_URGENT
            data["push"] = {"sound": {"name": "default", "critical": 1, "volume": 1.0}}
    elif kind == OVER:
        data["channel"] = CHANNEL_CRITICAL
    elif kind in (SUMMARY, QUESTION):
        # A question is never critical: it comes with the summary (#96).
        data["channel"] = CHANNEL_SUMMARY
    return data


def question_actions(question_id: str, lang: str) -> list[dict[str, str]]:
    """Yes and No of the companion app for one question."""
    yes, no = texts.buttons(lang)
    return [
        {"action": f"{ACTION_YES}{question_id}", "title": yes},
        {"action": f"{ACTION_NO}{question_id}", "title": no},
    ]


def parse_action(action: Any) -> tuple[str, bool] | None:
    """The question id and the answer of a pressed button; None when it is
    not one of Dead Parrot's."""
    if not isinstance(action, str):
        return None
    for prefix, yes in ((ACTION_YES, True), (ACTION_NO, False)):
        if action.startswith(prefix) and len(action) > len(prefix):
            return action[len(prefix) :], yes
    return None


@dataclass
class _Outgoing:
    """One message to one target, until it is sent or given up."""

    target: str
    kind: str
    title: str
    text: str
    data: dict[str, Any]
    first: datetime


class Notifier:
    """Decides on every change of the health and sends to every target."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        coordinator: IntegrationCoordinator,
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._coordinator = coordinator
        self.targets, self.options = options_of(entry)
        self._store = MessagesStore(hass)
        self.state = messages.State()
        self._retry: list[_Outgoing] = []
        # The moves of the watcher already applied to `state` (#59).
        self._moves_seen = 0
        self._unsub_wake: CALLBACK_TYPE | None = None

    async def async_load(self) -> None:
        """Read what was sent before; never fails the setup."""
        self.state = await self._store.async_load()

    async def async_save_now(self) -> None:
        await self._store.async_save(self.state)

    @callback
    def async_start(self) -> None:
        """Follow the health of the devices until the entry unloads."""
        entry = self._entry
        self._remove_issues(keep=set(self.targets))
        if not self.targets:
            return
        entry.async_on_unload(
            self._coordinator.async_add_listener(self._async_evaluate)
        )
        entry.async_on_unload(
            async_dispatcher_connect(self.hass, SIGNAL_HEALTH, self._async_evaluate)
        )
        entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_tick, TICK)
        )
        entry.async_on_unload(
            self.hass.bus.async_listen(EVENT_ACTION, self._async_answered)
        )
        entry.async_on_unload(self._async_stop)

    @callback
    def _async_answered(self, event: Event) -> None:
        """Yes or No pressed on a phone: the first answer counts, a later one
        finds no open question and changes nothing (#96)."""
        if (found := parse_action(event.data.get("action"))) is None:
            return
        key, yes = found
        coordinator = self._coordinator
        if questions.answer(coordinator.devices.batteries, key, yes, dt_util.utcnow()):
            coordinator.async_batteries_changed()

    @callback
    def _async_stop(self) -> None:
        if self._unsub_wake is not None:
            self._unsub_wake()
            self._unsub_wake = None

    @callback
    def _async_tick(self, now: datetime) -> None:
        # No evaluation here: the watcher's minute leads to one through
        # SIGNAL_HEALTH already (#61).
        self._async_retry()

    @callback
    def _async_evaluate(self, *_: Any) -> None:
        if not self.targets or self._coordinator.data is None:
            return
        # A new installation sends nothing, and marks nothing as sent, until
        # its five steps are finished; then `SIGNAL_HEALTH` looks at once
        # (ADR-0014 section 8).
        if CONF_SETUP_STEP in self._entry.data:
            return
        now = dt_util.utcnow()
        # Nothing is sent during the startup grace (#52).
        if now < self._coordinator.grace_end:
            return
        self._update_issues()
        before = messages.to_json(self.state)
        moves = self._coordinator.devices.moves
        for old, new in moves[self._moves_seen :]:
            messages.move(self.state, old, new)
        self._moves_seen = len(moves)
        dev_reg = dr.async_get(self.hass)
        messages.forget(self.state, lambda d: dev_reg.async_get(d) is not None)
        batteries = self._coordinator.devices.batteries
        decision = messages.decide(
            self.state,
            self._coordinator.health,
            self._coordinator.devices.integrations,
            now,
            dt_util.get_default_time_zone(),
            self.options,
            questions=questions.open_questions(batteries, now),
            entered=questions.entered(batteries, now),
        )
        if messages.to_json(self.state) != before:
            self._store.async_delay_save(self.state)
        self._wake_at(decision.wake_at)
        for message in decision.messages:
            self._async_send_message(message, now)

    @callback
    def _wake_at(self, moment: datetime | None) -> None:
        if self._unsub_wake is not None:
            self._unsub_wake()
            self._unsub_wake = None
        if moment is None:
            return

        @callback
        def _wake(now: datetime) -> None:
            self._unsub_wake = None
            self._async_evaluate()

        self._unsub_wake = async_track_point_in_utc_time(self.hass, _wake, moment)

    def _names(self, message: Message) -> texts.Names:
        return names_of(
            self.hass,
            self._coordinator,
            _device_ids(message),
            [*message.problems, *(e.problem for e in message.ended)],
        )

    @callback
    def _async_send_message(self, message: Message, now: datetime) -> None:
        lang = language_of(self._entry, self.hass)
        title, text = texts.render(message, lang, now, self._names(message))
        device_ids = _device_ids(message) - set(d for d, _ in message.entered)
        device_id = next(iter(device_ids)) if len(device_ids) == 1 else None
        # An own check without a device has no device page to open (#54).
        dev_reg = dr.async_get(self.hass)
        if device_id is not None and dev_reg.async_get(device_id) is None:
            device_id = None
        tag = SUMMARY_TAG if message.kind == SUMMARY else message.tag
        data = companion_data(
            message.kind, tag=tag, urgent=message.urgent, device_id=device_id
        )
        if message.buttons:
            data["actions"] = question_actions(message.questions[0].id, lang)
        for target in self.targets:
            companion = self._is_companion(target)
            if message.kind == CLEAR and not companion:
                # Only the companion app can take a message back.
                continue
            body = text
            if message.buttons and not companion:
                body = f"{text}\n{texts.answer_on_page(lang)}"
            outgoing = _Outgoing(target, message.kind, title, body, data, now)
            self.hass.async_create_task(
                self._async_try(outgoing), f"{DOMAIN} message", eager_start=True
            )

    @callback
    def _async_retry(self) -> None:
        now = dt_util.utcnow()
        retry, self._retry = self._retry, []
        for outgoing in retry:
            if now - outgoing.first < TICK:
                # The first try failed within this minute: a tick right after
                # it must not try again at once.
                self._retry.append(outgoing)
                continue
            limit = (
                RETRY_SUMMARY_FOR
                if outgoing.kind in (SUMMARY, QUESTION)
                else RETRY_CRITICAL_FOR
            )
            if now - outgoing.first > limit:
                _LOGGER.warning(
                    "A message could not be sent to %s; giving up", outgoing.target
                )
                continue
            self.hass.async_create_task(
                self._async_try(outgoing), f"{DOMAIN} message", eager_start=True
            )

    async def _async_try(self, outgoing: _Outgoing) -> None:
        if not await self._async_call(outgoing):
            self._retry.append(outgoing)

    def _is_companion(self, target: str) -> bool:
        # By the name, not by a registered action: while `mobile_app` reloads
        # the action is gone for a moment, and a CLEAR or a question must not
        # be taken for a message to another target then.
        domain, _, name = target.partition(".")
        return (
            domain == NOTIFY
            and name.startswith(MOBILE_APP)
            and self._kind(target) != "entity"
        )

    def _kind(self, target: str) -> str | None:
        """`entity`, `action`, or None when the target does not exist."""
        domain, _, name = target.partition(".")
        if domain != NOTIFY or not name:
            return None
        if er.async_get(self.hass).async_get(target) is not None or (
            self.hass.states.get(target) is not None
        ):
            return "entity"
        if self.hass.services.has_service(NOTIFY, name):
            return "action"
        return None

    async def _async_call(self, outgoing: _Outgoing) -> bool:
        """Send one message to one target; False when it failed."""
        target = outgoing.target
        kind = self._kind(target)
        name = target.partition(".")[2]
        try:
            if kind == "entity":
                await self.hass.services.async_call(
                    NOTIFY,
                    SEND_MESSAGE,
                    {
                        "entity_id": target,
                        "title": outgoing.title,
                        "message": outgoing.text,
                    },
                    blocking=True,
                )
            elif kind == "action":
                payload: dict[str, Any]
                if outgoing.kind == CLEAR:
                    payload = {
                        "message": CLEAR_NOTIFICATION,
                        "data": {"tag": outgoing.data.get("tag")},
                    }
                else:
                    payload = {"title": outgoing.title, "message": outgoing.text}
                    if name.startswith(MOBILE_APP):
                        payload["data"] = outgoing.data
                await self.hass.services.async_call(
                    NOTIFY, name, payload, blocking=True
                )
            else:
                return False
        # A target that refuses the data raises vol.Invalid.
        except (HomeAssistantError, vol.Invalid, ValueError) as err:
            _LOGGER.debug("Sending to %s failed: %s", target, err)
            return False
        return True

    async def async_test_message(self, urgent: bool) -> list[str]:
        """Send the test message to every target now; the targets that failed."""
        lang = language_of(self._entry, self.hass)
        title, text = texts.for_test_message(lang, urgent=urgent)
        urgent = urgent and self.options.urgent
        data = companion_data(CRITICAL, tag=TEST_TAG, urgent=urgent, device_id=None)
        failed = []
        now = dt_util.utcnow()
        for target in self.targets:
            outgoing = _Outgoing(target, CRITICAL, title, text, data, now)
            if not await self._async_call(outgoing):
                failed.append(target)
        return failed

    @callback
    def _update_issues(self) -> None:
        for target in self.targets:
            issue_id = f"{ISSUE_MISSING}_{target}"
            if self._kind(target) is None:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_MISSING,
                    translation_placeholders={"target": target},
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    @callback
    def _remove_issues(self, keep: set[str]) -> None:
        remove_issues(self.hass, keep)


@dataclass(frozen=True, slots=True)
class DeviceName:
    """A device as the messages and the page name it: its name without the
    area, the area, its integration and its model."""

    name: str
    area: str | None
    domain: str
    model: str | None


@callback
def device_name_of(
    hass: HomeAssistant, coordinator: IntegrationCoordinator, device_id: str
) -> DeviceName | None:
    """The name of a device, or of an own check without one; None when the
    device is not in the registry."""
    ent_reg = er.async_get(hass)
    area_reg = ar.async_get(hass)
    own = coordinator.devices.settings.own
    if device_id in own:
        # An own check without a device: named by its sensor (#54).
        entity_id = next(iter(coordinator.devices.own_entities(device_id)), None)
        entity = None if entity_id is None else ent_reg.async_get(entity_id)
        state = None if entity_id is None else hass.states.get(entity_id)
        area = (
            None
            if entity is None or entity.area_id is None
            else area_reg.async_get_area(entity.area_id)
        )
        return DeviceName(
            own[device_id].name if state is None else state.name,
            None if area is None else area.name,
            "",
            None,
        )
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    lang = language_of(coordinator.config_entry, hass)
    area = None if device.area_id is None else area_reg.async_get_area(device.area_id)
    entry = hass.config_entries.async_get_entry(device.config_entry_id)
    # A child device has no manufacturer or model; reading them logs a
    # deprecation (docs/upstream.md, "Child devices").
    main = isinstance(device, dr.DeviceEntry)
    manufacturer = device.manufacturer if main else None
    model = device.model if main else None
    made_by = texts.made_by(manufacturer, model)
    name = device.name_by_user or device.name
    return DeviceName(
        texts.device_name(
            name,
            manufacturer,
            model,
            None if name or made_by else _entity_name(hass, device),
            "" if entry is None else _integration_name(hass, entry.domain),
            lang,
        ),
        None if area is None else area.name,
        "" if entry is None else entry.domain,
        made_by or None,
    )


def _integration_name(hass: HomeAssistant, domain: str) -> str:
    """The name of an integration as Home Assistant shows it; its domain while
    it is not loaded."""
    try:
        return async_get_loaded_integration(hass, domain).name
    except IntegrationNotLoaded:
        return domain


def _entity_name(hass: HomeAssistant, device: dr.DeviceEntry | Any) -> str | None:
    """The name of one of the entities of a device, the first by entity id.
    Only those of the device's own integration: our own entities hang on it
    too."""
    entities = sorted(
        (
            e
            for e in er.async_entries_for_device(er.async_get(hass), device.id)
            if e.config_entry_id == device.config_entry_id
        ),
        key=lambda e: e.entity_id,
    )
    for entity in entities:
        state = hass.states.get(entity.entity_id)
        friendly = None if state is None else state.attributes.get(ATTR_FRIENDLY_NAME)
        if found := entity.name or entity.original_name or friendly:
            return str(found)
    return None


@callback
def names_of(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    device_ids: Iterable[str],
    problems: Iterable[Problem],
) -> texts.Names:
    """What the texts need to name these devices and problems: for the
    messages and for the page."""
    problems = list(problems)
    own = coordinator.devices.settings.own
    devices: dict[str, tuple[str, str]] = {}
    for device_id in device_ids:
        if (found := device_name_of(hass, coordinator, device_id)) is not None:
            devices[device_id] = (
                texts.display_name(found.name, found.area),
                found.domain,
            )
    entities = {}
    units = {}
    for problem in problems:
        if problem.entity is not None:
            state = hass.states.get(problem.entity)
            entities[problem.entity] = problem.entity if state is None else state.name
            unit = None if state is None else state.attributes.get(UNIT)
            if isinstance(unit, str):
                units[problem.entity] = unit
    checks = {p.check: own[p.check].name for p in problems if p.check in own}
    watcher = coordinator.devices
    batteries = {}
    for device_id in {p.device_id for p in problems if p.check == BATTERY}:
        kind = watcher.battery_kind(device_id)
        last = watcher.batteries.get(device_id).last
        batteries[device_id] = (
            "" if kind is None else kind.text,
            None if last is None else dt_util.as_local(last).date(),
        )
    return texts.Names(
        devices, entities, units, checks, batteries, dt_util.get_default_time_zone()
    )


def _device_ids(message: Message) -> set[str]:
    """The devices a message names."""
    return (
        {p.device_id for p in message.problems}
        | {e.problem.device_id for e in message.ended}
        | {q.device for q in message.questions}
        | {device_id for device_id, _ in message.entered}
    )


@callback
def remove_issues(hass: HomeAssistant, keep: set[str] | None = None) -> None:
    """Remove the repair issues of targets that are no longer chosen."""
    keep = keep or set()
    prefix = f"{ISSUE_MISSING}_"
    for domain, issue_id in list(ir.async_get(hass).issues):
        if (
            domain == DOMAIN
            and issue_id.startswith(prefix)
            and issue_id.removeprefix(prefix) not in keep
        ):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
