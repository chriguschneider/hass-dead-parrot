"""Actions `accept`, `confirm` and `get_devices`, and for administrators
`set_check`, `reset_check`, `mute`, `unmute` and `get_settings` (#50) and
`test_message` (#52)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from . import settings
from .baseline import BETTER
from .checks import BATTERY, DROPOUTS, FAULT, OFFLINE, SIGNAL, battery, dropouts
from .const import DOMAIN
from .coordinator import IntegrationCoordinator, IntegrationData
from .defaults import OTHER
from .devices import Device, FaultSensor
from .entity import device_attributes
from .settings import (
    AFTER,
    ALL,
    COUNT,
    DEVICE,
    LEVEL,
    LEVELS,
    LIMITS,
    MAX_AFTER,
    OFF,
    SENSOR,
    URGENT,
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
ATTR_INCIDENT_ID = "incident_id"
ATTR_DEVICE_ID = "device_id"
ATTR_ENTITY_ID = "entity_id"
ATTR_CHECK = "check"
ATTR_UNTIL = "until"

_TARGET = {
    vol.Required(ATTR_CHECK): cv.string,
    vol.Exclusive(ATTR_DEVICE_ID, "target"): cv.string,
    vol.Exclusive(ATTR_ENTITY_ID, "target"): cv.entity_id,
}

SET_CHECK_SCHEMA = vol.Schema(
    {
        **_TARGET,
        vol.Optional(LEVEL): vol.In([*LEVELS, OFF]),
        vol.Optional(AFTER): vol.All(
            vol.Coerce(int),
            vol.Range(min=0, max=int(MAX_AFTER.total_seconds() // 60)),
        ),
        vol.Optional(LIMITS): vol.All(
            {
                vol.In(LEVELS): vol.All(
                    vol.Coerce(float), vol.Range(min=0, max=100, min_included=False)
                )
            },
            vol.Length(min=1),
        ),
        vol.Optional(COUNT): vol.All(
            vol.Coerce(int),
            vol.Range(min=settings.COUNT_RANGE[0], max=settings.COUNT_RANGE[1]),
        ),
        vol.Optional(URGENT): cv.boolean,
    }
)

RESET_CHECK_SCHEMA = vol.Schema(_TARGET)

MUTE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_CHECK): cv.string,
        # A date alone is read as midnight of that day.
        vol.Required(ATTR_UNTIL): vol.Any(cv.datetime, cv.date),
    }
)

UNMUTE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_CHECK): cv.string,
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


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions once for the integration."""
    hass.services.async_register(
        DOMAIN, SERVICE_ACCEPT, _async_accept, schema=ACCEPT_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CONFIRM, _async_confirm, schema=CONFIRM_SCHEMA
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


def _data(hass: HomeAssistant) -> IntegrationData:
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    if entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    return entry.runtime_data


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
    registry_id = next(
        (
            rid
            for rid, check in (coordinator.data or {}).items()
            if check.device_id == device_id
        ),
        None,
    )
    if registry_id is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device",
            translation_placeholders={"device_id": device_id},
        )
    if coordinator.incidents.open_problem(registry_id) is None:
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


async def _async_get_devices(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call.hass)
    devices = []
    for registry_id, check in (coordinator.data or {}).items():
        device = device_attributes(call.hass, registry_id, check)
        device |= {
            "radio": check.radio,
            "spread": (
                None if check.result.spread is None else round(check.result.spread, 1)
            ),
            # A better device is `normal` to the incidents (ADR-0003).
            "status": BETTER if check.better_since is not None else check.status,
        }
        devices.append(device)
    devices.sort(key=lambda d: (d["name"] or "", d["entity"] or ""))
    return {"devices": devices}


def _refused(err: Invalid) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=err.key,
        translation_placeholders=err.placeholders or None,
    )


def _sensor(
    coordinator: IntegrationCoordinator, registry_id: str
) -> tuple[Device, FaultSensor] | None:
    for device in coordinator.devices.raw.values():
        for sensor in device.faults:
            if sensor.registry_id == registry_id:
                return device, sensor
    return None


def _target(
    hass: HomeAssistant,
    coordinator: IntegrationCoordinator,
    data: Mapping[str, Any],
) -> Key:
    """Where a setting belongs, for a check the target has; raises `Invalid`."""
    check = data[ATTR_CHECK]
    kind = settings.kind(check)
    raw = coordinator.devices.raw
    if (entity_id := data.get(ATTR_ENTITY_ID)) is not None:
        if kind != FAULT:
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
        if kind == FAULT and not any(
            sensor.key == check for d in raw.values() for sensor in d.faults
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
    }
    if not has[kind]:
        raise Invalid("check_not_on_device", device_id=device_id, check=check)
    return Key(check, DEVICE, main)


def _needs_level(
    coordinator: IntegrationCoordinator, key: Key, changed: settings.Settings
) -> None:
    """A check that is not there by default needs a level on its device or
    sensor: `offline` of a device not checked by default, an `unset` fault."""
    if key.id is None:
        return
    raw = coordinator.devices.raw
    if key.scope == SENSOR:
        found = _sensor(coordinator, key.id)
        if found is None or found[1].fault.level is not None:
            return
        level = changed.resolve(key.check, found[0].id, key.id).level
    elif key.check == OFFLINE:
        if raw[key.id].default is not None:
            return
        level = changed.resolve(OFFLINE, key.id).level
    elif settings.kind(key.check) == FAULT:
        if any(
            s.fault.level is not None for s in raw[key.id].faults if s.key == key.check
        ):
            return
        level = changed.resolve(key.check, key.id).level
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
        elif (device_id := data.get(ATTR_DEVICE_ID)) is not None:
            key = Key(check, DEVICE, coordinator.devices.main_of(device_id))
        else:
            key = Key(check, ALL)
    except Invalid as err:
        raise _refused(err) from err
    if coordinator.devices.settings.reset(key):
        coordinator.async_settings_changed()


def _muted_device(
    coordinator: IntegrationCoordinator, data: Mapping[str, Any]
) -> tuple[str, str | None]:
    """The main id and the check of a mute; the check one the device has."""
    device_id = data[ATTR_DEVICE_ID]
    main = coordinator.devices.main_of(device_id)
    if main not in coordinator.health:
        raise Invalid("unknown_device", device_id=device_id)
    check = data.get(ATTR_CHECK)
    if check is not None and check not in coordinator.health[main]:
        raise Invalid("check_not_on_device", device_id=device_id, check=check)
    return main, check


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
    try:
        main, check = _muted_device(coordinator, call.data)
        coordinator.devices.settings.mute(
            main, check, _moment(call.data[ATTR_UNTIL]), dt_util.utcnow()
        )
    except Invalid as err:
        raise _refused(err) from err
    coordinator.async_settings_changed()


async def _async_unmute(call: ServiceCall) -> None:
    coordinator = _coordinator(call.hass)
    main = coordinator.devices.main_of(call.data[ATTR_DEVICE_ID])
    if coordinator.devices.settings.unmute(main, call.data.get(ATTR_CHECK)):
        coordinator.async_settings_changed()


def _built_in(coordinator: IntegrationCoordinator, key: Key) -> dict[str, Any]:
    """The built-in default a setting replaces, in the fields of a setting."""
    if key.scope == SENSOR and key.id is not None:
        found = _sensor(coordinator, key.id)
        return {} if found is None else _fault_default(found[1])
    device = None if key.id is None else coordinator.devices.raw.get(key.id)
    kind = settings.kind(key.check)
    if kind == OFFLINE:
        default = OTHER if device is None else device.default
        if default is None:
            return {LEVEL: OFF}
        return settings.setting_to_json(
            Setting(level=default.level.value, after=default.after)
        )
    if kind == BATTERY:
        return settings.setting_to_json(Setting(limits=battery.STEPS))
    if kind == DROPOUTS:
        rule = dropouts.Rule()
        return {LEVEL: rule.level.value, COUNT: rule.limit}
    if kind == FAULT and device is not None:
        sensors = [s for s in device.faults if s.key == key.check]
        if sensors:
            return _fault_default(sensors[0])
    return {}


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
        item |= settings.setting_to_json(setting)
        item["default"] = _built_in(coordinator, key)
        checks.append(item)
    checks.sort(key=lambda i: (i["check"], i["scope"], i.get("name") or ""))
    mutes = [
        {
            "device_id": device_id,
            "name": device_name(device_id),
            "check": name,
            "until": until.isoformat(),
        }
        for (device_id, name), until in sorted(
            found.mutes.items(), key=lambda m: (m[1], m[0][0], m[0][1] or "")
        )
    ]
    defaults: dict[str, Any] = {
        check: _built_in(coordinator, Key(check, ALL))
        for check in (OFFLINE, DROPOUTS, BATTERY, SIGNAL)
    }
    # A fault sensor without a default that gets a level waits this long.
    defaults[FAULT] = {AFTER: int(settings.FAULT_AFTER.total_seconds() // 60)}
    return {"checks": checks, "mutes": mutes, "defaults": defaults}
