"""`offline`, `dropouts`, `battery`, `fault` and `value` of every device and
the own checks, between the runs of the coordinator (#44, #46, #48, #54), and
what each device hangs on. The open updates of the house are counted here
too, as information only (#100).

Only the entities behind a check and the `update` entities are followed, by
state change events, plus
one timer a minute for the running waiting times, `older_than` and
`not_reported`, which reads `last_reported` instead of following its sensors
(ADR-0008 section 9). There is no loop over all states and no template. The
start of an outage, the dropouts of the last 3 hours, the last access point
of a client, the last battery result, the start of a fault or of a step of a
value check, the last report of a `not_reported` check (#60) and the new
devices are kept in `.storage/dead_parrot.devices`.
The settings, mutes and own checks of #50 and #54 are kept in
`.storage/dead_parrot.settings` and applied to every device here.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_RESTORED,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import batteries, causes, groups, house, library, settings
from .causes import INTEGRATION, INTEGRATION_AFTER
from .checks import (
    BATTERY,
    DROPOUTS,
    OFFLINE,
    battery,
    dropouts,
    fault,
    offline,
    value,
)
from .const import DOMAIN
from .defaults import CONNECTED_FOR, GROUP_BY_KEY, OTHER_GROUP, Group
from .devices import Device, FaultSensor, async_discover
from .levels import Answer, CheckResult, Level
from .rollout import Rollout
from .settings import SENSOR, Key, OwnCheck, Setting, Settings
from .store import BatteryStore, DeviceRecords, DeviceStore, SettingsStore

_LOGGER = logging.getLogger(__name__)

# Registry changes come in bursts, e.g. while an integration sets up.
REGISTRY_DELAY = 5.0
TICK = timedelta(minutes=1)

# docs/upstream.md, "Access point of a client": the UniFi client tracker names
# its access point in this attribute while the client is connected.
AP_MAC = "ap_mac"

# What belongs to the run of Home Assistant, not to the entry: a reload keeps
# it, a start of Home Assistant begins it again (#60).
_RUN = f"{DOMAIN}_run"


@dataclass
class _Run:
    """The start of the run, and the `last_reported` of the first known state
    of each sensor of a `not_reported` check in it.

    After a start many integrations write a restored state: the first state
    of a sensor is no report, a later one is (#60).
    """

    start: datetime
    first: dict[str, datetime] = field(default_factory=dict)
    started: bool = False


@callback
def _run_of(hass: HomeAssistant) -> _Run:
    run: _Run | None = hass.data.get(_RUN)
    # A reload while Home Assistant starts belongs to that start.
    if run is None or (hass.state is not CoreState.running and run.started):
        run = hass.data[_RUN] = _Run(dt_util.utcnow())
    return run


class DeviceWatcher:
    """The devices there are, the checks of each checked one, and what each
    hangs on.

    `count_from(config_entry_id)` is the moment from which an outage of a
    device of that config entry may start, None while it is not loaded;
    `grace_end()` the end of the startup grace.
    `on_change(device_ids)` is called with the main ids whose result or `new`
    changed outside the coordinator's run; None stands for all of them.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        excluded: frozenset[str],
        count_from: Callable[[str], datetime | None],
        grace_end: Callable[[], datetime],
        on_change: Callable[[set[str] | None], None],
    ) -> None:
        self.hass = hass
        self._excluded = excluded
        self._count_from = count_from
        self._grace_end = grace_end
        self._on_change = on_change
        self._store = DeviceStore(hass)
        self._records = DeviceRecords()
        self._settings_store = SettingsStore(hass)
        self.settings = Settings()
        # The config subentry id of each automatic group, by its key; a group
        # without one has no setting of its own (ADR-0010).
        self.group_ids: dict[str, str] = {}
        # The device ids chosen for each group of one's own, by subentry id,
        # and its group of each device they hold, by main id (ADR-0010).
        self.own_groups: dict[str, tuple[str, ...]] = {}
        self._member_of: dict[str, str] = {}
        # Told the groups of one's own whose devices a move or a deletion in
        # the registry changed, so that their subentries follow (#59).
        self.on_groups_followed: Callable[[dict[str, tuple[str, ...]]], None] = (
            lambda _: None
        )
        # Battery type and changes, by main id; they move and leave like the
        # settings, but a deleted device keeps them for 30 days (#74).
        self._battery_store = BatteryStore(hass)
        self.batteries = batteries.Batteries()
        self._models: dict[tuple[str, str], batteries.Kind] = {}
        # The library, only what matches `_library_for`, its battery type of
        # every device with the check `battery` (#102) and its `offline` of
        # every device, as a setting below all of the user's (#103).
        self._library = library.Known()
        self._library_for: frozenset[library.Model] = frozenset()
        self._from_library: dict[str, batteries.Kind] = {}
        self._offline_library: dict[str, Setting] = {}
        # The devices as found, with their built-in defaults.
        self.raw: dict[str, Device] = {}
        # Devices of `raw` per config entry: an entry with one device is that
        # device (#50).
        self._per_entry: Counter[str] = Counter()
        # Every registry entry of a device the user left out (#59).
        self.left_out = excluded
        # The main entries that handed a device on, in order, as (old, new).
        self.moves: list[tuple[str, str]] = []
        # The check names of the fault and value sensors as last found.
        self._names: dict[str, str] = {}
        # The devices after the settings.
        self.devices: dict[str, Device] = {}
        # Main ids of the devices with the check `battery` (#74).
        self.with_battery: frozenset[str] = frozenset()
        # The battery type sensors of those devices, and the types stored (#82).
        self._type_sensors: tuple[str, ...] = ()
        self._stored_types: frozenset[str] = frozenset()
        # The watcher's checks of every checked device, by main registry id.
        self.results: dict[str, dict[str, CheckResult]] = {}
        # What each device hangs on: main ids of its bridges and access point.
        self.parents: dict[str, frozenset[str]] = {}
        # Main ids of the devices another one hangs on by `via_device`.
        self._bridges: frozenset[str] = frozenset()
        self._main_of: dict[str, str] = {}
        self._by_entity: dict[str, str] = {}
        # Offline, but not judged yet: startup, or integration not loaded.
        self._pending: set[str] = set()
        # Devices with a connection or app sensor whose check is not there yet
        # (#98, #99).
        self._learning: set[str] = set()
        # Config entries of the devices that are not loaded, and since when.
        self._not_loaded: dict[str, datetime] = {}
        # The integrations whose entries with one device are all not loaded,
        # and since when, by domain (#142).
        self._whole: dict[str, datetime] = {}
        # The last state of network equipment other than `unavailable` and
        # `unknown`, by main id: those are no dropout and do not end one.
        self._last_network: dict[str, str] = {}
        # The results of the own checks by where they show: the main id of
        # the first sensor's device, or the check's own key without one (#54).
        self.own_results: dict[str, dict[str, CheckResult]] = {}
        # Per own check: where it shows, and the entity ids of its sensors,
        # None for one that no longer exists.
        self._own: dict[str, tuple[str, tuple[str | None, ...]]] = {}
        # Where an own check showed while its sensor existed.
        self._own_home: dict[str, str] = {}
        # The enabled `update` entities not of a device left out, with their
        # integration, and those that are `on`: information only, no check
        # (#100).
        self._update_of: dict[str, str] = {}
        self._open_updates: set[str] = set()
        # First seen of each version offered, and the open updates for the
        # rules of ADR-0013: it follows nothing, this watcher tells it.
        self.rollout = Rollout(hass, self)
        self._run = _run_of(hass)
        self._unsub_states: CALLBACK_TYPE | None = None
        self._listening = False

    @property
    def new(self) -> set[str]:
        """Main ids of the devices seen after the first run, not confirmed."""
        return self._records.new

    def group_of(self, device_id: str) -> tuple[str | None, Group]:
        """The subentry id of the group of a device, None without one, and
        its row: a group of one's own goes before the automatic one."""
        if (own := self._member_of.get(device_id)) is not None:
            return own, groups.OWN
        device = self.raw.get(device_id)
        key = OTHER_GROUP.key if device is None else device.group
        return self.group_ids.get(key), GROUP_BY_KEY[key]

    def group_id(self, device_id: str) -> str | None:
        """The subentry id of the group of a device; None without one."""
        return self.group_of(device_id)[0] if device_id in self.raw else None

    def main_of(self, device_id: str) -> str:
        """The main registry id of the device's group."""
        return self._main_of.get(device_id, device_id)

    def grace_end(self) -> datetime:
        """The end of the startup grace; far in the future until HA started."""
        return self._grace_end()

    def _alone(self, device: Device) -> bool:
        """The only device of its config entry (#50)."""
        return self._per_entry[device.config_entry_id] == 1

    @property
    def integrations(self) -> list[tuple[str, datetime]]:
        """Domain and since of the integrations not loaded for 15 minutes.

        Entries with several devices, of which at least one has a checked
        `offline`: an entry with one device is that device (#50). And the
        integrations of which three or more such entries are all not loaded
        (#142). Each once, with its earliest since.
        """
        return causes.integrations(
            ((domain, since) for domain, since, _ in self._down()),
            dt_util.utcnow(),
        )

    def not_running(self) -> list[causes.NotRunning]:
        """The integrations of `integrations` from the first minute on, with
        their config entries (ADR-0014 section 5)."""
        return causes.not_running(self._down(), dt_util.utcnow())

    def _down(self) -> list[tuple[str, datetime, tuple[str, ...]]]:
        """Domain, since and config entries of what counts as an integration
        that is not loaded."""
        checked = [d for d in self.devices.values() if d.default is not None]
        listed = {d.config_entry_id for d in checked if not self._alone(d)}
        found = [
            (
                domain,
                since,
                tuple(
                    d.config_entry_id
                    for d in checked
                    if self._alone(d)
                    and d.config_entry_id in self._not_loaded
                    and self._domain(d.config_entry_id) == domain
                ),
            )
            for domain, since in self._whole.items()
        ]
        for entry_id, since in self._not_loaded.items():
            entry = self.hass.config_entries.async_get_entry(entry_id)
            if entry is not None and entry_id in listed:
                found.append((entry.domain, since, (entry_id,)))
        return found

    def devices_of(self, entry_ids: Iterable[str]) -> list[str]:
        """Main ids of the checked devices of these config entries."""
        wanted = set(entry_ids)
        return sorted(
            d.id
            for d in self.devices.values()
            if d.checked and d.config_entry_id in wanted
        )

    def dropouts_over(self, now: datetime) -> dict[str, tuple[datetime, datetime]]:
        """Start and last dropout of the `dropouts` problems that ended by
        themselves, by main id, until 24 hours after that dropout (ADR-0014
        section 5)."""
        return {
            device_id: over
            for device_id, over in self._records.dropouts_over.items()
            if device_id in self.devices
            and self.devices[device_id].has_dropouts
            and now - over[1] < dropouts.SHOWN
        }

    @property
    def pending(self) -> frozenset[str]:
        """Offline devices whose outage has not started: during the startup
        grace, or while their integration is not loaded."""
        return frozenset(self._pending)

    @property
    def excluded(self) -> frozenset[str]:
        """The registry ids the user left out in the options."""
        return self._excluded

    def facts(self, device_id: str) -> house.Facts:
        """What is known of a device beyond its checks: why it may be
        `unknown` (ADR-0014 section 5)."""
        device = self.devices.get(device_id)
        if device is None:
            return house.Facts()
        controller_gone = False
        if device.network_state is not None:
            state = self.hass.states.get(device.network_state)
            controller_gone = state is not None and state.state == STATE_UNAVAILABLE
        return house.Facts(
            pending=device_id in self._pending,
            silent=not device.followed,
            never_unavailable=device.never_unavailable,
            controller_gone=controller_gone,
            offline_off=device.default is None,
        )

    def unchecked(self) -> dict[str, str]:
        """Why each device that is found has no check of the watcher, by
        main id."""
        return {
            device_id: house.not_checked_reason(
                self.raw[device_id].group if device_id in self.raw else "",
                bool(device.adjusted),
            )
            for device_id, device in self.devices.items()
            if not device.checked
        }

    async def async_load(self) -> None:
        """Read the stored records and settings; never fails the setup."""
        self._records = await self._store.async_load()
        self.settings = await self._settings_store.async_load()
        self.batteries = await self._battery_store.async_load()
        await self.rollout.async_load()

    async def async_save_now(self) -> None:
        """Write the records at once, e.g. before the entry unloads."""
        await self.rollout.async_save_now()
        await self._store.async_save(self._records)
        await self._settings_store.async_save(self.settings)
        await self._battery_store.async_save(self.batteries)

    @callback
    def async_batteries_changed(self) -> None:
        """Battery data were entered: save them, and the types of the same
        model follow."""
        self._battery_store.async_delay_save(self.batteries)
        self._update_models()

    @callback
    def _update_models(self) -> None:
        self._models = batteries.same_model(
            {device_id: d.model for device_id, d in self.raw.items()}, self.batteries
        )
        self._stored_types = frozenset(
            b.type for b in self.batteries.devices.values() if b.type is not None
        )
        self._from_library = {}
        self._offline_library = {}
        for device_id, device in self.raw.items():
            if device.library_model is None:
                continue
            if device.battery:
                found = self._library.battery(device.library_model)
                if found is not None:
                    self._from_library[device_id] = batteries.Kind(
                        found.type, found.quantity, batteries.LIBRARY
                    )
            offline = self._library.own.offline(device.library_model)
            if offline is not None:
                self._offline_library[device_id] = Setting(
                    level=offline.level, after=offline.after
                )

    def offline_library(self, device_id: str) -> Setting | None:
        """Level and waiting time of `offline` the library has for a device
        (#103); None when it has neither."""
        return self._offline_library.get(device_id)

    async def async_update_library(self) -> bool:
        """Read the library in the executor when a model is there that it was
        not read for; True if it was read (#102, #103).

        Only what matches the models of this house stays in memory, so a new
        model means reading both files again. The devices are judged again:
        `offline` may come from the library.
        """
        models = frozenset(
            d.library_model for d in self.raw.values() if d.library_model is not None
        )
        if models <= self._library_for:
            return False
        wanted = self._library_for | models
        self._library = await self.hass.async_add_executor_job(
            library.read_all, wanted
        )
        self._library_for = wanted
        self.async_update_devices()
        return True

    def battery_types(self) -> frozenset[str]:
        """Every battery type stored, named by a sensor or by the library for
        a device in this house (#82, #102)."""
        named = set()
        for entity_id in self._type_sensors:
            state = self.hass.states.get(entity_id)
            if state is not None and _known(state.state):
                if (kind := batteries.parse(state.state)[1]) is not None:
                    named.add(kind)
        named.update(kind.type for kind in self._from_library.values())
        return self._stored_types | named

    def battery_kind(self, device_id: str) -> batteries.Kind | None:
        """The battery type of a device: entered, named by the device, that
        of the same model in this house, or that of the library (#74, #102)."""
        device = self.raw.get(device_id)
        sensor = None
        if device is not None and device.battery_type is not None:
            state = self.hass.states.get(device.battery_type)
            if state is not None and _known(state.state):
                sensor = state.state
        quantity = None
        if device is not None and device.battery_quantity is not None:
            state = self.hass.states.get(device.battery_quantity)
            if state is not None and _known(state.state):
                quantity = state.state
        return batteries.kind_of(
            self.batteries.get(device_id),
            sensor,
            None if device is None else device.model,
            self._models,
            quantity,
            self._from_library.get(device_id),
        )

    @callback
    def async_settings_changed(self) -> None:
        """A setting or mute changed: judge every device again at once."""
        self._settings_store.async_delay_save(self.settings)
        self.async_update_devices()
        self._on_change(None)

    @callback
    def async_save_settings(self) -> None:
        """Save the settings a little later, e.g. after mutes ended."""
        self._settings_store.async_delay_save(self.settings)

    @callback
    def async_start(self, entry: ConfigEntry) -> None:
        """Follow states, registries and the clock until the entry unloads."""
        debouncer = Debouncer(
            self.hass,
            _LOGGER,
            cooldown=REGISTRY_DELAY,
            immediate=False,
            function=self._async_registry_changed,
        )
        entry.async_on_unload(debouncer.async_cancel)

        @callback
        def _registry_updated(event: Event) -> None:
            debouncer.async_schedule_call()

        entry.async_on_unload(
            self.hass.bus.async_listen(
                dr.EVENT_DEVICE_REGISTRY_UPDATED, _registry_updated
            )
        )
        entry.async_on_unload(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED,
                _registry_updated,
                event_filter=self._is_not_ours,
            )
        )
        entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_tick, TICK)
        )
        entry.async_on_unload(self._async_stop)
        run = self._run

        @callback
        def _started(hass: HomeAssistant) -> None:
            run.started = True

        entry.async_on_unload(async_at_started(self.hass, _started))
        self._listening = True
        self._follow()

    @property
    def followed(self) -> set[str]:
        """The entity ids whose state changes are followed."""
        own = self.settings.own
        return (
            self._by_entity.keys()
            | self._update_of.keys()
            | self.rollout.watching
            | {
                entity_id
                for key, (_, entity_ids) in self._own.items()
                if key in own and own[key].rule.condition != value.NOT_REPORTED
                for entity_id in entity_ids
                if entity_id is not None
            }
        )

    @callback
    def async_follow(self) -> None:
        """Follow `followed` again: an install started or ended (ADR-0013)."""
        self._follow()

    def telling(self, device_id: str) -> tuple[str, ...]:
        """The entity ids whose states tell whether the device is offline,
        also when its check `offline` is off."""
        device = self.devices.get(self.main_of(device_id))
        return () if device is None else device.followed

    def offline_now(self, device_id: str) -> bool | None:
        """Whether the device is offline now, also when its check `offline`
        is off; None when nothing tells (ADR-0013 section 5)."""
        device = self.devices.get(self.main_of(device_id))
        return None if device is None else self._is_offline(device)

    @callback
    def _is_not_ours(self, event_data: er.EventEntityRegistryUpdatedData) -> bool:
        # The Health sensors are added to the registry of other devices.
        entity = er.async_get(self.hass).async_get(event_data["entity_id"])
        return entity is None or entity.platform != DOMAIN

    @callback
    def _async_stop(self) -> None:
        self._listening = False
        if self._unsub_states is not None:
            self._unsub_states()
            self._unsub_states = None

    async def _async_registry_changed(self) -> None:
        changed = self.async_update_devices()
        if await self.async_update_library() or changed:
            self._on_change(None)

    @callback
    def async_update_devices(self) -> bool:
        """Read the registries again and judge every device; True if changed."""
        records = self._records
        found = async_discover(
            self.hass, self._excluded, records.mains(), records.names
        )
        # Before deleted devices are forgotten: a main entry that was deleted
        # hands on what is kept of it (#59).
        for old, new in found.moved.items():
            self._move(old, new)
        self._forget_deleted(found.devices.keys())
        dev_reg = dr.async_get(self.hass)
        if followed := groups.follow(
            self.own_groups,
            found.moved,
            lambda device_id: dev_reg.async_get(device_id) is not None,
        ):
            self.own_groups = self.own_groups | followed
            self.on_groups_followed(followed)
        self.left_out = found.left_out
        self._names = found.names
        self.raw = found.devices
        main_of = {m: d.id for d in self.raw.values() for m in d.members}
        self._member_of = groups.members(
            self.own_groups, lambda device_id: main_of.get(device_id, device_id)
        )
        self._update_models()
        self._per_entry = Counter(d.config_entry_id for d in self.raw.values())
        # Before the settings: the level of a connection sensor depends on it.
        self._bridges = _hung_on(self.raw)
        devices = {device_id: self._applied(d) for device_id, d in self.raw.items()}
        changed = devices != self.devices
        followed = self.followed
        now = dt_util.utcnow()
        if changed:
            self._carry(self.devices, devices, now)
            self.devices = devices
            self.with_battery = frozenset(d.id for d in devices.values() if d.battery)
            self._type_sensors = tuple(
                sorted(
                    raw.battery_type
                    for device_id in self.with_battery
                    if (raw := self.raw.get(device_id)) is not None
                    and raw.battery_type is not None
                )
            )
            self._main_of = {m: d.id for d in devices.values() for m in d.members}
            self._by_entity = {
                e: d.id for d in devices.values() if d.checked for e in d.watched
            }
        self._update_own()
        updates = self.updates
        self._update_updates()
        changed |= updates != self.updates
        if self.followed != followed:
            self._follow()
        self._update_records()
        self._update_integrations(now)
        parents = self.parents
        self._update_parents()
        changed |= parents != self.parents
        self._track_unchecked(now)
        results = {
            d.id: self._evaluate(d, now) for d in self.devices.values() if d.checked
        }
        changed |= results != self.results
        self.results = results
        own_results = self._own_results(set(self._own), now)
        changed |= own_results != self.own_results
        self.own_results = own_results
        return changed

    @callback
    def _update_own(self) -> None:
        """Where each own check shows and the entity ids of its sensors.

        A check belongs to the device of its first sensor and shows in its
        Health, also when that device has no other check; without a device it
        stands for a device of its own (#54).
        """
        ent_reg = er.async_get(self.hass)
        found: dict[str, tuple[str, tuple[str | None, ...]]] = {}
        for key, check in self.settings.own.items():
            entries = [ent_reg.async_get(ref) for ref in check.sensors]
            entity_ids = tuple(
                ref if entry is None and "." in ref and self._has_state(ref)
                else (None if entry is None else entry.entity_id)
                for ref, entry in zip(check.sensors, entries, strict=True)
            )
            first = entries[0]
            if first is not None:
                home = key if first.device_id is None else self.main_of(first.device_id)
                self._own_home[key] = home
            elif entity_ids[0] is not None:
                home = self._own_home[key] = key
            else:
                # A deleted sensor: shown where it was, or as a device of its own.
                home = self._own_home.get(key, key)
            found[key] = (home, entity_ids)
        self._own = found
        for key in self._own_home.keys() - found.keys():
            del self._own_home[key]

    @property
    def updates(self) -> list[tuple[str, int]]:
        """Integration and number of its open updates, highest first (#100)."""
        counts = Counter(self._update_of[e] for e in self._open_updates)
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))

    @callback
    def _update_updates(self) -> None:
        """The `update` entities to count, from the registry, and which are on.

        A skipped version is `off` (docs/upstream.md, "Apps and updates").
        """
        left_out = self.left_out
        self._update_of = {
            entry.entity_id: entry.platform
            for entry in er.async_get(self.hass).entities.values()
            if entry.domain == Platform.UPDATE
            and entry.disabled_by is None
            and entry.device_id not in left_out
        }
        self._open_updates = {
            entity_id
            for entity_id in self._update_of
            if (state := self.hass.states.get(entity_id)) is not None
            and state.state == STATE_ON
        }
        self.rollout.refresh()

    @callback
    def updates_moved(self) -> None:
        """The queue of updates changed: the check `update` may have, so the
        devices are looked at again. No device changed by itself."""
        self._on_change(set())

    @property
    def update_entities(self) -> Collection[str]:
        """The enabled `update` entities not of a device left out."""
        return self._update_of.keys()

    @callback
    def _update_changed(self, entity_id: str, new_state: State | None) -> None:
        # Also a newer version while the entity stays `on`.
        self.rollout.changed(entity_id, new_state)
        was = entity_id in self._open_updates
        if new_state is not None and new_state.state == STATE_ON:
            self._open_updates.add(entity_id)
        else:
            self._open_updates.discard(entity_id)
        if was != (entity_id in self._open_updates):
            # No device changed: only the house sensor writes, once per burst.
            self._on_change(set())

    def own_entities(self, key: str) -> tuple[str | None, ...]:
        """The entity ids of an own check's sensors; None for a deleted one."""
        return self._own.get(key, ("", ()))[1]

    def _has_state(self, entity_id: str) -> bool:
        return self.hass.states.get(entity_id) is not None

    @callback
    def _own_results(
        self, keys: set[str], now: datetime
    ) -> dict[str, dict[str, CheckResult]]:
        """The own results with those of `keys` evaluated again."""
        results: dict[str, dict[str, CheckResult]] = {}
        for key, (home, _) in self._own.items():
            old = next(
                (r[key] for r in self.own_results.values() if key in r), None
            )
            result = self._evaluate_own(key, now) if key in keys or old is None else old
            results.setdefault(home, {})[key] = result
        return results

    @callback
    def _judge_own(self, keys: set[str], *, notify: bool = True) -> set[str]:
        """Evaluate some own checks again; the places whose results changed."""
        now = dt_util.utcnow()
        results = self._own_results(keys, now)
        changed = {
            home
            for home in results.keys() | self.own_results.keys()
            if results.get(home) != self.own_results.get(home)
        }
        self.own_results = results
        if changed and notify:
            self._on_change(changed)
        return changed

    @callback
    def _evaluate_own(self, key: str, now: datetime) -> CheckResult:
        kept = self._records.values.get(key, {})
        result, starts = self._own_rule(key, self.settings.own[key].rule, kept, now)
        self._keep_starts(key, kept, starts)
        return result

    @callback
    def _own_rule(
        self,
        key: str,
        rule: value.Rule,
        since: dict[Level, datetime],
        now: datetime,
    ) -> tuple[CheckResult, dict[Level, datetime]]:
        """An own check judged by a rule from the starts given."""
        _, entity_ids = self._own[key]
        existing = [e for e in entity_ids if e is not None]
        first = entity_ids[0]
        if not existing or (rule.condition != value.NOT_REPORTED and first is None):
            missing = CheckResult(Answer.UNKNOWN, reason=value.MISSING, entity=first)
            return missing, dict(since)
        if rule.condition == value.NOT_REPORTED:
            return value.evaluate(
                rule,
                state=None,
                changed=None,
                now=now,
                since=since,
                last_report=self._last_report(key, existing, now),
                entity=existing[0],
            )
        assert first is not None
        state = self.hass.states.get(first)
        return value.evaluate(
            rule,
            state=None if state is None else state.state,
            changed=None if state is None else state.last_changed,
            now=now,
            since=since,
            entity=first,
        )

    @callback
    def _last_report(self, key: str, entity_ids: list[str], now: datetime) -> datetime:
        """The latest report of the sensors of a `not_reported` check, kept.

        An open problem goes on over a reload and a restart until a sensor
        really reports again. Without one the silence counts from the start
        of Home Assistant at the earliest, so that a night with Home Assistant
        switched off is no silence; a new check counts from now (#60).
        """
        run = self._run
        reports = []
        for entity_id in entity_ids:
            state = self.hass.states.get(entity_id)
            if state is None or not value.known(state.state):
                continue
            first = run.first.setdefault(entity_id, state.last_reported)
            if state.last_reported > first:
                reports.append(state.last_reported)
        records = self._records
        stored = records.reports.get(key)
        if stored is None:
            floor = now
        elif key in records.values:
            floor = stored
        else:
            floor = max(stored, run.start)
        last = max([*reports, floor])
        if last != stored:
            records.reports[key] = last
            self._store.async_delay_save(records)
        return last

    @callback
    def _keep_starts(
        self, ref: str, kept: dict[Level, datetime], starts: dict[Level, datetime]
    ) -> None:
        if starts == kept:
            return
        if starts:
            self._records.values[ref] = starts
        else:
            self._records.values.pop(ref, None)
        self._store.async_delay_save(self._records)

    @callback
    def async_own_edited(self, key: str, old: OwnCheck, new: OwnCheck) -> None:
        """Keep or drop since when the steps of an edited own check hold."""
        kept = self._records.values.get(key, {})
        now = dt_util.utcnow()
        fresh: dict[Level, datetime] = {}
        if old.sensors == new.sensors and old.rule != new.rule and key in self._own:
            _, fresh = self._own_rule(key, new.rule, {}, now)
        self._keep_starts(
            key, kept, settings.starts_after_edit(old, new, kept, fresh, now)
        )

    @callback
    def _carry(
        self, before: dict[str, Device], after: dict[str, Device], now: datetime
    ) -> None:
        """A changed setting keeps a running problem and its start (#60).

        A new level, waiting time or `urgent` keeps them; a new limit or
        number is judged afresh, without the hold of the old one, and a
        problem that holds with it too goes on with its old start. `offline`
        and `fault` keep their start anyway: they have no limit.
        """
        records = self._records
        rules = {v.registry_id: v.rule for d in before.values() for v in d.values}
        for device in after.values():
            for sensor in device.values:
                was = rules.get(sensor.registry_id)
                kept = records.values.get(sensor.registry_id, {})
                if was is None or was == sensor.rule:
                    continue
                state = self.hass.states.get(sensor.entity_id)
                _, fresh = value.evaluate(
                    sensor.rule,
                    state=None if state is None else state.state,
                    changed=None if state is None else state.last_changed,
                    now=now,
                    since={},
                )
                self._keep_starts(
                    sensor.registry_id,
                    kept,
                    value.starts_after_change(was, sensor.rule, kept, fresh, now),
                )
            old = before.get(device.id)
            if old is None:
                continue
            last = records.battery.get(device.id)
            if (
                last is not None
                and old.battery
                and device.battery
                and old.battery_rule != device.battery_rule
            ):
                records.battery[device.id] = battery.after_change(
                    last, old.battery_rule, device.battery_rule
                )
                self._store.async_delay_save(records)
            since = records.dropouts_since.get(device.id)
            if (
                since is not None
                and old.dropouts_rule is not None
                and device.dropouts_rule is not None
                and old.dropouts_rule.limit != device.dropouts_rule.limit
                and dropouts.since_after_change(
                    records.dropouts.get(device.id, ()),
                    since,
                    now,
                    device.dropouts_rule.limit,
                )
                is None
            ):
                del records.dropouts_since[device.id]
                self._store.async_delay_save(records)

    @callback
    def _move(self, old: str, new: str) -> None:
        """The main entry of a device is gone or no longer eligible: the
        device is the same, its records, settings and mutes follow (#59)."""
        self._records.move(old, new)
        self._store.async_delay_save(self._records)
        if self.settings.move(old, new):
            self._settings_store.async_delay_save(self.settings)
        if self.batteries.move(old, new):
            self._battery_store.async_delay_save(self.batteries)
        self.moves.append((old, new))

    @callback
    def _forget_deleted(self, checked: Collection[str]) -> None:
        """Settings and mutes leave with a deleted device or sensor, not with
        a disabled one (#50); battery data 30 days later (#74)."""
        dev_reg = dr.async_get(self.hass)
        entities = er.async_get(self.hass).entities

        def exists(device_id: str) -> bool:
            return dev_reg.async_get(device_id) is not None

        group_ids = {*self.group_ids.values(), *self.own_groups}
        if self.settings.forget(
            exists,
            lambda registry_id: entities.get_entry(registry_id) is not None,
            lambda group_id: group_id in group_ids,
        ):
            self._settings_store.async_delay_save(self.settings)
        changed = self.batteries.forget(exists, dt_util.utcnow())
        # A question about a device that is gone or left out cannot be
        # answered (#194); `raw` is set only after this runs.
        if self.batteries.close_questions(lambda device_id: device_id in checked):
            changed = True
        if changed:
            self._battery_store.async_delay_save(self.batteries)

    def _applied(self, device: Device) -> Device:
        """The device after the settings (#50)."""
        found = self.settings
        device_id = device.id
        group_id, group = self.group_of(device_id)
        adjusted: set[str] = set()
        urgent: set[str] = set()

        def resolve(name: str, check: str, sensor_id: str | None = None) -> Setting:
            if found.adjusted(check, device_id, sensor_id, group_id):
                adjusted.add(name)
            return found.resolve(check, device_id, sensor_id, group_id)

        # The library comes after every setting of the user and before the
        # default of the group (ADR-0012 section 3); it is no setting of the
        # device, so it does not count as adjusted.
        from_library = self._offline_library.get(device_id)
        setting = found.resolve(OFFLINE, device_id, None, group_id, from_library)
        if device.service:
            # A service has no `offline`; only a level set for the service
            # itself switches it on, not one of its group or all devices
            # (#133).
            own_setting = found.checks.get(Key(OFFLINE, settings.DEVICE, device_id))
            if own_setting is not None:
                adjusted.add(OFFLINE)
            if own_setting is None or own_setting.level is None:
                setting = replace(setting, level=None)
        else:
            resolve(OFFLINE, OFFLINE)
        default = settings.offline_rule(
            None if device.service else group.default,
            setting,
            quick=found.quick(OFFLINE, device_id, None, group_id, from_library),
            after=group.after,
        )
        if default is not None and setting.urgent:
            urgent.add(OFFLINE)
        dropouts_rule = None
        if device.network_state is not None:
            setting = resolve(DROPOUTS, DROPOUTS)
            dropouts_rule = settings.dropouts_rule(setting)
            if dropouts_rule is not None and setting.urgent:
                urgent.add(DROPOUTS)
        battery_ids, battery_rule = device.battery, device.battery_rule
        battery_sources = device.battery_sources
        if device.battery:
            setting = resolve(BATTERY, BATTERY)
            rule = settings.battery_rule(setting)
            if rule is None:
                battery_ids, battery_sources = (), ()
            else:
                battery_rule = rule
                if setting.urgent:
                    urgent.add(BATTERY)
        faults = []
        # One sensor, one result: an own check goes first (ADR-0008,
        # amendment 2026-12-31, section 5).
        own = {ref for check in found.own.values() for ref in check.sensors}
        for sensor in device.faults:
            built_in = sensor.fault
            chosen = False
            if built_in.learned:
                if own & {sensor.registry_id, sensor.entity_id}:
                    continue
                # What others hang on is critical, as a radio (ADR-0010).
                if built_in.connection and device_id in self._bridges:
                    built_in = replace(built_in, level=Level.CRITICAL)
                one = found.checks.get(Key(sensor.key, SENSOR, sensor.registry_id))
                chosen = one is not None and one.level is not None
            rule = settings.fault_rule(
                built_in, resolve(sensor.name, sensor.key, sensor.registry_id)
            )
            if rule is None:
                continue
            faults.append(replace(sensor, fault=rule, chosen=chosen))
            if rule.urgent and rule.level is not None:
                urgent.add(sensor.name)
        values = []
        for sensor in device.values:
            rule = settings.value_rule(
                sensor.rule, resolve(sensor.name, sensor.key, sensor.registry_id)
            )
            if rule is None:
                continue
            values.append(replace(sensor, rule=rule))
            if rule.urgent:
                urgent.add(sensor.name)
        return replace(
            device,
            default=default,
            dropouts_rule=dropouts_rule,
            battery=battery_ids,
            battery_sources=battery_sources,
            battery_rule=battery_rule,
            faults=tuple(faults),
            values=tuple(values),
            adjusted=frozenset(adjusted),
            urgent=frozenset(urgent),
        )

    @callback
    def _update_records(self) -> None:
        records = self._records
        before = records.to_json()
        if records.first_run:
            # Everything present when Dead Parrot first runs is confirmed.
            records.first_run = False
            records.known |= self.devices.keys()
        else:
            seen = self.devices.keys() - records.known
            records.known |= seen
            records.new |= seen
        # A deleted device that comes back is a new device (ADR-0008).
        dev_reg = dr.async_get(self.hass)
        gone = {d for d in records.known if dev_reg.async_get(d) is None}
        records.known -= gone
        records.new -= gone
        for device in self.devices.values():
            if len(device.members) > 1:
                records.members[device.id] = set(device.members)
            else:
                records.members.pop(device.id, None)
        for device_id in records.members.keys() - records.known:
            del records.members[device_id]
        # A name stays while its sensor exists, also when it is not checked
        # for a while (#59).
        entities = er.async_get(self.hass).entities
        records.names = {
            registry_id: name
            for registry_id, name in records.names.items()
            if entities.get_entry(registry_id) is not None
        } | self._names
        checked = {d.id for d in self.devices.values() if d.default is not None}
        # A device whose `offline` is off or that is left out keeps its outage,
        # so it is not a new one when it is checked again (#200, #216).
        for device_id in records.offline_since.keys() - self.devices.keys():
            if device_id not in records.known or device_id not in self.left_out:
                del records.offline_since[device_id]
        network = {d.id for d in self.devices.values() if d.has_dropouts}
        for kept in (
            records.dropouts,
            records.dropouts_since,
            records.dropouts_over,
            self._last_network,
        ):
            for device_id in kept.keys() - network:
                del kept[device_id]
        for device_id in records.access_point.keys() - self.devices.keys():
            del records.access_point[device_id]
        with_battery = {d.id for d in self.devices.values() if d.battery}
        for device_id in records.battery.keys() - with_battery:
            del records.battery[device_id]
        for device_id, kept in list(records.fault_since.items()):
            device = self.devices.get(device_id)
            sensors = (
                set() if device is None else {f.registry_id for f in device.faults}
            )
            if kept.keys() <= sensors:
                continue
            if kept := {r: s for r, s in kept.items() if r in sensors}:
                records.fault_since[device_id] = kept
            else:
                del records.fault_since[device_id]
        # Of every connection and app sensor found, also one an own check or
        # a setting leaves out for now (#98, #99).
        learned = {
            f.registry_id
            for d in self.raw.values()
            for f in d.faults
            if f.fault.learned
        }
        for ref in records.connected_since.keys() - learned:
            del records.connected_since[ref]
        with_values = {
            v.registry_id for d in self.devices.values() for v in d.values
        } | self.settings.own.keys()
        for ref in records.values.keys() - with_values:
            del records.values[ref]
        silent = {
            key
            for key, check in self.settings.own.items()
            if check.rule.condition == value.NOT_REPORTED
        }
        for key in records.reports.keys() - silent:
            del records.reports[key]
        for device_id in network - self._last_network.keys():
            state = self.hass.states.get(self.devices[device_id].followed[0])
            if state is not None and _known(state.state):
                self._last_network[device_id] = state.state
        self._pending &= checked
        self._learning &= self.devices.keys()
        if records.to_json() != before:
            self._store.async_delay_save(records)

    @callback
    def _update_integrations(self, now: datetime) -> None:
        entry_ids = {d.config_entry_id for d in self.devices.values()}
        for entry_id in entry_ids:
            since = causes.not_loaded_since(
                self._entry_state(entry_id), self._not_loaded.get(entry_id), now
            )
            if since is None:
                self._not_loaded.pop(entry_id, None)
            else:
                self._not_loaded[entry_id] = since
        for entry_id in self._not_loaded.keys() - entry_ids:
            del self._not_loaded[entry_id]
        alone = {
            d.config_entry_id
            for d in self.devices.values()
            if d.default is not None and self._alone(d)
        }
        self._whole = causes.whole(
            (domain, self._not_loaded.get(entry_id))
            for entry_id in alone
            # A disabled entry does not count (#142).
            if self._entry_state(entry_id) is not None
            and (domain := self._domain(entry_id)) is not None
        )

    @callback
    def _entry_state(self, entry_id: str) -> str | None:
        """The state of a config entry, None when it is removed or disabled:
        that ends its time not loaded (#142)."""
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.disabled_by is not None:
            return None
        return entry.state.value

    @callback
    def _domain(self, entry_id: str) -> str | None:
        entry = self.hass.config_entries.async_get_entry(entry_id)
        return None if entry is None else entry.domain

    @callback
    def _update_parents(self) -> None:
        """What each device hangs on: its bridges and its access point.

        Only reading states and the registry (ADR-0002).
        """
        records = self._records
        access_points = {
            mac: d.id
            for d in self.devices.values()
            if d.network_state is not None
            for mac in d.macs
        }
        parents: dict[str, frozenset[str]] = {}
        for device in self.devices.values():
            found = {
                main
                for via in device.via
                if (main := self.main_of(via)) in self.devices and main != device.id
            }
            for entity_id in device.trackers:
                state = self.hass.states.get(entity_id)
                ap_mac = None if state is None else state.attributes.get(AP_MAC)
                if not isinstance(ap_mac, str):
                    continue
                access_point = access_points.get(dr.format_mac(ap_mac))
                if (
                    access_point is not None
                    and records.access_point.get(device.id) != access_point
                ):
                    records.access_point[device.id] = access_point
                    self._store.async_delay_save(records)
            # An offline client loses the attribute: the last one counts.
            access_point = records.access_point.get(device.id)
            if (
                access_point is not None
                and access_point in self.devices
                and access_point != device.id
            ):
                found.add(access_point)
            if found:
                parents[device.id] = frozenset(found)
        self.parents = parents

    @callback
    def _follow(self) -> None:
        if not self._listening:
            return
        if self._unsub_states is not None:
            self._unsub_states()
            self._unsub_states = None
        if followed := self.followed:
            self._unsub_states = async_track_state_change_event(
                self.hass, sorted(followed), self._async_state_changed
            )

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if entity_id in self._update_of:
            # Also the entity of a check, e.g. behind `offline`.
            self._update_changed(entity_id, event.data["new_state"])
        if entity_id in self.rollout.watching:
            # Every change: `in_progress` and the versions too (ADR-0013).
            self.rollout.judge()
        own = {
            key
            for key, (_, entity_ids) in self._own.items()
            if entity_id in entity_ids
        }
        if own:
            self._judge_own(own)
        device_id = self._by_entity.get(entity_id)
        if device_id is None:
            return
        device = self.devices.get(device_id)
        new_state = event.data["new_state"]
        if (
            device is not None
            and device.network_state == entity_id
            and new_state is not None
            and _known(new_state.state)
        ):
            # Counted from the state change events, each change once (#46).
            last = self._last_network.get(device_id)
            if dropouts.is_dropout(last, new_state.state):
                records = self._records
                moment = new_state.last_changed
                records.dropouts[device_id] = [
                    *dropouts.recent(records.dropouts.get(device_id, ()), moment),
                    moment,
                ]
                self._store.async_delay_save(records)
            self._last_network[device_id] = new_state.state
        self._judge({device_id})

    @callback
    def _async_tick(self, now: datetime) -> None:
        records = self._records
        before = self.integrations
        # Devices of an integration that loads again are judged once more too.
        not_loaded_before = set(self._not_loaded)
        self._update_integrations(dt_util.utcnow())
        parents = self.parents
        self._update_parents()
        not_loaded = {
            d.id
            for d in self.devices.values()
            if d.config_entry_id in self._not_loaded.keys() | not_loaded_before
        }
        self._track_unchecked(dt_util.utcnow())
        changed = self._judge(
            records.offline_since.keys()
            | self._pending
            | records.dropouts.keys()
            | records.dropouts_since.keys()
            # A problem that is over is shown for 24 hours (ADR-0014).
            | records.dropouts_over.keys()
            | records.fault_since.keys()
            # A connection or app sensor's check appears after 7 days (#98, #99).
            | self._learning
            # `older_than` moves with the clock, a waiting time too (#54).
            | {d.id for d in self.devices.values() if d.values}
            | not_loaded,
            notify=False,
        )
        # `not_reported` reads `last_reported` here instead of following
        # every report (#54).
        changed |= self._judge_own(set(self._own), notify=False)
        # A running install is finished, failed or stuck by the clock too.
        self.rollout.judge()
        if self.integrations != before or parents != self.parents:
            self._on_change(None)
        else:
            # A cause that is over explains for a while longer: the
            # coordinator looks again every minute, also when nothing changed.
            self._on_change(changed)

    @callback
    def _judge(self, device_ids: set[str], *, notify: bool = True) -> set[str]:
        now = dt_util.utcnow()
        changed = set()
        for device_id in device_ids:
            device = self.devices.get(device_id)
            if device is None or not device.checked:
                continue
            results = self._evaluate(device, now)
            if results != self.results.get(device_id):
                self.results[device_id] = results
                changed.add(device_id)
        if changed and notify:
            self._on_change(changed)
        return changed

    @callback
    def _evaluate(self, device: Device, now: datetime) -> dict[str, CheckResult]:
        """The checks of one checked device."""
        results: dict[str, CheckResult] = {}
        if device.default is not None:
            results[OFFLINE] = self._offline(device, now)
            since = self._not_loaded.get(device.config_entry_id)
            if self._alone(device):
                # An entry with one device is that device: `offline` judges
                # it as usual (#50), unless all entries of its integration
                # are not loaded; a critical one still speaks at once (#142).
                since = (
                    None
                    if device.default.level is Level.CRITICAL
                    else self._whole.get(self._domain(device.config_entry_id) or "")
                )
            if (
                since is not None
                and now - since >= INTEGRATION_AFTER
                # Between two ticks the entry may have loaded again.
                and self._entry_not_loaded(device)
            ):
                # Its devices say nothing now; no device is named after it
                # (#46).
                results[OFFLINE] = CheckResult(Answer.UNKNOWN, reason=INTEGRATION)
        if device.has_dropouts:
            results[DROPOUTS] = self._dropouts(device, now)
        if device.battery:
            results[BATTERY] = self._battery(device)
        results |= self._faults(device, now)
        results |= self._values(device, now)
        return results

    @callback
    def _values(self, device: Device, now: datetime) -> dict[str, CheckResult]:
        """The sensors of the value table of one device (#54)."""
        results = {}
        for sensor in device.values:
            state = self.hass.states.get(sensor.entity_id)
            kept = self._records.values.get(sensor.registry_id, {})
            result, starts = value.evaluate(
                sensor.rule,
                state=None if state is None else state.state,
                changed=None if state is None else state.last_changed,
                now=now,
                since=kept,
                entity=sensor.entity_id,
            )
            self._keep_starts(sensor.registry_id, kept, starts)
            results[sensor.name] = result
        return results

    @callback
    def _battery_source(self, device: Device) -> tuple[list[State | None], bool]:
        """The states of the first battery source that is there, and whether
        it is binary.

        A source is there while one of its entities is provided: it has a
        state other than the `unavailable` Home Assistant writes for an
        entity that nobody provides (`restored`). So when Battery Notes goes
        away the device's own sensor answers at once, without a gap, and
        when it comes back it answers again (#74).
        """
        for entity_ids, binary in device.battery_sources:
            states = [self.hass.states.get(e) for e in entity_ids]
            if any(
                s is not None and not s.attributes.get(ATTR_RESTORED) for s in states
            ):
                return states, binary
        if not device.battery_sources:
            return [], False
        entity_ids, binary = device.battery_sources[0]
        return [self.hass.states.get(e) for e in entity_ids], binary

    @callback
    def battery_sensor(self, device_id: str) -> str | None:
        """The entity id of the sensor behind `battery` whose history tells a
        change (#95): the first of the source that is there; None for a binary
        source or without the check."""
        device = self.devices.get(device_id)
        if device is None or not device.battery:
            return None
        states, binary = self._battery_source(device)
        if binary:
            return None
        return next((s.entity_id for s in states if s is not None), None)

    @callback
    def _battery(self, device: Device) -> CheckResult:
        """`battery` of one device; keeps the last result that had a value."""
        states, binary = self._battery_source(device)
        known = [s.state for s in states if s is not None and fault.known(s.state)]
        value = low = None
        if binary:
            if known:
                low = STATE_ON in known
        else:
            value = min(
                (v for s in known if (v := battery.percent(s)) is not None),
                default=None,
            )
        records = self._records
        last = records.battery.get(device.id)
        result = battery.check(
            value=value,
            low=low,
            last=last,
            offline=self._is_offline(device) is True,
            rule=device.battery_rule,
        )
        if (value is not None or low is not None) and result != last:
            records.battery[device.id] = result
            self._store.async_delay_save(records)
        return result

    @callback
    def _faults(self, device: Device, now: datetime) -> dict[str, CheckResult]:
        """The fault sensors of one device; starts and ends their problems.

        A state that says nothing neither starts nor ends one, so that its
        start survives a restart like that of `offline` (#48).
        """
        records = self._records
        kept = records.fault_since.get(device.id, {})
        starts: dict[str, datetime] = {}
        results = {}
        # One loss is one problem: `offline` speaks while it waits or has one
        # (ADR-0008, amendment 2026-12-31, section 1). With `offline` off the
        # outage stays quiet rather than coming back as a lost connection
        # (#132).
        offline_now = (
            any(f.fault.connection for f in device.faults)
            and self._is_offline(device) is True
        )
        learning = False
        for sensor in device.faults:
            state = self.hass.states.get(sensor.entity_id)
            value = None if state is None else state.state
            since = kept.get(sensor.registry_id)
            if (
                sensor.fault.level is not None
                and state is not None
                and (fault.known(value))
            ):
                if not sensor.fault.is_problem(state.state):
                    since = None
                elif since is None:
                    since = state.last_changed
            if since is not None:
                starts[sensor.registry_id] = since
            if sensor.fault.learned:
                if not self._connected(sensor, state, since, now):
                    learning = True
                    continue
                if offline_now and sensor.fault.connection:
                    results[sensor.name] = CheckResult(
                        Answer.UNKNOWN, reason=OFFLINE, entity=sensor.entity_id
                    )
                    continue
            results[sensor.name] = fault.check(
                fault=sensor.fault,
                state=value,
                since=since,
                now=now,
                entity=sensor.entity_id,
            )
        if starts != kept:
            if starts:
                records.fault_since[device.id] = starts
            else:
                records.fault_since.pop(device.id, None)
            self._store.async_delay_save(records)
        if learning:
            self._learning.add(device.id)
        else:
            self._learning.discard(device.id)
        return results

    @callback
    def _connected(
        self,
        sensor: FaultSensor,
        state: State | None,
        since: datetime | None,
        now: datetime,
    ) -> bool:
        """Whether the check of a connection or app sensor is there (#98, #99).

        It is once the sensor has been `on` for 7 days, or a level is set for
        that sensor. An `off` shorter than the waiting time does not break the
        7 days, nor do `unavailable` and `unknown`; a longer one does, until
        the check is there. `since` is the start of its `off`.
        """
        records = self._records
        on_since = records.connected_since.get(sensor.registry_id)
        if on_since is not None and now - on_since >= CONNECTED_FOR:
            return True
        if state is not None and state.state == STATE_ON:
            if on_since is None:
                on_since = records.connected_since[sensor.registry_id] = (
                    state.last_changed
                )
                self._store.async_delay_save(records)
        elif (
            on_since is not None
            and since is not None
            and state is not None
            and sensor.fault.is_problem(state.state)
            and now - since >= sensor.fault.after
        ):
            on_since = None
            del records.connected_since[sensor.registry_id]
            self._store.async_delay_save(records)
        return sensor.chosen or (
            on_since is not None and now - on_since >= CONNECTED_FOR
        )

    @callback
    def _dropouts(self, device: Device, now: datetime) -> CheckResult:
        """`dropouts` of network equipment; starts and ends its problem."""
        rule = device.dropouts_rule
        assert rule is not None
        records = self._records
        kept = records.dropouts.get(device.id, [])
        moments = dropouts.recent(kept, now)
        old_since = records.dropouts_since.get(device.id)
        since = dropouts.problem_since(moments, old_since, now, rule.limit)
        over = records.dropouts_over.get(device.id)
        if since is not None and old_since is None:
            # A new problem is shown as such, not as the one that was over.
            over = None
        elif since is None and old_since is not None and kept:
            # Over by itself, 3 hours after the last dropout; a changed number
            # or `off` does not come here (ADR-0014 section 5).
            over = (old_since, max(kept))
        if over is not None and now - over[1] >= dropouts.SHOWN:
            over = None
        if over != records.dropouts_over.get(device.id):
            if over is None:
                records.dropouts_over.pop(device.id, None)
            else:
                records.dropouts_over[device.id] = over
            self._store.async_delay_save(records)
        if moments != kept or since != old_since:
            if moments:
                records.dropouts[device.id] = moments
            else:
                records.dropouts.pop(device.id, None)
            if since is None:
                records.dropouts_since.pop(device.id, None)
            else:
                records.dropouts_since[device.id] = since
            self._store.async_delay_save(records)
        state = self.hass.states.get(device.followed[0])
        return dropouts.check(
            moments=moments,
            since=since,
            now=now,
            available=state is not None and state.state != STATE_UNAVAILABLE,
            level=rule.level,
        )

    @callback
    def _entry_not_loaded(self, device: Device) -> bool:
        entry_id = device.config_entry_id
        return causes.not_loaded(
            self._entry_state(entry_id), self._not_loaded.get(entry_id)
        )

    @callback
    def _is_offline(self, device: Device) -> bool | None:
        """Whether the device is offline now; None when nothing tells.

        The only device of an entry that is not loaded is offline: a relay
        without power while Home Assistant starts leaves its entry waiting
        for a retry (#50).
        """
        if self._alone(device) and self._entry_not_loaded(device):
            return True
        if device.never_unavailable:
            return None
        states = [self.hass.states.get(e) for e in device.followed]
        if device.network_state is not None:
            return offline.network_offline(
                None if states[0] is None else states[0].state
            )
        # A bridge is still there when its own connection is lost (#97).
        lost = set() if device.id in self._bridges else device.connections
        values = {
            e: None if s is None else s.state
            for e, s in zip(device.followed, states, strict=True)
        }
        return offline.entities_offline(
            (v for e, v in values.items() if e not in lost),
            (v for e, v in values.items() if e in lost),
        )

    @callback
    def _track_unchecked(self, now: datetime) -> None:
        """What happens to a stored outage while nobody looks: `offline` is
        off or the device is left out (#200, #216).

        It ends when the device is back, or when it cannot be known that it
        stayed away. A state is compared with the moment nobody looked
        anymore, not with the start of the outage: a restart of Home
        Assistant during the outage gives every state a new moment.
        """
        records = self._records
        before = dict(records.unwatched)
        for device_id in records.unwatched.keys() - records.offline_since.keys():
            del records.unwatched[device_id]
        for device_id in list(records.offline_since):
            device = self.devices.get(device_id)
            if device is None:
                # Left out: judged when it is checked again.
                records.unwatched.setdefault(device_id, now)
                continue
            watched = device.default is not None
            if watched and device_id not in records.unwatched:
                continue
            from_then = records.unwatched.setdefault(device_id, now)
            over = any(
                (state := self.hass.states.get(e)) is not None
                and state.last_changed > from_then
                for e in device.followed
            )
            if watched:
                del records.unwatched[device_id]
            else:
                count_from = self._count_from(device.config_entry_id)
                if count_from is None or now < count_from:
                    continue
                over = over or self._is_offline(device) is not True
            if over:
                del records.offline_since[device_id]
                records.unwatched.pop(device_id, None)
                self._store.async_delay_save(records)
        if records.unwatched != before:
            self._store.async_delay_save(records)

    @callback
    def _offline(self, device: Device, now: datetime) -> CheckResult:
        """`offline` of one device; starts and ends its outage when it may."""
        assert device.default is not None
        states = [self.hass.states.get(e) for e in device.followed]
        is_offline = self._is_offline(device)
        records = self._records
        since = records.offline_since.get(device.id)
        count_from = self._count_from(device.config_entry_id)
        # During the startup grace, or while the integration is not loaded, a
        # stored outage is neither ended nor started.
        if count_from is not None and now >= count_from:
            if is_offline is True and since is None:
                since = max(
                    [s.last_changed for s in states if s is not None] + [count_from]
                )
                records.offline_since[device.id] = since
                self._store.async_delay_save(records)
            elif is_offline is False and since is not None:
                since = None
                del records.offline_since[device.id]
                self._store.async_delay_save(records)
        elif (
            since is None
            and self._alone(device)
            and self._entry_not_loaded(device)
        ):
            # The only device of an entry that is not loaded: its outage
            # starts when the entry was first seen not loaded, after the
            # startup grace (#50).
            start = max(
                self._not_loaded.setdefault(device.config_entry_id, now),
                self._grace_end(),
            )
            if now >= start:
                since = records.offline_since[device.id] = start
                self._store.async_delay_save(records)
        if is_offline is True and since is None:
            self._pending.add(device.id)
        else:
            self._pending.discard(device.id)

        return offline.device_check(
            offline=is_offline,
            since=since,
            now=now,
            after=device.default.after,
            level=device.default.level,
        )

    @callback
    def async_confirm(self, device_id: str | None) -> None:
        """Confirm one new device, or all of them when `device_id` is None."""
        if device_id is None:
            confirmed = set(self._records.new)
        else:
            confirmed = {self.main_of(device_id)} & self._records.new
        if not confirmed:
            return
        self._records.new -= confirmed
        self._store.async_delay_save(self._records)
        self._on_change(confirmed)


def _known(state: str) -> bool:
    return state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


def _hung_on(devices: dict[str, Device]) -> frozenset[str]:
    """Main ids of the devices another one hangs on by `via_device`."""
    main_of = {m: d.id for d in devices.values() for m in d.members}
    return frozenset(
        main
        for device in devices.values()
        for via in device.via
        if (main := main_of.get(via, via)) in devices and main != device.id
    )
