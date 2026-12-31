"""The waiting time of `offline` on the device page, and critical is quick
(#83, ADR-0010 section 4)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.auth.models import User
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN

from .helpers import add_device
from .test_device_page import LIGHT, LOCK, _call, _choose, _select
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _set_all,
    _setup,
    _since,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone, _with


def _number(hass: HomeAssistant, device: dr.DeviceEntry):
    entity_id = er.async_get(hass).async_get_entity_id(
        "number", DOMAIN, f"{device.id}_offline_after"
    )
    assert entity_id is not None
    return hass.states.get(entity_id)


async def _set(
    hass: HomeAssistant, device: dr.DeviceEntry, value: float, **more: Any
) -> None:
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": _number(hass, device).entity_id, "value": value},
        blocking=True,
        **more,
    )


def _device_settings(response: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [
        (c["check"], c["scope"], c.get("level"), c.get("after"))
        for c in response["checks"]
    ]


async def test_entity_id_name_category_and_range(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.config.language = "de"
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    dr.async_get(hass).async_update_device(lamp.id, name_by_user="Garden lamp")
    await _setup(hass, config_entry)

    number = _number(hass, lamp)
    # English in every language (#62), the name translated.
    assert number.entity_id == "number.garden_lamp_offline_after"
    assert number.attributes["friendly_name"] == "Garden lamp Offline nach"
    assert number.attributes["unit_of_measurement"] == "min"
    assert number.attributes["mode"] == "box"
    assert number.attributes["min"] == 1
    # The longest `set_check` takes: 14 days.
    assert number.attributes["max"] == 20160
    entry = er.async_get(hass).async_get(number.entity_id)
    assert entry.entity_category == "config"
    assert entry.device_id == lamp.id


async def test_it_shows_what_applies_and_follows_the_action(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    tv = _loaded(hass, add_device(hass, "cast", (("media_player", None),)))
    await _setup(hass, config_entry)

    assert _number(hass, lamp).state == "720"
    assert _number(hass, lock).state == "15"
    # Not checked by default: the check is off, so is the number.
    assert _number(hass, tv).state == STATE_UNAVAILABLE

    # The number is `set_check` with this device and `after`.
    await _set(hass, lamp, 30)
    assert _number(hass, lamp).state == "30"
    assert _select(hass, lamp).attributes["after"] == 30
    assert _select(hass, lamp).state == "default_daily"
    assert _device_settings(await _call(hass, "get_settings")) == [
        ("offline", "device", None, 30)
    ]
    # And the other way round.
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=45)
    assert _number(hass, lamp).state == "45"
    # A waiting time of the device wins over critical.
    await _choose(hass, lamp, "critical")
    assert _number(hass, lamp).state == "45"

    # The default takes back level and waiting time.
    await _choose(hass, lamp, "default_daily")
    assert _number(hass, lamp).state == "720"
    assert (await _call(hass, "get_settings"))["checks"] == []

    # Critical without a waiting time: at most 15 minutes.
    await _choose(hass, lamp, "critical")
    assert _number(hass, lamp).state == "15"
    await _call(hass, "reset_check", check="offline", device_id=lamp.id)
    # Critical for all devices, the TV switched on with it.
    await _call(hass, "set_check", check="offline", level="critical")
    assert _number(hass, lamp).state == "15"
    assert _number(hass, tv).state == "15"
    assert _number(hass, lock).state == "15"
    await _call(hass, "set_check", check="offline", after=120)
    assert _number(hass, lamp).state == "120"
    await _call(hass, "reset_check", check="offline")

    # Off: unavailable; the waiting time is kept for when it is on again.
    await _set(hass, lamp, 90)
    await _choose(hass, lamp, "off")
    assert _number(hass, lamp).state == STATE_UNAVAILABLE
    await _call(hass, "set_check", check="offline", device_id=lamp.id, level="info")
    assert _number(hass, lamp).state == "90"


async def test_only_whole_minutes_and_administrators(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    hass_admin_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)

    with pytest.raises(ServiceValidationError):
        await _set(hass, lamp, 2.5)
    with pytest.raises(Unauthorized):
        await _set(hass, lamp, 60, context=Context(user_id=hass_read_only_user.id))
    assert _number(hass, lamp).state == "720"
    await _set(hass, lamp, 60, context=Context(user_id=hass_admin_user.id))
    assert _number(hass, lamp).state == "60"


async def test_a_change_during_an_outage_counts_from_its_start(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _with(hass, config_entry, _options(PHONE))
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=20))
    assert _health(hass, lamp).state == "ok"

    # Critical without a waiting time: 15 minutes from the start, so at once.
    await _choose(hass, lamp, "critical")
    await _at(hass, freezer, timedelta(minutes=21))
    assert _health(hass, lamp).state == "critical"
    assert _since(hass, lamp) == T0
    assert len(phone) == 1

    # A shorter time keeps the problem as it is: no second message.
    await _set(hass, lamp, 5)
    await _at(hass, freezer, timedelta(minutes=22))
    assert _health(hass, lamp).state == "critical"
    assert _since(hass, lamp) == T0
    await _set(hass, lamp, 10)
    await _at(hass, freezer, timedelta(minutes=23))
    assert _health(hass, lamp).state == "critical"
    assert len(phone) == 1
