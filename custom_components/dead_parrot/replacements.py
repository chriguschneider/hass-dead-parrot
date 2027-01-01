"""Look for battery changes once a day (#95, ADR-0011).

At the summary time, with or without a message target, the hourly means of
the last 60 days of every sensor behind `battery` are read in one statistics
call, in the recorder's executor; the rule of `replacement.py` judges each of
them and `questions.py` asks or enters. A run that was missed, because Home
Assistant was not running, is made up once after the startup grace.

Left out: a binary battery sensor, the type `Rechargeable` and the
integrations of `NO_BATTERY_TO_CHANGE` (which have no check `battery` at
all): charging looks like a change.

The moment of the last new firmware version of each watched device is taken
from the device registry and kept for 14 days.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import datetime, time, timedelta, tzinfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import questions, replacement, sources
from .batteries import RECHARGEABLE
from .const import DOMAIN
from .messages import summary_moment
from .notify import options_of
from .watcher import DeviceWatcher

_LOGGER = logging.getLogger(__name__)

TICK = timedelta(minutes=1)
RECORDER = "recorder"
SW_VERSION = "sw_version"


def last_due(now: datetime, at: time, tz: tzinfo) -> datetime:
    """The latest summary moment at or before `now`."""
    local = now.astimezone(tz)
    moment = summary_moment(local.date(), at, tz)
    if moment > now:
        moment = summary_moment(local.date() - timedelta(days=1), at, tz)
    return moment


def judge_all(
    hours: Mapping[str, list[float | None]],
    sensors: Mapping[str, str],
    end: datetime,
    firmware: Mapping[str, datetime],
) -> list[questions.Change]:
    """The changes the rule finds, one per device at most; no I/O."""
    found = []
    for device_id, entity_id in sorted(sensors.items()):
        series = hours.get(entity_id)
        if not series or all(v is None for v in series):
            continue
        profile = replacement.profile(series)
        judgement = replacement.judge(series, end, profile)
        decision = replacement.decide(judgement, profile, firmware.get(device_id))
        if judgement is not None and decision in (replacement.SURE, replacement.UNSURE):
            found.append(
                questions.Change(
                    device_id,
                    judgement.start,
                    decision == replacement.SURE,
                    judgement.before,
                    judgement.level,
                )
            )
    return found


class BatteryChanges:
    """The daily look for battery changes of one config entry.

    `grace_end()` is the end of the startup grace; `on_change()` is called
    when a question was asked, answered or a change was entered.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        watcher: DeviceWatcher,
        grace_end: Callable[[], datetime],
        on_change: Callable[[], None],
    ) -> None:
        self.hass = hass
        self._entry = entry
        self._watcher = watcher
        self._grace_end = grace_end
        self._on_change = on_change
        self._summary_time = options_of(entry)[1].summary_time
        self._running = False

    @callback
    def async_start(self) -> None:
        """Follow the clock and new firmware until the entry unloads."""
        data = self._watcher.batteries
        if data.last_run is None:
            # A new house starts at the next summary time, not at once.
            data.last_run = dt_util.utcnow()
            self._watcher.async_batteries_changed()
        entry = self._entry
        entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_tick, TICK)
        )
        entry.async_on_unload(
            self.hass.bus.async_listen(
                dr.EVENT_DEVICE_REGISTRY_UPDATED,
                self._async_device_updated,
                event_filter=_is_new_firmware,
            )
        )

    @callback
    def _async_device_updated(self, event: Event) -> None:
        main = self._watcher.main_of(event.data["device_id"])
        if main not in self._watcher.devices:
            return
        questions.new_firmware(self._watcher.batteries, main, dt_util.utcnow())
        self._watcher.async_batteries_changed()

    def due(self, now: datetime) -> bool:
        """After the startup grace, when the last run was before the last
        summary moment."""
        last = self._watcher.batteries.last_run
        if now < self._grace_end() or self._running:
            return False
        moment = last_due(now, self._summary_time, dt_util.get_default_time_zone())
        return last is None or last < moment

    @callback
    def _async_tick(self, now: datetime) -> None:
        now = dt_util.utcnow()
        if self.due(now):
            self._running = True
            self._entry.async_create_task(
                self.hass, self.async_run(now), f"{DOMAIN} battery changes"
            )

    async def async_run(self, now: datetime) -> None:
        """Judge every battery sensor once, then ask or enter."""
        self._running = True
        try:
            await self._async_run(now)
        finally:
            self._running = False

    def _sensors(self) -> dict[str, str]:
        watcher = self._watcher
        sensors = {}
        for device_id in watcher.with_battery:
            kind = watcher.battery_kind(device_id)
            if kind is not None and kind.type == RECHARGEABLE:
                continue
            if (entity_id := watcher.battery_sensor(device_id)) is not None:
                sensors[device_id] = entity_id
        return sensors

    async def _async_run(self, now: datetime) -> None:
        watcher = self._watcher
        data = watcher.batteries
        # One try a day: a run that fails is not repeated every minute, and
        # the next day still sees a change of the last 3 days.
        data.last_run = now
        sensors = self._sensors()
        end = now.replace(minute=0, second=0, microsecond=0)
        hours: dict[str, list[float | None]] = {}
        # Without the recorder there are no statistics, and nothing to judge.
        if sensors and RECORDER in self.hass.config.components:
            hours = await sources.async_read_hourly(
                self.hass,
                set(sensors.values()),
                end,
                replacement.ASSUMPTIONS.window_days,
            )
        found = await self.hass.async_add_executor_job(
            judge_all, hours, sensors, end, dict(data.firmware)
        )
        models = {device_id: d.model for device_id, d in watcher.raw.items()}
        outcome = questions.detect(data, found, models, dt_util.utcnow())
        watcher.async_batteries_changed()
        if outcome.asked or outcome.entered:
            _LOGGER.debug(
                "Battery changes: %d asked, %d entered",
                len(outcome.asked),
                len(outcome.entered),
            )
        self._on_change()


@callback
def _is_new_firmware(event_data: Mapping) -> bool:
    """`changes` holds the old values (docs/upstream.md, "Devices"); a first
    version is no new one."""
    changes = event_data.get("changes") or {}
    return (
        event_data.get("action") == "update"
        and changes.get(SW_VERSION) is not None
    )
