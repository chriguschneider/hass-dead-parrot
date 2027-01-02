"""The Home Assistant side of updates, one after the other (ADR-0013).

Builds the `OpenUpdate`s of `updates.py` from the `update` entities the watcher
already follows, and remembers when each model and version was first seen
offered (sections 2, 3 and 9). It hands out the next due update and judges it
until it is through (sections 4 and 5). It follows nothing itself: the watcher
tells it of every change of an update entity, also of one that stays `on` while
its latest version changes, of the entities of a device whose install runs,
of every change of the registries and of the minute. It only reads; the install
is never its own (ADR-0002).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.update import UpdateEntityFeature
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import settings, updates
from .checks import UPDATE
from .checks import update as update_check
from .levels import CheckResult, Level, device_level
from .store import UpdateRecords, UpdatesStore
from .updates import OpenUpdate

if TYPE_CHECKING:
    from .watcher import DeviceWatcher

# The reasons that do not depend on the version offered now: what decides
# whether a device can have the controls of *Updates* (ADR-0013 section 1).
_STATIC = frozenset({updates.INTEGRATION, updates.HANGS_ON_IT, updates.KIND})

# What an update is without a setting (ADR-0013 section 1).
MANUAL = settings.MANUAL

# Why `async_take` hands out nothing (ADR-0013 section 4).
TAKE_RUNNING = "running"
TAKE_STOPPED = "stopped"
TAKE_NOTHING_DUE = "nothing_due"
TAKE_STARTING = "starting"


@dataclass
class _Registries:
    """What the registries say, read once for a whole run through the updates."""

    hass: HomeAssistant
    dev_reg: dr.DeviceRegistry
    ent_reg: er.EntityRegistry
    # Devices by the device they hang on (`via_device_id`), all of the registry.
    hung: dict[str, set[str]] = field(default_factory=dict)
    kinds: dict[str, frozenset[tuple[str, str | None]]] = field(default_factory=dict)

    @classmethod
    def read(cls, hass: HomeAssistant) -> _Registries:
        dev_reg = dr.async_get(hass)
        found = cls(hass, dev_reg, er.async_get(hass))
        for device in dev_reg.devices:
            if device.via_device_id is not None:
                found.hung.setdefault(device.via_device_id, set()).add(device.id)
        return found

    def never(self, members: frozenset[str]) -> frozenset[tuple[str, str | None]]:
        """`(domain, device class)` of every registry entry of the device, the
        helpers', disabled ones' and child devices' included; the class is the
        one the user chose, else the integration's."""
        key = min(members)
        if (kept := self.kinds.get(key)) is not None:
            return kept
        ids = set(members)
        for member in members:
            ids.update(
                c.id for c in dr.async_entries_for_parent_device(self.dev_reg, member)
            )
        found = frozenset(
            (entry.domain, entry.device_class or entry.original_device_class)
            for device_id in ids
            for entry in er.async_entries_for_device(
                self.ent_reg, device_id, include_disabled_entities=True
            )
        )
        self.kinds[key] = found
        return found


def _text(value: Any) -> str:
    return "" if value is None else str(value)


class Rollout:
    """First seen of every offered version, and the open updates for the rules.

    `seen` is `updates.record_seen`'s mapping; it is kept in
    `.storage/dead_parrot.updates`.
    """

    def __init__(self, hass: HomeAssistant, watcher: DeviceWatcher) -> None:
        self.hass = hass
        self._watcher = watcher
        self._store = UpdatesStore(hass)
        self._records = UpdateRecords()
        # The time line of the running install, kept in memory only.
        self._samples: list[updates.Sample] = []
        # A running install gets a fresh time limit from here: a restart that
        # took longer than the limit is no sign that it is stuck.
        self._loaded = dt_util.utcnow()
        # Installs started by hand, since when they say `in_progress`, by
        # entity id; in memory only, so a restart counts from then.
        self._by_hand: dict[str, datetime] = {}
        # Whether each entity with failed attempts was *Automatic* when last
        # looked at: set to it anew, its count starts again (section 5).
        self._was_automatic: dict[str, bool] = {}
        self._automatic: frozenset[str] = frozenset()
        self._automatic_groups: frozenset[str] = frozenset()

    @property
    def seen(self) -> dict[str, datetime]:
        return self._records.seen

    async def async_load(self) -> None:
        """Read the stored first-seen moments; never fails the setup."""
        self._records = await self._store.async_load()
        self._loaded = dt_util.utcnow()

    async def async_save_now(self) -> None:
        await self._store.async_save(self._records)

    def _members(self, device_id: str) -> frozenset[str]:
        main = self._watcher.main_of(device_id)
        device = self._watcher.devices.get(main)
        return frozenset({device_id}) if device is None else device.members

    def _open_update(
        self, entity_id: str, state: State, registries: _Registries | None
    ) -> OpenUpdate | None:
        """The update an entity offers; None when it offers none we can read.

        Without `registries` only what the key of first seen needs is read.
        """
        ent_reg = registries.ent_reg if registries else er.async_get(self.hass)
        dev_reg = registries.dev_reg if registries else dr.async_get(self.hass)
        entry = ent_reg.async_get(entity_id)
        attributes = state.attributes
        latest = attributes.get("latest_version")
        if entry is None or latest is None:
            return None
        device = None if entry.device_id is None else dev_reg.async_get(entry.device_id)
        hangs = False
        never: frozenset[tuple[str, str | None]] = frozenset()
        if registries is not None and entry.device_id is not None:
            members = self._members(entry.device_id)
            hangs = any(registries.hung.get(m, set()) - members for m in members)
            never = registries.never(members)
        features = attributes.get("supported_features") or 0
        name = None if device is None else device.name_by_user or device.name
        return OpenUpdate(
            entity_id=entry.id,
            name=name or attributes.get("friendly_name") or entity_id,
            installed=_text(attributes.get("installed_version")),
            latest=_text(latest),
            integration=entry.platform,
            device_id=None
            if entry.device_id is None
            else self._watcher.main_of(entry.device_id),
            manufacturer=None if device is None else device.manufacturer,
            model=None if device is None else device.model,
            translation_key=entry.translation_key,
            identifiers=frozenset(() if device is None else device.identifiers),
            hangs_on_it=hangs,
            never=never,
            can_install=bool(features & UpdateEntityFeature.INSTALL),
            auto_update=attributes.get("auto_update") is True,
        )

    def _entities(self) -> list[tuple[str, State]]:
        """The states of the update entities the watcher follows that exist."""
        return [
            (entity_id, state)
            for entity_id in self._watcher.update_entities
            if (state := self.hass.states.get(entity_id)) is not None
        ]

    @callback
    def open_updates(self) -> list[OpenUpdate]:
        """Every update that is offered (`on`) now, for the rules."""
        registries = _Registries.read(self.hass)
        found = (
            self._open_update(entity_id, state, registries)
            for entity_id, state in self._entities()
            if state.state == STATE_ON
        )
        return [u for u in found if u is not None]

    @callback
    def has_update(self, device_id: str) -> bool:
        """Whether the device has an update entity the watcher follows."""
        ent_reg = er.async_get(self.hass)
        main = self._watcher.main_of(device_id)
        return any(
            (entry := ent_reg.async_get(entity_id)) is not None
            and entry.device_id is not None
            and self._watcher.main_of(entry.device_id) == main
            for entity_id in self._watcher.update_entities
        )

    def _rule(self, update: OpenUpdate) -> settings.UpdateRule:
        return self._rule_of(update.device_id)

    def _rule_of(self, device_id: str | None) -> settings.UpdateRule:
        rule = self._watcher.settings.resolve(
            UPDATE,
            device_id,
            group_id=None if device_id is None else self._watcher.group_id(device_id),
        )
        return settings.update_rule(rule)

    def _mode(self, update: OpenUpdate, why: str | None) -> str:
        """`automatic` only when the settings say so and the rules of section 2
        allow it: a reason why not is a rule, no setting goes past it."""
        if why is not None:
            return MANUAL
        return self._rule(update).install

    def _has_problem(self, update: OpenUpdate) -> bool:
        """A `daily` or `critical` problem of the device (section 4)."""
        if update.device_id is None:
            return False
        level = device_level(self._watcher.results.get(update.device_id, {}).values())
        return isinstance(level, Level) and level >= Level.DAILY

    @callback
    def plan(self, now: datetime | None = None) -> updates.Plan:
        """What would be done next, from the open updates (section 7): those
        that may be automatic and are set to *Automatic*, ordered."""
        now = dt_util.utcnow() if now is None else now
        candidates = []
        for update in self.open_updates():
            if updates.why_not(update) is not None:
                continue
            rule = self._rule(update)
            if rule.install != settings.AUTOMATIC:
                continue
            first_seen = self.seen.get(updates.seen_key(update))
            limit = updates.time_limit(update)
            if limit is None:
                continue
            candidates.append(
                updates.Candidate(
                    update,
                    limit,
                    None
                    if first_seen is None
                    else updates.due_at(first_seen, rule.wait.days),
                    self._has_problem(update),
                )
            )
        return updates.plan(candidates, now)

    def _about(
        self, ref: str, installed: str | None, latest: str | None
    ) -> dict[str, Any]:
        """Device, name and entity id of an update entity, by registry id or
        entity id, with the versions given."""
        entry = er.async_get(self.hass).async_get(ref)
        entity_id = None if entry is None else entry.entity_id
        device = (
            None
            if entry is None or entry.device_id is None
            else dr.async_get(self.hass).async_get(entry.device_id)
        )
        state = None if entity_id is None else self.hass.states.get(entity_id)
        name = None if device is None else device.name_by_user or device.name
        if name is None and state is not None:
            name = state.attributes.get("friendly_name")
        return {
            "device_id": None
            if entry is None or entry.device_id is None
            else self._watcher.main_of(entry.device_id),
            "name": name or entity_id,
            "entity_id": entity_id,
            "installed_version": installed,
            "latest_version": latest,
        }

    @callback
    def next_update(self, now: datetime | None = None) -> tuple[str, dict[str, Any]]:
        """The state of `sensor.dead_parrot_next_update` and its attributes
        (section 7): the install that runs or stopped the queue, else the
        update that is next, else the one that is due soonest.

        `due` is the moment it has waited for, null before it is seen; `since`
        when it was handed out, started by hand or stopped the queue; `reason`
        why it stopped. The failed device that may be tried again is `due`.
        """
        now = dt_util.utcnow() if now is None else now
        empty: dict[str, Any] = {
            "device_id": None,
            "name": None,
            "entity_id": None,
            "installed_version": None,
            "latest_version": None,
        }
        due: datetime | None = None
        since: datetime | None = None
        reason: str | None = None
        run, stop = self._records.running, self._records.queue.stop
        by_hand = self._held_by_hand(now)
        if run is not None:
            about = self._about(run.entity_id, run.installed, run.latest)
            # A stop older than the run is of an earlier attempt.
            if (
                stop is not None
                and stop.entity_id == run.entity_id
                and stop.at >= run.started
            ):
                state, since, reason = updates.STOPPED, stop.at, stop.reason
            else:
                state, since = updates.RUNNING, run.started
        elif by_hand is not None:
            entity_id, since = by_hand
            attributes = self._attributes(entity_id)
            about = self._about(
                entity_id,
                _text(attributes.get("installed_version")) or None,
                _text(attributes.get("latest_version")) or None,
            )
            state = updates.RUNNING
        else:
            plan = self.plan(now)
            picked = self._records.queue.pick(plan.ordered, now)
            chosen: OpenUpdate | None = None
            if picked is not None:
                state, chosen, due = updates.DUE, picked.update, picked.due_at
            elif stop is not None:
                attributes = self._attributes(stop.entity_id)
                state, since, reason = updates.STOPPED, stop.at, stop.reason
                about = self._about(
                    stop.entity_id,
                    _text(attributes.get("installed_version")) or None,
                    stop.version,
                )
            elif plan.waiting:
                candidate = plan.waiting[0]
                state, chosen, due = updates.WAITING, candidate.update, candidate.due_at
            else:
                state = updates.IDLE
            if chosen is not None:
                about = self._about(chosen.entity_id, chosen.installed, chosen.latest)
                about["name"] = chosen.name
            elif state == updates.IDLE:
                about = empty
        return state, {
            **about,
            "due": None if due is None else due.isoformat(),
            "since": None if since is None else since.isoformat(),
            "reason": reason,
        }

    def _attributes(self, ref: str) -> Any:
        entry = er.async_get(self.hass).async_get(ref)
        state = self.hass.states.get(ref if entry is None else entry.entity_id)
        return {} if state is None else state.attributes

    @callback
    def listing(self) -> list[dict[str, Any]]:
        """Every open update as `get_updates` shows it (ADR-0013 section 7).

        `why` is the reason of `why_not`, None when it could be automatic.
        `due` says the update may be handed out now, `position` its place in
        the order of section 4 (1 is the next one); a device with a `daily` or
        `critical` problem is passed over and has neither.
        """
        plan = self.plan()
        positions = {d.update.entity_id: i for i, d in enumerate(plan.ordered, 1)}
        registries = _Registries.read(self.hass)
        area_reg = ar.async_get(self.hass)
        found = []
        for entity_id, state in self._entities():
            if state.state != STATE_ON:
                continue
            update = self._open_update(entity_id, state, registries)
            if update is None:
                continue
            entry = registries.ent_reg.async_get(entity_id)
            device = (
                None
                if entry is None or entry.device_id is None
                else registries.dev_reg.async_get(entry.device_id)
            )
            area_id = entry.area_id if entry is not None else None
            if area_id is None and device is not None:
                area_id = device.area_id
            area = None if area_id is None else area_reg.async_get_area(area_id)
            first_seen = self.seen.get(updates.seen_key(update))
            why = updates.why_not(update)
            found.append(
                {
                    "entity_id": entity_id,
                    "device_id": update.device_id,
                    "name": update.name,
                    "area": None if area is None else area.name,
                    "installed_version": update.installed,
                    "latest_version": update.latest,
                    "first_seen": None
                    if first_seen is None
                    else first_seen.isoformat(),
                    "mode": self._mode(update, why),
                    "why": why,
                    "due": update.entity_id in positions,
                    "position": positions.get(update.entity_id),
                }
            )
        found.sort(key=lambda u: (u["name"], u["entity_id"]))
        return found

    def _static_reasons(self, only: str | None = None) -> dict[str, str | None]:
        """By main device id of every device with an update entity (or just
        `only`'s): None when it could be automatic, else the first static
        reason why not. One entity that could be is enough."""
        registries = _Registries.read(self.hass)
        found: dict[str, str | None] = {}
        for entity_id in self._watcher.update_entities:
            entry = registries.ent_reg.async_get(entity_id)
            if entry is None or entry.device_id is None:
                continue
            main = self._watcher.main_of(entry.device_id)
            if main in found and found[main] is None:
                continue
            if only is not None and main != only:
                continue
            state = self.hass.states.get(entity_id) or State(entity_id, STATE_UNKNOWN)
            # A state without a latest version, e.g. `unavailable`, still counts.
            attributes = {**state.attributes, "latest_version": ""}
            update = self._open_update(
                entity_id, State(entity_id, state.state, attributes), registries
            )
            if update is None:
                continue
            reason = updates.why_not(update)
            if reason not in _STATIC:
                found[main] = None
            else:
                found.setdefault(main, reason)
        return found

    def _automatic_devices(self, only: str | None = None) -> set[str]:
        """The main ids of the devices with an update entity that could be
        automatic, or just `only`'s when given."""
        return {m for m, why in self._static_reasons(only).items() if why is None}

    @callback
    def group_reasons(self) -> dict[str, str | None]:
        """By group id of every group with a device that has an update entity:
        None when one of them could be automatic, else the reason why not, the
        first of `integration`, `hangs_on_it` and `kind` that a device has.
        A group that is not in it has no update entity at all."""
        order = (updates.INTEGRATION, updates.HANGS_ON_IT, updates.KIND)
        raw = self._watcher.raw
        found: dict[str, str | None] = {}
        for device_id, why in self._static_reasons().items():
            group_id = self._watcher.group_id(device_id) if device_id in raw else None
            if group_id is None:
                continue
            if why is None or found.get(group_id, "") is None:
                found[group_id] = None
            elif group_id not in found or order.index(why) < order.index(
                found[group_id] or updates.KIND
            ):
                found[group_id] = why
        return found

    @callback
    def could_be_automatic(self, device_id: str) -> bool:
        """Whether any update entity of the device could be automatic: none of
        the reasons `integration`, `hangs_on_it` and `kind` holds. The version
        offered now is left out, so the controls do not come and go with it."""
        main = self._watcher.main_of(device_id)
        return main in self._automatic_devices(main)

    @property
    def automatic(self) -> frozenset[str]:
        """What `async_automatic` found last."""
        return self._automatic

    @callback
    def async_automatic(self) -> frozenset[str]:
        """The devices that have the controls of *Updates*, read again. The
        platforms ask once per run before their entities look, which then read
        `automatic` instead of every registry again."""
        raw = self._watcher.raw
        self._automatic = frozenset(self._automatic_devices() & raw.keys())
        self._automatic_groups = frozenset(
            group_id
            for device_id in self._automatic
            if (group_id := self._watcher.group_id(device_id)) is not None
        )
        return self._automatic

    @callback
    def async_automatic_groups(self) -> frozenset[str]:
        """The groups with such a device, read again."""
        self.async_automatic()
        return self._automatic_groups

    @property
    def automatic_groups(self) -> frozenset[str]:
        """The subentry ids of the groups with such a device, as found last."""
        return self._automatic_groups

    @callback
    def refresh(self) -> None:
        """The registries or the entities followed changed: note what is
        offered, and forget what is a year old and not offered."""
        now = dt_util.utcnow()
        seen = updates.record_seen(self.seen, self.open_updates(), now)
        if seen != self.seen:
            self._records.seen = seen
            self._store.async_delay_save(self._records)
        ent_reg = er.async_get(self.hass)
        # First: an install handed out that the owner ended counts as one
        # started by hand at once, not at the next state change.
        self._follow_owner()
        # Rebuilt from the entities followed: a hold of an entity that was
        # removed, disabled or left out goes with it.
        self._by_hand = {
            entity_id: self._by_hand.get(entity_id, now)
            for entity_id in self._watcher.update_entities
            if self._by_hand_now(entity_id, ent_reg)
        }

    def _by_hand_now(self, entity_id: str, ent_reg: er.EntityRegistry) -> bool:
        """The entity says `in_progress` and is not the install handed out."""
        state = self.hass.states.get(entity_id)
        if state is None or not state.attributes.get("in_progress"):
            return False
        run = self._records.running
        entry = ent_reg.async_get(entity_id)
        return run is None or entry is None or entry.id != run.entity_id

    def _held_by_hand(self, now: datetime) -> tuple[str, datetime] | None:
        """The install started by hand that holds the next one back, the
        oldest first: it says `in_progress`, 12 hours at most (section 4)."""
        held = sorted(
            (since, entity_id)
            for entity_id, since in self._by_hand.items()
            if now - since < updates.BY_HAND
        )
        return None if not held else (held[0][1], held[0][0])

    def _automatic_now(self, device_id: str | None) -> bool:
        """The device is set to *Automatic* and section 2 allows it."""
        if device_id is None:
            return False
        main = self._watcher.main_of(device_id)
        return self._rule_of(
            main
        ).install == settings.AUTOMATIC and main in self._automatic_devices(main)

    def _offer(
        self, registry_id: str, ent_reg: er.EntityRegistry
    ) -> updates.Offer | None:
        """What an entity of the queue offers now; None when it is gone:
        removed, disabled, or its device disabled, left out or deleted."""
        entry = ent_reg.async_get(registry_id)
        if entry is None or entry.entity_id not in self._watcher.update_entities:
            return None
        automatic = self._automatic_now(entry.device_id)
        state = self.hass.states.get(entry.entity_id)
        if state is None or state.state not in (STATE_ON, STATE_OFF):
            return updates.Offer(None, automatic, known=False)
        latest = state.attributes.get("latest_version")
        return updates.Offer(
            _text(latest) if state.state == STATE_ON and latest is not None else None,
            automatic,
        )

    def _run_dropped(self, run: updates.Run, ent_reg: er.EntityRegistry) -> bool:
        """The owner ended the install handed out: the entity is gone, the
        device is *Manual*, or the version is skipped (section 5)."""
        offer = self._offer(run.entity_id, ent_reg)
        if offer is None or not offer.automatic:
            return True
        skipped = self._attributes(run.entity_id).get("skipped_version")
        return skipped is not None and _text(skipped) == run.latest

    @callback
    def _follow_owner(self) -> None:
        """End what the owner ended (section 5): the install handed out, the
        stop and the count of failed attempts."""
        records = self._records
        ent_reg = er.async_get(self.hass)
        changed = False
        run = records.running
        if run is not None and self._run_dropped(run, ent_reg):
            records.running = run = None
            self._samples = []
            self._watcher.async_follow()
            changed = True
        queue = records.queue
        ids = set(queue.failures)
        if queue.stop is not None:
            ids.add(queue.stop.entity_id)
        offers = {k: o for k in ids if (o := self._offer(k, ent_reg)) is not None}
        for key, offer in offers.items():
            if offer.automatic and self._was_automatic.get(key) is False:
                queue = queue.reset(key)
        self._was_automatic = {k: o.automatic for k, o in offers.items()}
        followed = queue.refresh(offers)
        stop = queue.stop
        if run is not None and stop is not None and stop.entity_id == run.entity_id:
            # A stuck install is still judged; how it ends decides.
            followed = replace(followed, stop=stop)
        if followed != records.queue:
            records.queue = followed
            changed = True
        if changed:
            self._store.async_delay_save(records)
            self._watcher.updates_moved()

    @callback
    def problems(self) -> dict[str, CheckResult]:
        """The check `update` by main device id (ADR-0013 section 6): a device
        with an automatic update that failed three times in a row, is not back
        or hangs. Only while it is a problem; the level is the setting's, and
        `off` hides it. One result per device, the one since longest."""
        queue, run = self._records.queue, self._records.running
        keys = set(queue.failures)
        if queue.stop is not None:
            keys.add(queue.stop.entity_id)
        ent_reg = er.async_get(self.hass)
        found: dict[str, CheckResult] = {}
        for key in sorted(keys):
            offer = self._offer(key, ent_reg)
            entry = ent_reg.async_get(key)
            if offer is None or not offer.automatic or entry is None:
                continue
            stop = queue.stop if queue.stop and queue.stop.entity_id == key else None
            failed = queue.failures.get(key)
            if stop is not None and stop.reason != updates.FAILED:
                reason, attempts = stop.reason, 0
                since = run.started if run and run.entity_id == key else stop.at
            elif failed is not None and (
                not offer.known or offer.latest == failed.version
            ):
                reason, attempts = updates.FAILED, failed.count
                since = failed.first or failed.last
            else:
                continue
            main = self._watcher.main_of(entry.device_id or key)
            result = update_check.check(
                reason=reason,
                attempts=attempts,
                since=since,
                level=self._rule_of(main).level,
                entity=entry.entity_id,
            )
            known = found.get(main)
            if result is not None and (
                known is None or result.since < known.since  # type: ignore[operator]
            ):
                found[main] = result
        return found

    @property
    def running(self) -> updates.Run | None:
        """The install handed out and not through yet; a stuck one too."""
        return self._records.running

    @property
    def queue(self) -> updates.Queue:
        return self._records.queue

    async def async_take(
        self, now: datetime | None = None
    ) -> tuple[OpenUpdate | None, str | None]:
        """Hand out the next due update (ADR-0013 section 4), or None and why.

        `plan` reads the registries again, so section 2 is checked at this
        moment. The update is stored as running before this returns. Nothing
        is awaited before it is marked running, so a second call at the same
        moment finds it running and takes nothing. Nothing is handed out in
        the first ten minutes after a start, nor while an install started by
        hand runs.
        """
        now = dt_util.utcnow() if now is None else now
        if now < self._watcher.grace_end():
            return None, TAKE_STARTING
        self._follow_owner()
        queue = self._records.queue
        if self._records.running is not None:
            # A stuck install is still running, and it stops the queue.
            return None, TAKE_STOPPED if queue.stop is not None else TAKE_RUNNING
        if self._held_by_hand(now) is not None:
            return None, TAKE_RUNNING
        chosen = queue.pick(self.plan(now).ordered, now)
        if chosen is None:
            return None, TAKE_STOPPED if queue.stop is not None else TAKE_NOTHING_DUE
        update = chosen.update
        self._records.running = updates.Run(
            update.entity_id, update.installed, update.latest, now, chosen.limit
        )
        self._samples = []
        self._add_sample(now)
        self._watcher.async_follow()
        await self._store.async_save(self._records)
        return update, None

    @property
    def watching(self) -> frozenset[str]:
        """While an install runs: its update entity and the entities that tell
        whether its device is there, also with `offline` off (section 5)."""
        run = self._records.running
        if run is None:
            return frozenset()
        entry = er.async_get(self.hass).async_get(run.entity_id)
        if entry is None:
            return frozenset()
        found = {entry.entity_id}
        if entry.device_id is not None:
            found.update(self._watcher.telling(entry.device_id))
        return frozenset(found)

    def _sample(self, run: updates.Run, now: datetime) -> updates.Sample:
        """What the entities say now of the running install.

        An update entity without a state or versions, e.g. `unavailable`,
        counts as a device that is not there: nothing can be judged from it.
        """
        entry = er.async_get(self.hass).async_get(run.entity_id)
        state = None if entry is None else self.hass.states.get(entry.entity_id)
        attributes = {} if state is None else state.attributes
        installed = attributes.get("installed_version")
        readable = (
            state is not None
            and state.state in (STATE_ON, STATE_OFF)
            and installed is not None
        )
        if not readable or entry is None or state is None:
            return updates.Sample(now, False, False, run.installed, None)
        there = (
            entry.device_id is None
            or self._watcher.offline_now(entry.device_id) is not True
        )
        return updates.Sample(
            now,
            there,
            bool(attributes.get("in_progress")),
            _text(installed),
            _text(attributes.get("latest_version"))
            if state.state == STATE_ON
            else None,
        )

    def _add_sample(self, now: datetime) -> None:
        """Add a sample to the time line when it says something new."""
        run = self._records.running
        if run is None:
            return
        sample = self._sample(run, now)
        if self._samples and replace(self._samples[-1], at=now) == sample:
            return
        self._samples.append(sample)

    @callback
    def judge(self, now: datetime | None = None) -> None:
        """Judge the running install again (section 5): on every change of
        its update entity and of its device, and every minute.

        A stuck install stops the queue and is still judged; a finished or
        failed one is over, and the queue takes in how it ended.
        """
        run = self._records.running
        if run is None:
            return
        now = dt_util.utcnow() if now is None else now
        self._add_sample(now)
        # The time limit counts from the start of this run at the earliest.
        fresh = replace(run, started=max(run.started, self._loaded))
        judgement = updates.judge(fresh, self._samples, now)
        stop = self._records.queue.stop
        if judgement.state == updates.RUNNING or (
            judgement.state == updates.STUCK
            and stop is not None
            and (stop.entity_id, stop.reason) == (run.entity_id, judgement.reason)
        ):
            return
        self._records.queue = self._records.queue.settle(run, judgement, now)
        if judgement.state != updates.STUCK:
            self._records.running = None
            self._samples = []
            self._watcher.async_follow()
        self._store.async_delay_save(self._records)
        self._watcher.updates_moved()

    @callback
    def changed(self, entity_id: str, state: State | None) -> None:
        """An update entity wrote a state. Also a newer version while it stays
        `on` comes here; a state that is not `on`, or names no version, keeps
        what was seen. An install by hand, a skipped or newer version end
        what they end (section 5)."""
        if self._by_hand_now(entity_id, er.async_get(self.hass)):
            self._by_hand.setdefault(entity_id, dt_util.utcnow())
        else:
            self._by_hand.pop(entity_id, None)
        self._follow_owner()
        if state is None or state.state != STATE_ON:
            return
        found = self._open_update(entity_id, state, None)
        if found is None:
            return
        key = updates.seen_key(found)
        if key not in self.seen:
            self.seen[key] = dt_util.utcnow()
            self._store.async_delay_save(self._records)
