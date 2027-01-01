"""A bridge that fails takes its devices with it in one burst (#61).

The house is looked at again once per burst, not once per device; the result
is the same as looking once per change. Time is frozen.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

import custom_components.dead_parrot as dead_parrot
from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.coordinator import IntegrationCoordinator

from .helpers import add_device
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    HOUSE,
    T0,
    _at,
    _health,
    _offline,
    _set_all,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _sensor_of, _smoke

DEVICES = 200


def _count_health(monkeypatch: pytest.MonkeyPatch) -> list[None]:
    """One entry per look at the whole house."""
    calls: list[None] = []
    original = IntegrationCoordinator._health

    def _health_counted(self: IntegrationCoordinator) -> Any:
        calls.append(None)
        return original(self)

    monkeypatch.setattr(IntegrationCoordinator, "_health", _health_counted)
    return calls


def _per_change(monkeypatch: pytest.MonkeyPatch) -> None:
    """The way before #61: the house is looked at again on every change."""
    original: Callable[..., None] = IntegrationCoordinator._async_devices_changed

    def _at_once(self: IntegrationCoordinator, device_ids: set[str] | None) -> None:
        original(self, device_ids)
        self.async_recompute_now()

    monkeypatch.setattr(IntegrationCoordinator, "_async_devices_changed", _at_once)


@pytest.mark.parametrize("per_change", [False, True], ids=["burst", "per_change"])
async def test_a_failing_bridge_is_one_recomputation(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
    per_change: bool,
) -> None:
    freezer.move_to(T0)
    if per_change:
        _per_change(monkeypatch)
    phone = async_mock_service(hass, "notify", PHONE.removeprefix("notify."))
    source = MockConfigEntry(domain="zha")
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    dev_reg = dr.async_get(hass)
    bridge = dev_reg.async_update_device(
        add_device(hass, "zha", (("sensor", None),), source=source).id,
        name_by_user="Garden bridge",
    )
    behind = [
        dev_reg.async_update_device(
            add_device(hass, "zha", (("light", None),), source=source).id,
            via_device_id=bridge.id,
        )
        for _ in range(DEVICES)
    ]
    smoke = _smoke(hass)
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=1))
    calls = _count_health(monkeypatch)

    # One burst: the bridge, everything behind it and a smoke alarm.
    _set_all(hass, bridge, STATE_UNAVAILABLE)
    for device in behind:
        _set_all(hass, device, STATE_UNAVAILABLE)
    hass.states.async_set(_sensor_of(hass, smoke), "on")
    await hass.async_block_till_done()
    if per_change:
        assert len(calls) > DEVICES
    else:
        assert len(calls) == 1

    # The critical message keeps its 30 second bundle.
    await _at(hass, freezer, timedelta(minutes=1, seconds=31))
    assert [c.data["title"] for c in phone] == ["Hall Smoke Alarm"]
    assert phone[0].data["message"].startswith("Smoke detected")

    await _at(hass, freezer, timedelta(hours=12, minutes=21))
    assert _health(hass, bridge).state == "daily"
    assert _health(hass, smoke).state == "critical"
    for device in behind:
        assert _health(hass, device).state == "info"
        assert _offline(hass, device)["cause"] == bridge.id
    house = hass.states.get(HOUSE)
    assert house.state == "critical"
    assert {
        k: house.attributes[k]
        for k in ("ok", "info", "daily", "critical", "unknown", "affected", "muted")
    } == {
        "ok": 0,
        # Explained by the bridge: counted as affected only.
        "info": 0,
        "daily": 1,
        "critical": 1,
        "unknown": 0,
        "affected": DEVICES,
        "muted": 0,
    }

    # The daily summary at 08:00 names the bridge and none behind it.
    await _at(hass, freezer, timedelta(hours=28, minutes=1))
    assert dt_util.now().strftime("%H:%M") == "08:01"
    assert [(c.data["title"], c.data["message"]) for c in phone] == [
        ("Hall Smoke Alarm", "Smoke detected, for 1 minute."),
        (
            "2 new problems",
            "Hall Smoke Alarm: smoke detected, for 28 hours\n"
            f"Garden bridge: offline for 28 hours, {DEVICES} devices affected",
        ),
    ]


# Set in #73: the device page settings must not make a burst of this many
# devices heavier; #74 adds the battery of 100 of them.
DEVICE_PAGE_DEVICES = 450
BATTERY_DEVICES = 100
# Looks at the whole house while 450 devices are set up, measured without the
# platforms of the device page; they add none.
SETUP_LOOKS = 1
DEVICE_PAGE_PLATFORMS = ("button", "date", "number", "select", "switch")
BATTERY = ("sensor", None, "battery")


@pytest.mark.parametrize(
    "device_page", [True, False], ids=["with_device_page", "without_device_page"]
)
async def test_the_device_page_adds_no_work_to_a_burst(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
    device_page: bool,
) -> None:
    freezer.move_to(T0)
    if not device_page:
        monkeypatch.setattr(
            dead_parrot,
            "PLATFORMS",
            [p for p in dead_parrot.PLATFORMS if p not in DEVICE_PAGE_PLATFORMS],
        )
    source = MockConfigEntry(domain="zha")
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    dev_reg = dr.async_get(hass)
    bridge = add_device(hass, "zha", (("sensor", None),), source=source)
    behind = [
        dev_reg.async_update_device(
            add_device(
                hass,
                "zha",
                (
                    (("light", None), BATTERY)
                    if n < BATTERY_DEVICES
                    else (("light", None),)
                ),
                source=source,
                state="50",
            ).id,
            via_device_id=bridge.id,
        )
        for n in range(DEVICE_PAGE_DEVICES)
    ]
    writes: Counter[str] = Counter()

    @callback
    def _written(event: Event) -> None:
        writes[event.data["entity_id"].split(".")[0]] += 1

    hass.bus.async_listen("state_changed", _written)
    calls = _count_health(monkeypatch)
    await _setup(hass, config_entry)
    assert len(calls) == SETUP_LOOKS
    devices = DEVICE_PAGE_DEVICES + 1
    # Each written once; the buttons with the one to accept all, the selects
    # with the battery type and the one of the group `zigbee`, the numbers
    # with the battery quantity and the one of the group.
    groups = 1
    assert writes["select"] == (
        devices + BATTERY_DEVICES + groups if device_page else 0
    )
    assert writes["number"] == (
        devices + BATTERY_DEVICES + groups if device_page else 0
    )
    assert writes["switch"] == (devices if device_page else 0)
    assert writes["date"] == (BATTERY_DEVICES if device_page else 0)
    # Three buttons per battery: replaced now, Yes and No (#95).
    assert writes["button"] == (3 * BATTERY_DEVICES + 1 if device_page else 0)
    await _at(hass, freezer, timedelta(minutes=1))

    calls.clear()
    writes.clear()
    _set_all(hass, bridge, STATE_UNAVAILABLE)
    for device in behind:
        _set_all(hass, device, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert len(calls) == 1
    # Nothing they show changed: no state written.
    for domain in DEVICE_PAGE_PLATFORMS:
        assert writes[domain] == 0

    await _at(hass, freezer, timedelta(hours=12, minutes=21))
    for domain in DEVICE_PAGE_PLATFORMS:
        assert writes[domain] == 0
    for device in behind:
        assert _offline(hass, device)["cause"] == bridge.id


async def test_an_action_applies_what_is_pending_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    smoke = _smoke(hass)
    other = _smoke(hass, "Attic Smoke Alarm")
    coordinator = await _setup(hass, config_entry)

    hass.states.async_set(_sensor_of(hass, smoke), "on")
    hass.states.async_set(_sensor_of(hass, other), "on")
    # Both are still pending; the mute of one returns with both applied.
    await hass.services.async_call(
        DOMAIN,
        "mute",
        {"device_id": other.id, "until": (T0 + timedelta(hours=1)).isoformat()},
        blocking=True,
    )
    assert coordinator._recompute is None
    assert _health(hass, smoke).state == "critical"
    assert _health(hass, other).attributes["muted_until"] is not None
    house = hass.states.get(HOUSE)
    assert house.state == "critical"
    assert house.attributes["critical"] == 1
    assert house.attributes["muted"] == 1


async def test_unload_cancels_what_is_pending(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freezer.move_to(T0)
    smoke = _smoke(hass)
    coordinator = await _setup(hass, config_entry)
    calls = _count_health(monkeypatch)

    hass.states.async_set(_sensor_of(hass, smoke), "on")
    assert coordinator._recompute is not None
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert coordinator._recompute is None
    assert calls == []
