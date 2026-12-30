"""Actions `dead_parrot.accept`, `dead_parrot.confirm` and `get_devices`."""

from __future__ import annotations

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

from .baseline import BETTER
from .const import DOMAIN
from .coordinator import IntegrationCoordinator
from .entity import device_attributes

SERVICE_ACCEPT = "accept"
SERVICE_CONFIRM = "confirm"
SERVICE_GET_DEVICES = "get_devices"
ATTR_INCIDENT_ID = "incident_id"
ATTR_DEVICE_ID = "device_id"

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


def _coordinator(hass: HomeAssistant) -> IntegrationCoordinator:
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    if entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    return entry.runtime_data.coordinator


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
