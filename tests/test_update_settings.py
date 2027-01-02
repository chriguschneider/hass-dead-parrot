"""The check `update`: automatic or manual, and a waiting time (#127, ADR-0013
section 1).

The first half is pure Python, the second goes through the actions.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import settings, updates
from custom_components.dead_parrot.settings import (
    ALL,
    DEVICE,
    GROUP,
    Invalid,
    Key,
    Setting,
    Settings,
)

from .helpers import add_device
from .test_devices import T0, _loaded, _setup, _unmark_sources  # noqa: F401
from .test_rollout import _device, _get_updates

UPDATE = "update"


def _resolved(found: Settings, **scopes: Any) -> settings.UpdateRule:
    return settings.update_rule(
        found.resolve(UPDATE, scopes.get("device"), group_id=scopes.get("group"))
    )


def test_without_any_setting_every_update_is_manual() -> None:
    rule = _resolved(Settings(), device="d1", group="g1")
    assert rule == settings.UpdateRule("manual", timedelta(days=7), "daily")


def test_resolve() -> None:
    """`install` and `wait` come each from the first scope that sets them."""
    found = Settings(
        {
            Key(UPDATE, ALL): Setting(install="automatic", wait=3, level="info"),
            Key(UPDATE, GROUP, "g1"): Setting(install="manual", wait=10),
            Key(UPDATE, GROUP, "g2"): Setting(wait=20),
            Key(UPDATE, DEVICE, "d1"): Setting(install="automatic"),
            Key(UPDATE, DEVICE, "d2"): Setting(wait=0),
        }
    )
    table = [
        # (device, group, install, wait in days, level)
        ("d1", "g1", "automatic", 10, "info"),  # install: device; wait: group
        ("d2", "g1", "manual", 0, "info"),  # install: group; wait: device
        ("d3", "g1", "manual", 10, "info"),  # both from the group
        ("d3", "g2", "automatic", 20, "info"),  # install: all; wait: group
        ("d3", None, "automatic", 3, "info"),  # both from all
        (None, "g1", "manual", 10, "info"),  # no device: the group
    ]
    for device, group, install, wait, level in table:
        rule = _resolved(found, device=device, group=group)
        assert (rule.install, rule.wait, rule.level) == (
            install,
            timedelta(days=wait),
            level,
        ), (device, group)
    # Only `install` set at the first scope: `wait` keeps the default.
    only = Settings({Key(UPDATE, ALL): Setting(install="automatic")})
    assert _resolved(only).wait == timedelta(days=7)
    assert _resolved(only).level == "daily"


def test_a_level_can_be_off() -> None:
    found = Settings({Key(UPDATE, DEVICE, "d1"): Setting(level="off")})
    assert _resolved(found, device="d1").level == "off"


@pytest.mark.parametrize("wait", [0, 7, 60])
def test_wait_in_range(wait: int) -> None:
    settings.validate(UPDATE, ALL, Setting(wait=wait))


@pytest.mark.parametrize("wait", [-1, 61])
def test_wait_out_of_range(wait: int) -> None:
    with pytest.raises(Invalid) as err:
        settings.validate(UPDATE, ALL, Setting(wait=wait))
    assert err.value.key == "wait_out_of_range"


def test_unknown_install() -> None:
    with pytest.raises(Invalid) as err:
        settings.validate(UPDATE, ALL, Setting(install="sometimes"))
    assert err.value.key == "unknown_install"


@pytest.mark.parametrize(
    "check", ["offline", "battery", "dropouts", "signal", "fault:smoke", "value:disk"]
)
@pytest.mark.parametrize("field", [{"install": "automatic"}, {"wait": 3}])
def test_install_and_wait_are_for_update_only(
    check: str, field: dict[str, Any]
) -> None:
    with pytest.raises(Invalid) as err:
        settings.validate(check, ALL, Setting(**field))
    assert err.value.key == "field_not_for_check"
    assert err.value.placeholders["field"] in field


def test_after_is_not_for_update() -> None:
    with pytest.raises(Invalid) as err:
        settings.validate(UPDATE, ALL, Setting(after=timedelta(minutes=5)))
    assert err.value.key == "field_not_for_check"


def test_update_takes_groups_but_not_sensors() -> None:
    settings.validate(UPDATE, GROUP, Setting(install="automatic"))
    with pytest.raises(Invalid) as err:
        settings.validate(UPDATE, settings.SENSOR, Setting(install="automatic"))
    assert err.value.key == "sensor_only_for_fault"
    with pytest.raises(Invalid) as err:
        settings.validate("battery", GROUP, Setting(level="info"))
    assert err.value.key == "group_only_for_offline"


def test_stored_settings_round_trip_and_old_ones_load_unchanged() -> None:
    found = Settings(
        {
            Key(UPDATE, GROUP, "g1"): Setting(install="automatic", wait=2),
            Key("offline", ALL): Setting(level="info"),
        }
    )
    data = found.to_json()
    assert {
        "check": UPDATE,
        "scope": GROUP,
        "id": "g1",
        "install": "automatic",
        "wait": 2,
    } in data["checks"]
    assert settings.from_json(data).checks == found.checks

    # A file written before this check existed has no field of it.
    old = {
        "checks": [{"check": "offline", "scope": "all", "id": None, "level": "info"}]
    }
    loaded = settings.from_json(old)
    assert loaded.checks == {Key("offline", ALL): Setting(level="info")}
    assert _resolved(loaded, device="d1") == settings.UpdateRule()


def test_unreadable_stored_values_are_dropped() -> None:
    bad = {
        "checks": [
            {"check": UPDATE, "scope": "all", "id": None, "install": "always"},
            {"check": UPDATE, "scope": "all", "id": None, "wait": 99},
            {"check": "offline", "scope": "all", "id": None, "install": "automatic"},
        ]
    }
    assert settings.from_json(bad).checks == {}


# --- Through the actions ------------------------------------------------------


async def _call(hass: HomeAssistant, action: str, **data: Any) -> Any:
    return await hass.services.async_call(
        "dead_parrot", action, data, blocking=True, return_response=True
    )


async def _modes(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    return {u["device_id"]: u for u in (await _get_updates(hass))["updates"]}


async def test_set_and_reset(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    device, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    assert (await _modes(hass))[device.id]["mode"] == "manual"

    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": UPDATE, "install": "automatic", "wait": 3},
        blocking=True,
    )
    assert (await _modes(hass))[device.id]["mode"] == "automatic"
    found = await _call(hass, "get_settings")
    [item] = found["checks"]
    assert (item["check"], item["scope"], item["install"], item["wait"]) == (
        UPDATE,
        "all",
        "automatic",
        3,
    )
    assert item["default"] == {"install": "manual", "wait": 7, "level": "daily"}
    assert found["defaults"][UPDATE] == item["default"]

    # `wait` alone goes back; `install` stays.
    await hass.services.async_call(
        "dead_parrot",
        "reset_check",
        {"check": UPDATE, "fields": ["wait"]},
        blocking=True,
    )
    [item] = (await _call(hass, "get_settings"))["checks"]
    assert (item["install"], "wait" in item) == ("automatic", False)

    await hass.services.async_call(
        "dead_parrot", "reset_check", {"check": UPDATE}, blocking=True
    )
    assert (await _modes(hass))[device.id]["mode"] == "manual"


async def test_a_device_overrides_all(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    one, _ = _device(hass, "zwave_js")
    two, _ = _device(hass, "zwave_js", model="Other")
    await _setup(hass, config_entry)
    for data in (
        {"install": "automatic"},
        {"device_id": two.id, "install": "manual"},
    ):
        await hass.services.async_call(
            "dead_parrot", "set_check", {"check": UPDATE, **data}, blocking=True
        )
    modes = await _modes(hass)
    assert (modes[one.id]["mode"], modes[two.id]["mode"]) == ("automatic", "manual")


async def test_refused_fields_and_values(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    device, _ = _device(hass, "zwave_js")
    bare = add_device(hass, "zwave_js", (("sensor", None),))
    _loaded(hass, bare)
    await _setup(hass, config_entry)

    async def refused(**data: Any) -> ServiceValidationError:
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(
                "dead_parrot", "set_check", data, blocking=True
            )
        return err.value

    assert (await refused(check="offline", install="automatic")).translation_key == (
        "field_not_for_check"
    )
    assert (await refused(check="battery", wait=3)).translation_key == (
        "field_not_for_check"
    )
    assert (await refused(check=UPDATE, after=5)).translation_key == (
        "field_not_for_check"
    )
    # Out of the schema: no day count above 60, no other install.
    with pytest.raises(Exception):  # noqa: B017 - voluptuous' own error
        await hass.services.async_call(
            "dead_parrot", "set_check", {"check": UPDATE, "wait": 61}, blocking=True
        )
    with pytest.raises(Exception):  # noqa: B017
        await hass.services.async_call(
            "dead_parrot",
            "set_check",
            {"check": UPDATE, "install": "later"},
            blocking=True,
        )
    # A device without an update entity has no check `update`.
    assert (
        await refused(check=UPDATE, device_id=bare.id, install="automatic")
    ).translation_key == "check_not_on_device"
    assert device.id != bare.id
    assert (await _call(hass, "get_settings"))["checks"] == []


async def test_a_group_on_automatic(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    lamp, _ = _device(hass, "zwave_js")
    lock, _ = _device(hass, "zwave_js", extra=(("lock", None),), model="Lock")
    await _setup(hass, config_entry)
    group = (await _call(hass, "set_group", name="Garden", devices=[lamp.id, lock.id]))[
        "group_id"
    ]

    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": UPDATE, "group_id": group, "install": "automatic", "wait": 1},
        blocking=True,
    )
    modes = await _modes(hass)
    assert (modes[lamp.id]["mode"], modes[lamp.id]["why"]) == ("automatic", None)
    # A rule, not a default: the lock is never automatic.
    assert (modes[lock.id]["mode"], modes[lock.id]["why"]) == (
        "manual",
        updates.KIND,
    )

    [item] = (await _call(hass, "get_settings"))["checks"]
    assert item["scope"] == "group"
    assert item["group_id"] == group


async def test_the_key_of_an_automatic_group_is_accepted(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    lock, _ = _device(hass, "zwave_js", extra=(("lock", None),), model="Lock")
    await _setup(hass, config_entry)
    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": UPDATE, "group_id": "locks", "install": "automatic"},
        blocking=True,
    )
    modes = await _modes(hass)
    assert (modes[lock.id]["mode"], modes[lock.id]["why"]) == ("manual", updates.KIND)
    # A check other than `offline` and `update` is still refused for a group.
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            "dead_parrot",
            "set_check",
            {"check": "battery", "group_id": "locks", "level": "info"},
            blocking=True,
        )
    assert err.value.translation_key == "group_only_for_offline"
