"""`offline` of every device, between the runs of the coordinator (#44).

Only the entities behind a check are followed, by state change events, plus
one timer a minute for the running waiting times (ADR-0008 section 9). There
is no loop over all states and no template. The start of an outage and the
new devices are kept in `.storage/dead_parrot.devices`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .checks import offline
from .const import DOMAIN
from .devices import Device, async_discover
from .levels import CheckResult
from .store import DeviceRecords, DeviceStore

_LOGGER = logging.getLogger(__name__)

# Registry changes come in bursts, e.g. while an integration sets up.
REGISTRY_DELAY = 5.0
TICK = timedelta(minutes=1)


class DeviceWatcher:
    """The devices there are and the `offline` result of each checked one.

    `count_from(config_entry_id)` is the moment from which an outage of a
    device of that config entry may start, None while it is not loaded.
    `on_change(device_ids)` is called with the main ids whose result or `new`
    changed outside the coordinator's run; None stands for all of them.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        excluded: frozenset[str],
        count_from: Callable[[str], datetime | None],
        on_change: Callable[[set[str] | None], None],
    ) -> None:
        self.hass = hass
        self._excluded = excluded
        self._count_from = count_from
        self._on_change = on_change
        self._store = DeviceStore(hass)
        self._records = DeviceRecords()
        self.devices: dict[str, Device] = {}
        # `offline` of every device that has it, by main registry id.
        self.results: dict[str, CheckResult] = {}
        self._main_of: dict[str, str] = {}
        self._by_entity: dict[str, str] = {}
        # Offline, but not judged yet: startup, or integration not loaded.
        self._pending: set[str] = set()
        self._unsub_states: CALLBACK_TYPE | None = None
        self._listening = False

    @property
    def new(self) -> set[str]:
        """Main ids of the devices seen after the first run, not confirmed."""
        return self._records.new

    def main_of(self, device_id: str) -> str:
        """The main registry id of the device's group."""
        return self._main_of.get(device_id, device_id)

    async def async_load(self) -> None:
        """Read the stored records; never fails the setup."""
        self._records = await self._store.async_load()

    async def async_save_now(self) -> None:
        """Write the records at once, e.g. before the entry unloads."""
        await self._store.async_save(self._records)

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
        self._listening = True
        self._follow()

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
        if self.async_update_devices():
            self._on_change(None)

    @callback
    def async_update_devices(self) -> bool:
        """Read the registries again and judge every device; True if changed."""
        devices = async_discover(self.hass, self._excluded)
        changed = devices != self.devices
        if changed:
            self.devices = devices
            self._main_of = {m: d.id for d in devices.values() for m in d.members}
            self._by_entity = {
                e: d.id
                for d in devices.values()
                if d.default is not None
                for e in d.followed
            }
            self._follow()
        self._update_records()
        now = dt_util.utcnow()
        results = {
            d.id: self._evaluate(d, now)
            for d in self.devices.values()
            if d.default is not None
        }
        changed |= results != self.results
        self.results = results
        return changed

    @callback
    def _update_records(self) -> None:
        records = self._records
        before = records.to_json()
        if records.first_run:
            # Everything present when this version first runs is confirmed.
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
        checked = {d.id for d in self.devices.values() if d.default is not None}
        for device_id in records.offline_since.keys() - checked:
            del records.offline_since[device_id]
        self._pending &= checked
        if records.to_json() != before:
            self._store.async_delay_save(records)

    @callback
    def _follow(self) -> None:
        if not self._listening:
            return
        if self._unsub_states is not None:
            self._unsub_states()
            self._unsub_states = None
        if self._by_entity:
            self._unsub_states = async_track_state_change_event(
                self.hass, list(self._by_entity), self._async_state_changed
            )

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        device_id = self._by_entity.get(event.data["entity_id"])
        if device_id is not None:
            self._judge({device_id})

    @callback
    def _async_tick(self, now: datetime) -> None:
        self._judge(self._records.offline_since.keys() | self._pending)

    @callback
    def _judge(self, device_ids: set[str]) -> None:
        now = dt_util.utcnow()
        changed = set()
        for device_id in device_ids:
            device = self.devices.get(device_id)
            if device is None or device.default is None:
                continue
            result = self._evaluate(device, now)
            if result != self.results.get(device_id):
                self.results[device_id] = result
                changed.add(device_id)
        if changed:
            self._on_change(changed)

    @callback
    def _evaluate(self, device: Device, now: datetime) -> CheckResult:
        """`offline` of one device; starts and ends its outage when it may."""
        assert device.default is not None
        states = [self.hass.states.get(e) for e in device.followed]
        if device.never_unavailable:
            is_offline = None
        elif device.network_state is not None:
            is_offline = offline.network_offline(
                None if states[0] is None else states[0].state
            )
        else:
            is_offline = offline.entities_offline(
                None if s is None else s.state for s in states
            )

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
