"""`dropouts` of network equipment and devices explained by what they hang on.

Time is frozen; the minute timer is fired by moving the clock with
`async_fire_time_changed` (#46).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_UNAVAILABLE
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.store import DEVICES_KEY

from .helpers import add_device, device_entities
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    T0,
    _at,
    _health,
    _loaded,
    _offline,
    _restart,
    _set_all,
    _setup,
    _unmark_sources,
)

AP_1 = "02:00:00:00:ab:01"
AP_2 = "02:00:00:00:ab:02"
CLIENT_1 = "02:00:00:00:cd:01"
CLIENT_2 = "02:00:00:00:cd:02"


def _unifi(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain="unifi")
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    return entry


def _equipment(
    hass: HomeAssistant, source: MockConfigEntry, mac: str
) -> tuple[dr.DeviceEntry, str]:
    """An access point of UniFi and its `device_state` entity."""
    device = add_device(
        hass,
        "unifi",
        (("sensor", "device_state"),),
        mac=mac,
        source=source,
        state="online",
    )
    (state_id,) = device_entities(hass, device)
    return device, state_id


def _client(
    hass: HomeAssistant, source: MockConfigEntry, mac: str, ap_mac: str
) -> tuple[dr.DeviceEntry, str]:
    """A lamp that UniFi also sees as a client, connected to `ap_mac`."""
    lamp = _loaded(hass, add_device(hass, "shelly", (("light", None),), mac=mac))
    client = add_device(
        hass, "unifi", (("device_tracker", None),), mac=mac, source=source
    )
    (tracker,) = device_entities(hass, client)
    hass.states.async_set(tracker, "home", {"ap_mac": ap_mac.upper()})
    return lamp, tracker


def _checks(hass: HomeAssistant, device: dr.DeviceEntry) -> dict[str, Any]:
    return _health(hass, device).attributes["checks"]


async def _drop(hass: HomeAssistant, freezer, state_id: str, minute: float) -> None:
    """Disconnected at T0 + `minute`, back one minute later."""
    await _at(hass, freezer, timedelta(minutes=minute))
    hass.states.async_set(state_id, "disconnected")
    await _at(hass, freezer, timedelta(minutes=minute + 1))
    hass.states.async_set(state_id, "online")
    await hass.async_block_till_done()


async def test_dropouts_of_an_access_point(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(T0)
    ap, state_id = _equipment(hass, _unifi(hass), AP_1)
    await _setup(hass, config_entry)
    assert _checks(hass, ap)["dropouts"]["answer"] == "ok"

    for minute in (0, 10, 20):
        await _drop(hass, freezer, state_id, minute)
    # `unavailable` in between is no dropout and does not end one: this is
    # the fourth, not the fourth and fifth.
    await _at(hass, freezer, timedelta(minutes=30))
    hass.states.async_set(state_id, "disconnected")
    hass.states.async_set(state_id, STATE_UNAVAILABLE)
    hass.states.async_set(state_id, "heartbeat_missed")
    hass.states.async_set(state_id, "online")
    await hass.async_block_till_done()
    assert _checks(hass, ap)["dropouts"]["answer"] == "ok"
    assert _health(hass, ap).state == "ok"

    await _drop(hass, freezer, state_id, 40)
    state = _health(hass, ap)
    assert state.state == "critical"
    assert state.attributes["checks"]["dropouts"] | {"since": None} == {
        "answer": "problem",
        "level": "critical",
        "reason": "dropouts",
        "value": 5,
        "since": None,
    }
    assert datetime.fromisoformat(state.attributes["checks"]["dropouts"]["since"]) == T0
    # Never offline long enough for the waiting time of 15 minutes.
    assert _offline(hass, ap)["answer"] == "ok"

    # A restart in the middle keeps the problem.
    await _restart(hass, config_entry, freezer, timedelta(hours=1, minutes=30))
    stored = hass_storage[DEVICES_KEY]["data"]["devices"][ap.id]
    assert len(stored["dropouts"]) == 5
    state = _health(hass, ap)
    assert state.state == "critical"
    # Only the last one, at 0:40, is within the hour.
    assert state.attributes["checks"]["dropouts"]["value"] == 1

    # Three hours without a dropout end it.
    await _at(hass, freezer, timedelta(hours=3, minutes=39))
    assert _health(hass, ap).state == "critical"
    await _at(hass, freezer, timedelta(hours=3, minutes=40))
    assert _checks(hass, ap)["dropouts"]["answer"] == "ok"
    assert _health(hass, ap).state == "ok"


async def test_dropouts_unknown_while_the_controller_is_missing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    ap, state_id = _equipment(hass, _unifi(hass), AP_1)
    await _setup(hass, config_entry)
    hass.states.async_set(state_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _checks(hass, ap)["dropouts"]["answer"] == "unknown"


async def test_a_client_of_a_failed_access_point_is_affected(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    unifi = _unifi(hass)
    ap_1, state_1 = _equipment(hass, unifi, AP_1)
    _equipment(hass, unifi, AP_2)
    on_1, tracker_1 = _client(hass, unifi, CLIENT_1, AP_1)
    on_2, tracker_2 = _client(hass, unifi, CLIENT_2, AP_2)
    await _setup(hass, config_entry)

    # The access point fails; its client loses the attribute. A lamp on the
    # other access point goes away at the same time on its own.
    hass.states.async_set(state_1, "disconnected")
    hass.states.async_set(tracker_1, "not_home", {})
    _set_all(hass, on_1, STATE_UNAVAILABLE)
    _set_all(hass, on_2, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=15))
    assert _health(hass, ap_1).state == "critical"
    # The lamps wait their 12 hours.
    assert _offline(hass, on_1)["reason"] == "waiting"

    await _at(hass, freezer, timedelta(hours=12))
    offline_1 = _offline(hass, on_1)
    assert offline_1["level"] == "info"
    assert offline_1["cause"] == ap_1.id
    assert _health(hass, on_1).state == "info"
    offline_2 = _offline(hass, on_2)
    assert offline_2["level"] == "daily"
    assert "cause" not in offline_2

    house = hass.states.get(HOUSE)
    assert house.state == "critical"
    assert house.attributes == house.attributes | {
        "critical": 1,
        "daily": 1,
        "info": 0,
        "ok": 1,
        "affected": 1,
    }

    # The last access point is known after a restart, without the attribute.
    await _restart(hass, config_entry, freezer, timedelta(hours=13))
    assert _offline(hass, on_1)["cause"] == ap_1.id
    await _at(hass, freezer, timedelta(hours=13, minutes=11))
    assert _offline(hass, on_1)["cause"] == ap_1.id
    assert hass.states.get(HOUSE).attributes["affected"] == 1


async def test_a_device_behind_a_bridge_and_the_15_minutes_after(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    source = MockConfigEntry(domain="zha")
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    bridge = add_device(hass, "zha", (("sensor", None),), source=source)
    behind = add_device(hass, "zha", (("light", None),), source=source)
    dr.async_get(hass).async_update_device(behind.id, via_device_id=bridge.id)
    await _setup(hass, config_entry)

    _set_all(hass, bridge, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=20))
    _set_all(hass, behind, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=12, minutes=20))
    assert _health(hass, bridge).state == "daily"
    assert _offline(hass, behind)["cause"] == bridge.id
    assert _health(hass, behind).state == "info"
    assert hass.states.get(HOUSE).attributes["affected"] == 1

    # The bridge is back: its devices have 15 minutes to follow.
    _set_all(hass, bridge, "on")
    await _at(hass, freezer, timedelta(hours=12, minutes=34))
    assert _offline(hass, behind)["cause"] == bridge.id
    await _at(hass, freezer, timedelta(hours=12, minutes=35))
    assert "cause" not in _offline(hass, behind)
    assert _health(hass, behind).state == "daily"
    assert hass.states.get(HOUSE).attributes["affected"] == 0


async def test_an_integration_that_does_not_load(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """A hub with three devices (#46); one device per entry is #50."""
    freezer.move_to(T0)
    hub = MockConfigEntry(domain="hue")
    hub.add_to_hass(hass)
    hub.mock_state(hass, ConfigEntryState.LOADED)
    lamps = [add_device(hass, "hue", (("light", None),), source=hub) for _ in "abc"]
    lamp = lamps[0]
    await _setup(hass, config_entry)

    hub.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    for each in lamps:
        _set_all(hass, each, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=1))
    assert _offline(hass, lamp)["answer"] == "unknown"
    assert _offline(hass, lamp)["reason"] is None
    assert hass.states.get(HOUSE).attributes["integrations"] == []

    await _at(hass, freezer, timedelta(minutes=16))
    assert _offline(hass, lamp)["answer"] == "unknown"
    assert _offline(hass, lamp)["reason"] == "integration"
    house = hass.states.get(HOUSE)
    assert house.state == "daily"
    assert house.attributes["integrations"] == [
        {"domain": "hue", "since": (T0 + timedelta(minutes=1)).isoformat()}
    ]
    # No device is named after it.
    assert house.attributes["daily"] == 0

    hub.mock_state(hass, ConfigEntryState.LOADED)
    for each in lamps:
        _set_all(hass, each, "on")
    await _at(hass, freezer, timedelta(minutes=17))
    assert _offline(hass, lamp)["answer"] == "ok"
    house = hass.states.get(HOUSE)
    assert house.state == "ok"
    assert house.attributes["integrations"] == []


async def test_a_relay_without_power_over_a_restart(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    """An entry with one device is that device (#50)."""
    freezer.move_to(T0)
    relay = _loaded(hass, add_device(hass, "shelly", (("switch", None),)))
    await _setup(hass, config_entry)
    _set_all(hass, relay, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _offline(hass, relay)["reason"] == "waiting"

    # Home Assistant restarts while the relay has no power: its entry waits
    # for a retry.
    await _restart(
        hass,
        config_entry,
        freezer,
        timedelta(hours=6),
        lambda: _loaded(hass, relay, ConfigEntryState.SETUP_RETRY),
    )
    for minutes in (1, 11, 16, 60):
        await _at(hass, freezer, timedelta(hours=6, minutes=minutes))
        offline = _offline(hass, relay)
        assert offline["reason"] == "waiting"
        assert datetime.fromisoformat(offline["since"]) == T0
        assert hass.states.get(HOUSE).attributes["integrations"] == []
    await _at(hass, freezer, timedelta(hours=11, minutes=59))
    assert _health(hass, relay).state == "ok"
    await _at(hass, freezer, timedelta(hours=12))
    assert _health(hass, relay).state == "daily"
    house = hass.states.get(HOUSE)
    assert house.state == "daily"
    assert house.attributes["integrations"] == []
    assert house.attributes["daily"] == 1

    # Power is back: the entry loads.
    _loaded(hass, relay)
    _set_all(hass, relay, "on")
    await _at(hass, freezer, timedelta(hours=12, minutes=1))
    assert _health(hass, relay).state == "ok"


async def test_a_relay_first_seen_not_loaded(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Without a stored start the outage starts when the entry was first
    seen not loaded, after the startup grace (#50)."""
    freezer.move_to(T0)
    relay = add_device(hass, "shelly", (("switch", None),), state=None)
    _loaded(hass, relay, ConfigEntryState.SETUP_RETRY)
    hass.set_state(CoreState.starting)
    await _setup(hass, config_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert _offline(hass, relay)["answer"] == "unknown"

    await _at(hass, freezer, timedelta(minutes=10))
    offline = _offline(hass, relay)
    assert offline["reason"] == "waiting"
    assert datetime.fromisoformat(offline["since"]) == T0 + timedelta(minutes=10)
    await _at(hass, freezer, timedelta(hours=12, minutes=10))
    assert _health(hass, relay).state == "daily"
    assert hass.states.get(HOUSE).attributes["integrations"] == []


async def test_a_printer_that_is_off_gives_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """`offline` not checked by default stays so for an entry with one
    device; several such devices do not list their integration (#50)."""
    freezer.move_to(T0)
    printer = add_device(hass, "prusalink", (("sensor", None),))
    tvs = MockConfigEntry(domain="cast")
    tvs.add_to_hass(hass)
    for _ in range(2):
        add_device(hass, "cast", (("media_player", None),), source=tvs)
    lamp = _loaded(hass, add_device(hass, "hue", (("light", None),)))
    await _setup(hass, config_entry)

    _loaded(hass, printer, ConfigEntryState.SETUP_RETRY)
    tvs.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    _set_all(hass, printer, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=13))
    house = hass.states.get(HOUSE)
    assert house.state == "ok"
    assert house.attributes["integrations"] == []
    assert _health(hass, lamp).state == "ok"


async def test_diagnostics_count_affected_without_names(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    unifi = _unifi(hass)
    _ap, state_id = _equipment(hass, unifi, AP_1)
    lamp, tracker = _client(hass, unifi, CLIENT_1, AP_1)
    await _setup(hass, config_entry)
    hass.states.async_set(state_id, "disconnected")
    hass.states.async_set(tracker, "not_home", {})
    _set_all(hass, lamp, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(hours=12))

    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["affected"] == 1
    assert result["health"]["critical"] == 1
    assert result["integrations_not_loaded"] == 0
    dumped = json.dumps(result).lower()
    assert "test device" not in dumped
    for device in dr.async_get(hass).devices:
        assert device.id not in dumped
    for entity in er.async_get(hass).entities.values():
        assert entity.entity_id not in dumped
    for mac in (AP_1, CLIENT_1):
        assert mac not in dumped
