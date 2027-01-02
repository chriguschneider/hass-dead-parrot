"""The check `update`: a failed update is a problem in the daily summary (#130,
ADR-0013 section 6).

Listed only while it is a problem; `unknown` and `ok` never appear. The
harness is that of `test_take_update.py`: time is frozen and moved.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import messages, overview, texts
from custom_components.dead_parrot.checks import update
from custom_components.dead_parrot.levels import Answer, Level
from custom_components.dead_parrot.messages import Problem
from custom_components.dead_parrot.overview import Device, House
from custom_components.dead_parrot.texts import DE, EN

from .test_battery_changes import _restart
from .test_devices import T0, _at, _setup, _unmark_sources  # noqa: F401
from .test_next_update import _automatic
from .test_rollout_watch import DAY, HOUR, MINUTE, _Device, _start
from .test_take_update import _fail, _install, _skip, _taken

SINCE = datetime(2027, 1, 2, 12, 0, tzinfo=T0.tzinfo)


def _check(reason: str, attempts: int = 0, level: str = "daily"):
    return update.check(
        reason=reason, attempts=attempts, since=SINCE, level=level, entity="update.x"
    )


@pytest.mark.parametrize("attempts", [0, 1, 2])
def test_one_and_two_failed_attempts_are_no_problem(attempts: int) -> None:
    assert _check(update.FAILED, attempts) is None


def test_the_third_failed_attempt_is_a_problem() -> None:
    result = _check(update.FAILED, 3)
    assert result is not None
    assert (result.answer, result.level) == (Answer.PROBLEM, Level.DAILY)
    assert (result.reason, result.value, result.since) == ("failed", 3, SINCE)
    assert result.entity == "update.x"


@pytest.mark.parametrize("reason", [update.NOT_BACK, update.HANGS])
def test_a_device_that_is_not_back_is_a_problem_at_once(reason: str) -> None:
    result = _check(reason)
    assert result is not None
    assert (result.level, result.reason) == (Level.DAILY, reason)


@pytest.mark.parametrize("reason", [update.FAILED, update.NOT_BACK, update.HANGS])
def test_off_hides_it(reason: str) -> None:
    assert _check(reason, 3, "off") is None


def test_the_level_is_the_settings() -> None:
    result = _check(update.NOT_BACK, level="critical")
    assert result is not None
    assert result.level is Level.CRITICAL


def test_the_words_in_both_languages() -> None:
    failed = _check(update.FAILED, 3)
    back = _check(update.NOT_BACK)
    hangs = _check(update.HANGS)
    assert failed and back and hangs
    names = texts.Names()

    def phrase(result, lang):
        problem = Problem(
            "device",
            update.UPDATE,
            result.level,
            result.reason,
            result.since,
            result.value,
        )
        return texts.phrase(problem, lang, SINCE + HOUR, names)

    assert phrase(failed, EN) == "failed 3 times to update"
    assert phrase(failed, DE) == "3-mal beim Update fehlgeschlagen"
    assert phrase(back, EN) == (
        "not back after an update, no further device is updated until it is"
    )
    assert "bis es wieder da ist" in phrase(back, DE)
    assert phrase(hangs, EN).startswith("hangs on an update")
    assert phrase(hangs, DE).startswith("hängt bei einem Update")


def _decide(state, health, now):
    return messages.decide(state, health, (), now, UTC, messages.Options())


def test_daily_is_in_one_summary_and_never_sent_at_once() -> None:
    state = messages.State()
    health = {"plug": {update.UPDATE: _check(update.NOT_BACK)}}
    found = [
        _decide(state, health, SINCE + timedelta(minutes=10 * n))
        for n in range(3 * 24 * 6)
    ]
    sent = [m for d in found for m in d.messages]
    assert [m.kind for m in sent] == [messages.SUMMARY]
    assert [p.key for p in sent[0].problems] == [("plug", update.UPDATE)]


def test_critical_is_sent_at_once_and_once() -> None:
    state = messages.State()
    health = {"plug": {update.UPDATE: _check(update.NOT_BACK, level="critical")}}
    _decide(state, health, SINCE)
    sent = _decide(state, health, SINCE + timedelta(seconds=30))
    assert [m.kind for m in sent.messages] == [messages.CRITICAL]
    assert _decide(state, health, SINCE + timedelta(hours=1)).messages == []


def _today(result) -> dict:
    found = House(
        {"plug": {update.UPDATE: result}}, {"plug": Device("Plug")}, plain=True
    )
    return overview.overview(found, SINCE + HOUR, EN, texts.Names(tz=SINCE.tzinfo))


def test_today_has_the_entry_with_its_sentence_and_mute() -> None:
    result = _check(update.FAILED, 3)
    assert result is not None
    content = _today(result)
    (entry,) = content["blocks"][overview.SOON]
    assert entry["title"] == "Plug"
    (device,) = entry["devices"]
    assert device["sentences"] == ["Failed 3 times to update."]
    (action,) = entry["actions"]
    assert action["kind"] == overview.MUTE
    assert action["calls"] == [
        {
            "action": "dead_parrot.mute",
            "data": {"device_id": "plug", "check": update.UPDATE},
        }
    ]
    assert entry["quip"] is None


def test_critical_is_in_now_and_the_muted_list_names_it() -> None:
    result = _check(update.NOT_BACK, level="critical")
    assert result is not None
    content = _today(result)
    (entry,) = content["blocks"][overview.NOW]
    assert entry["devices"][0]["sentences"][0].startswith("Not back after an update")
    assert texts.mute_about(update.UPDATE, EN, texts.Names()) == "Update failed"
    assert texts.mute_about(update.UPDATE, DE, texts.Names()) == "Update fehlgeschlagen"


def _health(entry: MockConfigEntry, device_id: str):
    return entry.runtime_data.coordinator.health.get(device_id, {})


async def test_a_failed_update_is_a_problem_from_the_third_attempt(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    rollout = await _start(hass, config_entry, freezer)

    assert await _taken(hass) == plug.id
    first = await _fail(hass, freezer, MINUTE)
    # One attempt, then two: the queue is stopped, and it is no problem yet.
    assert "update" not in _health(config_entry, plug.id)
    await _at(hass, freezer, first + DAY)
    assert await _taken(hass) == plug.id
    await _fail(hass, freezer, first + DAY)
    assert "update" not in _health(config_entry, plug.id)
    await _at(hass, freezer, first + 2 * DAY + 20 * MINUTE)
    assert await _taken(hass) == plug.id
    await _fail(hass, freezer, first + 2 * DAY + 20 * MINUTE)

    result = _health(config_entry, plug.id)["update"]
    assert (result.answer, result.level) == (Answer.PROBLEM, Level.DAILY)
    assert (result.reason, result.value) == ("failed", 3)
    # Since the first failed attempt.
    assert result.since == T0 + first
    assert result.entity == plug.update
    assert rollout.queue.stop is not None


async def test_a_device_that_is_not_back_is_one_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 30 * MINUTE)
    assert "update" not in _health(config_entry, plug.id)

    await _at(hass, freezer, 2 * HOUR)
    result = _health(config_entry, plug.id)["update"]
    assert (result.level, result.reason) == (Level.DAILY, "not_back")
    # Since it was taken.
    assert result.since == T0 + MINUTE


async def test_a_device_that_hangs_is_one_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.set("on", in_progress=True)
    await _at(hass, freezer, 2 * HOUR)
    assert _health(config_entry, plug.id)["update"].reason == "hangs"


async def test_it_ends_and_leaves_no_ok_behind(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """A device of which nothing else is known is not `ok` afterwards."""
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": "offline", "level": "off"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 2 * HOUR)
    # No Health of its own before: this is the only check it has.
    assert list(_health(config_entry, plug.id)) == ["update"]

    plug.done()
    await _at(hass, freezer, 2 * HOUR + 10 * MINUTE)
    assert plug.id not in config_entry.runtime_data.coordinator.health


@pytest.mark.parametrize("how", ["manual", "skip", "installed"])
async def test_manual_skipped_and_installed_end_it(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, how: str
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 2 * HOUR)
    assert "update" in _health(config_entry, plug.id)

    if how == "manual":
        await _install(hass, plug, "manual")
    elif how == "skip":
        _skip(plug)
    else:
        plug.done()
    await _at(hass, freezer, 2 * HOUR + 10 * MINUTE)
    assert "update" not in _health(config_entry, plug.id)


async def test_level_off_hides_it_and_critical_is_critical(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    rollout = await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 2 * HOUR)
    assert _health(config_entry, plug.id)["update"].level == Level.DAILY

    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": "update", "level": "off"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert "update" not in _health(config_entry, plug.id)
    # Nothing about installing or stopping changed.
    assert rollout.queue.stop is not None

    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": "update", "level": "critical"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _health(config_entry, plug.id)["update"].level == Level.CRITICAL


async def test_waiting_and_due_updates_are_no_problem(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _setup(hass, config_entry)
    await _automatic(hass, wait=7)
    await _at(hass, freezer, 3 * DAY)
    assert "update" not in _health(config_entry, plug.id)
    await _automatic(hass, wait=0)
    await _at(hass, freezer, 3 * DAY + MINUTE)
    assert "update" not in _health(config_entry, plug.id)


async def test_it_can_be_muted(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 2 * HOUR)

    await hass.services.async_call(
        "dead_parrot",
        "mute",
        {"device_id": [plug.id], "check": "update"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _health(config_entry, plug.id)["update"].muted
    await hass.services.async_call(
        "dead_parrot",
        "unmute",
        {"device_id": [plug.id], "check": "update"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not _health(config_entry, plug.id)["update"].muted


async def test_it_survives_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    plug = _Device(hass, "Plug")
    await _start(hass, config_entry, freezer)
    assert await _taken(hass) == plug.id
    plug.away()
    await _at(hass, freezer, 2 * HOUR)
    since = _health(config_entry, plug.id)["update"].since

    await _restart(hass, config_entry, freezer, T0 + 3 * HOUR)
    await _at(hass, freezer, 3 * HOUR + 15 * MINUTE)
    result = _health(config_entry, plug.id)["update"]
    assert (result.reason, result.since) == ("not_back", since)
