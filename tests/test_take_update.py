"""`dead_parrot.take_update` hands out one update at a time (#229, ADR-0013
sections 4, 5, 7 and 9), and `sensor.dead_parrot_next_update` says `running`
and `stopped`.

Time is frozen; the clock is moved to run what is due. A restart is an unload,
then a setup while Home Assistant starts: what is in memory is lost.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dead_parrot import updates
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .test_battery_changes import _restart
from .test_devices import T0, _at, _setup, _unmark_sources  # noqa: F401
from .test_next_update import SENSOR, _automatic
from .test_rollout import INSTALL
from .test_rollout_watch import DAY, HOUR, MINUTE, _Device, _rollout, _start

NULL = {
    "entity_id": None,
    "device_id": None,
    "name": None,
    "installed_version": None,
    "latest_version": None,
}


async def _take(hass: HomeAssistant, context: Context | None = None) -> dict[str, Any]:
    answer = await hass.services.async_call(
        "dead_parrot",
        "take_update",
        blocking=True,
        return_response=True,
        context=context,
    )
    await hass.async_block_till_done()
    return answer


async def _taken(hass: HomeAssistant) -> str | None:
    """The device handed out, or the reason why none."""
    answer = await _take(hass)
    return answer["device_id"] or answer["reason"]


def _sensor(hass: HomeAssistant) -> tuple[str, str | None, str | None]:
    state = hass.states.get(SENSOR)
    assert state is not None
    return state.state, state.attributes["device_id"], state.attributes["reason"]


def _skip(device: _Device) -> None:
    """The owner skipped 1.1: nothing is offered (docs/upstream.md)."""
    device.hass.states.async_set(
        device.update,
        "off",
        {
            "installed_version": device.installed,
            "latest_version": "1.1",
            "skipped_version": "1.1",
            "supported_features": INSTALL,
            "auto_update": False,
            "in_progress": False,
        },
    )


async def _install(hass: HomeAssistant, device: _Device, install: str) -> None:
    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": "update", "device_id": device.id, "install": install},
        blocking=True,
    )
    await hass.async_block_till_done()


async def _fail(hass: HomeAssistant, freezer, start: timedelta) -> timedelta:
    """An install taken at `start` in which nothing happens: failed after 15
    minutes. The moment it failed."""
    await _at(hass, freezer, start + 15 * MINUTE)
    return start + 15 * MINUTE


async def test_the_answer_and_administrators_only(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_admin_user,
    hass_read_only_user,
    hass_storage,
) -> None:
    freezer.move_to(T0)
    installs = async_mock_service(hass, "update", "install")
    calls: list[Event] = []
    hass.bus.async_listen(
        EVENT_CALL_SERVICE,
        lambda event: calls.append(event)
        if event.data["domain"] == "update"
        else None,
    )
    plug = _Device(hass, "Plug")
    _Device(hass, "Relay")
    await _start(hass, config_entry, freezer)
    assert _sensor(hass) == ("due", plug.id, None)

    with pytest.raises(Unauthorized):
        await _take(hass, Context(user_id=hass_read_only_user.id))
    assert _rollout(config_entry).running is None

    answer = await _take(hass, Context(user_id=hass_admin_user.id))
    assert answer == {
        "entity_id": plug.update,
        "device_id": plug.id,
        "name": "Plug",
        "installed_version": "1.0",
        "latest_version": "1.1",
        "reason": None,
    }
    # Stored before it answered.
    registry_id = er.async_get(hass).async_get(plug.update).id
    assert hass_storage["dead_parrot.updates"]["data"]["running"]["entity_id"] == (
        registry_id
    )
    state = hass.states.get(SENSOR)
    assert (state.state, state.attributes["entity_id"]) == ("running", plug.update)
    assert state.attributes["since"] == (T0 + MINUTE).isoformat()

    # Without a user, as an automation calls it.
    assert await _take(hass) == {**NULL, "reason": "running"}
    # ADR-0002: whoever takes it installs it, not Dead Parrot.
    assert calls == []
    assert installs == []


async def test_with_everything_on_manual_nothing_is_handed_out(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _Device(hass, "Plug")
    _Device(hass, "Lamp", "zwave_js")
    await _setup(hass, config_entry)
    for days in (0, 1, 7, 30):
        await _at(hass, freezer, days * DAY + MINUTE)
        assert await _take(hass) == {**NULL, "reason": "nothing_due"}
    assert _sensor(hass) == ("idle", None, None)


async def test_nothing_in_the_first_ten_minutes(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    await _restart(hass, config_entry, freezer, T0 + HOUR)

    for minutes in (0, 5, 9):
        await _at(hass, freezer, HOUR + minutes * MINUTE)
        assert await _taken(hass) == "starting"
    await _at(hass, freezer, HOUR + 10 * MINUTE)
    assert await _taken(hass) == plug.id


async def test_a_failure_stops_and_the_device_is_due_again_after_a_day(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    _Device(hass, "Relay")
    await _start(hass, config_entry, freezer)

    assert await _taken(hass) == plug.id
    failed = await _fail(hass, freezer, MINUTE)
    assert await _taken(hass) == "stopped"
    state = hass.states.get(SENSOR)
    assert (state.state, state.attributes["reason"]) == ("stopped", "failed")
    assert state.attributes["device_id"] == plug.id
    assert state.attributes["since"] == (T0 + failed).isoformat()

    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["rollout"] == {
        "running": 0,
        "stopped": 1,
        "stop_reason": "failed",
        "failed": 1,
    }
    assert "Plug" not in str(result["rollout"])

    await _at(hass, freezer, failed + DAY)
    assert _sensor(hass) == ("due", plug.id, None)
    assert await _taken(hass) == plug.id
    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert (result["rollout"]["running"], result["rollout"]["stopped"]) == (1, 1)


async def test_a_restart_before_the_install_started(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    _Device(hass, "Relay")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id

    await _restart(hass, config_entry, freezer, T0 + 5 * MINUTE)
    assert _rollout(config_entry).running is not None
    assert _sensor(hass)[0] == "running"
    await _at(hass, freezer, 10 * MINUTE)
    assert await _taken(hass) == "starting"
    # After the start it is still running: nothing is handed out twice.
    await _at(hass, freezer, 16 * MINUTE)
    assert await _taken(hass) == "running"
    # Nothing happened since it was first judged after the restart: failed.
    await _at(hass, freezer, 26 * MINUTE)
    assert await _taken(hass) == "stopped"


async def test_a_restart_during_the_install_gives_a_fresh_time_limit(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """A restart longer than the time limit of 1 hour is no sign of a hang."""
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.set("on", in_progress=True)
    await _at(hass, freezer, 5 * MINUTE)

    await _restart(hass, config_entry, freezer, T0 + 2 * HOUR)
    rollout = _rollout(config_entry)
    for minutes in (1, 15, 59):
        await _at(hass, freezer, 2 * HOUR + minutes * MINUTE)
        assert rollout.queue.stop is None
        assert await _taken(hass) in ("starting", "running")

    plug.done()
    await _at(hass, freezer, 2 * HOUR + 59 * MINUTE + 5 * MINUTE)
    assert rollout.running is None
    assert await _taken(hass) == relay.id


async def test_a_restart_while_the_device_is_away(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 10 * MINUTE)

    await _restart(hass, config_entry, freezer, T0 + 3 * HOUR)
    rollout = _rollout(config_entry)
    await _at(hass, freezer, 3 * HOUR + 30 * MINUTE)
    assert rollout.queue.stop is None
    assert _sensor(hass)[0] == "running"
    await _at(hass, freezer, 4 * HOUR + 2 * MINUTE)
    assert _sensor(hass) == ("stopped", plug.id, "not_back")
    assert await _taken(hass) == "stopped"


async def test_a_restart_while_stopped(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    _Device(hass, "Relay")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    failed = await _fail(hass, freezer, MINUTE)

    await _restart(hass, config_entry, freezer, T0 + failed + HOUR)
    await _at(hass, freezer, failed + HOUR + 10 * MINUTE)
    assert await _taken(hass) == "stopped"
    assert _sensor(hass) == ("stopped", plug.id, "failed")
    await _at(hass, freezer, failed + DAY)
    assert await _taken(hass) == plug.id


@pytest.mark.parametrize("how", ["manual", "skip", "by_hand", "newer"])
async def test_the_owner_ends_a_stop(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, how: str
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    failed = await _fail(hass, freezer, MINUTE)
    assert rollout.queue.stop is not None

    if how == "manual":
        await _install(hass, plug, "manual")
    elif how == "skip":
        _skip(plug)
    elif how == "newer":
        plug.set("on", latest="1.2")
    else:
        # Started by hand: it holds the next one back while it runs.
        plug.set("on", in_progress=True)
        await _at(hass, freezer, failed + MINUTE)
        assert await _taken(hass) == "running"
        assert _sensor(hass)[:2] == ("running", plug.id)
        plug.done()
    await _at(hass, freezer, failed + 2 * MINUTE)
    assert rollout.queue.stop is None
    # A newer version starts again and waits like any other (here 0 days);
    # the relay is before it by name.
    assert await _taken(hass) == relay.id


async def test_setting_updates_anew_starts_the_count_again(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    rollout = await _start(hass, config_entry, freezer)
    registry_id = er.async_get(hass).async_get(plug.update).id

    start = MINUTE
    for _ in range(updates.MAX_ATTEMPTS):
        assert await _taken(hass) == plug.id
        failed = await _fail(hass, freezer, start)
        start = failed + DAY
        await _at(hass, freezer, start)
    assert rollout.queue.exhausted(registry_id, "1.1")
    assert await _taken(hass) == "stopped"

    # *Manual* ends the stop and keeps the count.
    await _install(hass, plug, "manual")
    assert rollout.queue.stop is None
    assert rollout.queue.attempts(registry_id, "1.1") == 3
    assert await _taken(hass) == "nothing_due"
    # *Automatic* again: the count starts again.
    await _install(hass, plug, "automatic")
    assert rollout.queue.attempts(registry_id, "1.1") == 0
    assert await _taken(hass) == plug.id


@pytest.mark.parametrize("how", ["manual", "skip", "removed", "disabled"])
async def test_a_running_install_is_dropped(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, how: str
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    rollout = await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.set("on", in_progress=True)
    # Stuck: it still says `in_progress` after its hour.
    await _at(hass, freezer, 2 * HOUR)
    assert rollout.queue.stop is not None
    assert rollout.queue.stop.reason == updates.HANGS

    ent_reg = er.async_get(hass)
    if how == "manual":
        # It still installs: that counts as one started by hand (#249), so
        # it is over before the next one is handed out.
        await _install(hass, plug, "manual")
        plug.done()
    elif how == "skip":
        _skip(plug)
    elif how == "removed":
        ent_reg.async_remove(plug.update)
    else:
        ent_reg.async_update_entity(
            plug.update, disabled_by=er.RegistryEntryDisabler.USER
        )
    await _at(hass, freezer, 2 * HOUR + MINUTE)
    assert rollout.running is None
    assert rollout.queue.stop is None
    assert plug.sensor not in rollout.watching
    assert await _taken(hass) == relay.id


async def test_an_install_by_hand_on_a_manual_device_holds_the_next_one(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    # Never automatic: not in the table of section 2.
    other = _Device(hass, "Other", "hue")
    await _start(hass, config_entry, freezer)

    other.set("on", in_progress=True)
    await _at(hass, freezer, 2 * MINUTE)
    assert await _taken(hass) == "running"
    assert _sensor(hass)[:2] == ("running", other.id)
    assert hass.states.get(SENSOR).attributes["since"] == (T0 + MINUTE).isoformat()

    # Through: the next one is handed out.
    other.done()
    await _at(hass, freezer, 3 * MINUTE)
    assert await _taken(hass) == plug.id


async def test_an_install_by_hand_holds_12_hours_at_most(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    other = _Device(hass, "Other", "hue")
    await _start(hass, config_entry, freezer)
    other.set("on", in_progress=True)
    await _at(hass, freezer, MINUTE + 12 * HOUR - MINUTE)
    assert await _taken(hass) == "running"
    await _at(hass, freezer, MINUTE + 12 * HOUR)
    assert await _taken(hass) == plug.id


async def test_a_hold_of_a_deleted_entity_goes(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    other = _Device(hass, "Other", "hue")
    await _start(hass, config_entry, freezer)
    other.set("on", in_progress=True)
    await _at(hass, freezer, 2 * MINUTE)
    assert await _taken(hass) == "running"

    # The state stays without its integration; the registry entry is gone.
    er.async_get(hass).async_remove(other.update)
    await _at(hass, freezer, 3 * MINUTE)
    assert await _taken(hass) == plug.id


@pytest.mark.parametrize("how", ["device", "group", "valve"])
async def test_an_install_the_owner_ended_holds_the_next_one_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, how: str
) -> None:
    """#249: the install of A goes on, B is not handed out meanwhile."""
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    relay = _Device(hass, "Relay")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.set("on", in_progress=True)
    await _at(hass, freezer, 2 * MINUTE)

    if how == "device":
        await _install(hass, plug, "manual")
    elif how == "group":
        await _automatic(hass, install="manual")
    else:
        er.async_get(hass).async_get_or_create(
            "valve",
            "zwave_js",
            "water",
            config_entry=hass.config_entries.async_get_entry(
                dr.async_get(hass).async_get(plug.id).config_entry_id
            ),
            device_id=plug.id,
        )
        await _at(hass, freezer, 3 * MINUTE)
    assert await _taken(hass) == "running"
    assert relay.id != _sensor(hass)[1]

    plug.done()
    await _at(hass, freezer, 4 * MINUTE)
    assert await _taken(hass) in (relay.id, "nothing_due")


async def test_the_sensor_says_running_in_the_second_attempt(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#249: the stop of the first attempt is not the state of the second."""
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    failed = await _fail(hass, freezer, MINUTE)
    assert _sensor(hass)[0] == "stopped"

    await _at(hass, freezer, failed + DAY)
    assert await _taken(hass) == plug.id
    assert _sensor(hass) == ("running", plug.id, None)


async def test_the_group_setting_starts_the_count_again_too(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Setting *Updates* anew for all devices counts as well."""
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    rollout = await _start(hass, config_entry, freezer)
    registry_id = er.async_get(hass).async_get(plug.update).id
    assert await _taken(hass) == plug.id
    await _fail(hass, freezer, MINUTE)
    assert rollout.queue.attempts(registry_id, "1.1") == 1

    await _automatic(hass, install="manual")
    assert rollout.queue.stop is None
    await _automatic(hass, wait=0)
    assert rollout.queue.attempts(registry_id, "1.1") == 0
