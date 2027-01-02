"""The rules for updates of devices, one after the other (ADR-0013).

Pure Python on purpose: nothing here imports Home Assistant, so the rules are
tested without a running instance. Reading the update entities, storing and the
actions come later; this module only decides.

- `why_not` says why an open update cannot be automatic (section 2).
- `seen_key`, `record_seen`, `is_due` and `order` are sections 3 and 4.
- `judge` tells a running install from a finished, failed or stuck one, and
  `Queue` stops and restarts the line (section 5).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .defaults import Kind, update_limit

# Reasons an update is not automatic, in the order they are tried.
INTEGRATION = "integration"
HANGS_ON_IT = "hangs_on_it"
KIND = "kind"
CANNOT_INSTALL = "cannot_install"
UPDATES_ITSELF = "updates_itself"
BETA = "beta"
NOT_NEWER = "not_newer"

# Entity domains of a device that must not fail (section 2).
NEVER_DOMAINS = frozenset({"lock", "valve", "climate", "water_heater"})
NEVER_COVER_CLASSES = frozenset({"garage", "gate", "door"})

BETA_TRANSLATION_KEY = "beta_firmware"

# Judgements of a running install (section 5).
RUNNING = "running"
FINISHED = "finished"
FAILED = "failed"
STUCK = "stuck"
NOT_BACK = "not_back"
HANGS = "hangs"
_AWAY = "away"
_BUSY = "busy"

FINISHED_AFTER = timedelta(minutes=5)
FAILED_AFTER = timedelta(minutes=15)
RETRY_AFTER = timedelta(hours=24)
# An install started by hand holds the next one back this long at most
# (section 4).
BY_HAND = timedelta(hours=12)
MAX_ATTEMPTS = 3
KEEP_SEEN = timedelta(days=365)


@dataclass(frozen=True, slots=True)
class OpenUpdate:
    """An update entity that says `on`, with what the rules need to know.

    `entity_id` is the entity registry id, `never` the `(domain, device class)`
    of every registry entry of the device, its helpers, disabled entries and
    child devices included, with the class the user chose else the
    integration's.
    """

    entity_id: str
    name: str
    installed: str
    latest: str
    integration: str
    device_id: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    translation_key: str | None = None
    identifiers: frozenset[tuple[str, str]] = frozenset()
    hangs_on_it: bool = False
    never: frozenset[tuple[str, str | None]] = frozenset()
    can_install: bool = True
    auto_update: bool = False


_BETA_WORD = re.compile(r"^\d*(alpha|beta|rc|dev|pre|nightly)\d*$")
_BETA_SHORT = re.compile(r"^\d+(a|b|rc)\d+$")
_DOTTED = re.compile(r"^v?(\d+(?:\.\d+)+)")


def is_beta(version: str, translation_key: str | None = None) -> bool:
    """A version called alpha, beta, rc, dev, pre or nightly, also as `0b1`;
    a commit hash such as `gcb84623` is not one."""
    if translation_key == BETA_TRANSLATION_KEY:
        return True
    tokens = re.split(r"[^a-z0-9]+", version.lower())
    return any(_BETA_WORD.match(t) or _BETA_SHORT.match(t) for t in tokens if t)


def _dotted(version: str) -> tuple[int, ...] | None:
    found = _DOTTED.match(version.strip().lower())
    return tuple(int(p) for p in found.group(1).split(".")) if found else None


def is_not_newer(latest: str, installed: str) -> bool:
    """The offered dotted number is lower than the installed one.

    Home Assistant says `on` when it cannot compare two versions. Without a
    dotted number on both sides (whole numbers, dates), and when the numbers
    are equal (`1.0 (123)` against `1.0`), that stays its call.
    """
    a, b = _dotted(latest), _dotted(installed)
    if a is None or b is None:
        return False
    size = max(len(a), len(b))
    pad = (0,) * size
    return (a + pad)[:size] < (b + pad)[:size]


def _never(never: Iterable[tuple[str, str | None]]) -> bool:
    return any(
        domain in NEVER_DOMAINS
        or (domain == "cover" and device_class in NEVER_COVER_CLASSES)
        for domain, device_class in never
    )


def time_limit(update: OpenUpdate) -> timedelta | None:
    """How long an install of this device may take; None for an integration
    that is not in the table."""
    return update_limit(Kind(update.integration, identifiers=update.identifiers))


def why_not(update: OpenUpdate) -> str | None:
    """The first reason this update cannot be automatic; None when it can."""
    if time_limit(update) is None:
        return INTEGRATION
    if update.hangs_on_it:
        return HANGS_ON_IT
    if _never(update.never):
        return KIND
    if not update.can_install:
        return CANNOT_INSTALL
    if update.auto_update:
        return UPDATES_ITSELF
    if is_beta(update.latest, update.translation_key):
        return BETA
    if is_not_newer(update.latest, update.installed):
        return NOT_NEWER
    return None


# --- First seen (section 3) -------------------------------------------------


def seen_key(update: OpenUpdate) -> str:
    """Model and version of an update; the entity when there is no model."""
    who = [update.manufacturer, update.model] if update.model else [update.entity_id]
    return json.dumps([update.integration, *who, update.translation_key, update.latest])


def record_seen(
    seen: Mapping[str, datetime], offered: Iterable[OpenUpdate], now: datetime
) -> dict[str, datetime]:
    """Add what is newly offered; drop what is a year old and not offered."""
    current = {seen_key(u) for u in offered}
    kept = {
        key: at for key, at in seen.items() if key in current or now - at < KEEP_SEEN
    }
    for key in current:
        kept.setdefault(key, now)
    return kept


def due_at(first_seen: datetime, wait_days: int) -> datetime:
    """Counts from the first time seen, so a changed wait keeps that moment."""
    return first_seen + timedelta(days=wait_days)


def is_due(first_seen: datetime, wait_days: int, now: datetime) -> bool:
    return now >= due_at(first_seen, wait_days)


# --- Order (section 4) ------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Due:
    """An update that is allowed, set to automatic and has waited."""

    update: OpenUpdate
    limit: timedelta
    due_at: datetime


def order(due: Iterable[Due]) -> list[Due]:
    """The shorter time limit first, then due the longest, then by name."""
    return sorted(due, key=lambda d: (d.limit, d.due_at, d.update.name))


IDLE = "idle"
WAITING = "waiting"
DUE = "due"
STOPPED = "stopped"
STATES = (IDLE, WAITING, DUE, RUNNING, STOPPED)


@dataclass(frozen=True, slots=True)
class Candidate:
    """An update that is allowed and set to automatic, with the moment it has
    waited for and whether its device has a `daily` or `critical` problem."""

    update: OpenUpdate
    limit: timedelta
    due_at: datetime | None
    problem: bool = False


@dataclass(frozen=True, slots=True)
class Plan:
    """What would be done next (section 7, the dry run).

    `ordered` are the due ones in the order of section 4, the first is the next
    one; `waiting` are the others, soonest first: not waited yet, not seen yet,
    or passed over because of a problem.
    """

    ordered: tuple[Due, ...] = ()
    waiting: tuple[Candidate, ...] = ()

    @property
    def state(self) -> str:
        if self.ordered:
            return DUE
        return WAITING if self.waiting else IDLE


def plan(candidates: Iterable[Candidate], now: datetime) -> Plan:
    """Split the candidates into due (ordered) and waiting. A device with a
    problem waits until it is over and does not hold back the others."""
    due: list[Due] = []
    waiting: list[Candidate] = []
    for c in candidates:
        if c.due_at is not None and not c.problem and now >= c.due_at:
            due.append(Due(c.update, c.limit, c.due_at))
        else:
            waiting.append(c)
    waiting.sort(
        key=lambda c: (
            c.due_at is None,
            c.due_at or now,
            c.update.name,
            c.update.entity_id,
        )
    )
    return Plan(tuple(order(due)), tuple(waiting))


# --- A running install (section 5) ------------------------------------------


@dataclass(frozen=True, slots=True)
class Run:
    """An install that was handed out: the entity, the version it was on and
    the one it was offered."""

    entity_id: str
    installed: str
    latest: str
    started: datetime
    limit: timedelta


@dataclass(frozen=True, slots=True)
class Sample:
    """What the entities said at `at`, until the next sample.

    `there` is whether the device is not offline; `offered` is the latest
    version while an update is still offered, else None.
    """

    at: datetime
    there: bool
    in_progress: bool
    installed: str
    offered: str | None


@dataclass(frozen=True, slots=True)
class Judgement:
    state: str
    reason: str | None = None


def _phase(sample: Sample, before: str) -> str:
    if not sample.there:
        return _AWAY
    if sample.in_progress:
        return _BUSY
    if sample.installed != before or sample.offered is None:
        return FINISHED
    return FAILED


def judge(run: Run, samples: Sequence[Sample], now: datetime) -> Judgement:
    """Judge a running install from its time line, oldest sample first.

    Finished: the device is there, not in progress, and has another version or
    is offered none, for 5 minutes. Failed: there, not in progress and still
    offered with the old version, for 15 minutes. Neither within the time limit:
    stuck, as `not_back` when the device is gone, as `hangs` when it still says
    `in_progress`. A stuck install is still judged and can end either way.
    """
    if not samples:
        return Judgement(RUNNING)
    phase = _phase(samples[-1], run.installed)
    since = samples[-1].at
    for sample in reversed(samples[:-1]):
        if _phase(sample, run.installed) != phase:
            break
        since = sample.at
    held = now - since
    if phase == FINISHED and held >= FINISHED_AFTER:
        return Judgement(FINISHED)
    if phase == FAILED and held >= FAILED_AFTER:
        return Judgement(FAILED, FAILED)
    if now - run.started > run.limit:
        if phase == _AWAY:
            return Judgement(STUCK, NOT_BACK)
        if phase == _BUSY:
            return Judgement(STUCK, HANGS)
    return Judgement(RUNNING)


# --- The queue (section 5) --------------------------------------------------


@dataclass(frozen=True, slots=True)
class Failures:
    """Attempts in a row that failed with one version; `first` is the moment
    the first of them was judged failed, None when stored before it was kept."""

    version: str
    count: int
    last: datetime
    first: datetime | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class Stop:
    """Why nothing else starts: `failed`, `not_back` or `hangs`."""

    entity_id: str
    version: str
    reason: str
    at: datetime


@dataclass(frozen=True, slots=True)
class Offer:
    """What is known now of an entity: the version offered (None when nothing
    is, or it is skipped) and whether it is set to *Automatic*. Not `known`
    while the entity says nothing, e.g. `unavailable` while the device
    restarts: that is no sign the owner did something."""

    latest: str | None
    automatic: bool
    known: bool = True


@dataclass(frozen=True, slots=True)
class Queue:
    stop: Stop | None = None
    failures: Mapping[str, Failures] = field(default_factory=dict)

    def attempts(self, entity_id: str, version: str) -> int:
        f = self.failures.get(entity_id)
        return f.count if f is not None and f.version == version else 0

    def exhausted(self, entity_id: str, version: str) -> bool:
        """Three attempts in a row with this version: never again with it."""
        return self.attempts(entity_id, version) >= MAX_ATTEMPTS

    def settle(self, run: Run, judgement: Judgement, now: datetime) -> Queue:
        """Take in the judgement of a running install."""
        if judgement.state == FINISHED:
            failures = {k: v for k, v in self.failures.items() if k != run.entity_id}
            mine = self.stop is not None and self.stop.entity_id == run.entity_id
            return Queue(None if mine else self.stop, failures)
        if judgement.state == STUCK:
            stop = Stop(run.entity_id, run.latest, judgement.reason or HANGS, now)
            return replace(self, stop=stop)
        if judgement.state == FAILED:
            count = self.attempts(run.entity_id, run.latest) + 1
            before = self.failures.get(run.entity_id)
            first = now
            if count > 1 and before is not None:
                first = before.first or before.last
            failures = {
                **self.failures,
                run.entity_id: Failures(run.latest, count, now, first),
            }
            return Queue(Stop(run.entity_id, run.latest, FAILED, now), failures)
        return self

    def refresh(self, offers: Mapping[str, Offer]) -> Queue:
        """End what the owner or the device ended.

        A stop ends when the entity is gone (removed, disabled, left out),
        nothing is offered any more (installed by hand, skipped, or the device
        has it), another version is offered, or it is set to *Manual*. The
        count of an entity starts again when it is gone or offered another
        version; a *Manual* one keeps it until `reset`. An entity that says
        nothing keeps both, unless it is *Manual*.
        """
        failures = {
            k: f
            for k, f in self.failures.items()
            if (o := offers.get(k)) is not None
            and (not o.known or o.latest == f.version)
        }
        stop = self.stop
        if stop is not None:
            offer = offers.get(stop.entity_id)
            if (
                offer is None
                or not offer.automatic
                or (offer.known and offer.latest != stop.version)
            ):
                stop = None
        return Queue(stop, failures)

    def reset(self, entity_id: str) -> Queue:
        """Setting *Updates* anew starts the count again, and ends its stop."""
        failures = {k: v for k, v in self.failures.items() if k != entity_id}
        mine = self.stop is not None and self.stop.entity_id == entity_id
        return Queue(None if mine else self.stop, failures)

    def pick(self, ordered: Iterable[Due], now: datetime) -> Due | None:
        """The next one to hand out. While stopped only the failed device
        itself, 24 hours after its last failure and not after three."""
        for due in ordered:
            update = due.update
            if self.exhausted(update.entity_id, update.latest):
                continue
            if self.stop is None or self._retry(update, now):
                return due
        return None

    def _retry(self, update: OpenUpdate, now: datetime) -> bool:
        stop = self.stop
        f = self.failures.get(update.entity_id)
        return (
            stop is not None
            and stop.entity_id == update.entity_id
            and stop.reason == FAILED
            and f is not None
            and f.version == update.latest
            and now - f.last >= RETRY_AFTER
        )
