"""Battery changes looked for once a day and answered on the device page
(#95, ADR-0011 sections 2 to 4).

Time is frozen; the daily look runs when the clock is moved past the summary
time (08:00) and the minute timer fires. Battery histories are invented, as in
`tests/test_replacement.py`, and imported as hourly statistics into the
in-memory recorder.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.auth.models import User
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Context, CoreState, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import sources
from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.dead_parrot.store import BATTERIES_KEY

from .helpers import import_means
from .test_battery_fault import _ids
from .test_battery_page import (
    NOW_BUTTON,
    REPLACED,
    _batteries,
    _call,
    _entity_id,
    _state,
    _with_battery,
)
from .test_devices import _unmark_sources  # noqa: F401  (a fixture)
from .test_replacement import _decline

# The look at 08:00, the default summary time, in the time zone of Home
# Assistant (set below); the new battery came 42 hours before, at 14:00 two
# days earlier.
RUN = datetime(2026, 12, 10, 8, 0, tzinfo=dt_util.UTC)
RISE = RUN - timedelta(hours=42)
HOURS = 60 * 24
YES = ("button", "battery_change_yes")
NO = ("button", "battery_change_no")


@pytest.fixture(autouse=True)
async def _utc(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("UTC")


def _history(hass: HomeAssistant, device: dr.DeviceEntry, end: datetime = RUN) -> None:
    """60 days down from 60 to about 20 %, then a new battery at `RISE`."""
    rise = HOURS - int((end - RISE) / timedelta(hours=1))
    series = _decline(60, 60, 20)[:rise]
    series += [float(round(100 - i / 48)) for i in range(HOURS - rise)]
    start = end - timedelta(hours=HOURS)
    import_means(
        hass,
        _ids(hass, device)[1],
        [(start + timedelta(hours=i), v) for i, v in enumerate(series)],
        unit="%",
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def _at(hass: HomeAssistant, freezer, moment: datetime) -> None:
    await async_wait_recording_done(hass)
    await hass.async_block_till_done()
    freezer.move_to(moment)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await hass.async_block_till_done()


async def _press(
    hass: HomeAssistant,
    device: dr.DeviceEntry,
    which: tuple[str, str],
    context: Context | None = None,
) -> None:
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": _entity_id(hass, device, which)},
        blocking=True,
        context=context,
    )


def _available(hass: HomeAssistant, device: dr.DeviceEntry, which) -> bool:
    return _state(hass, device, which).state != "unavailable"


def _source(hass: HomeAssistant, device: dr.DeviceEntry) -> Any:
    return _state(hass, device, REPLACED).attributes["source"]


async def test_a_change_is_asked_and_answered_on_the_page(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    cellar = _with_battery(hass)
    _history(hass, garden)
    _history(hass, cellar)
    await _setup(hass, config_entry)
    # Nothing to answer yet, and a new house waits for the summary time.
    for device in (garden, cellar):
        assert not _available(hass, device, YES)
        assert not _available(hass, device, NO)
    assert (await _batteries(hass))[garden.id]["question"] is None

    await _at(hass, freezer, RUN)
    found = await _call(hass, "get_batteries")
    assert (found["yes_in_a_row"], found["yes_needed"]) == (0, 5)
    question = {d["device_id"]: d["question"] for d in found["devices"]}
    assert question[garden.id] == {
        "moment": RISE.astimezone(dt_util.UTC).isoformat(),
        "sure": True,
        "asked": RUN.astimezone(dt_util.UTC).isoformat(),
    }
    for device in (garden, cellar):
        assert _available(hass, device, YES)
        assert _available(hass, device, NO)
        # Nothing is entered before an answer.
        assert _state(hass, device, REPLACED).state == "unknown"

    await _press(hass, garden, YES)
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()
    assert _source(hass, garden) is None
    await _press(hass, cellar, NO)
    assert _state(hass, cellar, REPLACED).state == "unknown"
    for device in (garden, cellar):
        assert not _available(hass, device, YES)
        assert not _available(hass, device, NO)
    # The No to a `sure` question set the count back to 0.
    assert (await _call(hass, "get_batteries"))["yes_in_a_row"] == 0

    # The next day nothing is asked again: the devices are left alone.
    await _at(hass, freezer, RUN + timedelta(days=1))
    assert not _available(hass, cellar, YES)

    result = await async_get_config_entry_diagnostics(hass, config_entry)
    asked = result["batteries"]["questions"]
    assert asked["answers"]["sure_yes"] == 1
    assert asked["answers"]["sure_no"] == 1
    assert asked["open"] == {"sure": 0, "unsure": 0}
    dumped = json.dumps(result)
    for text in (garden.id, cellar.id, RISE.date().isoformat()):
        assert text not in dumped


async def test_learned_enters_by_itself_and_no_takes_it_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    shed = _with_battery(hass)
    _history(hass, garden)
    coordinator = await _setup(hass, config_entry)
    coordinator.devices.batteries.streak = 5

    await _at(hass, freezer, RUN)
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()
    assert _source(hass, garden) == "detected"
    # No question; *No* takes the entry back.
    assert not _available(hass, garden, YES)
    assert _available(hass, garden, NO)
    await _press(hass, garden, NO)
    assert _state(hass, garden, REPLACED).state == "unknown"
    assert not _available(hass, garden, NO)
    assert (await _call(hass, "get_batteries"))["yes_in_a_row"] == 0

    # The next `sure` change is asked again.
    _history(hass, shed, RUN + timedelta(days=1))
    await _at(hass, freezer, RUN + timedelta(days=1))
    assert _available(hass, shed, YES)
    assert _state(hass, shed, REPLACED).state == "unknown"

    answers = (await async_get_config_entry_diagnostics(hass, config_entry))[
        "batteries"
    ]["questions"]
    assert (answers["entered"], answers["taken_back"]) == (1, 1)
    assert answers["open"] == {"sure": 1, "unsure": 0}


async def test_removing_a_detected_change_with_set_battery_takes_it_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    _history(hass, garden)
    coordinator = await _setup(hass, config_entry)
    coordinator.devices.batteries.streak = 7
    await _at(hass, freezer, RUN)
    assert _source(hass, garden) == "detected"

    earlier = RUN - timedelta(days=200)
    await _call(hass, "set_battery", device_id=garden.id, replaced=earlier.isoformat())
    assert _source(hass, garden) is None
    assert coordinator.devices.batteries.streak == 0
    assert coordinator.devices.batteries.answers["taken_back"] == 1

    # Keeping it is no taking back.
    coordinator.devices.batteries.streak = 7
    await _call(hass, "set_battery", device_id=garden.id, note="Under the lid")
    assert coordinator.devices.batteries.streak == 7


async def test_battery_replaced_now_is_the_same_change(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    pressed_before = _with_battery(hass)
    pressed_after = _with_battery(hass)
    _history(hass, pressed_before)
    _history(hass, pressed_after)
    await _setup(hass, config_entry)

    # Pressed before the look: nothing is asked or entered a second time.
    await _press(hass, pressed_before, NOW_BUTTON)
    await _at(hass, freezer, RUN)
    assert not _available(hass, pressed_before, YES)
    found = await _batteries(hass)
    assert found[pressed_before.id]["replaced"] == [
        (RUN - timedelta(hours=1)).astimezone(dt_util.UTC).isoformat()
    ]

    # Pressed while asked: Yes, at the moment found.
    assert _available(hass, pressed_after, YES)
    await _press(hass, pressed_after, NOW_BUTTON)
    assert not _available(hass, pressed_after, YES)
    found = await _batteries(hass)
    assert found[pressed_after.id]["replaced"] == [
        RISE.astimezone(dt_util.UTC).isoformat()
    ]
    assert found[pressed_after.id]["question"] is None


async def test_only_administrators_answer(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_read_only_user: User,
    hass_admin_user: User,
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    _history(hass, garden)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    for which in (YES, NO):
        with pytest.raises(Unauthorized):
            await _press(hass, garden, which, Context(user_id=hass_read_only_user.id))
    assert _available(hass, garden, YES)
    await _press(hass, garden, YES, Context(user_id=hass_admin_user.id))
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()


async def _restart(
    hass: HomeAssistant, entry: MockConfigEntry, freezer, moment: datetime
) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    freezer.move_to(moment)
    hass.set_state(CoreState.starting)
    await _setup(hass, entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()


async def test_a_restart_keeps_the_question_and_makes_up_a_missed_day_once(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    shed = _with_battery(hass)
    _history(hass, garden)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    assert _available(hass, garden, YES)

    reads: list[set[str]] = []
    read = sources.async_read_hourly

    async def _counted(hass, entity_ids, end, days):
        reads.append(set(entity_ids))
        return await read(hass, entity_ids, end, days)

    monkeypatch.setattr(sources, "async_read_hourly", _counted)
    # Home Assistant was down at 08:00 the next day and starts at 09:00.
    _history(hass, shed, RUN + timedelta(days=1))
    await async_wait_recording_done(hass)
    await _restart(hass, config_entry, freezer, RUN + timedelta(days=1, hours=1))
    assert BATTERIES_KEY in hass_storage
    assert _available(hass, garden, YES)
    # Not during the startup grace,
    await _at(hass, freezer, RUN + timedelta(days=1, hours=1, minutes=5))
    assert reads == []
    assert not _available(hass, shed, YES)
    # after it, once.
    await _at(hass, freezer, RUN + timedelta(days=1, hours=1, minutes=11))
    await _at(hass, freezer, RUN + timedelta(days=1, hours=1, minutes=12))
    await _at(hass, freezer, RUN + timedelta(days=1, hours=2))
    assert len(reads) == 1
    assert _available(hass, shed, YES)
    assert _available(hass, garden, YES)


@pytest.mark.parametrize("how", ["deleted", "excluded"])
async def test_the_question_of_a_device_no_longer_checked_is_closed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, how: str
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    cellar = _with_battery(hass)
    _history(hass, garden)
    _history(hass, cellar)
    coordinator = await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    batteries = coordinator.devices.batteries
    assert {q.device for q in batteries.questions.values()} == {garden.id, cellar.id}

    if how == "deleted":
        dr.async_get(hass).async_remove_device(garden.id)
        await _at(hass, freezer, RUN + timedelta(seconds=10))
    else:
        hass.config_entries.async_update_entry(
            config_entry, options={CONF_EXCLUDED_DEVICES: [garden.id]}
        )
        await hass.async_block_till_done()
        coordinator = config_entry.runtime_data.coordinator
        batteries = coordinator.devices.batteries
    assert {q.device for q in batteries.questions.values()} == {cellar.id}
    assert _available(hass, cellar, YES)
    # Closed, not answered: nothing is counted.
    assert batteries.answers == {}


async def test_new_firmware_near_the_rise_is_never_entered(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RISE + timedelta(hours=2))
    garden = _with_battery(hass)
    dev_reg = dr.async_get(hass)
    dev_reg.async_update_device(garden.id, sw_version="1.0")
    _history(hass, garden)
    coordinator = await _setup(hass, config_entry)
    coordinator.devices.batteries.streak = 5
    dev_reg.async_update_device(garden.id, sw_version="1.1")
    await hass.async_block_till_done()
    assert garden.id in coordinator.devices.batteries.firmware

    await _at(hass, freezer, RUN)
    # Learned, but `unsure` after new firmware: asked, not entered.
    assert _state(hass, garden, REPLACED).state == "unknown"
    question = (await _batteries(hass))[garden.id]["question"]
    assert question is not None
    assert question["sure"] is False


async def test_one_statistics_call_for_100_sensors_off_the_loop(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    devices = [_with_battery(hass) for _ in range(100)]
    _history(hass, devices[0])
    await _setup(hass, config_entry)

    calls: list[tuple[int, bool]] = []
    query = sources.statistics_during_period

    def _counted(hass, start, end, ids, *args):
        calls.append((len(ids), threading.current_thread() is threading.main_thread()))
        return query(hass, start, end, ids, *args)

    monkeypatch.setattr(sources, "statistics_during_period", _counted)
    await _at(hass, freezer, RUN)
    await _at(hass, freezer, RUN + timedelta(hours=3))
    assert calls == [(100, False)]
    assert _available(hass, devices[0], YES)
    assert not _available(hass, devices[1], YES)


async def test_a_rechargeable_battery_is_left_out(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _with_battery(hass)
    _history(hass, garden)
    await _setup(hass, config_entry)
    await _call(hass, "set_battery", device_id=garden.id, type="Rechargeable")
    await _at(hass, freezer, RUN)
    assert not _available(hass, garden, YES)
    assert (await _batteries(hass))[garden.id]["question"] is None
