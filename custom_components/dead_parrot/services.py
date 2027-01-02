"""Action `get_devices`, and for administrators `accept` and `confirm`
(#224), `set_check`, `reset_check`, `mute`, `unmute` and `get_settings` (#50),
`test_message` (#52), `set_own_check` and `remove_own_check` (#54),
`set_battery` and `get_batteries` (#74), `answer_battery_change` (#145),
`set_messages` (#155), `set_group` and `remove_group` (#156), `set_page`
(#185), and `set_watching` and `set_setup` (#222)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from types import MappingProxyType
from typing import Any
from uuid import uuid4

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from . import batteries, group_edit, groups, questions, settings
from .checks import (
    BATTERY,
    DROPOUTS,
    FAULT,
    OFFLINE,
    SIGNAL,
    UPDATE,
    VALUE,
    battery,
    dropouts,
)
from .checks.value import NUMBERS
from .checks.value import Rule as ValueRule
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
    LANGUAGES,
    RADIOS,
    SETUP_STEPS,
    SIGNAL_HEALTH,
    unit_of,
)
from .coordinator import IntegrationCoordinator, IntegrationData
from .defaults import OTHER_GROUP, VALUE_RULES
from .devices import Device, FaultSensor, ValueSensor
from .entity import check_attributes, device_attributes, signal_status, state_of
from .levels import device_level
from .notify import targets_offered
from .settings import (
    AFTER,
    ALL,
    COUNT,
    DEVICE,
    GROUP,
    INSTALL,
    INSTALLS,
    LEVEL,
    LEVELS,
    LIMITS,
    MAX_AFTER,
    OFF,
    SENSOR,
    URGENT,
    WAIT,
    Invalid,
    Key,
    Setting,
)

SERVICE_ACCEPT = "accept"
SERVICE_CONFIRM = "confirm"
SERVICE_GET_DEVICES = "get_devices"
SERVICE_SET_CHECK = "set_check"
SERVICE_RESET_CHECK = "reset_check"
SERVICE_MUTE = "mute"
SERVICE_UNMUTE = "unmute"
SERVICE_GET_SETTINGS = "get_settings"
SERVICE_TEST_MESSAGE = "test_message"
SERVICE_SET_OWN_CHECK = "set_own_check"
SERVICE_REMOVE_OWN_CHECK = "remove_own_check"
ATTR_INCIDENT_ID = "incident_id"
ATTR_DEVICE_ID = "device_id"
ATTR_GROUP_ID = "group_id"
ATTR_ENTITY_ID = "entity_id"
ATTR_CHECK = "check"
ATTR_UNTIL = "until"
ATTR_NAME = "name"
ATTR_CONDITION = "condition"
ATTR_STEPS = "steps"
ATTR_VALUE = "value"
SERVICE_SET_BATTERY = "set_battery"
SERVICE_GET_BATTERIES = "get_batteries"
SERVICE_GET_UPDATES = "get_updates"
SERVICE_TAKE_UPDATE = "take_update"
ATTR_TYPE = "type"
ATTR_QUANTITY = "quantity"
ATTR_NOTE = "note"
ATTR_REPLACED = "replaced"
SERVICE_ANSWER_BATTERY_CHANGE = "answer_battery_change"
SERVICE_SET_MESSAGES = "set_messages"
SERVICE_SET_PAGE = "set_page"
SERVICE_SET_WATCHING = "set_watching"
SERVICE_SET_SETUP = "set_setup"
ATTR_LEAVE_OUT = "leave_out"
ATTR_CHECK_AGAIN = "check_again"
ATTR_RADIOS = "radios"
ATTR_STEP = "step"
ATTR_DONE = "done"
ATTR_CHANGED = "changed"
SERVICE_SET_GROUP = "set_group"
SERVICE_REMOVE_GROUP = "remove_group"
ATTR_DEVICES = groups.DEVICES
ATTR_FIELDS = "fields"
# The fields `reset_check` can take back on their own, as the select on the
# page of a group does (#73).
RESET_FIELDS = (LEVEL, AFTER, INSTALL, WAIT)

_TARGET = {
    vol.Required(ATTR_CHECK): cv.string,
    vol.Exclusive(ATTR_DEVICE_ID, "target"): cv.string,
    vol.Exclusive(ATTR_ENTITY_ID, "target"): cv.entity_id,
    # The id of the group's subentry, or the key of an automatic group.
    vol.Exclusive(ATTR_GROUP_ID, "target"): cv.string,
}


def _limits_in_range(data: dict[str, Any]) -> dict[str, Any]:
    """Battery limits are percentages; those of a value check are in the
    unit of its sensor and checked with the check (#54)."""
    limits = data.get(LIMITS)
    if (
        limits is not None
        and not str(data.get(ATTR_CHECK, "")).startswith(f"{VALUE}:")
        and any(not 0 < percent <= 100 for percent in limits.values())
    ):
        raise vol.Invalid("limits must be above 0 and up to 100", path=[LIMITS])
    return data


def _coerce(kind: type[int] | type[float]) -> Callable[[Any], int | float]:
    """`vol.Coerce`, which lets the `OverflowError` of an infinite or huge
    number through (#197)."""
    coerce = vol.Coerce(kind)

    def checked(value: Any) -> int | float:
        try:
            return coerce(value)
        except OverflowError as err:
            raise vol.Invalid("number out of range") from err

    return checked


SET_CHECK_SCHEMA = vol.All(
    vol.Schema(
        {
            **_TARGET,
            vol.Optional(LEVEL): vol.In([*LEVELS, OFF]),
            vol.Optional(AFTER): vol.All(
                _coerce(int),
                vol.Range(min=0, max=int(MAX_AFTER.total_seconds() // 60)),
            ),
            vol.Optional(LIMITS): vol.All(
                {vol.In(LEVELS): _coerce(float)}, vol.Length(min=1)
            ),
            vol.Optional(COUNT): vol.All(
                _coerce(int),
                vol.Range(min=settings.COUNT_RANGE[0], max=settings.COUNT_RANGE[1]),
            ),
            vol.Optional(URGENT): cv.boolean,
            vol.Optional(INSTALL): vol.In(INSTALLS),
            vol.Optional(WAIT): vol.All(
                _coerce(int), vol.Range(min=0, max=settings.MAX_WAIT_DAYS)
            ),
        }
    ),
    _limits_in_range,
)

RESET_CHECK_SCHEMA = vol.Schema(
    {
        **_TARGET,
        # Only these go back to the default; without it the whole setting
        # (ADR-0014 section 9).
        vol.Optional(ATTR_FIELDS): vol.All(
            cv.ensure_list, [vol.In(RESET_FIELDS)], vol.Length(min=1)
        ),
    }
)

# One device or several, each muted with the same check (ADR-0014 section 9).
_DEVICE_IDS = vol.All(cv.ensure_list, [cv.string], vol.Length(min=1))

# An own check without a device is muted by its check alone (#54).
MUTE_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional(ATTR_DEVICE_ID): _DEVICE_IDS,
            vol.Optional(ATTR_CHECK): cv.string,
            # A date alone is read as midnight of that day; without one the
            # mute lasts until unmuted (#73).
            vol.Optional(ATTR_UNTIL): vol.Any(cv.datetime, cv.date),
        }
    ),
    cv.has_at_least_one_key(ATTR_DEVICE_ID, ATTR_CHECK),
)

UNMUTE_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional(ATTR_DEVICE_ID): _DEVICE_IDS,
            vol.Optional(ATTR_CHECK): cv.string,
        }
    ),
    cv.has_at_least_one_key(ATTR_DEVICE_ID, ATTR_CHECK),
)

# Loose on purpose: every wrong combination of condition, value and steps is
# refused by `settings.own_check` with an error that says what is wrong.
SET_OWN_CHECK_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_NAME): cv.string,
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Required(ATTR_CONDITION): cv.string,
        vol.Optional(ATTR_STEPS): vol.All(cv.ensure_list, [dict]),
        # A number stays a number and a text a text, as inside `steps`: `equal`
        # takes "5", `above` takes 5 and "5" (#60).
        vol.Optional(ATTR_VALUE): vol.Any(None, int, float, cv.string, [cv.string]),
        vol.Optional(LEVEL): cv.string,
        vol.Optional(AFTER): _coerce(int),
        vol.Optional(URGENT): cv.boolean,
        vol.Optional(ATTR_CHECK): cv.string,
    }
)

REMOVE_OWN_CHECK_SCHEMA = vol.Schema({vol.Required(ATTR_CHECK): cv.string})

# Null or an empty text takes a field back (#74).
SET_BATTERY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_TYPE): vol.Any(
            None, vol.All(cv.string, vol.Length(max=batteries.MAX_TEXT))
        ),
        vol.Optional(ATTR_QUANTITY): vol.Any(
            None,
            vol.All(vol.Coerce(int), vol.Range(min=1, max=batteries.MAX_QUANTITY)),
        ),
        vol.Optional(ATTR_NOTE): vol.Any(
            None, vol.All(cv.string, vol.Length(max=batteries.MAX_TEXT))
        ),
        vol.Optional(ATTR_REPLACED): vol.All(cv.ensure_list, [cv.datetime]),
    }
)

ANSWER_BATTERY_CHANGE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_CHANGED): cv.boolean,
    }
)

ACCEPT_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Exclusive(ATTR_INCIDENT_ID, "accept"): cv.string,
            vol.Exclusive(ATTR_DEVICE_ID, "accept"): cv.string,
        }
    ),
    cv.has_at_least_one_key(ATTR_INCIDENT_ID, ATTR_DEVICE_ID),
)

CONFIRM_SCHEMA = vol.Schema({vol.Optional(ATTR_DEVICE_ID): cv.string})

TEST_MESSAGE_SCHEMA = vol.Schema({vol.Optional(URGENT, default=False): cv.boolean})

# The section *Messages* of the options; only the fields given change
# (ADR-0014 section 9). An empty list of targets is no messages at all.
SET_MESSAGES_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_TARGETS): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional(CONF_SUMMARY_TIME): cv.time,
        vol.Optional(CONF_URGENT_BREAKS_THROUGH): cv.boolean,
        vol.Optional(CONF_SAY_WHEN_OVER): cv.boolean,
        vol.Optional(CONF_LANGUAGE): vol.In(LANGUAGES),
    }
)

# The option of the page (ADR-0014 section 10): no expressions.
SET_PAGE_SCHEMA = vol.Schema({vol.Required(CONF_PLAIN): cv.boolean})

# What is watched (ADR-0014 section 9): only the fields given change. `radios`
# is the full list of radios that stay on.
_DEVICE_LIST = vol.All(cv.ensure_list, [cv.string])
SET_WATCHING_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_LEAVE_OUT): _DEVICE_LIST,
        vol.Optional(ATTR_CHECK_AGAIN): _DEVICE_LIST,
        vol.Optional(ATTR_RADIOS): vol.All(cv.ensure_list, [vol.In(RADIOS)]),
    }
)

# The step of a new installation, or its end: exactly one.
SET_SETUP_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Exclusive(ATTR_STEP, "setup"): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=SETUP_STEPS)
            ),
            vol.Exclusive(ATTR_DONE, "setup"): vol.All(cv.boolean, True),
        }
    ),
    cv.has_at_least_one_key(ATTR_STEP, ATTR_DONE),
)

# A group of one's own (ADR-0014 section 9); level and waiting time stay with
# `set_check`. An empty list of devices empties the group.
SET_GROUP_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_GROUP_ID): cv.string,
        vol.Optional(ATTR_NAME): cv.string,
        vol.Optional(ATTR_DEVICES): vol.All(cv.ensure_list, [cv.string]),
    }
)

REMOVE_GROUP_SCHEMA = vol.Schema({vol.Required(ATTR_GROUP_ID): cv.string})


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions once for the integration."""
    # Everything that changes something is for administrators; an automation
    # has no user and still may (#224).
    async_register_admin_service(
        hass, DOMAIN, SERVICE_ACCEPT, _async_accept, ACCEPT_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_CONFIRM, _async_confirm, CONFIRM_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_DEVICES,
        _async_get_devices,
        supports_response=SupportsResponse.ONLY,
    )
    # Changing what is watched is for administrators only (ADR-0008 section 8).
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_CHECK, _async_set_check, SET_CHECK_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_RESET_CHECK, _async_reset_check, RESET_CHECK_SCHEMA
    )
    async_register_admin_service(hass, DOMAIN, SERVICE_MUTE, _async_mute, MUTE_SCHEMA)
    async_register_admin_service(
        hass, DOMAIN, SERVICE_UNMUTE, _async_unmute, UNMUTE_SCHEMA
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_GET_SETTINGS,
        _async_get_settings,
        supports_response=SupportsResponse.ONLY,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_TEST_MESSAGE,
        _async_test_message,
        TEST_MESSAGE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_OWN_CHECK,
        _async_set_own_check,
        SET_OWN_CHECK_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_REMOVE_OWN_CHECK,
        _async_remove_own_check,
        REMOVE_OWN_CHECK_SCHEMA,
    )
    # Battery data, for administrators like the device page (#74).
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_BATTERY, _async_set_battery, SET_BATTERY_SCHEMA
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_GET_BATTERIES,
        _async_get_batteries,
        supports_response=SupportsResponse.ONLY,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_GET_UPDATES,
        _async_get_updates,
        supports_response=SupportsResponse.ONLY,
    )
    # Only with a response: an update taken and not read would hold the
    # queue until its time limit (ADR-0013 section 4).
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_TAKE_UPDATE,
        _async_take_update,
        supports_response=SupportsResponse.ONLY,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_ANSWER_BATTERY_CHANGE,
        _async_answer_battery_change,
        ANSWER_BATTERY_CHANGE_SCHEMA,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_MESSAGES, _async_set_messages, SET_MESSAGES_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_PAGE, _async_set_page, SET_PAGE_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_WATCHING, _async_set_watching, SET_WATCHING_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_SETUP, _async_set_setup, SET_SETUP_SCHEMA
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SET_GROUP,
        _async_set_group,
        SET_GROUP_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_REMOVE_GROUP, _async_remove_group, REMOVE_GROUP_SCHEMA
    )


def _entry(hass: HomeAssistant) -> ConfigEntry[IntegrationData]:
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    if entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    return entry


def _data(hass: HomeAssistant) -> IntegrationData:
    return _entry(hass).runtime_data


def _coordinator(hass: HomeAssistant) -> IntegrationCoordinator:
    return _data(hass).coordinator


async def _async_test_message(call: ServiceCall) -> ServiceResponse:
    notifier = _data(call.hass).notifier
    if not notifier.targets:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_target"
        )
    failed = await notifier.async_test_message(call.data[URGENT])
    return {"failed": failed}


async def _async_set_messages(call: ServiceCall) -> None:
    """Change the options of the messages as the gear does; every other
    option stays. A change reloads the entry, as the gear does; the same
    values do not."""
    hass = call.hass
    entry = _entry(hass)
    given = call.data
    if not given:
        raise _refused(Invalid("no_message_field"))
    options = dict(entry.options)
    if CONF_TARGETS in given:
        # A chosen target that is gone may stay chosen; a new one must exist.
        offered = set(targets_offered(hass, options.get(CONF_TARGETS, ())))
        for target in given[CONF_TARGETS]:
            if target not in offered:
                raise _refused(Invalid("unknown_target", target=target))
        options[CONF_TARGETS] = list(dict.fromkeys(given[CONF_TARGETS]))
    if CONF_SUMMARY_TIME in given:
        # As the time selector of the gear stores it.
        options[CONF_SUMMARY_TIME] = given[CONF_SUMMARY_TIME].strftime("%H:%M:%S")
    for key in (CONF_URGENT_BREAKS_THROUGH, CONF_SAY_WHEN_OVER):
        if key in given:
            options[key] = given[key]
    if CONF_LANGUAGE in given:
        # `auto` is stored as a missing key, as in the gear.
        if given[CONF_LANGUAGE] == LANGUAGE_AUTO:
            options.pop(CONF_LANGUAGE, None)
        else:
            options[CONF_LANGUAGE] = given[CONF_LANGUAGE]
    hass.config_entries.async_update_entry(entry, options=options)


async def _async_set_page(call: ServiceCall) -> None:
    """Change the option of the page; every other option stays. Off is stored
    as a missing key, so the entry of one who updates is the same as a new one.
    A change does not reload the entry: the page and the sidebar work their
    content out anew (ADR-0014 section 10)."""
    hass = call.hass
    entry = _entry(hass)
    options = dict(entry.options)
    if call.data[CONF_PLAIN]:
        options[CONF_PLAIN] = True
    else:
        options.pop(CONF_PLAIN, None)
    hass.config_entries.async_update_entry(entry, options=options)


async def _async_set_watching(call: ServiceCall) -> None:
    """Change the radios and the devices left out as the gear does; every
    other option stays. A change reloads the entry, the same values do not."""
    hass = call.hass
    coordinator = _coordinator(hass)
    entry = coordinator.config_entry
    watcher = coordinator.devices
    given = call.data
    try:
        if not given:
            raise Invalid("no_watching_field")
        if ATTR_RADIOS in given and not given[ATTR_RADIOS]:
            raise Invalid("no_radio")
        for device_id in given.get(ATTR_LEAVE_OUT, ()):
            if watcher.main_of(device_id) not in watcher.raw:
                raise Invalid("unknown_device", device_id=device_id)
    except Invalid as err:
        raise _refused(err) from err
    options = dict(entry.options)
    excluded = list(options.get(CONF_EXCLUDED_DEVICES, ()))
    for device_id in given.get(ATTR_CHECK_AGAIN, ()):
        main = watcher.main_of(device_id)
        excluded = [
            found
            for found in excluded
            if found != device_id and watcher.main_of(found) != main
        ]
    excluded += given.get(ATTR_LEAVE_OUT, ())
    if ATTR_LEAVE_OUT in given or ATTR_CHECK_AGAIN in given:
        options[CONF_EXCLUDED_DEVICES] = list(dict.fromkeys(excluded))
    if ATTR_RADIOS in given:
        # What is off: a radio added later is on, as in the gear.
        options[CONF_RADIOS_OFF] = [r for r in RADIOS if r not in given[ATTR_RADIOS]]
    hass.config_entries.async_update_entry(entry, options=options)


async def _async_set_setup(call: ServiceCall) -> None:
    """The step a new installation is at, or its end. Only a pending entry
    changes; the entry is not reloaded (`data` alone never reloads it)."""
    hass = call.hass
    entry = _entry(hass)
    if CONF_SETUP_STEP not in entry.data:
        return
    data = dict(entry.data)
    if ATTR_DONE in call.data:
        del data[CONF_SETUP_STEP]
    else:
        data[CONF_SETUP_STEP] = call.data[ATTR_STEP]
    hass.config_entries.async_update_entry(entry, data=data)
    if ATTR_DONE in call.data:
        # What is a problem now is reported now.
        async_dispatcher_send(hass, SIGNAL_HEALTH)


def _own_group(coordinator: IntegrationCoordinator, given: str) -> ConfigSubentry:
    """The subentry of a group of one's own; raises `Invalid` for an
    automatic group, by its id or key, and for none at all."""
    entry = coordinator.config_entry
    subentry = entry.subentries.get(given)
    if subentry is None or subentry.subentry_type != groups.SUBENTRY_TYPE:
        if given in coordinator.devices.group_ids:
            raise Invalid("not_own_group", group_id=given)
        raise Invalid("unknown_group", group_id=given)
    if groups.row(subentry.data) is not groups.OWN:
        raise Invalid("not_own_group", group_id=given)
    return subentry


async def _async_set_group(call: ServiceCall) -> ServiceResponse:
    """Add a group of one's own, or change its name or devices, by the rules
    of its form (`group_edit`). Nothing reloads the entry."""
    hass = call.hass
    coordinator = _coordinator(hass)
    entry = coordinator.config_entry
    watcher = coordinator.devices
    data = call.data
    group_id = data.get(ATTR_GROUP_ID)
    try:
        subentry = None if group_id is None else _own_group(coordinator, group_id)
        if subentry is not None and not {ATTR_NAME, ATTR_DEVICES} & data.keys():
            raise Invalid("no_group_field")
        name = None
        if ATTR_NAME in data or subentry is None:
            name = str(data.get(ATTR_NAME, "")).strip()
            error = group_edit.name_error(entry, name, group_id)
            if error == group_edit.NO_NAME:
                raise Invalid("no_group_name")
            if error == group_edit.NAME_EXISTS:
                raise Invalid("group_name_exists", name=name)
        device_ids = None
        if ATTR_DEVICES in data:
            for device_id in data[ATTR_DEVICES]:
                if watcher.main_of(device_id) not in watcher.raw:
                    raise Invalid("unknown_device", device_id=device_id)
            device_ids = group_edit.chosen_once(data[ATTR_DEVICES], watcher.main_of)
    except Invalid as err:
        raise _refused(err) from err
    if device_ids is not None:
        group_edit.take_devices(hass, entry, watcher.main_of, device_ids, group_id)
    if subentry is None:
        subentry = ConfigSubentry(
            data=MappingProxyType({groups.DEVICES: device_ids or []}),
            subentry_type=groups.SUBENTRY_TYPE,
            title=str(name),
            unique_id=uuid4().hex,
        )
        hass.config_entries.async_add_subentry(entry, subentry)
        return {ATTR_GROUP_ID: subentry.subentry_id}
    if name is not None:
        group_edit.rename(hass, entry, subentry.subentry_id, name)
    hass.config_entries.async_update_subentry(
        entry,
        subentry,
        title=subentry.title if name is None else name,
        data={
            **subentry.data,
            groups.DEVICES: (
                list(groups.chosen(subentry.data)) if device_ids is None else device_ids
            ),
        },
    )
    return {ATTR_GROUP_ID: subentry.subentry_id}


async def _async_remove_group(call: ServiceCall) -> None:
    """Delete a group of one's own as Home Assistant does: its devices go back
    to their automatic group, its settings are forgotten."""
    coordinator = _coordinator(call.hass)
    try:
        subentry = _own_group(coordinator, call.data[ATTR_GROUP_ID])
    except Invalid as err:
        raise _refused(err) from err
    call.hass.config_entries.async_remove_subentry(
        coordinator.config_entry, subentry.subentry_id
    )


async def _async_accept(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    if (incident_id := call.data.get(ATTR_INCIDENT_ID)) is not None:
        if not any(i.id == incident_id for i in coordinator.incidents.incidents):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_incident",
                translation_placeholders={"incident_id": incident_id},
            )
        await coordinator.async_accept_incident(incident_id)
        return

    device_id = call.data[ATTR_DEVICE_ID]
    # The page sends the main device; the sensor may sit on another registry
    # entry of the same device, and there may be several (#194).
    main = coordinator.devices.main_of(device_id)
    registry_ids = [
        rid
        for rid, check in (coordinator.data or {}).items()
        if coordinator.devices.main_of(check.device_id) == main
    ]
    if not registry_ids:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device",
            translation_placeholders={"device_id": device_id},
        )
    registry_id = next(
        (
            rid
            for rid in registry_ids
            if coordinator.incidents.open_problem(rid) is not None
        ),
        None,
    )
    if registry_id is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_open_incident",
            translation_placeholders={"device_id": device_id},
        )
    await coordinator.async_accept_device(registry_id)


async def _async_confirm(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    device_id = call.data.get(ATTR_DEVICE_ID)
    if (
        device_id is not None
        and coordinator.devices.main_of(device_id) not in coordinator.health
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device",
            translation_placeholders={"device_id": device_id},
        )
    coordinator.async_confirm(device_id)


def _signals(
    hass: HomeAssistant, coordinator: IntegrationCoordinator
) -> dict[str, dict[str, Any]]:
    """The signal of every device that has a signal sensor, by main id.

    Of several sensors of one device, the one with an open problem, otherwise
    the first by entity id.
    """
    state = coordinator.incidents
    found: dict[str, tuple[tuple[bool, str], dict[str, Any]]] = {}
    for registry_id, check in (coordinator.data or {}).items():
        attributes = device_attributes(hass, registry_id, check)
        signal = {
            "radio": check.radio,
            "entity": attributes["entity"],
            "usual": attributes["usual"],
            "spread": (
                None if check.result.spread is None else round(check.result.spread, 1)
            ),
            "current": attributes["current"],
            "unit": unit_of(check.radio),
            "status": signal_status(registry_id, check, state),
        }
        rank = (state.open_problem(registry_id) is None, check.entity_id)
        main = coordinator.devices.main_of(check.device_id)
        if main not in found or rank < found[main][0]:
            found[main] = (rank, signal)
    return {main: signal for main, (_, signal) in found.items()}


async def _async_get_devices(call: ServiceCall) -> ServiceResponse:
    """One entry per watched device, as its Health sensor shows it (#62)."""
    hass = call.hass
    coordinator = _coordinator(hass)
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)
    signals = _signals(hass, coordinator)
    devices = []
    for device_id, results in coordinator.health.items():
        # An own check on a sensor without a device is no device (#54).
        if (device := dev_reg.async_get(device_id)) is None:
            continue
        area = (
            None if device.area_id is None else area_reg.async_get_area(device.area_id)
        )
        muted_until = coordinator.muted_until(device_id)
        entry: dict[str, Any] = {
            "device_id": device_id,
            "name": device.name_by_user or device.name,
            "area": None if area is None else area.name,
            "health": state_of(device_level(results.values())),
            "new": device_id in coordinator.devices.new,
            # `muted_until` is null both when not muted and when muted without
            # an end; `muted` tells them apart (#73).
            "muted": muted_until is not None,
            "muted_until": settings.until_to_json(muted_until),
            "checks": {
                name: check_attributes(result)
                for name, result in sorted(results.items())
            },
        }
        if (signal := signals.get(device_id)) is not None:
            entry["signal"] = signal
        devices.append(entry)
    devices.sort(key=lambda d: (d["name"] or "", d["device_id"]))
    return {"devices": devices}


def _refused(err: Invalid) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=err.key,
        translation_placeholders=err.placeholders or None,
    )


def _sensor(
    coordinator: IntegrationCoordinator, registry_id: str
) -> tuple[Device, FaultSensor | ValueSensor] | None:
    for device in coordinator.devices.raw.values():
        for sensor in (*device.faults, *device.values):
            if sensor.registry_id == registry_id:
                return device, sensor
    return None


def _group(coordinator: IntegrationCoordinator, given: str) -> str:
    """The subentry id of a group, given by it or by the key of an automatic
    group; raises `Invalid`."""
    found = coordinator.devices.group_ids
    if given in found.values() or given in coordinator.devices.own_groups:
        return given
    if given in found:
        return found[given]
    raise Invalid("unknown_group", group_id=given)


def _target(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    data: Mapping[str, Any],
) -> Key:
    """Where a setting belongs, for a check the target has; raises `Invalid`."""
    check = data[ATTR_CHECK]
    kind = settings.kind(check)
    raw = coordinator.devices.raw
    if (group_id := data.get(ATTR_GROUP_ID)) is not None:
        if kind not in settings.PER_GROUP:
            raise Invalid("group_only_for_offline", check=check)
        return Key(check, GROUP, _group(coordinator, group_id))
    if (entity_id := data.get(ATTR_ENTITY_ID)) is not None:
        if kind not in settings.PER_SENSOR:
            raise Invalid("sensor_only_for_fault", check=check)
        entity = er.async_get(hass).async_get(entity_id)
        found = None if entity is None else _sensor(coordinator, entity.id)
        if entity is None or found is None:
            raise Invalid("unknown_sensor", entity_id=entity_id)
        if found[1].key != check:
            raise Invalid(
                "sensor_of_other_check",
                entity_id=entity_id,
                check=check,
                other=found[1].key,
            )
        return Key(check, SENSOR, entity.id)
    if (device_id := data.get(ATTR_DEVICE_ID)) is None:
        if kind in settings.PER_SENSOR and not any(
            sensor.key == check
            for d in raw.values()
            for sensor in (*d.faults, *d.values)
        ):
            raise Invalid("unknown_check", check=check)
        return Key(check, ALL)
    main = coordinator.devices.main_of(device_id)
    device = raw.get(main)
    if device is None and main not in coordinator.signal_devices:
        raise Invalid("unknown_device", device_id=device_id)
    has = {
        OFFLINE: device is not None,
        SIGNAL: main in coordinator.signal_devices,
        DROPOUTS: device is not None and device.network_state is not None,
        BATTERY: device is not None and bool(device.battery),
        FAULT: device is not None and any(s.key == check for s in device.faults),
        VALUE: device is not None and any(s.key == check for s in device.values),
        UPDATE: coordinator.devices.rollout.has_update(main),
    }
    if not has[kind]:
        raise Invalid("check_not_on_device", device_id=device_id, check=check)
    return Key(check, DEVICE, main)


def _needs_level(
    coordinator: IntegrationCoordinator, key: Key, changed: settings.Settings
) -> None:
    """A check that is not there by default needs a level on its sensor,
    device, group or all devices: `offline` of a device not checked by
    default, an `unset` fault. A group may stay without one: its level is
    that of its devices. The level is looked up as the device does (#119);
    a service only by its own (#138)."""
    if key.id is None or key.scope == GROUP:
        return
    devices = coordinator.devices
    raw = devices.raw
    if key.scope == SENSOR:
        found = _sensor(coordinator, key.id)
        if (
            found is None
            or not isinstance(found[1], FaultSensor)
            or found[1].fault.level is not None
        ):
            return
        device_id = found[0].id
        group_id = devices.group_of(device_id)[0]
        level = changed.resolve(key.check, device_id, key.id, group_id).level
    elif key.check == OFFLINE and raw[key.id].service:
        # Only a level of the service itself switches `offline` on, not one
        # of its group or all devices (#133, #138).
        level = changed.checks.get(Key(OFFLINE, DEVICE, key.id), Setting()).level
    elif key.check == OFFLINE:
        group_id, group = devices.group_of(key.id)
        # The library may switch the check on or off for a model (#103).
        found = devices.offline_library(key.id)
        from_library = None if found is None else found.level
        if from_library is None:
            # The group of the device decides, one of one's own too.
            if group.default is not None:
                return
        elif from_library != OFF:
            return
        level = changed.resolve(OFFLINE, key.id, None, group_id).level
    elif settings.kind(key.check) == FAULT:
        if any(
            s.fault.level is not None for s in raw[key.id].faults if s.key == key.check
        ):
            return
        group_id = devices.group_of(key.id)[0]
        level = changed.resolve(key.check, key.id, None, group_id).level
    else:
        return
    if level is None:
        raise Invalid("needs_level", check=key.check)


async def _async_set_check(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    data = call.data
    setting = Setting(
        level=data.get(LEVEL),
        after=None if AFTER not in data else timedelta(minutes=data[AFTER]),
        limits=None if LIMITS not in data else settings.limits_from(data[LIMITS]),
        count=data.get(COUNT),
        urgent=data.get(URGENT),
        install=data.get(INSTALL),
        wait=data.get(WAIT),
    )
    try:
        if not setting.given():
            raise Invalid("no_field")
        key = _target(call.hass, coordinator, data)
        changed = coordinator.devices.settings.with_fields(key, setting)
        _needs_level(coordinator, key, changed)
    except Invalid as err:
        raise _refused(err) from err
    coordinator.devices.settings = changed
    coordinator.async_settings_changed()


async def _async_reset_check(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    data = call.data
    check = data[ATTR_CHECK]
    try:
        settings.kind(check)
        if (entity_id := data.get(ATTR_ENTITY_ID)) is not None:
            entity = er.async_get(call.hass).async_get(entity_id)
            if entity is None:
                raise Invalid("unknown_sensor", entity_id=entity_id)
            key = Key(check, SENSOR, entity.id)
        elif (group_id := data.get(ATTR_GROUP_ID)) is not None:
            key = Key(check, GROUP, _group(coordinator, group_id))
        elif (device_id := data.get(ATTR_DEVICE_ID)) is not None:
            key = Key(check, DEVICE, coordinator.devices.main_of(device_id))
        else:
            key = Key(check, ALL)
    except Invalid as err:
        raise _refused(err) from err
    found = coordinator.devices.settings
    if ATTR_FIELDS in data:
        changed = found.reset_fields(key, *data[ATTR_FIELDS])
    else:
        changed = found.reset(key)
    if changed:
        coordinator.async_settings_changed()


def _muted_devices(
    coordinator: IntegrationCoordinator, data: Mapping[str, Any]
) -> tuple[list[str], str | None]:
    """The main ids and the check of a mute, each main id once; the check one
    every device has. Raises `Invalid` for the first device that is unknown
    or lacks the check, so that nothing is muted.

    An own check without a device is a device of its own: its check alone
    (#54).
    """
    device_ids = data.get(ATTR_DEVICE_ID)
    if device_ids is None:
        check = data[ATTR_CHECK]
        if check not in coordinator.health.get(check, {}):
            raise Invalid("check_needs_device", check=check)
        return [check], None
    check = data.get(ATTR_CHECK)
    mains: dict[str, None] = {}
    for device_id in device_ids:
        main = coordinator.devices.main_of(device_id)
        if main not in coordinator.health:
            raise Invalid("unknown_device", device_id=device_id)
        if check is not None and check not in coordinator.health[main]:
            raise Invalid("check_not_on_device", device_id=device_id, check=check)
        mains[main] = None
    return list(mains), check


def _moment(value: date | datetime) -> datetime:
    """A date alone is the start of that day; a moment without a time zone
    is local time."""
    if not isinstance(value, datetime):
        value = datetime.combine(value, time())
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_util.get_default_time_zone())
    return value


async def _async_mute(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    found = coordinator.devices.settings
    until = call.data.get(ATTR_UNTIL)
    end = settings.FOREVER if until is None else _moment(until)
    now = dt_util.utcnow()
    try:
        mains, check = _muted_devices(coordinator, call.data)
        if end <= now:
            raise Invalid("in_the_past", until=end.isoformat())
    except Invalid as err:
        raise _refused(err) from err
    for main in mains:
        found.mute(main, check, end, now)
    # Once for the whole list: 200 devices are one recompute.
    coordinator.async_settings_changed()


async def _async_unmute(call: ServiceCall) -> None:
    """Not checked against the devices: a mute of a device that is gone can
    still be ended."""
    coordinator = _coordinator(call.hass)
    if (device_ids := call.data.get(ATTR_DEVICE_ID)) is None:
        mains, check = [call.data[ATTR_CHECK]], None
    else:
        mains = list(dict.fromkeys(map(coordinator.devices.main_of, device_ids)))
        check = call.data.get(ATTR_CHECK)
    found = coordinator.devices.settings
    # A list, not `any()`: every mute is ended, not only up to the first.
    if any([found.unmute(main, check) for main in mains]):
        coordinator.async_settings_changed()


def _own_steps(data: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The steps given, or the one step of `value`, `level` and `after`."""
    single = {k: data[k] for k in (ATTR_VALUE, LEVEL, AFTER) if k in data}
    if ATTR_STEPS in data:
        if single:
            raise Invalid("steps_and_single")
        return list(data[ATTR_STEPS])
    return [single] if single else []


async def _async_set_own_check(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    coordinator = _coordinator(hass)
    data = call.data
    found = coordinator.devices.settings
    ent_reg = er.async_get(hass)
    try:
        key = data.get(ATTR_CHECK)
        if key is not None and key not in found.own:
            raise Invalid("unknown_own_check", check=key)
        sensors = []
        for entity_id in data[ATTR_ENTITY_ID]:
            entity = ent_reg.async_get(entity_id)
            if entity is not None:
                sensors.append(entity.id)
            elif hass.states.get(entity_id) is not None:
                # Without a registry entry it cannot be renamed: kept by its
                # entity id.
                sensors.append(entity_id)
            else:
                raise Invalid("unknown_entity", entity_id=entity_id)
        check = settings.own_check(
            data[ATTR_NAME],
            sensors,
            data[ATTR_CONDITION],
            _own_steps(data),
            data.get(URGENT, False),
        )
    except Invalid as err:
        raise _refused(err) from err
    if key is None:
        key = settings.own_key(found.own)
    else:
        coordinator.devices.async_own_edited(key, found.own[key], check)
    found.own[key] = check
    coordinator.async_settings_changed()
    return {"check": key}


async def _async_remove_own_check(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    key = call.data[ATTR_CHECK]
    if not coordinator.devices.settings.remove_own(key):
        raise _refused(Invalid("unknown_own_check", check=key))
    coordinator.async_settings_changed()


def _battery_device(coordinator: IntegrationCoordinator, device_id: str) -> str:
    """The main id of a device with a battery, its check on or off; raises
    `Invalid`."""
    main = coordinator.devices.main_of(device_id)
    device = coordinator.devices.raw.get(main)
    if device is None or not device.battery:
        raise Invalid("no_battery", device_id=device_id)
    return main


def _text(value: str | None) -> str | None:
    """A text as given; empty is none."""
    return None if value is None or not value.strip() else value.strip()


async def _async_set_battery(call: ServiceCall) -> None:
    """Only the fields given are replaced; `replaced` replaces every change."""
    coordinator = _coordinator(call.hass)
    data = call.data
    found = coordinator.devices.batteries
    try:
        given = {ATTR_TYPE, ATTR_QUANTITY, ATTR_NOTE, ATTR_REPLACED} & data.keys()
        if not given:
            raise Invalid("no_battery_field")
        main = _battery_device(coordinator, data[ATTR_DEVICE_ID])
        battery = found.get(main)
        if ATTR_TYPE in data:
            quantity, kind = batteries.parse(_text(data[ATTR_TYPE]))
            battery = replace(battery, type=kind, quantity=quantity)
        if ATTR_QUANTITY in data:
            battery = replace(battery, quantity=data[ATTR_QUANTITY])
        if ATTR_NOTE in data:
            battery = replace(battery, note=_text(data[ATTR_NOTE]))
        replaced = None
        if ATTR_REPLACED in data:
            replaced = batteries.changes(data[ATTR_REPLACED], dt_util.utcnow())
    except (Invalid, batteries.Invalid) as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key=err.key,
            translation_placeholders=err.placeholders or None,
        ) from err
    found.set(main, battery)
    if replaced is not None:
        # A detected change left out is taken back (#95).
        questions.replaced_by_hand(found, main, replaced, dt_util.utcnow())
    coordinator.async_batteries_changed()


async def _async_answer_battery_change(call: ServiceCall) -> None:
    """Yes or No to the open question about a device, as the phone and the
    buttons answer it (ADR-0011 section 4, ADR-0014 section 9). Unlike the
    button No, it never takes back a change entered without asking."""
    coordinator = _coordinator(call.hass)
    device_id = call.data[ATTR_DEVICE_ID]
    main = coordinator.devices.main_of(device_id)
    data = coordinator.devices.batteries
    now = dt_util.utcnow()
    if main not in coordinator.devices.raw:
        raise _refused(Invalid("unknown_device", device_id=device_id))
    question = questions.open_question(data, main, now)
    if question is None or not questions.answer(
        data, question.id, call.data[ATTR_CHANGED], now
    ):
        raise _refused(Invalid("no_open_question", device_id=device_id))
    coordinator.async_batteries_changed()


async def _async_get_updates(call: ServiceCall) -> ServiceResponse:
    """Every open update, all of them `manual` for now (ADR-0013 section 7)."""
    return {"updates": _coordinator(call.hass).devices.rollout.listing()}


async def _async_take_update(call: ServiceCall) -> ServiceResponse:
    """The next due update, stored as running before this answers; whoever
    takes it installs it. Dead Parrot calls no action of `update` (ADR-0002,
    ADR-0013 section 4)."""
    coordinator = _coordinator(call.hass)
    update, reason = await coordinator.devices.rollout.async_take()
    entry = (
        None if update is None else er.async_get(call.hass).async_get(update.entity_id)
    )
    if update is None or entry is None:
        answer: dict[str, Any] = {
            "entity_id": None,
            "device_id": None,
            "name": None,
            "installed_version": None,
            "latest_version": None,
            "reason": reason,
        }
    else:
        answer = {
            "entity_id": entry.entity_id,
            "device_id": update.device_id,
            "name": update.name,
            "installed_version": update.installed,
            "latest_version": update.latest,
            "reason": None,
        }
    if update is not None:
        # The sensor says `running` at once.
        async_dispatcher_send(call.hass, SIGNAL_HEALTH)
    return answer


async def _async_get_batteries(call: ServiceCall) -> ServiceResponse:
    """Every device with a battery, its check on or off (#74)."""
    hass = call.hass
    coordinator = _coordinator(hass)
    watcher = coordinator.devices
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)
    devices = []
    now = dt_util.utcnow()
    for device_id, device in watcher.raw.items():
        if not device.battery or (entry := dev_reg.async_get(device_id)) is None:
            continue
        question = questions.open_question(watcher.batteries, device_id, now)
        area = None if entry.area_id is None else area_reg.async_get_area(entry.area_id)
        result = coordinator.health.get(device_id, {}).get(BATTERY)
        battery = watcher.batteries.get(device_id)
        kind = watcher.battery_kind(device_id)
        devices.append(
            {
                "device_id": device_id,
                "name": entry.name_by_user or entry.name,
                "area": None if area is None else area.name,
                "level": None if result is None else result.value,
                "type": None if kind is None else kind.type,
                "quantity": None if kind is None else kind.quantity,
                # null when entered, else where the type comes from.
                "source": None if kind is None else kind.source,
                "note": battery.note,
                "replaced": [m.isoformat() for m in battery.replaced],
                # The detected change waiting for Yes or No (#95).
                "question": None
                if question is None
                else {
                    "moment": question.moment.isoformat(),
                    "sure": question.sure,
                    "asked": question.start.isoformat(),
                },
            }
        )
    devices.sort(key=lambda d: (d["name"] or "", d["device_id"]))
    return {
        "devices": devices,
        # Yes to `sure` questions in a row, and how many make it enter a
        # `sure` change without asking (ADR-0011 section 2).
        "yes_in_a_row": watcher.batteries.streak,
        "yes_needed": questions.LEARNED,
    }


def _built_in(coordinator: IntegrationCoordinator, key: Key) -> dict[str, Any]:
    """The built-in default a setting replaces, in the fields of a setting."""
    if key.scope == SENSOR and key.id is not None:
        found = _sensor(coordinator, key.id)
        return {} if found is None else _sensor_default(found[1])
    device = None if key.id is None else coordinator.devices.raw.get(key.id)
    kind = settings.kind(key.check)
    if kind == VALUE:
        rule = next(
            (r for k, r in VALUE_RULES.values() if f"{VALUE}:{k}" == key.check), None
        )
        return {} if rule is None else _value_default(rule)
    if kind == OFFLINE:
        group = OTHER_GROUP
        if key.scope == GROUP:
            subentry = coordinator.config_entry.subentries.get(key.id or "")
            group = (subentry and groups.row(subentry.data)) or OTHER_GROUP
        elif device is not None:
            group = coordinator.devices.group_of(device.id)[1]
        default = None if device is not None and device.service else group.default
        built_in = (
            Setting(level=OFF, after=group.after)
            if default is None
            else Setting(level=default.level.value, after=default.after)
        )
        # On a device the library comes before the default of its group.
        from_library = (
            None
            if key.scope != DEVICE or key.id is None
            else coordinator.devices.offline_library(key.id)
        )
        if from_library is None:
            return settings.setting_to_json(built_in)
        return settings.setting_to_json(from_library.over(built_in)) | {
            "source": batteries.LIBRARY
        }
    if kind == BATTERY:
        return settings.setting_to_json(Setting(limits=battery.STEPS))
    if kind == UPDATE:
        rule = settings.UpdateRule()
        return {
            INSTALL: rule.install,
            WAIT: rule.wait.days,
            LEVEL: rule.level,
        }
    if kind == DROPOUTS:
        rule = dropouts.Rule()
        return {LEVEL: rule.level.value, COUNT: rule.limit}
    if kind == FAULT and device is not None:
        sensors = [s for s in device.faults if s.key == key.check]
        if sensors:
            return _fault_default(sensors[0])
    return {}


def _sensor_default(sensor: FaultSensor | ValueSensor) -> dict[str, Any]:
    if isinstance(sensor, ValueSensor):
        return _value_default(sensor.rule)
    return _fault_default(sensor)


def _value_default(rule: ValueRule) -> dict[str, Any]:
    """A built-in value check in the fields of `set_check`, with its steps."""
    data: dict[str, Any] = {
        ATTR_CONDITION: rule.condition,
        ATTR_STEPS: settings.own_to_json(settings.OwnCheck("", (), rule))[ATTR_STEPS],
    }
    if rule.condition in NUMBERS:
        data[LIMITS] = {step.level.value: step.value for step in rule.steps}
    return data


def _fault_default(sensor: FaultSensor) -> dict[str, Any]:
    fault = sensor.fault
    if fault.level is None:
        return {}
    return settings.setting_to_json(
        Setting(level=fault.level.value, after=fault.after, urgent=fault.urgent)
    )


async def _async_get_settings(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    coordinator = _coordinator(hass)
    found = coordinator.devices.settings
    dev_reg = dr.async_get(hass)
    entities = er.async_get(hass).entities

    def device_name(device_id: str | None) -> str | None:
        device = None if device_id is None else dev_reg.async_get(device_id)
        return None if device is None else device.name_by_user or device.name

    checks = []
    for key, setting in found.checks.items():
        item: dict[str, Any] = {"check": key.check, "scope": key.scope}
        if key.scope == SENSOR and key.id is not None:
            entity = entities.get_entry(key.id)
            device_id = None if entity is None else entity.device_id
            item |= {
                "registry_id": key.id,
                "entity_id": None if entity is None else entity.entity_id,
                "device_id": device_id,
                "name": device_name(device_id),
            }
        elif key.scope == DEVICE:
            item |= {"device_id": key.id, "name": device_name(key.id)}
        elif key.scope == GROUP and key.id is not None:
            subentry = coordinator.config_entry.subentries.get(key.id)
            item |= {
                ATTR_GROUP_ID: key.id,
                "group": None if subentry is None else subentry.data.get(groups.KEY),
                "name": None if subentry is None else subentry.title,
            }
        item |= settings.setting_to_json(setting)
        item["default"] = _built_in(coordinator, key)
        checks.append(item)
    checks.sort(key=lambda i: (i["check"], i["scope"], i.get("name") or ""))
    mutes = [
        {
            "device_id": device_id,
            "name": device_name(device_id),
            "check": name,
            # null without an end (#73).
            "until": settings.until_to_json(until),
        }
        for (device_id, name), until in sorted(
            found.mutes.items(), key=lambda m: (m[1], m[0][0], m[0][1] or "")
        )
    ]
    defaults: dict[str, Any] = {
        check: _built_in(coordinator, Key(check, ALL))
        for check in (OFFLINE, DROPOUTS, BATTERY, SIGNAL, UPDATE)
    }
    # A fault sensor without a default that gets a level waits this long.
    defaults[FAULT] = {AFTER: int(settings.FAULT_AFTER.total_seconds() // 60)}
    own = []
    for key, check in sorted(found.own.items(), key=lambda o: (o[1].name, o[0])):
        item = {"check": key} | settings.own_to_json(check)
        refs = item.pop("sensors")
        # Entity ids as they are now; None for a sensor that was deleted.
        item[ATTR_ENTITY_ID] = [_entity_id(entities, ref) for ref in refs]
        first = entities.get_entry(refs[0])
        device_id = None if first is None else first.device_id
        item |= {"device_id": device_id, "device_name": device_name(device_id)}
        own.append(item)
    response: dict[str, Any] = {"checks": checks, "mutes": mutes}
    # `own` is in the answer only when there is an own check.
    if own:
        response["own"] = own
    return response | {"defaults": defaults}


def _entity_id(entities: er.EntityRegistryItems, ref: str) -> str | None:
    """The entity id of a sensor of an own check; None once deleted."""
    if "." in ref:
        return ref
    entity = entities.get_entry(ref)
    return None if entity is None else entity.entity_id
