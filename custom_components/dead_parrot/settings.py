"""Changed checks and mutes (ADR-0008 sections 2 and 8, #50, ADR-0010).

Pure Python on purpose: nothing here imports Home Assistant. A setting belongs
to a check name and one scope: one sensor (`fault` only, by entity registry
id), one device (main device registry id), one group (`offline` only, by the
id of its config subentry) or all devices. Each field is resolved on its own,
sensor before device before group before all before the library (`offline`
only, ADR-0012) before the built-in default, so a device that only changes
the waiting time keeps the level set for all.
"""

from __future__ import annotations

import logging
import math
import re
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from .checks import (
    BATTERY,
    DROPOUTS,
    FAULT,
    OFFLINE,
    OWN,
    SIGNAL,
    UPDATE,
    VALUE,
    battery,
    dropouts,
    value,
)
from .defaults import (
    CRITICAL_AFTER,
    OFF,
    OTHER_GROUP,
    VALUE_CONDITIONS,
    Default,
    Fault,
)
from .levels import Level

_LOGGER = logging.getLogger(__name__)

LEVELS = tuple(level.value for level in Level)

SENSOR = "sensor"
DEVICE = "device"
GROUP = "group"
ALL = "all"
SCOPES = (SENSOR, DEVICE, GROUP, ALL)

# Set by the owner in #50.
MAX_AFTER = timedelta(days=14)
MAX_AFTER_MINUTES = int(MAX_AFTER.total_seconds() // 60)
# 10 years, so `timedelta(hours=...)` never overflows (#197).
MAX_OLDER_THAN = timedelta(days=3650)
MAX_OLDER_THAN_HOURS = int(MAX_OLDER_THAN.total_seconds() // 3600)
COUNT_RANGE = (2, 100)
# A fault sensor without a default that gets a level waits this long, unless
# `after` is set too (#50); the most common holding time of the fault table.
FAULT_AFTER = timedelta(minutes=5)
# The end of a mute without an end (#73): later than any moment, so every
# comparison of a mute holds without a case of its own. Stored and shown as
# null, never as this date.
FOREVER = datetime.max.replace(tzinfo=UTC)

LEVEL = "level"
AFTER = "after"
LIMITS = "limits"
COUNT = "count"
URGENT = "urgent"
INSTALL = "install"
WAIT = "wait"

# ADR-0013 section 1: `automatic` or `manual`, and the waiting time in whole
# days; everything starts as `manual`, 7 days, `daily`.
AUTOMATIC = "automatic"
MANUAL = "manual"
INSTALLS = (AUTOMATIC, MANUAL)
MAX_WAIT_DAYS = 60
# The waiting times the page of a group offers, in days (ADR-0013 section 1).
WAIT_CHOICES = (0, 1, 3, 7, 14, 30, 60)
DEFAULT_WAIT_DAYS = 7

# The fields each check takes; `signal` only `level: off` (ADR-0003).
CHECK_FIELDS: Mapping[str, frozenset[str]] = {
    OFFLINE: frozenset({LEVEL, AFTER, URGENT}),
    FAULT: frozenset({LEVEL, AFTER, URGENT}),
    BATTERY: frozenset({LEVEL, LIMITS, URGENT}),
    DROPOUTS: frozenset({LEVEL, COUNT, URGENT}),
    SIGNAL: frozenset({LEVEL}),
    VALUE: frozenset({LEVEL, LIMITS, URGENT}),
    UPDATE: frozenset({LEVEL, INSTALL, WAIT}),
}
# The checks a setting may belong to one sensor of.
PER_SENSOR = frozenset({FAULT, VALUE})
# The checks a setting may belong to a group of; more need an amendment of
# ADR-0010 (section 5). `update`: ADR-0013 section 1.
PER_GROUP = frozenset({OFFLINE, UPDATE})

# Translation keys and device classes: lower case, digits and underscores.
_FAULT_NAME = re.compile(rf"^{FAULT}:[a-z0-9_]+$")
_VALUE_NAME = re.compile(rf"^{VALUE}:[a-z0-9_]+$")
_OWN_NAME = re.compile(rf"^{OWN}:[a-z0-9]+$")


class Invalid(ValueError):
    """A setting or mute that is refused; `key` is a translation key."""

    def __init__(self, key: str, **placeholders: str) -> None:
        super().__init__(key)
        self.key = key
        self.placeholders = placeholders


def kind(check: str) -> str:
    """`offline`, `dropouts`, `battery`, `signal`, `update`, `fault` or `value`.

    Raises `Invalid` for anything else; `fault:<key>` and `value:<key>` take
    no registry id. Own checks have no setting: they are changed as a whole.
    """
    if check in CHECK_FIELDS and check not in PER_SENSOR:
        return check
    if _FAULT_NAME.match(check):
        return FAULT
    if (
        _VALUE_NAME.match(check)
        and check.removeprefix(f"{VALUE}:") in VALUE_CONDITIONS
    ):
        return VALUE
    raise Invalid("unknown_check", check=check)


def is_own(check: str | None) -> bool:
    """True for the key of an own check, `own:<id>`."""
    return check is not None and _OWN_NAME.match(check) is not None


@dataclass(frozen=True, slots=True)
class Setting:
    """The fields of one setting; None is not set.

    `level` is a level or `off`; `limits` are the battery steps, highest level
    first, as `(percent, level)`.
    """

    level: str | None = None
    after: timedelta | None = None
    limits: tuple[tuple[float, Level], ...] | None = None
    count: int | None = None
    urgent: bool | None = None
    install: str | None = None
    wait: int | None = None

    def given(self) -> set[str]:
        """The names of the fields that are set."""
        return {f.name for f in fields(self) if getattr(self, f.name) is not None}

    def over(self, below: Setting) -> Setting:
        """This setting, with the fields it does not set taken from `below`."""
        return Setting(
            **{
                f.name: (
                    getattr(below, f.name)
                    if getattr(self, f.name) is None
                    else getattr(self, f.name)
                )
                for f in fields(self)
            }
        )


def limits_from(value: Mapping[str, float]) -> tuple[tuple[float, Level], ...]:
    """Battery limits from `{level: percent}`, highest level first."""
    return tuple(
        sorted(
            ((float(percent), Level(level)) for level, percent in value.items()),
            key=lambda step: step[1],
            reverse=True,
        )
    )


def validate(check: str, scope: str, setting: Setting) -> None:
    """Refuse a setting that cannot be: wrong field, scope or value."""
    check_kind = kind(check)
    if scope == SENSOR and check_kind not in PER_SENSOR:
        raise Invalid("sensor_only_for_fault", check=check)
    if scope == GROUP and check_kind not in PER_GROUP:
        raise Invalid("group_only_for_offline", check=check)
    if extra := sorted(setting.given() - CHECK_FIELDS[check_kind]):
        raise Invalid("field_not_for_check", field=extra[0], check=check)
    if setting.level is not None:
        if check_kind == SIGNAL and setting.level != OFF:
            raise Invalid("signal_only_off")
        if setting.level not in (*LEVELS, OFF):
            raise Invalid("unknown_level", level=str(setting.level))
    if setting.install is not None and setting.install not in INSTALLS:
        raise Invalid("unknown_install", install=str(setting.install))
    if setting.wait is not None and not 0 <= setting.wait <= MAX_WAIT_DAYS:
        raise Invalid("wait_out_of_range")
    if setting.after is not None and not timedelta(0) <= setting.after <= MAX_AFTER:
        raise Invalid("after_out_of_range")
    if setting.count is not None and not (
        COUNT_RANGE[0] <= setting.count <= COUNT_RANGE[1]
    ):
        raise Invalid("count_out_of_range")
    if setting.limits is not None:
        if check_kind == VALUE:
            _validate_value_limits(check, setting.limits)
        elif not setting.limits or any(
            not 0 < percent <= 100 for percent, _ in setting.limits
        ):
            raise Invalid("limits_out_of_range")
        if setting.level not in (None, OFF):
            raise Invalid("limits_and_level")


def _validate_value_limits(
    check: str, limits: tuple[tuple[float, Level], ...]
) -> None:
    condition = VALUE_CONDITIONS[check.removeprefix(f"{VALUE}:")]
    if condition not in value.NUMBERS:
        raise Invalid("limits_not_for_check", check=check)
    if not limits or any(not math.isfinite(limit) for limit, _ in limits):
        raise Invalid("value_needs_number", condition=condition)
    if condition == value.OLDER_THAN and any(
        not 0 < limit <= MAX_OLDER_THAN_HOURS for limit, _ in limits
    ):
        raise Invalid("value_needs_positive", condition=condition)
    _in_order(condition, [(level, limit) for limit, level in limits])


def _in_order(condition: str, steps: list[tuple[Level, float]]) -> None:
    """A higher level needs a value that is worse: higher, or for `below`
    lower."""
    ordered = sorted(steps, key=lambda step: step[0])
    for (_, lower), (_, higher) in zip(ordered, ordered[1:], strict=False):
        worse = higher < lower if condition == value.BELOW else higher > lower
        if not worse:
            raise Invalid("steps_out_of_order", condition=condition)


@dataclass(frozen=True, slots=True)
class Key:
    """Where a setting belongs: `id` is None for all devices."""

    check: str
    scope: str
    id: str | None = None


@dataclass(frozen=True, slots=True)
class OwnCheck:
    """A check the user made (#54).

    `sensors` are entity registry ids, so a rename keeps them; an entity
    without a registry entry is kept by its entity id. The first sensor's
    device is the device of the check.
    """

    name: str
    sensors: tuple[str, ...]
    rule: value.Rule


def starts_after_edit(
    old: OwnCheck,
    new: OwnCheck,
    starts: Mapping[Level, datetime],
    fresh: Mapping[Level, datetime],
    now: datetime,
) -> dict[Level, datetime]:
    """Since when the steps of an edited own check hold (#56, #60, #197).

    A new sensor drops every start; a new condition starts every holding step
    again at `now`. A new name, level, waiting time or `urgent` keeps the
    starts, each with its step; a new value of a step is judged afresh: a
    level that was already due keeps its old start when it holds too, and a
    newly reached or waiting step starts again at `now`
    (`value.starts_after_change`).
    """
    if old.sensors != new.sensors:
        return {}
    return value.starts_after_change(old.rule, new.rule, starts, fresh, now)


def own_key(existing: Iterable[str]) -> str:
    """A new key `own:<id>`; the id is made once and stays."""
    taken = set(existing)
    while (key := f"{OWN}:{uuid.uuid4().hex[:8]}") in taken:
        pass
    return key


def _as_number(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        raw = raw.strip()
    try:
        found = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return found if math.isfinite(found) else None


def _step_value(condition: str, raw: Any) -> float | tuple[str, ...] | None:
    if condition in (value.ON, value.OFF):
        if raw is not None:
            raise Invalid("value_not_for_condition", condition=condition)
        return None
    if condition in value.TEXTS:
        texts = [raw] if isinstance(raw, str) else raw
        if (
            not isinstance(texts, list | tuple)
            or not texts
            or any(not isinstance(t, str) or not t for t in texts)
        ):
            raise Invalid("value_needs_texts", condition=condition)
        return tuple(dict.fromkeys(texts))
    found = _as_number(raw)
    if found is None:
        raise Invalid("value_needs_number", condition=condition)
    if condition == value.OLDER_THAN and not 0 < found <= MAX_OLDER_THAN_HOURS:
        raise Invalid("value_needs_positive", condition=condition)
    if condition == value.NOT_REPORTED and not 0 < found <= MAX_AFTER_MINUTES:
        raise Invalid("value_needs_positive", condition=condition)
    return found


def _step(condition: str, raw: Mapping[str, Any]) -> value.Step:
    level = raw.get(LEVEL)
    if level not in LEVELS:
        raise Invalid("step_needs_level")
    after = raw.get(AFTER, 0)
    if after is None:
        after = 0
    if not _is_int(after) or not 0 <= after <= MAX_AFTER_MINUTES:
        raise Invalid("after_out_of_range")
    return value.Step(
        Level(level), _step_value(condition, raw.get("value")), timedelta(minutes=after)
    )


def own_check(
    name: Any,
    sensors: Iterable[str],
    condition: Any,
    steps: Iterable[Mapping[str, Any]],
    urgent: bool = False,
) -> OwnCheck:
    """An own check from what was given; raises `Invalid` with a clear key
    for every wrong combination of condition, value and steps."""
    if not isinstance(name, str) or not name.strip():
        raise Invalid("no_name")
    found = tuple(dict.fromkeys(sensors))
    if condition not in value.CONDITIONS:
        raise Invalid("unknown_condition", condition=str(condition))
    if not found:
        raise Invalid("no_sensor")
    if condition == value.NOT_REPORTED:
        if len(found) > value.MAX_SENSORS:
            raise Invalid("too_many_sensors", count=str(value.MAX_SENSORS))
    elif len(found) > 1:
        raise Invalid("one_sensor_only", condition=condition)
    given = list(steps)
    if not given:
        raise Invalid("no_step")
    if any(not isinstance(raw, Mapping) for raw in given):
        raise Invalid("unreadable")
    if condition in value.ONE_STEP and len(given) > 1:
        raise Invalid("one_step_only", condition=condition)
    built = tuple(_step(condition, raw) for raw in given)
    levels = [step.level for step in built]
    if len(set(levels)) < len(levels):
        raise Invalid("same_level_twice")
    if condition in value.NUMBERS:
        _in_order(
            condition,
            [(step.level, float(step.value)) for step in built],  # type: ignore[arg-type]
        )
    return OwnCheck(
        name.strip(),
        found,
        value.Rule(condition, tuple(sorted(built, key=lambda s: s.level)), urgent),
    )


def own_to_json(check: OwnCheck) -> dict[str, Any]:
    """An own check as stored and listed; `after` in minutes."""
    rule = check.rule
    return {
        "name": check.name,
        "sensors": list(check.sensors),
        "condition": rule.condition,
        "steps": [
            {
                "value": list(step.value)
                if isinstance(step.value, tuple)
                else step.value,
                LEVEL: step.level.value,
                AFTER: int(step.after.total_seconds() // 60),
            }
            for step in rule.steps
        ],
        URGENT: rule.urgent,
    }


def own_from_json(data: Mapping[str, Any]) -> OwnCheck:
    """A stored own check; raises `Invalid`."""
    sensors = data.get("sensors")
    urgent = data.get(URGENT, False)
    steps = data.get("steps")
    if (
        not isinstance(sensors, list)
        or any(not isinstance(s, str) for s in sensors)
        or not isinstance(urgent, bool)
        or not isinstance(steps, list)
    ):
        raise Invalid("unreadable")
    return own_check(data.get("name"), sensors, data.get("condition"), steps, urgent)


@dataclass
class Settings:
    """Every setting, mute and own check.

    Mutes are keyed by main device registry id and the name of a result as
    the Health sensor lists it, None for the whole device. An own check
    without a device stands for a device of its own: its mute is keyed by
    its key and None (#54).
    """

    checks: dict[Key, Setting] = field(default_factory=dict)
    mutes: dict[tuple[str, str | None], datetime] = field(default_factory=dict)
    own: dict[str, OwnCheck] = field(default_factory=dict)

    def _keys(
        self,
        check: str,
        device_id: str | None,
        sensor_id: str | None = None,
        group_id: str | None = None,
    ) -> list[Key]:
        """The keys in order, first wins; no device is the group alone."""
        keys = [] if sensor_id is None else [Key(check, SENSOR, sensor_id)]
        if device_id is not None:
            keys.append(Key(check, DEVICE, device_id))
        if group_id is not None:
            keys.append(Key(check, GROUP, group_id))
        return [*keys, Key(check, ALL)]

    def resolve(
        self,
        check: str,
        device_id: str | None,
        sensor_id: str | None = None,
        group_id: str | None = None,
        library: Setting | None = None,
    ) -> Setting:
        """Each field from the first scope that sets it; unset fields None.

        Without a device the setting of the group, after all devices.
        `library` comes after all devices (ADR-0012 section 3).
        """
        resolved = Setting() if library is None else library
        for key in reversed(self._keys(check, device_id, sensor_id, group_id)):
            if (setting := self.checks.get(key)) is not None:
                resolved = setting.over(resolved)
        return resolved

    def quick(
        self,
        check: str,
        device_id: str | None,
        sensor_id: str | None = None,
        group_id: str | None = None,
        library: Setting | None = None,
    ) -> bool:
        """True when the scope that gives the level sets `critical` and
        neither it nor a scope before it sets `after` (ADR-0010 section 4):
        then at most `CRITICAL_AFTER` applies. `library` is the last scope."""
        keys = self._keys(check, device_id, sensor_id, group_id)
        for setting in (*(self.checks.get(key) for key in keys), library):
            if setting is None:
                continue
            if setting.after is not None:
                return False
            if setting.level is not None:
                return setting.level == Level.CRITICAL.value
        return False

    def adjusted(
        self,
        check: str,
        device_id: str | None,
        sensor_id: str | None = None,
        group_id: str | None = None,
    ) -> bool:
        """True when any setting applies."""
        return any(
            k in self.checks
            for k in self._keys(check, device_id, sensor_id, group_id)
        )

    def with_fields(self, key: Key, setting: Setting) -> Settings:
        """A copy with the fields given replaced; raises `Invalid`."""
        merged = setting.over(self.checks.get(key, Setting()))
        validate(key.check, key.scope, merged)
        return Settings(self.checks | {key: merged}, dict(self.mutes), dict(self.own))

    def remove_own(self, key: str) -> bool:
        """Remove an own check and its mutes; True if there was one."""
        if self.own.pop(key, None) is None:
            return False
        for muted in [m for m in self.mutes if key in m]:
            del self.mutes[muted]
        return True

    def reset(self, key: Key) -> bool:
        """Remove a setting; True if there was one."""
        return self.checks.pop(key, None) is not None

    def reset_fields(self, key: Key, *names: str) -> bool:
        """Take back some fields of a setting only, keeping the others (#73,
        ADR-0010 section 4); True if any was set."""
        setting = self.checks.get(key)
        if setting is None or not setting.given() & set(names):
            return False
        rest = replace(setting, **dict.fromkeys(names))
        if rest.given():
            self.checks[key] = rest
        else:
            del self.checks[key]
        return True

    def offline_default(
        self,
        default: Default | None,
        group_id: str | None = None,
        after: timedelta = OTHER_GROUP.after,
        library: Setting | None = None,
    ) -> str:
        """The level of `offline` on a device without a level of its own:
        the built-in default after the settings for its group and for all
        devices and the library, or `off` (#73, ADR-0010 section 4, #103).
        `after` is the waiting time of its group."""
        rule = offline_rule(
            default,
            self.resolve(OFFLINE, None, group_id=group_id, library=library),
            after=after,
        )
        return OFF if rule is None else rule.level.value

    def muted_until(
        self, device_id: str, name: str | None, now: datetime
    ) -> datetime | None:
        """The end of the mute of a device (`name` None) or of one of its
        results, the later one when both are; None when not muted, `FOREVER`
        without an end."""
        ends = [
            until
            for key in {(device_id, None), (device_id, name)}
            if (until := self.mutes.get(key)) is not None and until > now
        ]
        return max(ends, default=None)

    def mute(
        self, device_id: str, name: str | None, until: datetime, now: datetime
    ) -> None:
        """Mute a device or one of its results until a moment in the future,
        or `FOREVER`."""
        if until <= now:
            raise Invalid("in_the_past", until=until.isoformat())
        self.mutes[(device_id, name)] = until

    def end_mute(self, device_id: str) -> bool:
        """End the mute of the whole device only; the mutes of its checks
        stay (#73). True if there was one."""
        return self.mutes.pop((device_id, None), None) is not None

    def unmute(self, device_id: str, name: str | None) -> bool:
        """End one mute, or every mute of the device without `name`."""
        keys = [
            key
            for key in self.mutes
            if key[0] == device_id and (name is None or key[1] == name)
        ]
        for key in keys:
            del self.mutes[key]
        return bool(keys)

    def expire(self, now: datetime) -> set[str]:
        """Drop the mutes that are over; the devices they belonged to."""
        over = [key for key, until in self.mutes.items() if until <= now]
        for key in over:
            del self.mutes[key]
        return {device_id for device_id, _ in over}

    def move(self, old: str, new: str) -> bool:
        """The settings and mutes of one main device id are those of another
        now, where it has none of its own (#59); True if any moved."""
        keys = [key for key in self.checks if key.scope == DEVICE and key.id == old]
        for key in keys:
            self.checks.setdefault(replace(key, id=new), self.checks.pop(key))
        muted = [key for key in self.mutes if key[0] == old]
        for key in muted:
            self.mutes.setdefault((new, key[1]), self.mutes.pop(key))
        return bool(keys or muted)

    def forget(
        self,
        device_exists: Callable[[str], bool],
        sensor_exists: Callable[[str], bool],
        group_exists: Callable[[str], bool] | None = None,
    ) -> bool:
        """Drop what belongs to deleted devices, sensors and groups; True if
        any. Without `group_exists` the settings of groups stay.

        Own checks stay: they were made by hand (#54).
        """
        exists = {
            DEVICE: device_exists,
            SENSOR: sensor_exists,
            GROUP: group_exists or (lambda _: True),
        }
        gone = [
            key
            for key in self.checks
            if key.id is not None and not exists[key.scope](key.id)
        ]
        for key in gone:
            del self.checks[key]
        muted = [
            key
            for key in self.mutes
            if not (key[0] in self.own if is_own(key[0]) else device_exists(key[0]))
        ]
        for key in muted:
            del self.mutes[key]
        return bool(gone or muted)

    def to_json(self) -> dict[str, Any]:
        data = self._settings_to_json()
        # `own` is stored only when there is an own check.
        if self.own:
            data["own"] = [
                {"check": key} | own_to_json(check)
                for key, check in sorted(self.own.items())
            ]
        return data

    def _settings_to_json(self) -> dict[str, Any]:
        return {
            "checks": [
                {"check": key.check, "scope": key.scope, "id": key.id}
                | setting_to_json(setting)
                for key, setting in sorted(
                    self.checks.items(),
                    key=lambda item: (item[0].check, item[0].scope, item[0].id or ""),
                )
            ],
            "mutes": [
                {"device": device_id, "check": name, "until": until_to_json(until)}
                for (device_id, name), until in sorted(
                    self.mutes.items(), key=lambda item: (item[0][0], item[0][1] or "")
                )
            ],
        }


def until_to_json(until: datetime | None) -> str | None:
    """The end of a mute as stored and shown: null without an end."""
    return None if until is None or until == FOREVER else until.isoformat()


def setting_to_json(setting: Setting) -> dict[str, Any]:
    """The fields that are set; `after` in minutes, `limits` by level."""
    data: dict[str, Any] = {}
    if setting.level is not None:
        data[LEVEL] = setting.level
    if setting.after is not None:
        data[AFTER] = int(setting.after.total_seconds() // 60)
    if setting.limits is not None:
        data[LIMITS] = {level.value: percent for percent, level in setting.limits}
    if setting.count is not None:
        data[COUNT] = setting.count
    if setting.urgent is not None:
        data[URGENT] = setting.urgent
    if setting.install is not None:
        data[INSTALL] = setting.install
    if setting.wait is not None:
        data[WAIT] = setting.wait
    return data


def setting_from_json(data: Mapping[str, Any]) -> Setting:
    """A setting as stored or given to an action; raises `Invalid`."""
    try:
        after = data.get(AFTER)
        limits = data.get(LIMITS)
        count = data.get(COUNT)
        urgent = data.get(URGENT)
        level = data.get(LEVEL)
        install = data.get(INSTALL)
        wait = data.get(WAIT)
        if (
            (install is not None and not isinstance(install, str))
            or (wait is not None and not _is_int(wait))
            or (level is not None and not isinstance(level, str))
            or (after is not None and not _is_int(after))
            or (count is not None and not _is_int(count))
            or (urgent is not None and not isinstance(urgent, bool))
            or (limits is not None and not isinstance(limits, Mapping))
        ):
            raise Invalid("unreadable")
        return Setting(
            level=level,
            after=None if after is None else timedelta(minutes=after),
            limits=None if limits is None else limits_from(limits),
            count=count,
            urgent=urgent,
            install=install,
            wait=wait,
        )
    except (TypeError, ValueError, OverflowError) as err:
        if isinstance(err, Invalid):
            raise
        raise Invalid("unreadable") from err


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def from_json(data: Any) -> Settings:
    """The stored settings; unreadable parts are dropped one by one."""
    settings = Settings()
    if not isinstance(data, Mapping):
        return settings
    for item in _items(data.get("checks")):
        try:
            check, scope, key_id = item["check"], item["scope"], item.get("id")
            if scope not in SCOPES or not isinstance(check, str):
                raise Invalid("unreadable")
            if (scope == ALL) != (key_id is None) or not (
                key_id is None or isinstance(key_id, str)
            ):
                raise Invalid("unreadable")
            setting = setting_from_json(item)
            validate(check, scope, setting)
            if not setting.given():
                raise Invalid("unreadable")
        except (Invalid, KeyError) as err:
            _LOGGER.warning("Dropping an unreadable setting: %s", err)
            continue
        settings.checks[Key(check, scope, key_id)] = setting
    for item in _items(data.get("mutes")):
        device_id, name = item.get("device"), item.get("check")
        # null is a mute without an end (#73); stores before it have none.
        raw_until = item.get("until", "")
        until = FOREVER if raw_until is None else _moment(raw_until)
        if (
            not isinstance(device_id, str)
            or not (name is None or isinstance(name, str))
            or until is None
        ):
            _LOGGER.warning("Dropping an unreadable mute")
            continue
        settings.mutes[(device_id, name)] = until
    for item in _items(data.get("own")):
        key = item.get("check")
        try:
            if not isinstance(key, str) or not is_own(key):
                raise Invalid("unreadable")
            settings.own[key] = own_from_json(item)
        except Invalid as err:
            _LOGGER.warning("Dropping an unreadable own check: %s", err)
    return settings


def _items(value: Any) -> Iterable[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    items = [item for item in value if isinstance(item, Mapping)]
    if len(items) < len(value):
        _LOGGER.warning("Dropping an unreadable part of the settings")
    return items


def _moment(value: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else None


# What a setting makes of the built-in default of each check.


def offline_rule(
    default: Default | None,
    setting: Setting,
    *,
    quick: bool = False,
    after: timedelta = OTHER_GROUP.after,
) -> Default | None:
    """Waiting time and level of `offline`; None when it is not there.

    A device that is not checked by default needs a level, and then waits as
    long as its group, `after`, unless `after` is set (#50, ADR-0010). `quick`
    (`Settings.quick`) caps the waiting time at `CRITICAL_AFTER` (ADR-0010
    section 4).
    """
    if setting.level == OFF:
        return None
    if default is None:
        if setting.level is None:
            return None
        default = Default(after, Level.DAILY)
    after = default.after if setting.after is None else setting.after
    if quick:
        after = min(after, CRITICAL_AFTER)
    return Default(
        after,
        default.level if setting.level is None else Level(setting.level),
    )


def fault_rule(default: Fault, setting: Setting) -> Fault | None:
    """The fault of a sensor after its setting; None when it is `off`.

    A sensor without a default becomes a normal check once it has a level,
    waiting 5 minutes unless `after` is set (#50).
    """
    if setting.level == OFF:
        return None
    level = default.level if setting.level is None else Level(setting.level)
    if level is None:
        return default
    after = setting.after
    if after is None:
        after = default.after if default.level is not None else FAULT_AFTER
    urgent = default.urgent if setting.urgent is None else setting.urgent
    return replace(default, level=level, after=after, urgent=urgent)


def battery_rule(setting: Setting) -> battery.Rule | None:
    """The limits of `battery`; `level` sets the level of every step."""
    if setting.level == OFF:
        return None
    steps = battery.STEPS if setting.limits is None else setting.limits
    if setting.level is None:
        return battery.Rule(steps)
    level = Level(setting.level)
    return battery.Rule(tuple((limit, level) for limit, _ in steps), low=level)


def value_rule(default: value.Rule, setting: Setting) -> value.Rule | None:
    """The rule of a built-in value check after its setting; None when off.

    `limits` replace the steps, each waiting as long as the built-in step of
    its level, or else the first one; a `level` alone gives the check that
    level, from the step that holds first (#54).
    """
    if setting.level == OFF:
        return None
    rule = default
    if setting.limits is not None:
        after_of = {step.level: step.after for step in default.steps}
        first = default.steps[0].after
        rule = replace(
            rule,
            steps=tuple(
                sorted(
                    (
                        value.Step(level, limit, after_of.get(level, first))
                        for limit, level in setting.limits
                    ),
                    key=lambda step: step.level,
                )
            ),
        )
    if setting.level is not None:
        rule = replace(
            rule, steps=(replace(rule.first_to_hold(), level=Level(setting.level)),)
        )
    if setting.urgent is not None:
        rule = replace(rule, urgent=setting.urgent)
    return rule


@dataclass(frozen=True, slots=True)
class UpdateRule:
    """What the settings make of *Updates* for a device (ADR-0013 section 1).

    `level` is a level or `off`.
    """

    install: str = MANUAL
    wait: timedelta = timedelta(days=DEFAULT_WAIT_DAYS)
    level: str = Level.DAILY.value


def update_rule(setting: Setting) -> UpdateRule:
    """The rule of `update` after its setting; a field not set is the default:
    `manual`, 7 days, `daily`."""
    rule = UpdateRule()
    return UpdateRule(
        rule.install if setting.install is None else setting.install,
        rule.wait if setting.wait is None else timedelta(days=setting.wait),
        rule.level if setting.level is None else setting.level,
    )


def dropouts_rule(setting: Setting) -> dropouts.Rule | None:
    """Dropouts within one hour and the level of `dropouts`."""
    if setting.level == OFF:
        return None
    rule = dropouts.Rule()
    return dropouts.Rule(
        rule.limit if setting.count is None else setting.count,
        rule.level if setting.level is None else Level(setting.level),
    )
