"""Turn device problems into incidents: open, group, close, accept.

Pure Python on purpose: nothing here imports Home Assistant, so the rules are
tested without a running instance. All numbers come from ADR-0003 and
ADR-0004.

The caller reports a status for every device on each check. For a device with
an open problem it reports `normal` only when the current value is back
within half of the limit (`baseline.is_recovered`); the hour of ADR-0003 is
counted here. A device missing from the input has been removed and leaves its
incident.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

# ADR-0004: 5 or more devices of one radio within 24 hours are one incident.
SHARED_MIN_DEVICES = 5
SHARED_WINDOW = timedelta(hours=24)
# ADR-0004: `grown` is announced at most once per hour.
GROWN_INTERVAL = timedelta(hours=1)
# ADR-0003: recovered after one hour within half of the limit.
RECOVERY_TIME = timedelta(hours=1)
# ADR-0004: open for 14 days is still listed, but no longer a warning.
ONGOING_AFTER = timedelta(days=14)

STORAGE_VERSION = 1

# Device statuses (input). `normal`, `weaker` and `learning` match baseline.py.
NORMAL = "normal"
WEAKER = "weaker"
GONE = "gone"
LEARNING = "learning"
PROBLEM_KINDS = frozenset({WEAKER, GONE})

# Steps (output), each announced once.
OPENED = "opened"
GROWN = "grown"
CLOSED = "closed"
ACCEPTED = "accepted"


@dataclass(frozen=True, slots=True)
class Device:
    """What the caller knows about one device on this check."""

    radio: str
    status: str


@dataclass(slots=True)
class Member:
    """One device's problem inside an incident."""

    kind: str
    start: datetime
    end: datetime | None = None
    normal_since: datetime | None = None


@dataclass(slots=True)
class Incident:
    """Devices of one radio that went bad together, or a single device."""

    id: str
    radio: str
    start: datetime
    shared: bool = False
    end: datetime | None = None
    last_joined: datetime | None = None
    last_grown: datetime | None = None
    grown_pending: bool = False
    members: dict[str, Member] = field(default_factory=dict)

    def open_devices(self) -> list[str]:
        """Devices whose problem has not ended."""
        return [d for d, m in self.members.items() if m.end is None]

    def is_ongoing(self, now: datetime) -> bool:
        """Open for 14 days: still listed, no longer a warning (ADR-0004)."""
        return self.end is None and now - self.start >= ONGOING_AFTER

    def snapshot(self) -> Incident:
        """An independent copy, so a step does not change with the state."""
        return replace(
            self, members={d: replace(m) for d, m in self.members.items()}
        )


@dataclass(frozen=True, slots=True)
class Step:
    """Something to announce. `merged` lists incidents folded into this one."""

    kind: str
    incident: Incident
    merged: tuple[str, ...] = ()


@dataclass(slots=True)
class State:
    """Open incidents only; a closed one leaves with its last step."""

    incidents: list[Incident] = field(default_factory=list)
    next_id: int = 1

    def open_problem(self, device: str) -> Incident | None:
        """The incident in which `device` still has an open problem."""
        for incident in self.incidents:
            member = incident.members.get(device)
            if member is not None and member.end is None:
                return incident
        return None

    def warnings(self, now: datetime) -> list[Incident]:
        """Open incidents that are not ongoing."""
        return [i for i in self.incidents if not i.is_ongoing(now)]

    def _new_id(self) -> str:
        new = str(self.next_id)
        self.next_id += 1
        return new

    def _find(self, incident_id: str) -> Incident | None:
        return next((i for i in self.incidents if i.id == incident_id), None)


def update(
    state: State,
    now: datetime,
    devices: Mapping[str, Device],
    shared_min: int = SHARED_MIN_DEVICES,
) -> list[Step]:
    """Apply one check to `state` in place and return the steps to announce.

    `shared_min` is the number of devices that make a shared incident.
    """
    steps: list[Step] = []
    touched: set[str] = set()

    new_by_radio: dict[str, list[tuple[str, str]]] = {}
    for device_id in sorted(devices):
        info = devices[device_id]
        incident = state.open_problem(device_id)
        if incident is None:
            if info.status in PROBLEM_KINDS:
                new_by_radio.setdefault(info.radio, []).append(
                    (device_id, info.status)
                )
            continue
        member = incident.members[device_id]
        if info.status in PROBLEM_KINDS:
            member.kind = info.status
            member.normal_since = None
        elif info.status == NORMAL:
            if member.normal_since is None:
                member.normal_since = now
            if now - member.normal_since >= RECOVERY_TIME:
                member.end = now
                touched.add(incident.id)
        # `learning` says nothing about the problem; leave it as it is.

    for incident in state.incidents:
        for device_id, member in incident.members.items():
            if member.end is None and device_id not in devices:
                member.end = now
                touched.add(incident.id)

    for incident in list(state.incidents):
        if incident.id in touched and not incident.open_devices():
            steps.append(_close(state, incident, now, CLOSED))

    for radio in sorted(new_by_radio):
        steps.extend(_place(state, now, radio, new_by_radio[radio], shared_min))

    # A join that came too soon after the last `grown` is announced later.
    for incident in state.incidents:
        if incident.grown_pending and _may_grow(incident, now):
            steps.append(_grow(incident, now))
    return steps


def _may_grow(incident: Incident, now: datetime) -> bool:
    return (
        incident.last_grown is None or now - incident.last_grown >= GROWN_INTERVAL
    )


def _grow(incident: Incident, now: datetime, merged: tuple[str, ...] = ()) -> Step:
    incident.last_grown = now
    incident.grown_pending = False
    return Step(GROWN, incident.snapshot(), merged)


def _close(state: State, incident: Incident, now: datetime, kind: str) -> Step:
    incident.end = now
    for member in incident.members.values():
        if member.end is None:
            member.end = now
    state.incidents.remove(incident)
    return Step(kind, incident.snapshot())


def _place(
    state: State,
    now: datetime,
    radio: str,
    new: list[tuple[str, str]],
    shared_min: int,
) -> list[Step]:
    """Put devices whose problem began now into an incident (ADR-0004)."""
    shared = next(
        (
            i
            for i in state.incidents
            if i.shared
            and i.radio == radio
            and i.last_joined is not None
            and now - i.last_joined <= SHARED_WINDOW
        ),
        None,
    )
    if shared is not None:
        _join(shared, now, new)
        return [_grow(shared, now)] if _may_grow(shared, now) else []

    recent = sorted(
        (
            i
            for i in state.incidents
            if not i.shared
            and i.radio == radio
            and now - i.start <= SHARED_WINDOW
        ),
        key=lambda i: i.start,
    )
    if len(recent) + len(new) < shared_min:
        steps = []
        for device_id, kind in new:
            incident = Incident(state._new_id(), radio, now, last_joined=now)
            incident.members[device_id] = Member(kind, now)
            state.incidents.append(incident)
            steps.append(Step(OPENED, incident.snapshot()))
        return steps

    if not recent:
        # `opened` starts the hour in which no `grown` follows.
        incident = Incident(state._new_id(), radio, now, shared=True, last_grown=now)
        _join(incident, now, new)
        incident.grown_pending = False
        state.incidents.append(incident)
        return [Step(OPENED, incident.snapshot())]

    # The fifth device arrived: the single incidents merge into the earliest,
    # which keeps its start.
    target, rest = recent[0], recent[1:]
    target.shared = True
    for other in rest:
        target.members.update(other.members)
        state.incidents.remove(other)
    _join(target, now, new)
    return [_grow(target, now, tuple(o.id for o in rest))]


def _join(incident: Incident, now: datetime, new: list[tuple[str, str]]) -> None:
    for device_id, kind in new:
        incident.members[device_id] = Member(kind, now)
    incident.last_joined = now
    incident.grown_pending = True


def accept_incident(
    state: State, incident_id: str, now: datetime
) -> tuple[list[Step], dict[str, datetime]]:
    """Accept a whole incident: "this is normal now" (ADR-0003).

    Returns the step and, per device, the moment from which its history
    counts again.
    """
    incident = state._find(incident_id)
    if incident is None:
        return [], {}
    restart = {d: now for d in incident.open_devices()}
    return [_close(state, incident, now, ACCEPTED)], restart


def accept_device(
    state: State, device_id: str, now: datetime
) -> tuple[list[Step], dict[str, datetime]]:
    """Accept one device; its incident closes when no other device is left."""
    incident = state.open_problem(device_id)
    if incident is None:
        return [], {}
    if incident.open_devices() == [device_id]:
        return [_close(state, incident, now, ACCEPTED)], {device_id: now}
    incident.members[device_id].end = now
    return [], {device_id: now}


def _time(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _parse_time(value: Any) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("time must be a string")
    moment = datetime.fromisoformat(value)
    # Compared with aware times later on, a naive one would stop every check.
    if moment.tzinfo is None:
        raise ValueError("time without a time zone")
    return moment


def to_json(state: State) -> dict[str, Any]:
    """Plain JSON data with a version number."""
    return {
        "version": STORAGE_VERSION,
        "next_id": state.next_id,
        "incidents": [
            {
                "id": i.id,
                "radio": i.radio,
                "start": _time(i.start),
                "shared": i.shared,
                "last_joined": _time(i.last_joined),
                "last_grown": _time(i.last_grown),
                "grown_pending": i.grown_pending,
                "members": {
                    d: {
                        "kind": m.kind,
                        "start": _time(m.start),
                        "end": _time(m.end),
                        "normal_since": _time(m.normal_since),
                    }
                    for d, m in i.members.items()
                },
            }
            for i in state.incidents
        ],
    }


def from_json(data: Any) -> State:
    """Read `to_json` output; unknown or broken data gives an empty state, a
    broken incident is left out (#63)."""
    if data is None:
        return State()
    try:
        if data["version"] != STORAGE_VERSION:
            raise ValueError(f"unknown version {data['version']!r}")
        state = State(next_id=int(data["next_id"]))
        stored = data["incidents"]
        if not isinstance(stored, list):
            raise TypeError("incidents must be a list")
    except _UNREADABLE as err:
        _LOGGER.warning("Stored incidents are unreadable, starting empty: %s", err)
        return State()
    for raw in stored:
        try:
            state.incidents.append(_incident_from_json(raw))
        except _UNREADABLE as err:
            _LOGGER.warning("Dropping an unreadable stored incident: %s", err)
    return state


_UNREADABLE = (KeyError, TypeError, ValueError, AttributeError)


def _incident_from_json(raw: Any) -> Incident:
    start = _parse_time(raw["start"])
    if start is None:
        raise ValueError("incident without start")
    incident = Incident(
        id=str(raw["id"]),
        radio=str(raw["radio"]),
        start=start,
        shared=bool(raw["shared"]),
        last_joined=_parse_time(raw["last_joined"]),
        last_grown=_parse_time(raw["last_grown"]),
        grown_pending=bool(raw["grown_pending"]),
    )
    for device_id, m in raw["members"].items():
        kind = m["kind"]
        member_start = _parse_time(m["start"])
        if kind not in PROBLEM_KINDS or member_start is None:
            raise ValueError(f"broken member {device_id!r}")
        incident.members[str(device_id)] = Member(
            kind,
            member_start,
            _parse_time(m["end"]),
            _parse_time(m["normal_since"]),
        )
    if not incident.open_devices():
        raise ValueError(f"incident {incident.id!r} has no open device")
    return incident
