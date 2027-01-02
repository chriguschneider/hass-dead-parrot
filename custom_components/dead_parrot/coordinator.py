"""Data update coordinator for Dead Parrot.

One coordinator per config entry runs the check every five minutes; entities
read ``coordinator.data`` and are told about new data through the
coordinator's listeners. Each check also feeds ``incidents.update``; the steps
it returns go out once through the ``SIGNAL_STEP`` dispatcher signal, with the
numbers of the check that produced them.

Every check but `signal` (`offline`, `dropouts`, `battery`, `fault:…`,
`value:…` and the own checks) is followed in between by the ``DeviceWatcher``;
a change of one device reaches only its Health sensor and the house's, through
``SIGNAL_HEALTH``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import CoreState, Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import causes, groups, incidents, sources

if TYPE_CHECKING:
    from .notify import Notifier
from .baseline import (
    LEARNING,
    WINDOW_DAYS,
    BaselineResult,
    better_days,
    evaluate,
    is_better,
    is_recovered,
)
from .checks import OFFLINE, SIGNAL, UPDATE, offline, signal
from .const import (
    CHECK_INTERVAL,
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_RADIOS_OFF,
    CONF_SHARED_MIN_DEVICES,
    DEFAULT_GONE_AFTER_MINUTES,
    DEFAULT_SHARED_MIN_DEVICES,
    DOMAIN,
    RADIO_BLUETOOTH,
    RADIOS,
    RULE_LEARNING_RADIOS,
    SIGNAL_HEALTH,
    SIGNAL_STEP,
    STARTUP_GRACE,
    signal_device_health,
)
from .levels import Answer, CheckResult, worse
from .replacements import BatteryChanges
from .settings import GROUP, OFF, Key, Setting
from .store import IncidentStore
from .watcher import DeviceWatcher

_LOGGER = logging.getLogger(__name__)

_LONG_AGO = datetime.min.replace(tzinfo=UTC)
_NOT_YET = datetime.max.replace(tzinfo=UTC)
# The end of the startup grace, for the whole run of Home Assistant: a reload
# of the entry continues it instead of ending it (#56).
_GRACE_END = f"{DOMAIN}_grace_end"


@callback
def async_note_start(hass: HomeAssistant) -> datetime:
    """Home Assistant has started: the startup grace ends from now on."""
    end = hass.data[_GRACE_END] = dt_util.utcnow() + STARTUP_GRACE
    return end

# ADR-0003: better than usual for 14 days is no news any more.
BETTER_NEWS_DAYS = 14


@dataclass
class IntegrationData:
    """Everything a loaded entry needs, stored on ``entry.runtime_data``."""

    coordinator: IntegrationCoordinator
    notifier: Notifier
    # The options the entry was set up with: only a change of them reloads.
    options: dict[str, Any] = field(default_factory=dict)


type IntegrationConfigEntry = ConfigEntry[IntegrationData]


def group_ids(entry: ConfigEntry) -> dict[str, str]:
    """The subentry id of each automatic group, by its key (ADR-0010)."""
    return {
        subentry.data[groups.KEY]: subentry_id
        for subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == groups.SUBENTRY_TYPE
        and isinstance(subentry.data.get(groups.KEY), str)
    }


def own_groups(entry: ConfigEntry) -> dict[str, tuple[str, ...]]:
    """The devices chosen for each group of one's own, by its subentry id,
    in the order they were added (ADR-0010)."""
    return {
        subentry_id: groups.chosen(subentry.data)
        for subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == groups.SUBENTRY_TYPE
        and groups.row(subentry.data) is groups.OWN
    }


@dataclass(frozen=True, slots=True)
class DeviceCheck:
    """One device's signal sensor and how it compares with its usual level.

    ``status`` is what was reported to ``incidents.update``: it adds `gone`
    and keeps an open problem until the device has recovered.
    """

    entity_id: str
    device_id: str
    radio: str
    current: float | None
    mean_24h: float | None
    result: BaselineResult
    status: str
    # First day of being better than usual, for a device without an open
    # problem; None when it is not, or has been for 14 days (ADR-0003).
    better_since: date | None = None
    # The checks of this sensor by name, after the incidents were updated
    # (ADR-0008).
    results: Mapping[str, CheckResult] = field(default_factory=dict)


class IntegrationCoordinator(DataUpdateCoordinator[dict[str, DeviceCheck]]):
    """Compare every wireless device with its usual level.

    ``data`` is keyed by entity registry id, so a renamed sensor keeps its
    identity (ADR-0002). The same id is the device key in the incidents.
    """

    config_entry: IntegrationConfigEntry

    def __init__(self, hass: HomeAssistant, entry: IntegrationConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=CHECK_INTERVAL,
        )
        self._daily: dict[str, list[float | None]] = {}
        self._daily_day: date | None = None
        self._hourly: dict[str, float | None] = {}
        self._hourly_hour: datetime | None = None
        # Bluetooth values measured in the current UTC hour, by statistic id
        # (ADR-0006). Only an hour seen from its start is written: after a
        # reload the hour in progress was already written on unload.
        self._samples: dict[str, list[float]] = {}
        self._sample_hour: datetime | None = None
        self._sample_hour_whole = False

        # Options only change through the options flow, which reloads the
        # entry: they are read once per coordinator.
        options = entry.options
        self._radios = frozenset(RADIOS) - frozenset(options.get(CONF_RADIOS_OFF, ()))
        self._excluded = frozenset(options.get(CONF_EXCLUDED_DEVICES, ()))
        self._gone_after = timedelta(
            minutes=options.get(CONF_GONE_AFTER, DEFAULT_GONE_AFTER_MINUTES)
        )
        self._shared_min = int(
            options.get(CONF_SHARED_MIN_DEVICES, DEFAULT_SHARED_MIN_DEVICES)
        )

        self._store = IncidentStore(hass)
        self.incidents = incidents.State()
        self.accepted: dict[str, datetime] = {}
        # The checks of every watched device, by main device registry id.
        self.health: dict[str, dict[str, CheckResult]] = {}
        # The signal sensors' checks by main device id, as of the last run.
        self._signal_health: dict[str, dict[str, CheckResult]] = {}
        # The last problem of every device others may hang on (#46).
        self._spans: dict[str, causes.Span] = {}
        self.devices = DeviceWatcher(
            hass,
            self._excluded,
            self.count_from,
            lambda: self._count_from,
            self._async_devices_changed,
        )
        # Before the first look at the devices: a setting of a group that has
        # no subentry is forgotten then (ADR-0010).
        self.devices.group_ids = group_ids(entry)
        self.devices.own_groups = own_groups(entry)
        self.devices.on_groups_followed = self._async_groups_followed
        # Level and waiting time chosen in "Add group", by the unique id of
        # the subentry that is not there yet: the flow cannot know its id,
        # and they are kept in the settings only (ADR-0010 section 3).
        self.new_groups: dict[str, Setting] = {}
        # The daily look for battery changes (#95).
        self.battery_changes = BatteryChanges(
            hass,
            entry,
            self.devices,
            lambda: self._count_from,
            self.async_update_listeners,
        )
        # Sensors seen with a state other than `unavailable` since setup; one
        # that never was is not reported as gone.
        self._seen: set[str] = set()
        # Unavailable time counts only from these moments on (ADR-0003). Home
        # Assistant keeps no start time: when it is already running, it
        # started before this entry and long enough ago, unless a start was
        # noted in this run (a reload).
        self._count_from = (
            hass.data.get(_GRACE_END, _LONG_AGO)
            if hass.state is CoreState.running
            else _NOT_YET
        )
        self._loaded_at: dict[str, datetime] = {}
        # Steps of the checks that run before the event entity and automations
        # listen: the first refresh runs before the platforms are set up, and
        # during a restart automations listen only once Home Assistant has
        # started. None once sent.
        self._held: list[tuple[incidents.Step, dict[str, DeviceCheck]]] | None = []
        # Main ids changed since the house was last looked at, None for all,
        # and the task that will look (#61).
        self._changed: set[str] | None = set()
        self._recompute: asyncio.Task[None] | None = None

    async def async_load_store(self) -> None:
        """Read open incidents and accepted moments; never fails the setup."""
        self.incidents, self.accepted = await self._store.async_load()
        await self.devices.async_load()

    async def async_save_now(self) -> None:
        """Write the state at once, e.g. before the entry unloads."""
        self._write_samples()
        await self._store.async_save(self.incidents, self.accepted)
        await self.devices.async_save_now()

    @callback
    def _write_samples(self) -> bool:
        written = False
        if self._sample_hour is not None and self._sample_hour_whole:
            for statistic_id, values in self._samples.items():
                sources.async_add_hourly_mean(
                    self.hass, statistic_id, self._sample_hour, values
                )
                written = True
        self._samples = {}
        # Written or not, this hour must not be written a second time.
        self._sample_hour_whole = False
        return written

    @callback
    def _next_sample_hour(self) -> bool:
        """Start a new hour if one began; True if the last one was written."""
        hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        if self._sample_hour == hour:
            return False
        first = self._sample_hour is None
        written = self._write_samples()
        self._sample_hour = hour
        self._sample_hour_whole = not first
        return written

    @callback
    def async_start_listening(self) -> None:
        """Follow registry changes, the start of HA and other integrations."""
        entry = self.config_entry
        entry.async_on_unload(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED,
                self._async_registry_updated,
                event_filter=_is_sensor_event,
            )
        )
        entry.async_on_unload(
            async_dispatcher_connect(
                self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._async_entry_changed
            )
        )
        entry.async_on_unload(self._async_cancel_recompute)
        if self._count_from is _NOT_YET:
            entry.async_on_unload(async_at_started(self.hass, self._async_started))
        self.devices.async_start(entry)
        self.battery_changes.async_start()

    @property
    def grace_end(self) -> datetime:
        """The end of the startup grace; far in the future until HA started."""
        return self._count_from

    @property
    def started(self) -> datetime | None:
        """When Home Assistant started in this run, if Dead Parrot saw it:
        None when it was running already, or has not started yet."""
        if self._count_from in (_NOT_YET, _LONG_AGO):
            return None
        return self._count_from - STARTUP_GRACE

    @callback
    def _async_started(self, hass: HomeAssistant) -> None:
        self._count_from = async_note_start(hass)

    @callback
    def _async_entry_changed(
        self, change: ConfigEntryChange, entry: ConfigEntry
    ) -> None:
        # A reload makes every sensor of that integration unavailable for a
        # moment; the time before it is loaded again does not count.
        if entry.state is ConfigEntryState.LOADED:
            self._loaded_at[entry.entry_id] = dt_util.utcnow()

    @callback
    def count_from(self, config_entry_id: str) -> datetime | None:
        """From when an outage of a device of this entry may start.

        None while the entry is not loaded: entities that drop out together
        with their config entry are no dropouts of the devices (ADR-0008).
        """
        entry = self.hass.config_entries.async_get_entry(config_entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return None
        return max(self._count_from, self._loaded_at.get(config_entry_id, _LONG_AGO))

    @callback
    def _async_devices_changed(self, device_ids: set[str] | None) -> None:
        """The watcher judged again between two runs.

        The house is looked at again once per burst, on the next turn of the
        event loop: a bridge that fails takes hundreds of devices with it in
        one go (#61).
        """
        if self.data is None:
            return
        if device_ids is None:
            self._changed = None
        elif self._changed is not None:
            self._changed |= device_ids
        if self._recompute is None:
            self._recompute = self.config_entry.async_create_task(
                self.hass, self._async_recompute_soon(), eager_start=False
            )

    async def _async_recompute_soon(self) -> None:
        self._recompute = None
        self._async_recompute()

    @callback
    def _async_cancel_recompute(self) -> None:
        """Nothing is pending any more: the run or an action did it."""
        if self._recompute is not None:
            self._recompute.cancel()
            self._recompute = None
        self._changed = set()

    @callback
    def async_recompute_now(self) -> None:
        """Apply what is pending at once, e.g. before an action returns."""
        if self._recompute is not None:
            self._recompute.cancel()
            self._recompute = None
        self._async_recompute()

    @callback
    def _async_recompute(self) -> None:
        """Every device is looked at again, as a device's change can explain
        the problems of the devices that hang on it; only those that changed
        are told.

        A change while this runs schedules one more.
        """
        device_ids, self._changed = self._changed, set()
        if self.data is None:
            return
        before = self.health
        self.health = self._health()
        if device_ids is None:
            self.async_update_listeners()
            return
        # A device that gains or loses its last check gains or loses its
        # Health, which the listeners add and remove (#99).
        if before.keys() != self.health.keys():
            self.async_update_listeners()
        changed = device_ids | {
            device_id
            for device_id in before.keys() | self.health.keys()
            if before.get(device_id) != self.health.get(device_id)
        }
        for device_id in changed:
            async_dispatcher_send(self.hass, signal_device_health(device_id))
        async_dispatcher_send(self.hass, SIGNAL_HEALTH)

    @callback
    def async_confirm(self, device_id: str | None) -> None:
        """Confirm one new device, or all of them."""
        self.devices.async_confirm(device_id)
        self.async_recompute_now()

    def _merged(
        self, device_id: str, updates: Mapping[str, CheckResult]
    ) -> dict[str, CheckResult]:
        """The signal checks and those of the watcher of one device.

        `offline` is the watcher's: its waiting time and level decide alone.
        The signal sensor adds only a `gone` problem of a shared incident
        (#46). A device whose `offline` is not checked has none at all.
        `signal` that is off leaves the health; its incidents stay (#50).
        """
        results = dict(self._signal_health.get(device_id, {}))
        from_signal = results.pop(OFFLINE, None)
        if self.devices.settings.resolve(SIGNAL, device_id).level == OFF:
            results.pop(SIGNAL, None)
        device = self.devices.devices.get(device_id)
        own = self.devices.results.get(device_id, {})
        results |= own
        if OFFLINE in own:
            if from_signal is not None and from_signal.answer is Answer.PROBLEM:
                results[OFFLINE] = worse(own[OFFLINE], from_signal)
        elif from_signal is not None and (device is None or device.default is not None):
            results[OFFLINE] = from_signal
        # The user's own checks of this device, or of none (#54).
        results |= self.devices.own_results.get(device_id, {})
        # A failed update is listed only while it is a problem, also on a
        # device without any other check (#130).
        if (failed := updates.get(device_id)) is not None:
            results[UPDATE] = failed
        return results

    def _health(self) -> dict[str, dict[str, CheckResult]]:
        """The checks of every device, those explained by a cause at `info`,
        each marked when adjusted, urgent or muted (#50).

        An own check of a sensor without a device is listed under its own key,
        as a device of its own (#54).
        """
        updates = self.devices.rollout.problems()
        ids = (
            self._signal_health.keys()
            | self.devices.results.keys()
            | self.devices.own_results.keys()
            | updates.keys()
        )
        merged = {
            device_id: results
            for device_id in sorted(ids)
            if (results := self._merged(device_id, updates))
        }
        now = dt_util.utcnow()
        self._spans = causes.track(
            self._spans,
            {device_id: causes.problem_start(r) for device_id, r in merged.items()},
            now,
        )
        if self.devices.settings.expire(now):
            self.devices.async_save_settings()
        parents = self.devices.parents
        return {
            device_id: self._marked(
                device_id,
                causes.explain(
                    device_id, results, parents.get(device_id, ()), self._spans, now
                ),
                now,
            )
            for device_id, results in merged.items()
        }

    def _marked(
        self, device_id: str, results: dict[str, CheckResult], now: datetime
    ) -> dict[str, CheckResult]:
        found = self.devices.settings
        device = self.devices.devices.get(device_id)
        marked = {}
        for name, result in results.items():
            own = found.own.get(name)
            if name == SIGNAL:
                adjusted = found.adjusted(SIGNAL, device_id)
            else:
                adjusted = device is not None and name in device.adjusted
            if own is not None:
                urgent = own.rule.urgent
            else:
                urgent = device is not None and name in device.urgent
            marked[name] = replace(
                result,
                adjusted=adjusted,
                urgent=urgent,
                muted_until=found.muted_until(device_id, name, now),
            )
        return marked

    @property
    def signal_devices(self) -> set[str]:
        """Main ids of the devices with a signal sensor, `signal` off or not."""
        return set(self._signal_health)

    def muted_until(self, device_id: str) -> datetime | None:
        """The end of the mute of a whole device; None when not muted."""
        return self.devices.settings.muted_until(device_id, None, dt_util.utcnow())

    @callback
    def async_groups_changed(self) -> None:
        """A group subentry was added, changed or deleted: its devices follow
        it, a new group of one's own gets the level and waiting time chosen
        for it."""
        entry = self.config_entry
        found, own = group_ids(entry), own_groups(entry)
        added = False
        for subentry_id in own.keys() - self.devices.own_groups.keys():
            unique_id = entry.subentries[subentry_id].unique_id
            setting = self.new_groups.pop(unique_id or "", None)
            if setting is not None:
                self.devices.settings = self.devices.settings.with_fields(
                    Key(OFFLINE, GROUP, subentry_id), setting
                )
                added = True
        if not added and (found, own) == (
            self.devices.group_ids,
            self.devices.own_groups,
        ):
            return
        self.devices.group_ids = found
        self.devices.own_groups = own
        self.async_settings_changed()

    @callback
    def _async_groups_followed(self, changed: dict[str, tuple[str, ...]]) -> None:
        """A device of a group of one's own moved to another main entry or
        was deleted: its subentry follows, as the settings do (#59)."""
        entry = self.config_entry
        for subentry_id, device_ids in changed.items():
            if (subentry := entry.subentries.get(subentry_id)) is not None:
                self.hass.config_entries.async_update_subentry(
                    entry,
                    subentry,
                    data={**subentry.data, groups.DEVICES: list(device_ids)},
                )

    @callback
    def async_settings_changed(self) -> None:
        """A setting or mute changed: every device is judged again at once."""
        self.devices.async_settings_changed()
        self.async_recompute_now()

    @callback
    def async_batteries_changed(self) -> None:
        """Battery data were changed in place, by an entity, an action or a
        phone: save them and tell the listeners. The entities follow, every
        device of the same model may show another type, and the evaluation
        this leads to takes an answered question off every phone (#96)."""
        self.devices.async_batteries_changed()
        self.async_update_listeners()

    async def _async_registry_updated(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        # Our own incidents sensor is no signal sensor; a refresh for it would
        # hold back the next real change by the debouncer's cooldown.
        entity = er.async_get(self.hass).async_get(event.data["entity_id"])
        if entity is not None and entity.platform == DOMAIN:
            return
        # A renamed sensor keeps its history. Reading it again could run
        # before the recorder has moved the statistics to the new id.
        if (old := event.data.get("old_entity_id")) is not None:
            new = event.data["entity_id"]
            if old in self._daily:
                self._daily[new] = self._daily.pop(old)
            if old in self._hourly:
                self._hourly[new] = self._hourly.pop(old)
        await self.async_request_refresh()

    def _history_days(self, today: date) -> int:
        # ADR-0003, frozen: 60 days before the oldest open problem began.
        open_since = [
            _days_ago(today, m.start)
            for i in self.incidents.incidents
            for m in i.members.values()
            if m.end is None
        ]
        return WINDOW_DAYS + max(open_since, default=0)

    async def async_accept_incident(self, incident_id: str) -> None:
        """Accept one incident: this is normal now (ADR-0003)."""
        now = dt_util.now()
        steps, restart = incidents.accept_incident(self.incidents, incident_id, now)
        await self._async_accepted(steps, restart)

    async def async_accept_device(self, registry_id: str) -> None:
        """Accept one device: this is normal now (ADR-0003)."""
        now = dt_util.now()
        steps, restart = incidents.accept_device(self.incidents, registry_id, now)
        await self._async_accepted(steps, restart)

    async def async_accept_all(self) -> None:
        """Accept every open incident, ongoing ones included."""
        now = dt_util.now()
        steps: list[incidents.Step] = []
        restart: dict[str, datetime] = {}
        for incident in list(self.incidents.incidents):
            more, more_restart = incidents.accept_incident(
                self.incidents, incident.id, now
            )
            steps += more
            restart |= more_restart
        await self._async_accepted(steps, restart)

    async def _async_accepted(
        self, steps: list[incidents.Step], restart: dict[str, datetime]
    ) -> None:
        if not restart:
            return
        self.accepted |= restart
        # An accepted gone device is gone again only after it was back.
        self._seen -= restart.keys()
        self._store.async_delay_save(self.incidents, self.accepted)
        self._send(steps, self.data)
        # The accepted devices are `learning` now; open cards must see that.
        await self.async_refresh()

    @callback
    def async_release_steps(self, hass: HomeAssistant) -> None:
        """Send the held steps, in order and once; send later ones at once."""
        held, self._held = self._held or [], None
        for step, checks in held:
            async_dispatcher_send(self.hass, SIGNAL_STEP, step, checks)

    @callback
    def _send(
        self, steps: list[incidents.Step], checks: dict[str, DeviceCheck] | None
    ) -> None:
        checks = checks or {}
        for step in steps:
            if self._held is not None:
                self._held.append((step, checks))
            else:
                async_dispatcher_send(self.hass, SIGNAL_STEP, step, checks)

    async def _async_update_data(self) -> dict[str, DeviceCheck]:
        self.devices.async_update_devices()
        await self.devices.async_update_library()
        # A device left out, or on a radio left out, is simply not there: an
        # open problem of it ends like that of a vanished device.
        found = {
            rid: s
            for rid, s in sources.async_discover(self.hass).items()
            if s.radio in self._radios and s.device_id not in self.devices.left_out
        }
        statistic_ids = {s.statistic_id for s in found.values()}
        now = dt_util.now()
        today = now.date()
        hour = now.replace(minute=0, second=0, microsecond=0)
        days = self._history_days(today)
        if self._next_sample_hour():
            # The recorder writes in its queue; the reads below must see the
            # hour that just ended.
            await sources.async_recorder_written(self.hass)

        if self._daily_day != today:
            self._daily = await sources.async_read_daily(
                self.hass, statistic_ids, today, days
            )
            self._daily_day = today
        elif missing := statistic_ids - self._daily.keys():
            # A new or renamed sensor: read just those, in one query.
            self._daily |= await sources.async_read_daily(
                self.hass, missing, today, days
            )

        if self._hourly_hour != hour:
            self._hourly = await sources.async_read_24h(self.hass, statistic_ids, now)
            self._hourly_hour = hour
        elif missing := statistic_ids - self._hourly.keys():
            self._hourly |= await sources.async_read_24h(self.hass, missing, now)

        self._forget_old_accepts(now)
        checks: dict[str, DeviceCheck] = {}
        for registry_id, sensor in found.items():
            state = self.hass.states.get(sensor.entity_id)
            if state is not None and state.state != STATE_UNAVAILABLE:
                self._seen.add(registry_id)
            current = self._current(sensor)
            mean_24h = self._hourly.get(sensor.statistic_id)
            problem = self.incidents.open_problem(registry_id)
            member = None if problem is None else problem.members[registry_id]

            series = self._daily.get(sensor.statistic_id, [])
            if (accepted := self.accepted.get(registry_id)) is not None:
                series = _history_after(series, today, accepted)
            result = evaluate(
                series,
                mean_24h,
                current,
                None if member is None else _day_index(series, today, member.start),
            )
            if sensor.radio in RULE_LEARNING_RADIOS:
                # Learned and shown, never a problem yet: no incident, no
                # event, no message, no better (ADR-0003, amendment).
                status = incidents.LEARNING
            elif self._is_gone(registry_id, sensor, state):
                status = incidents.GONE
            elif current is None:
                # No value says nothing: leave an open problem as it is.
                status = incidents.LEARNING
            elif member is None:
                status = result.status
            elif result.status == LEARNING or is_recovered(result, current):
                # The hour of ADR-0003 is counted in incidents.py.
                status = incidents.NORMAL
            else:
                status = incidents.WEAKER
            better_since = None
            if (
                member is None
                and sensor.radio not in RULE_LEARNING_RADIOS
                and is_better(result, mean_24h, current)
            ):
                days = better_days(series, result)
                if days < BETTER_NEWS_DAYS:
                    better_since = today - timedelta(days=days)
            checks[registry_id] = DeviceCheck(
                entity_id=sensor.entity_id,
                device_id=sensor.device_id,
                radio=sensor.radio,
                current=current,
                mean_24h=mean_24h,
                result=result,
                status=status,
                better_since=better_since,
            )

        before = incidents.to_json(self.incidents)
        steps = incidents.update(
            self.incidents,
            now,
            {rid: incidents.Device(c.radio, c.status) for rid, c in checks.items()},
            self._shared_min,
        )
        if incidents.to_json(self.incidents) != before:
            self._store.async_delay_save(self.incidents, self.accepted)
        checks = {
            rid: replace(c, results=self._results(rid, c, found[rid]))
            for rid, c in checks.items()
        }
        self._signal_health = {}
        for device_id, results in results_by_device(checks).items():
            main = self._signal_health.setdefault(self.devices.main_of(device_id), {})
            for name, result in results.items():
                main[name] = worse(main[name], result) if name in main else result
        self.health = self._health()
        # The listeners are told right after this: what was pending is done.
        self._async_cancel_recompute()
        self._send(steps, checks)
        return checks

    @callback
    def _results(
        self, registry_id: str, check: DeviceCheck, sensor: sources.SignalSensor
    ) -> dict[str, CheckResult]:
        """The checks of one sensor, from the incidents as they are now."""
        incident = self.incidents.open_problem(registry_id)
        member = None if incident is None else incident.members[registry_id]

        def since(kind: str) -> datetime | None:
            return None if member is None or member.kind != kind else member.start

        state = self.hass.states.get(sensor.entity_id)
        return {
            SIGNAL: signal.check(
                learning=check.result.status == LEARNING,
                current=check.current,
                mean_24h=check.mean_24h,
                weaker_since=since(incidents.WEAKER),
                shared=incident is not None and incident.shared,
                rule_learning=sensor.radio in RULE_LEARNING_RADIOS,
            ),
            OFFLINE: offline.check(
                gone_since=since(incidents.GONE),
                shared=incident is not None and incident.shared,
                available=state is not None and state.state != STATE_UNAVAILABLE,
                platform=sensor.platform,
            ),
        }

    @callback
    def _current(self, sensor: sources.SignalSensor) -> float | None:
        if sensor.radio != RADIO_BLUETOOTH:
            return sources.current_value(self.hass, sensor.entity_id)
        # The BTHome sensor shows whichever scanner delivered first, not how
        # well the device is heard (ADR-0006): measure it here.
        if sensor.address is None:
            return None
        current = sources.strongest_rssi(self.hass, sensor.address)
        if current is not None:
            self._samples.setdefault(sensor.statistic_id, []).append(current)
        return current

    def _is_gone(
        self, registry_id: str, sensor: sources.SignalSensor, state: State | None
    ) -> bool:
        """`unavailable` for the set minutes of the time that counts (ADR-0003)."""
        if (
            state is None
            or state.state != STATE_UNAVAILABLE
            or registry_id not in self._seen
        ):
            return False
        count_from = max(state.last_changed, self._count_from)
        if (entry_id := sensor.config_entry_id) is not None:
            entry = self.hass.config_entries.async_get_entry(entry_id)
            if entry is None or entry.state is not ConfigEntryState.LOADED:
                return False
            count_from = max(count_from, self._loaded_at.get(entry_id, _LONG_AGO))
        return dt_util.utcnow() - count_from >= self._gone_after

    def _forget_old_accepts(self, now: datetime) -> None:
        # Older than the window, an accepted moment cuts nothing any more.
        limit = timedelta(days=WINDOW_DAYS + 1)
        self.accepted = {d: t for d, t in self.accepted.items() if now - t <= limit}


def results_by_device(
    checks: Mapping[str, DeviceCheck],
) -> dict[str, dict[str, CheckResult]]:
    """The checks of every watched device, by device registry id.

    A device with two signal sensors gets the worse result of each check.
    """
    devices: dict[str, dict[str, CheckResult]] = {}
    for check in checks.values():
        results = devices.setdefault(check.device_id, {})
        for name, result in check.results.items():
            results[name] = (
                worse(results[name], result) if name in results else result
            )
    return devices


def _days_ago(today: date, moment: datetime) -> int:
    return (today - dt_util.as_local(moment).date()).days


def _day_index(series: Sequence[float | None], today: date, moment: datetime) -> int:
    """Index in a series of the days before `today` of the day of `moment`."""
    return max(0, len(series) - _days_ago(today, moment))


def _history_after(
    series: list[float | None], today: date, accepted: datetime
) -> list[float | None]:
    """The series without the accepted day and the days before it."""
    keep = min(len(series), max(0, _days_ago(today, accepted) - 1))
    return [None] * (len(series) - keep) + series[len(series) - keep :]


@callback
def _is_sensor_event(event_data: er.EventEntityRegistryUpdatedData) -> bool:
    return event_data["entity_id"].startswith("sensor.")
