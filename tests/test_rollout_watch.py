"""A running install, taken and watched until it is through (#129, ADR-0013
sections 4, 5 and 9). No action takes it yet; the tests call the rollout.

Time is frozen; the clock is moved to run what is due. The states of the update
entity and of the device are set the way an install goes.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dead_parrot import updates
from custom_components.dead_parrot.rollout import (
    TAKE_NOTHING_DUE,
    TAKE_RUNNING,
    TAKE_STOPPED,
    Rollout,
)
from custom_components.dead_parrot.store import UPDATES_KEY

from .helpers import device_entities
from .test_devices import T0, _at, _setup, _unmark_sources  # noqa: F401
from .test_next_update import _automatic
from .test_rollout import INSTALL, _device

MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


class _Device:
    """A device with an update entity and one sensor that tells whether it is
    there."""

    def __init__(
        self, hass: HomeAssistant, name: str, integration: str = "shelly"
    ) -> None:
        self.hass = hass
        device, self.update = _device(
            hass, integration, (("sensor", None),), model=name
        )
        dr.async_get(hass).async_update_device(device.id, name_by_user=name)
        self.id = device.id
        self.sensor = next(
            e for e in device_entities(hass, device) if e.startswith("sensor.")
        )
        self.installed = "1.0"
        self.set("on")

    def set(
        self,
        state: str,
        *,
        installed: str | None = None,
        latest: str = "1.1",
        in_progress: bool = False,
        there: bool = True,
    ) -> None:
        if installed is not None:
            self.installed = installed
        attributes: dict[str, Any] = {
            "installed_version": self.installed,
            "latest_version": latest,
            "supported_features": INSTALL,
            "auto_update": False,
            "in_progress": in_progress,
        }
        self.hass.states.async_set(
            self.update, state, {} if state == "unavailable" else attributes
        )
        self.hass.states.async_set(self.sensor, "on" if there else "unavailable")

    def away(self) -> None:
        self.set("unavailable", there=False)

    def done(self, version: str = "1.1") -> None:
        """Back with the new version: nothing is offered any more."""
        self.set("off", installed=version, latest=version)


def _rollout(entry: MockConfigEntry) -> Rollout:
    return entry.runtime_data.coordinator.devices.rollout


async def _take(rollout: Rollout) -> tuple[str | None, str | None]:
    """The device handed out, or None and why."""
    update, reason = await rollout.async_take()
    return (None if update is None else update.device_id), reason


def _stored(hass_storage: dict[str, Any]) -> dict[str, Any]:
    return hass_storage[UPDATES_KEY]["data"]


async def _start(
    hass: HomeAssistant, entry: MockConfigEntry, freezer
) -> Rollout:
    await _setup(hass, entry)
    await _automatic(hass, wait=0)
    await _at(hass, freezer, MINUTE)
    return _rollout(entry)


async def test_two_takes_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)

    first, second = await asyncio.gather(rollout.async_take(), rollout.async_take())
    taken = [u for u, _ in (first, second) if u is not None]
    assert [u.device_id for u in taken] == [plug.id]
    assert {first[1], second[1]} == {None, TAKE_RUNNING}
    # Stored as running before it answered.
    running = _stored(hass_storage)["running"]
    assert running["entity_id"] == taken[0].entity_id
    assert (running["installed"], running["latest"]) == ("1.0", "1.1")
    assert running["started"] == (T0 + MINUTE).isoformat()


async def test_whole_way(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)

    assert await _take(rollout) == (plug.id, None)
    assert plug.sensor in rollout.watching
    assert await _take(rollout) == (None, TAKE_RUNNING)

    # The automation started it: in progress, then the device restarts.
    await _at(hass, freezer, 2 * MINUTE)
    plug.set("on", in_progress=True)
    await _at(hass, freezer, 6 * MINUTE)
    plug.away()
    await _at(hass, freezer, 10 * MINUTE)
    assert rollout.running is not None

    # Back with the new version; finished only after 5 minutes.
    plug.done()
    await _at(hass, freezer, 14 * MINUTE)
    assert rollout.running is not None
    assert await _take(rollout) == (None, TAKE_RUNNING)
    await _at(hass, freezer, 15 * MINUTE)
    assert rollout.running is None
    assert rollout.queue == updates.Queue()
    assert plug.sensor not in rollout.watching
    await _at(hass, freezer, 16 * MINUTE)
    assert _stored(hass_storage)["running"] is None

    # The next one is due.
    assert await _take(rollout) == (relay.id, None)


async def test_a_device_that_does_not_come_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    # In another group, and slow.
    lamp = _Device(hass, "Lamp", "zwave_js")
    rollout = await _start(hass, config_entry, freezer)
    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": "offline", "device_id": plug.id, "level": "off"},
        blocking=True,
    )
    await hass.async_block_till_done()
    watcher = config_entry.runtime_data.coordinator.devices
    assert watcher.devices[plug.id].default is None

    assert await _take(rollout) == (plug.id, None)
    plug.set("on", in_progress=True)
    await _at(hass, freezer, 3 * MINUTE)
    # `offline` is off for it; its entities still tell that it is gone. The
    # update entity keeps the old version: without that, this would fail.
    plug.set("on", there=False)
    await _at(hass, freezer, MINUTE + HOUR)
    assert rollout.queue.stop is None
    await _at(hass, freezer, 2 * MINUTE + HOUR)
    stop = rollout.queue.stop
    assert stop is not None
    assert stop.reason == updates.NOT_BACK
    assert rollout.running is not None
    # Nothing else, in no group.
    await _at(hass, freezer, 5 * HOUR)
    assert await _take(rollout) == (None, TAKE_STOPPED)

    # Back again with the new version: it goes on by itself.
    plug.done()
    await _at(hass, freezer, 5 * HOUR + 4 * MINUTE)
    assert rollout.queue.stop is not None
    await _at(hass, freezer, 5 * HOUR + 5 * MINUTE)
    assert rollout.queue.stop is None
    assert rollout.running is None
    assert await _take(rollout) == (lamp.id, None)


async def test_a_slow_install_is_not_interrupted(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    slow = _Device(hass, "Slow", "zwave_js")
    other = _Device(hass, "Other slow", "zwave_js")
    fast = _Device(hass, "Fast")
    # The fast one has nothing to offer yet.
    fast.set("off", latest="1.0")
    rollout = await _start(hass, config_entry, freezer)

    # "Other slow" goes first by name; "Slow" is the other.
    taken = await _take(rollout)
    assert taken == (other.id, None)
    other.set("on", in_progress=True)

    # A fast device becomes due meanwhile.
    await _at(hass, freezer, HOUR)
    fast.set("on")
    await _at(hass, freezer, HOUR + MINUTE)
    assert [d.update.device_id for d in rollout.plan().ordered][0] == fast.id
    assert await _take(rollout) == (None, TAKE_RUNNING)

    # Three hours later the slow install is through.
    await _at(hass, freezer, 4 * HOUR)
    other.done()
    await _at(hass, freezer, 4 * HOUR + 5 * MINUTE)
    assert rollout.running is None
    # The fast one is next, before the slow one that waited longer.
    assert [d.update.device_id for d in rollout.plan().ordered] == [fast.id, slow.id]
    assert await _take(rollout) == (fast.id, None)


async def test_an_install_that_fails_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_storage
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)
    registry_id = er.async_get(hass).async_get(plug.update).id

    start = MINUTE
    for attempt in (1, 2, 3):
        assert await _take(rollout) == (plug.id, None)
        # Nothing happens: there, not in progress, the old version offered.
        await _at(hass, freezer, start + 14 * MINUTE)
        assert rollout.running is not None
        await _at(hass, freezer, start + 15 * MINUTE)
        assert rollout.running is None
        stop = rollout.queue.stop
        assert stop is not None
        assert stop.reason == updates.FAILED
        assert rollout.queue.attempts(registry_id, "1.1") == attempt
        # No other device is taken; the same one only after 24 hours.
        assert await _take(rollout) == (None, TAKE_STOPPED)
        failed = start + 15 * MINUTE
        await _at(hass, freezer, failed + DAY - MINUTE)
        assert await _take(rollout) == (None, TAKE_STOPPED)
        # Failed attempts are stored per entity.
        assert _stored(hass_storage)["failures"][registry_id]["count"] == attempt
        await _at(hass, freezer, failed + DAY)
        start = failed + DAY

    # After three never again with this version, and the queue stays stopped.
    assert await _take(rollout) == (None, TAKE_STOPPED)
    await _at(hass, freezer, start + 10 * DAY)
    assert await _take(rollout) == (None, TAKE_STOPPED)
    assert rollout.queue.exhausted(registry_id, "1.1")


async def test_the_running_install_and_the_failures_are_read_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)
    assert await _take(rollout) == (plug.id, None)
    await _at(hass, freezer, 16 * MINUTE)
    assert rollout.queue.stop is not None
    await _at(hass, freezer, 16 * MINUTE + DAY)
    assert await _take(rollout) == (plug.id, None)
    queue, running = rollout.queue, rollout.running

    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    rollout = _rollout(config_entry)
    assert (rollout.queue, rollout.running) == (queue, running)
    assert plug.sensor in rollout.watching
    # Judged on after the reload: through, and the relay is next.
    plug.done()
    await _at(hass, freezer, 22 * MINUTE + DAY)
    assert rollout.running is None
    assert rollout.queue == updates.Queue()
    assert await _take(rollout) == (relay.id, None)


async def test_a_lock_added_before_the_take(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    rollout = await _start(hass, config_entry, freezer)
    assert rollout.plan().state == updates.DUE

    device = dr.async_get(hass).async_get(plug.id)
    assert device is not None
    source = hass.config_entries.async_get_entry(device.config_entry_id)
    er.async_get(hass).async_get_or_create(
        "lock", "shelly", f"{plug.id}_lock", config_entry=source, device_id=plug.id
    )
    # Taken at once, before the registry change is followed.
    assert await _take(rollout) == (None, TAKE_NOTHING_DUE)
    assert rollout.running is None


async def test_no_update_action_is_called(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """ADR-0002: Dead Parrot decides and never installs."""
    freezer.move_to(T0)
    installs = async_mock_service(hass, "update", "install")
    async_mock_service(hass, "update", "skip")
    async_mock_service(hass, "update", "clear_skipped")
    calls: list[Event] = []
    hass.bus.async_listen(
        EVENT_CALL_SERVICE,
        lambda event: calls.append(event)
        if event.data["domain"] == "update"
        else None,
    )
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)

    assert await _take(rollout) == (plug.id, None)
    plug.set("on", in_progress=True)
    await _at(hass, freezer, 5 * MINUTE)
    plug.done()
    await _at(hass, freezer, 11 * MINUTE)
    assert await _take(rollout) == (relay.id, None)
    # The relay fails, and is stuck on its retry.
    await _at(hass, freezer, 30 * MINUTE)
    await _at(hass, freezer, 30 * MINUTE + DAY)
    assert await _take(rollout) == (relay.id, None)
    relay.set("on", in_progress=True)
    await _at(hass, freezer, 3 * HOUR + DAY)
    assert rollout.queue.stop is not None

    assert calls == []
    assert installs == []
