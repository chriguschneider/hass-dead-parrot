"""Open incidents and accepted moments in `.storage/dead_parrot`, the start of
outages and the new devices in `.storage/dead_parrot.devices`, changed checks
and mutes in `.storage/dead_parrot.settings`, what was sent to the phone in
`.storage/dead_parrot.messages`, battery type, changes and open questions
about a change in `.storage/dead_parrot.batteries`, when each version of an
update was first seen, the running install and the failed attempts in
`.storage/dead_parrot.updates`.

Nothing else is stored: levels come from long-term statistics (ADR-0002).
Incidents are keyed by entity registry id, devices by device registry id, so a
rename keeps them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from . import batteries, incidents, messages, settings, updates
from .checks import battery
from .const import DOMAIN
from .levels import Answer, CheckResult, Level

_LOGGER = logging.getLogger(__name__)

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
# Several changes in one check, or a few checks in a row, make one write.
SAVE_DELAY = 10


class IncidentStore:
    """Load and save the incident state and accepted moments."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)

    async def async_load(self) -> tuple[incidents.State, dict[str, datetime]]:
        """The stored state; anything unreadable gives an empty one."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            # A JSON syntax error is handled by Store itself (it keeps the file
            # aside and returns None); this is for anything else.
            _LOGGER.warning("Stored incidents are unreadable, starting empty: %s", err)
            return incidents.State(), {}
        if not isinstance(data, dict):
            return incidents.State(), {}
        return incidents.from_json(data.get("incidents")), _accepted_from_json(
            data.get("accepted")
        )

    @callback
    def async_delay_save(
        self, state: incidents.State, accepted: dict[str, datetime]
    ) -> None:
        """Save a little later; Store also writes a pending save at stop."""
        data = _to_json(state, accepted)
        self._store.async_delay_save(lambda: data, SAVE_DELAY)

    async def async_save(
        self, state: incidents.State, accepted: dict[str, datetime]
    ) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(_to_json(state, accepted))

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


DEVICES_KEY = f"{DOMAIN}.devices"
DEVICES_VERSION = 1


@dataclass
class DeviceRecords:
    """What is kept per main device registry id (#44).

    `known` holds every device seen so far; `offline_since` the start of an
    outage, so a restart does not reset it; `unwatched` since when nobody looks
    at it, because `offline` is off or the device is left out (#216); `new` the
    devices not confirmed.
    `dropouts` are the moments of the last 3 hours and `dropouts_since` the
    start of a running `dropouts` problem; `dropouts_over` the start and the
    last dropout of one that ended by itself, for the page until 24 hours
    after that dropout (ADR-0014 section 5); `access_point` the registry id of
    the access point last named by the device's network client, which loses
    the name while it is offline (#46). `battery` is the last `battery` result
    that had a value, so a device that died with a low battery keeps it over a
    restart; `fault_since` the start of the problem state of each fault
    sensor, by entity registry id (#48). `values` is the start of each step
    that holds of a value check, by the registry id of its sensor or the key
    of an own check, so a running waiting time survives a restart (#54).
    `reports` is the latest report of the sensors of a `not_reported` check,
    by its key, so that a reload or a restart does not end its problem (#60).
    `connected_since` is since when each connection sensor has been `on`, by
    its entity registry id: its check is there after 7 days (#98).
    `members` are the registry ids of the group of a device with more than
    one, so that its main entry stays and what is kept moves along when the
    main entry goes; `names` the check name of each fault and value sensor by
    its registry id, so that a name stays (#59).
    `first_run` is True when nothing was stored yet.
    """

    known: set[str] = field(default_factory=set)
    offline_since: dict[str, datetime] = field(default_factory=dict)
    unwatched: dict[str, datetime] = field(default_factory=dict)
    new: set[str] = field(default_factory=set)
    dropouts: dict[str, list[datetime]] = field(default_factory=dict)
    dropouts_since: dict[str, datetime] = field(default_factory=dict)
    dropouts_over: dict[str, tuple[datetime, datetime]] = field(default_factory=dict)
    access_point: dict[str, str] = field(default_factory=dict)
    battery: dict[str, CheckResult] = field(default_factory=dict)
    fault_since: dict[str, dict[str, datetime]] = field(default_factory=dict)
    values: dict[str, dict[Level, datetime]] = field(default_factory=dict)
    reports: dict[str, datetime] = field(default_factory=dict)
    connected_since: dict[str, datetime] = field(default_factory=dict)
    members: dict[str, set[str]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    first_run: bool = False

    def mains(self) -> dict[str, set[str]]:
        """Every known main id with the registry ids of its group."""
        return {d: self.members.get(d, {d}) for d in self.known}

    def move(self, old: str, new: str) -> None:
        """What is kept of a main entry is now that of another (#59).

        The device is the same, so it is new only when it was.
        """
        if old in self.new:
            self.new.add(new)
        self.new.discard(old)
        self.known.discard(old)
        self.known.add(new)
        for kept in (
            self.offline_since,
            self.unwatched,
            self.dropouts,
            self.dropouts_since,
            self.dropouts_over,
            self.access_point,
            self.battery,
            self.fault_since,
            self.members,
        ):
            if old in kept:
                value = kept.pop(old)
                kept.setdefault(new, value)  # type: ignore[arg-type]
        for device_id, access_point in self.access_point.items():
            if access_point == old:
                self.access_point[device_id] = new

    def to_json(self) -> dict[str, Any]:
        devices: dict[str, dict[str, Any]] = {}
        for device_id in sorted(self.known):
            record: dict[str, Any] = {}
            if (since := self.offline_since.get(device_id)) is not None:
                record["offline_since"] = since.isoformat()
            if (since := self.unwatched.get(device_id)) is not None:
                record["unwatched"] = since.isoformat()
            if device_id in self.new:
                record["new"] = True
            if moments := self.dropouts.get(device_id):
                record["dropouts"] = [m.isoformat() for m in moments]
            if (since := self.dropouts_since.get(device_id)) is not None:
                record["dropouts_since"] = since.isoformat()
            if (over := self.dropouts_over.get(device_id)) is not None:
                record["dropouts_over"] = {
                    "since": over[0].isoformat(),
                    "last": over[1].isoformat(),
                }
            if (access_point := self.access_point.get(device_id)) is not None:
                record["access_point"] = access_point
            if (battery := self.battery.get(device_id)) is not None:
                record["battery"] = {
                    "level": None if battery.level is None else battery.level.value,
                    "value": battery.value,
                }
            if faults := self.fault_since.get(device_id):
                record["fault_since"] = {
                    registry_id: since.isoformat()
                    for registry_id, since in sorted(faults.items())
                }
            if members := self.members.get(device_id):
                record["members"] = sorted(members)
            devices[device_id] = record
        data: dict[str, Any] = {"devices": devices}
        if self.values:
            data["values"] = {
                ref: {level.value: since.isoformat() for level, since in starts.items()}
                for ref, starts in sorted(self.values.items())
            }
        if self.reports:
            data["reports"] = {
                key: last.isoformat() for key, last in sorted(self.reports.items())
            }
        if self.connected_since:
            data["connected_since"] = {
                ref: since.isoformat()
                for ref, since in sorted(self.connected_since.items())
            }
        if self.names:
            data["names"] = dict(sorted(self.names.items()))
        return data


class DeviceStore:
    """Load and save `.storage/dead_parrot.devices`."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, DEVICES_VERSION, DEVICES_KEY)

    async def async_load(self) -> DeviceRecords:
        """The stored records; anything unreadable counts as a first run."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            _LOGGER.warning("Stored devices are unreadable, starting empty: %s", err)
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("devices"), dict):
            return DeviceRecords(first_run=True)
        records = DeviceRecords()
        for device_id, record in data["devices"].items():
            device_id = str(device_id)
            records.known.add(device_id)
            if not isinstance(record, dict):
                continue
            if record.get("new") is True:
                records.new.add(device_id)
            if (since := _moment(record.get("offline_since"))) is not None:
                records.offline_since[device_id] = since
            if (since := _moment(record.get("unwatched"))) is not None:
                records.unwatched[device_id] = since
            moments = record.get("dropouts")
            if isinstance(moments, list) and (
                kept := [m for m in map(_moment, moments) if m is not None]
            ):
                records.dropouts[device_id] = kept
            if (since := _moment(record.get("dropouts_since"))) is not None:
                records.dropouts_since[device_id] = since
            over = record.get("dropouts_over")
            if isinstance(over, dict) and (
                (since := _moment(over.get("since"))) is not None
                and (last := _moment(over.get("last"))) is not None
            ):
                records.dropouts_over[device_id] = (since, last)
            if isinstance(access_point := record.get("access_point"), str):
                records.access_point[device_id] = access_point
            if (battery := _battery(record.get("battery"))) is not None:
                records.battery[device_id] = battery
            faults = record.get("fault_since")
            if isinstance(faults, dict) and (
                kept := {
                    str(registry_id): since
                    for registry_id, value in faults.items()
                    if (since := _moment(value)) is not None
                }
            ):
                records.fault_since[device_id] = kept
            members = record.get("members")
            if isinstance(members, list) and all(isinstance(m, str) for m in members):
                records.members[device_id] = set(members)
        values = data.get("values")
        for ref, starts in values.items() if isinstance(values, dict) else ():
            if isinstance(starts, dict) and (kept := _starts(starts)):
                records.values[str(ref)] = kept
        reports = data.get("reports")
        for key, last in reports.items() if isinstance(reports, dict) else ():
            if (moment := _moment(last)) is not None:
                records.reports[str(key)] = moment
        connected = data.get("connected_since")
        for ref, since in connected.items() if isinstance(connected, dict) else ():
            if (moment := _moment(since)) is not None:
                records.connected_since[str(ref)] = moment
        names = data.get("names")
        for registry_id, name in names.items() if isinstance(names, dict) else ():
            if isinstance(name, str):
                records.names[str(registry_id)] = name
        return records

    @callback
    def async_delay_save(self, records: DeviceRecords) -> None:
        """Save a little later; Store also writes a pending save at stop."""
        data = records.to_json()
        self._store.async_delay_save(lambda: data, SAVE_DELAY)

    async def async_save(self, records: DeviceRecords) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(records.to_json())

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


SETTINGS_KEY = f"{DOMAIN}.settings"
SETTINGS_VERSION = 1


class SettingsStore:
    """Load and save `.storage/dead_parrot.settings` (#50)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, SETTINGS_VERSION, SETTINGS_KEY
        )

    async def async_load(self) -> settings.Settings:
        """The stored settings; unreadable parts are dropped one by one."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            _LOGGER.warning("Stored settings are unreadable, starting empty: %s", err)
            data = None
        return settings.from_json(data)

    @callback
    def async_delay_save(self, value: settings.Settings) -> None:
        """Save a little later; Store also writes a pending save at stop."""
        data = value.to_json()
        self._store.async_delay_save(lambda: data, SAVE_DELAY)

    async def async_save(self, value: settings.Settings) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(value.to_json())

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


BATTERIES_KEY = f"{DOMAIN}.batteries"
BATTERIES_VERSION = 1


class BatteryStore:
    """Load and save `.storage/dead_parrot.batteries`: type, quantity, note
    and every change of each device's battery (#74)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, BATTERIES_VERSION, BATTERIES_KEY
        )

    async def async_load(self) -> batteries.Batteries:
        """The stored data; unreadable parts are dropped one by one."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            _LOGGER.warning("Stored batteries are unreadable, starting empty: %s", err)
            data = None
        return batteries.from_json(data)

    @callback
    def async_delay_save(self, value: batteries.Batteries) -> None:
        """Save a little later; Store also writes a pending save at stop."""
        data = value.to_json()
        self._store.async_delay_save(lambda: data, SAVE_DELAY)

    async def async_save(self, value: batteries.Batteries) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(value.to_json())

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


MESSAGES_KEY = f"{DOMAIN}.messages"
MESSAGES_VERSION = 1


class MessagesStore:
    """Load and save `.storage/dead_parrot.messages`: what was sent (#52)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, MESSAGES_VERSION, MESSAGES_KEY
        )

    async def async_load(self) -> messages.State:
        """What was sent; unreadable parts are dropped one by one."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            _LOGGER.warning("Stored messages are unreadable, starting empty: %s", err)
            data = None
        return messages.from_json(data)

    @callback
    def async_delay_save(self, value: messages.State) -> None:
        """Save a little later; Store also writes a pending save at stop."""
        data = messages.to_json(value)
        self._store.async_delay_save(lambda: data, SAVE_DELAY)

    async def async_save(self, value: messages.State) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(messages.to_json(value))

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


UPDATES_KEY = f"{DOMAIN}.updates"
UPDATES_VERSION = 1


@dataclass
class UpdateRecords:
    """`seen` is the moment each model and version was first seen offered,
    by `updates.seen_key` (ADR-0013 section 3); `running` the install handed
    out, `queue` its stop and the failed attempts per entity (section 9)."""

    seen: dict[str, datetime] = field(default_factory=dict)
    running: updates.Run | None = None
    queue: updates.Queue = field(default_factory=updates.Queue)

    def to_json(self) -> dict[str, Any]:
        run, stop = self.running, self.queue.stop
        return {
            "seen": {k: at.isoformat() for k, at in sorted(self.seen.items())},
            "running": None
            if run is None
            else {
                "entity_id": run.entity_id,
                "installed": run.installed,
                "latest": run.latest,
                "started": run.started.isoformat(),
                "limit": run.limit.total_seconds(),
            },
            "stop": None
            if stop is None
            else {
                "entity_id": stop.entity_id,
                "version": stop.version,
                "reason": stop.reason,
                "at": stop.at.isoformat(),
            },
            "failures": {
                k: {
                    "version": f.version,
                    "count": f.count,
                    "last": f.last.isoformat(),
                    "first": None if f.first is None else f.first.isoformat(),
                }
                for k, f in sorted(self.queue.failures.items())
            },
        }


def _run(value: Any) -> updates.Run | None:
    if not isinstance(value, dict):
        return None
    started = _moment(value.get("started"))
    limit = value.get("limit")
    texts = [value.get(k) for k in ("entity_id", "installed", "latest")]
    if (
        started is None
        or isinstance(limit, bool)
        or not isinstance(limit, int | float)
        or limit <= 0
        or not all(isinstance(t, str) for t in texts)
    ):
        return None
    return updates.Run(*texts, started, timedelta(seconds=limit))


def _stop(value: Any) -> updates.Stop | None:
    if not isinstance(value, dict):
        return None
    at = _moment(value.get("at"))
    texts = [value.get(k) for k in ("entity_id", "version", "reason")]
    if at is None or not all(isinstance(t, str) for t in texts):
        return None
    return updates.Stop(*texts, at)


def _failures(value: Any) -> dict[str, updates.Failures]:
    found: dict[str, updates.Failures] = {}
    for key, item in value.items() if isinstance(value, dict) else ():
        if not isinstance(item, dict):
            continue
        last = _moment(item.get("last"))
        version, count = item.get("version"), item.get("count")
        if (
            last is not None
            and isinstance(version, str)
            and isinstance(count, int)
            and not isinstance(count, bool)
            and count > 0
        ):
            found[str(key)] = updates.Failures(
                version, count, last, _moment(item.get("first"))
            )
    return found


class UpdatesStore:
    """Load and save `.storage/dead_parrot.updates` (ADR-0013 section 9)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, UPDATES_VERSION, UPDATES_KEY)

    async def async_load(self) -> UpdateRecords:
        """The stored records; unreadable parts are dropped one by one."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            _LOGGER.warning("Stored updates are unreadable, starting empty: %s", err)
            data = None
        records = UpdateRecords()
        if not isinstance(data, dict):
            return records
        seen = data.get("seen")
        for key, value in seen.items() if isinstance(seen, dict) else ():
            if (moment := _moment(value)) is not None:
                records.seen[str(key)] = moment
        records.running = _run(data.get("running"))
        records.queue = updates.Queue(
            _stop(data.get("stop")), _failures(data.get("failures"))
        )
        return records

    @callback
    def async_delay_save(self, records: UpdateRecords) -> None:
        """Save a little later, read when it is written, so a burst of
        changes makes one write; Store also writes a pending save at stop."""
        self._store.async_delay_save(records.to_json, SAVE_DELAY)

    async def async_save(self, records: UpdateRecords) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(records.to_json())

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


def _moment(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        moment = None
    if moment is None or moment.tzinfo is None:
        _LOGGER.warning("Dropping an unreadable moment")
        return None
    return moment


def _starts(value: dict[Any, Any]) -> dict[Level, datetime]:
    """The stored start of each step of a value check, by level."""
    starts = {}
    for level, since in value.items():
        try:
            found = Level(level)
        except ValueError:
            _LOGGER.warning("Dropping an unreadable level")
            continue
        if (moment := _moment(since)) is not None:
            starts[found] = moment
    return starts


def _battery(value: Any) -> CheckResult | None:
    """The last `battery` result as stored; None when unreadable."""
    if not isinstance(value, dict):
        return None
    number = value.get("value")
    if number is not None and (
        isinstance(number, bool) or not isinstance(number, int | float)
    ):
        return None
    try:
        level = None if value.get("level") is None else Level(value["level"])
    except ValueError:
        return None
    if level is None:
        return CheckResult(Answer.OK, value=number)
    return CheckResult(Answer.PROBLEM, level, battery.LOW, number)


def _to_json(state: incidents.State, accepted: dict[str, datetime]) -> dict[str, Any]:
    return {
        "incidents": incidents.to_json(state),
        "accepted": {d: t.isoformat() for d, t in accepted.items()},
    }


def _accepted_from_json(data: Any) -> dict[str, datetime]:
    if not isinstance(data, dict):
        return {}
    accepted: dict[str, datetime] = {}
    for device, value in data.items():
        try:
            moment = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            moment = None
        if moment is None or moment.tzinfo is None:
            _LOGGER.warning("Dropping an unreadable accepted moment")
            continue
        accepted[str(device)] = moment
    return accepted
