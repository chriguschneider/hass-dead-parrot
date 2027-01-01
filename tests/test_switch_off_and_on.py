"""A check switched off and on is not the end of a problem (#200, ADR-0008
sections 4 and 6). All names are invented."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .helpers import add_device, device_entities
from .test_device_page import LOCK, _call
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _restart,
    _set_all,
    _setup,
    _since,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone

CLEAR = "clear_notification"
WAYS = ["device", "group", "all"]


def _said(calls: list[Any]) -> list[str]:
    """What was sent at once to the phone, not taking a message back and not
    the summary, whose time of day is none of this test's business."""
    return [
        str(call.data.get("message"))
        for call in calls
        if call.data.get("message") != CLEAR
        and call.data.get("data", {}).get("tag") != "dead_parrot_summary"
    ]


def _target(hass: HomeAssistant, lock, way: str) -> dict[str, str]:
    if way == "device":
        return {"device_id": lock.id}
    if way == "group":
        (entry,) = hass.config_entries.async_entries("dead_parrot")
        (group,) = (
            s.subentry_id
            for s in entry.subentries.values()
            if s.data.get("key") == "locks"
        )
        return {"group_id": group}
    return {}


async def _off(hass: HomeAssistant, lock, way: str) -> None:
    target = _target(hass, lock, way)
    await _call(hass, "set_check", check="offline", level="off", **target)


async def _on(hass: HomeAssistant, lock, way: str) -> None:
    target = _target(hass, lock, way)
    await _call(hass, "reset_check", check="offline", **target)


async def _critical_lock(hass: HomeAssistant, config_entry, freezer):
    freezer.move_to(T0)
    phone = _phone(hass)
    lock = _loaded(hass, add_device(hass, "shelly", (LOCK,)))
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=11))
    _set_all(hass, lock, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=27))
    await _at(hass, freezer, timedelta(minutes=28))
    assert _health(hass, lock).state == "critical"
    assert len(_said(phone)) == 1
    return phone, lock


@pytest.mark.parametrize("way", WAYS)
async def test_off_and_on_in_one_outage_keeps_its_start_and_says_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, way: str
) -> None:
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    since = _since(hass, lock)
    assert since is not None
    said = _said(phone)

    await _off(hass, lock, way)
    await _at(hass, freezer, timedelta(minutes=40))
    assert _said(phone) == said
    await _on(hass, lock, way)
    await _at(hass, freezer, timedelta(minutes=50))
    await _at(hass, freezer, timedelta(hours=2))

    assert _since(hass, lock) == since
    assert _health(hass, lock).state == "critical"
    # No "fine again" and no second critical message.
    assert _said(phone) == said

    # A real end is still reported.
    _set_all(hass, lock, "locked")
    await _at(hass, freezer, timedelta(hours=2, minutes=1))
    assert len(_said(phone)) == len(said) + 1


@pytest.mark.parametrize("way", WAYS)
async def test_coming_back_while_off_starts_the_outage_anew(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, way: str
) -> None:
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    since = _since(hass, lock)
    said = _said(phone)

    await _off(hass, lock, way)
    await _at(hass, freezer, timedelta(minutes=40))
    _set_all(hass, lock, "locked")
    await _at(hass, freezer, timedelta(minutes=45))
    _set_all(hass, lock, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=46))
    await _on(hass, lock, way)
    await _at(hass, freezer, timedelta(minutes=47))

    # Not the old 30 hours, and not a word about the old problem.
    assert _since(hass, lock) != since
    assert _since(hass, lock) >= T0 + timedelta(minutes=45)
    assert _said(phone) == said


@pytest.mark.parametrize("way", WAYS)
async def test_off_and_on_during_the_startup_grace_is_no_end(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    way: str,
) -> None:
    """The case of the report: switched off and on some seconds later while
    the startup grace still runs."""
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    since = _since(hass, lock)
    said = _said(phone)

    await _restart(hass, config_entry, freezer, timedelta(hours=30))
    await _off(hass, lock, way)
    await _at(hass, freezer, timedelta(hours=30, seconds=5))
    await _on(hass, lock, way)
    await _at(hass, freezer, timedelta(hours=30, seconds=10))
    await _at(hass, freezer, timedelta(hours=30, minutes=11))
    await _at(hass, freezer, timedelta(hours=30, minutes=30))

    assert _since(hass, lock) == since
    assert _said(phone) == said


async def test_an_outage_that_is_over_after_a_restart_is_reported(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    said = _said(phone)
    await _restart(
        hass,
        config_entry,
        freezer,
        timedelta(hours=3),
        lambda: _set_all(hass, lock, "locked"),
    )
    await _at(hass, freezer, timedelta(hours=3, minutes=11))
    await _at(hass, freezer, timedelta(hours=3, minutes=12))
    assert len(_said(phone)) == len(said) + 1


async def test_leaving_a_device_out_says_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    said = _said(phone)
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, "excluded_devices": [lock.id]},
    )
    await hass.async_block_till_done()
    await _at(hass, freezer, timedelta(minutes=40))
    await _at(hass, freezer, timedelta(minutes=55))
    assert _said(phone) == said


async def _restarted(hass: HomeAssistant, config_entry, freezer, lock) -> None:
    """A restart 30 hours later: the states are new, still unavailable."""

    def states() -> None:
        freezer.move_to(T0 + timedelta(hours=30))
        for entity_id in device_entities(hass, lock):
            hass.states.async_remove(entity_id)
        _set_all(hass, lock, STATE_UNAVAILABLE)

    await _restart(hass, config_entry, freezer, timedelta(hours=30), states)
    await _at(hass, freezer, timedelta(hours=30, minutes=12))


@pytest.mark.parametrize("way", WAYS)
async def test_off_and_on_long_after_a_restart_in_the_outage(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    way: str,
) -> None:
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    since = _since(hass, lock)
    said = _said(phone)
    await _restarted(hass, config_entry, freezer, lock)
    assert _since(hass, lock) == since

    await _at(hass, freezer, timedelta(hours=31))
    await _off(hass, lock, way)
    await _at(hass, freezer, timedelta(hours=31, minutes=5))
    await _on(hass, lock, way)
    for minutes in (6, 20, 40):
        await _at(hass, freezer, timedelta(hours=31, minutes=minutes))

    assert _since(hass, lock) == since
    assert _said(phone) == said


async def _leave_out(hass: HomeAssistant, config_entry, *devices) -> None:
    """Choose the devices left out in the options; Dead Parrot reloads."""
    hass.config_entries.async_update_entry(
        config_entry,
        options={**config_entry.options, "excluded_devices": [d.id for d in devices]},
    )
    await hass.async_block_till_done()


@pytest.mark.parametrize("out_for", [timedelta(minutes=1), timedelta(hours=3)])
async def test_left_out_and_taken_back_in_one_outage_is_no_new_outage(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    out_for: timedelta,
) -> None:
    """Both within the startup grace of the reload, and long after it. Home
    Assistant was restarted during the outage, so the states do not tell its
    start anymore."""
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    since = _since(hass, lock)
    said = _said(phone)

    await _restarted(hass, config_entry, freezer, lock)
    start = timedelta(hours=31)
    await _at(hass, freezer, start)
    await _leave_out(hass, config_entry, lock)
    await _at(hass, freezer, start + out_for)
    await _leave_out(hass, config_entry)
    back = start + out_for
    for minutes in (1, 11, 12, 30, 60):
        await _at(hass, freezer, back + timedelta(minutes=minutes))

    assert _since(hass, lock) == since
    assert _health(hass, lock).state == "critical"
    assert _said(phone) == said

    # A real end is still reported.
    _set_all(hass, lock, "locked")
    await _at(hass, freezer, back + timedelta(hours=2))
    assert len(_said(phone)) == len(said) + 1


async def test_back_while_left_out_starts_the_outage_anew(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    said = _said(phone)
    await _leave_out(hass, config_entry, lock)
    await _at(hass, freezer, timedelta(minutes=45))
    _set_all(hass, lock, "locked")
    await _at(hass, freezer, timedelta(minutes=50))
    _set_all(hass, lock, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=55))
    await _leave_out(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=66))

    assert _since(hass, lock) >= T0 + timedelta(minutes=50)
    assert _said(phone) == said


async def test_fine_when_taken_back_has_no_outage(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
) -> None:
    _, lock = await _critical_lock(hass, config_entry, freezer)
    await _leave_out(hass, config_entry, lock)
    await _at(hass, freezer, timedelta(minutes=45))
    _set_all(hass, lock, "locked")
    await _at(hass, freezer, timedelta(minutes=50))
    await _leave_out(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=61))

    assert _since(hass, lock) is None
    assert _health(hass, lock).state == "ok"
