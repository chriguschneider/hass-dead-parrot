"""Days are local days, also just after midnight and across a change of the
clock (ADR-0003: the usual level is made of finished days).

Home Assistant runs in Europe/Zurich here: there, local midnight is 23:00 or
22:00 UTC of the day before, so a UTC date is the wrong day for the first one
or two hours of every local day.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot.baseline import (
    LEARNING,
    MIN_DAYS,
    NORMAL,
    WINDOW_DAYS,
)
from custom_components.dead_parrot.store import STORAGE_KEY, STORAGE_VERSION

from .helpers import add_signal_sensor, import_means

ZURICH = ZoneInfo("Europe/Zurich")

# Just after local midnight, on ordinary days and around both changes of the
# clock in 2026: 29 March (02:00 -> 03:00) and 25 October (03:00 -> 02:00).
JUST_AFTER_MIDNIGHT = [
    datetime(2026, 1, 15, 0, 0, 30, tzinfo=ZURICH),
    datetime(2026, 1, 15, 0, 30, tzinfo=ZURICH),
    # The day of the change, still +01:00 at this hour.
    datetime(2026, 3, 29, 0, 30, tzinfo=ZURICH),
    # The day after a day of 23 hours, +02:00.
    datetime(2026, 3, 30, 0, 30, tzinfo=ZURICH),
    datetime(2026, 3, 30, 1, 30, tzinfo=ZURICH),
    datetime(2026, 7, 1, 1, 59, tzinfo=ZURICH),
    # The day of the change, still +02:00 at this hour.
    datetime(2026, 10, 25, 0, 30, tzinfo=ZURICH),
    # The day after a day of 25 hours, +01:00.
    datetime(2026, 10, 26, 0, 30, tzinfo=ZURICH),
]


@pytest.fixture(autouse=True)
async def _zurich(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("Europe/Zurich")


def _midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=ZURICH)


async def _sensor_with_history(
    hass: HomeAssistant, today: date, days_ago: Iterable[int]
):
    """A sensor at -50 dBm with values on the local days so many days before
    `today`.

    Each day has its first hour, which a UTC day puts on the day before, and
    its noon. Without a later hour the recorder drops a last day of 25 hours
    that has only its first.
    """
    sensor = add_signal_sensor(hass, "wifi_garden_1")
    import_means(
        hass,
        sensor.entity_id,
        [
            (_midnight(today - timedelta(days=d)) + timedelta(hours=h), -50.0)
            for d in days_ago
            for h in (0, 12)
        ],
    )
    await async_wait_recording_done(hass)
    hass.states.async_set(sensor.entity_id, "-50")
    return sensor


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


@pytest.mark.parametrize("now", JUST_AFTER_MIDNIGHT, ids=str)
async def test_the_days_of_the_usual_level_are_local(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, now: datetime
) -> None:
    # Exactly the days needed, at both ends of the window: a day shifted by
    # one at either end falls out, and the device is `learning`.
    freezer.move_to(now)
    days_ago = [1, *range(WINDOW_DAYS - MIN_DAYS + 2, WINDOW_DAYS + 1)]
    assert len(days_ago) == MIN_DAYS
    sensor = await _sensor_with_history(hass, now.date(), days_ago)

    coordinator = await _setup(hass, config_entry)

    result = coordinator.data[sensor.id].result
    assert result.status == NORMAL
    assert result.usual == -50.0


@pytest.mark.parametrize(
    "accepted",
    [
        datetime(2026, 1, 10, 0, 30, tzinfo=ZURICH),
        # A change of the clock between accepting and the days after.
        datetime(2026, 3, 24, 0, 30, tzinfo=ZURICH),
        datetime(2026, 10, 20, 0, 30, tzinfo=ZURICH),
        # Accepted on the day of a change, in its first hour.
        datetime(2026, 3, 29, 0, 30, tzinfo=ZURICH),
        datetime(2026, 10, 25, 0, 30, tzinfo=ZURICH),
    ],
    ids=str,
)
async def test_accept_cuts_at_the_local_day(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_storage: dict[str, Any],
    accepted: datetime,
) -> None:
    """The accepted day and the ones before it are left out; the usual level
    is back after seven finished local days after it."""
    day = accepted.date()
    seventh = _midnight(day + timedelta(days=MIN_DAYS)) + timedelta(minutes=30)
    freezer.move_to(seventh)
    eighth = seventh + timedelta(days=1)
    sensor = await _sensor_with_history(hass, eighth.date(), range(1, 31))
    # Stored as UTC, as any other moment may be: the day is still the local
    # one, the evening before in UTC.
    assert dt_util.as_utc(accepted).date() == day - timedelta(days=1)
    hass_storage[STORAGE_KEY] = {
        "version": STORAGE_VERSION,
        "key": STORAGE_KEY,
        "data": {
            "incidents": None,
            "accepted": {sensor.id: dt_util.as_utc(accepted).isoformat()},
        },
    }

    coordinator = await _setup(hass, config_entry)
    # Six finished days after the accepted one.
    assert coordinator.data[sensor.id].result.status == LEARNING

    freezer.move_to(eighth)
    await coordinator.async_refresh()
    result = coordinator.data[sensor.id].result
    assert result.status == NORMAL
    assert result.usual == -50.0
