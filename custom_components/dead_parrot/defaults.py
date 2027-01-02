"""Defaults by kind of device and sensor (ADR-0008, #44, #48, #54).

Pure Python on purpose: nothing here imports Home Assistant. A default is
chosen by integration, entity domain, device class or translation key, never
by an entity id or a name (ADR-0008). The `offline` table and its numbers were
set by the owner in #44, the fault table and the batteries not to change in
#48, the value table in #54; the measurements behind them are in
docs/upstream.md, "Devices", "Batteries and faults" and "System and value
sensors".
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta

from .checks import value
from .const import ZIGBEE2MQTT_IDENTIFIER_PREFIX, ZIGBEE2MQTT_PLATFORM
from .levels import Level


@dataclass(frozen=True, slots=True)
class Kind:
    """What a default may look at: never an entity id or a name.

    `domains` and `translation_keys` are those of the enabled entities of the
    device's own integration, `identifiers` the device's own registry
    identifiers as `(domain, id)`.
    """

    integration: str
    domains: frozenset[str] = frozenset()
    translation_keys: frozenset[str] = frozenset()
    identifiers: frozenset[tuple[str, str]] = frozenset()


@dataclass(frozen=True, slots=True)
class Default:
    """How long a device may be offline before it is a problem, and how bad."""

    after: timedelta
    level: Level


# The value of a level that switches a check off; a setting uses it too.
OFF = "off"

# The UniFi integration gives each piece of network equipment (router, switch,
# access point) a sensor with this translation key; network clients have none.
UNIFI = "unifi"
NETWORK_EQUIPMENT_KEY = "device_state"

# Critical is quick (ADR-0010 section 4): a level `critical` set without a
# waiting time of its own waits at most as long as network equipment and
# locks do by default.
CRITICAL_AFTER = timedelta(minutes=15)


def is_network_equipment(kind: Kind) -> bool:
    """A router, switch or access point of UniFi, not one of its clients."""
    return kind.integration == UNIFI and NETWORK_EQUIPMENT_KEY in kind.translation_keys


def _is_zigbee2mqtt_device(kind: Kind) -> bool:
    """An `mqtt` device that Zigbee2MQTT made for a Zigbee device; not its
    bridge or a group (docs/upstream.md, "Zigbee2MQTT device identifier")."""
    return kind.integration == ZIGBEE2MQTT_PLATFORM and any(
        domain == ZIGBEE2MQTT_PLATFORM
        and ident.startswith(ZIGBEE2MQTT_IDENTIFIER_PREFIX)
        for domain, ident in kind.identifiers
    )


def _of(*integrations: str) -> Callable[[Kind], bool]:
    found = frozenset(integrations)
    return lambda kind: kind.integration in found


@dataclass(frozen=True, slots=True)
class Group:
    """An automatic group (ADR-0010 section 1): its key, which devices it
    takes, and level and waiting time of `offline` without a setting.

    `level` is a level or `off`; a group that is `off` still has a waiting
    time, the one that applies once a level is set.
    """

    key: str
    matches: Callable[[Kind], bool]
    level: str
    after: timedelta

    @property
    def default(self) -> Default | None:
        """The built-in `offline` of its devices; None when it is off."""
        return None if self.level == OFF else Default(self.after, Level(self.level))


_HOUR = timedelta(hours=1)
_QUARTER = timedelta(minutes=15)
# With one hour, 6 of 10 days had something new, mostly lamps without power
# for a while; with 12 hours two real outages were left in 10 days (#44).
_HALF_DAY = timedelta(hours=12)

# First match wins (ADR-0010 section 1, values of #44 and ADR-0008); a new
# kind of device is one new row. The last row takes every device.
GROUPS: tuple[Group, ...] = (
    Group("pets", _of("surepetcare"), Level.DAILY, _HOUR),
    # Switched off on purpose most of the day: offline says nothing about them.
    Group(
        "often_off",
        _of(
            "androidtv_remote",
            "cast",
            "music_assistant",
            "prusalink",
            "samsungtv",
            "samsungtv_smart",
            "wake_on_lan",
        ),
        OFF,
        _HALF_DAY,
    ),
    # A Zigbee or Thread radio takes all its devices with it, like an access
    # point (ADR-0010).
    Group(
        "network",
        lambda k: is_network_equipment(k) or k.integration == "smlight",
        Level.CRITICAL,
        _QUARTER,
    ),
    Group("locks", lambda k: "lock" in k.domains, Level.CRITICAL, _QUARTER),
    # The inverter's modules sleep at night: measured up to 16.2 hours (#44).
    Group("solar", _of("huawei_solar"), Level.DAILY, timedelta(hours=20)),
    Group("bluetooth", _of("bthome"), Level.DAILY, _HALF_DAY),
    Group("matter", _of("matter"), Level.DAILY, _HALF_DAY),
    Group("zwave", _of("zwave_js"), Level.DAILY, _HALF_DAY),
    Group(
        "zigbee",
        lambda k: k.integration in ("zha", "deconz") or _is_zigbee2mqtt_device(k),
        Level.DAILY,
        _HALF_DAY,
    ),
    Group(
        "wifi",
        _of("shelly", "esphome", "localtuya", "tasmota", "wled", "tplink"),
        Level.DAILY,
        _HALF_DAY,
    ),
    Group("other", lambda _: True, Level.DAILY, _HALF_DAY),
)
GROUP_KEYS = tuple(group.key for group in GROUPS)
GROUP_BY_KEY: Mapping[str, Group] = {group.key: group for group in GROUPS}
OTHER_GROUP = GROUPS[-1]


def group_of(kind: Kind) -> Group:
    """The automatic group of a device: the first row that matches."""
    return next(group for group in GROUPS if group.matches(kind))


def offline_default(kind: Kind) -> Default | None:
    """The default of `offline` for a device; None when it is not checked."""
    return group_of(kind).default


# They charge themselves or are the house's storage: no battery to change
# (#48).
NO_BATTERY_TO_CHANGE = frozenset(
    {
        "aiper",
        "dreame_vacuum",
        "familylink",
        "huawei_solar",
        "husqvarna_automower",
        "mobile_app",
    }
)


@dataclass(frozen=True, slots=True)
class Entity:
    """What a fault default may look at: never an entity id or a name.

    `integration` is the platform of the entity, `device_class` the one the
    user chose or else the integration's.
    """

    integration: str
    domain: str
    device_class: str | None = None
    translation_key: str | None = None


@dataclass(frozen=True, slots=True)
class Fault:
    """Level and holding time of a fault sensor; `level` None is no default.

    The sensor has a problem in one of the `problem` states or, with `fine`,
    in any state but those. `urgent`: its critical message breaks through a
    silent phone. `learned`: the check is there only once the sensor has been
    `on` for a while (#98, #99). `connection`: a connection sensor, whose
    problem is a lost connection and can explain others (#98).
    """

    level: Level | None
    after: timedelta = timedelta(0)
    urgent: bool = False
    problem: frozenset[str] = frozenset({"on"})
    fine: frozenset[str] | None = None
    learned: bool = False
    connection: bool = False

    def is_problem(self, state: str) -> bool:
        if self.fine is not None:
            return state not in self.fine
        return state in self.problem


BINARY_SENSOR = "binary_sensor"
# Binary sensors with these device classes are fault sensors (#48).
URGENT_CLASSES = frozenset({"smoke", "gas", "carbon_monoxide"})
FAULT_CLASSES = URGENT_CLASSES | {"heat", "problem", "safety", "moisture"}

# A fault sensor without a default: listed as open work, no level (ADR-0008).
UNSET = Fault(None)

_AT_ONCE = timedelta(0)
_HOUR = timedelta(hours=1)
# Measured over 10 days (#48): a tumble dryer had a problem for 43 seconds,
# vacuums report `washboard_level` for seconds on every return to the dock.
_FIVE_MINUTES = timedelta(minutes=5)

_SHELLY_URGENT = ("overheating", "overpowering")
_SHELLY_CRITICAL = ("overcurrent", "overvoltage")
_PROBLEM_AFTER_FIVE_MINUTES = frozenset(
    {
        "aquaforte_dm_vario_local",
        "bora_dryer",
        "bright_side",
        "miele",
        "rpi_power",
        "unifiprotect",
        "vzug",
    }
)


def _with_channel(*keys: str) -> tuple[str, ...]:
    """The keys, each also with the `_with_channel_name` Shelly adds."""
    return (*keys, *(f"{key}_with_channel_name" for key in keys))


def _binary(e: Entity, integration: str, *keys: str) -> bool:
    return (
        e.domain == BINARY_SENSOR
        and e.integration == integration
        and e.translation_key in keys
    )


def _of_class(e: Entity, *classes: str) -> bool:
    return e.domain == BINARY_SENSOR and e.device_class in classes


# docs/upstream.md, "Connection sensors": binary sensors of this class say
# whether the device is connected; `off` is the connection lost.
CONNECTIVITY = "connectivity"
# Set by the owner in #98 (ADR-0008, amendment 2026-12-31, section 2): a pool
# robot is out of reach under water, and these keys speak of a service or a
# choice, not of the device.
NO_CONNECTION_CHECK = frozenset({"aiper"})
NOT_THE_DEVICE = frozenset({"cloud", "internet", "vpn"})
# Assumptions of the owner in #98, not measured.
CONNECTION = Fault(
    Level.DAILY,
    timedelta(minutes=15),
    problem=frozenset({"off"}),
    learned=True,
    connection=True,
)
# The check is there once the sensor has been `on` this long: the shortest
# history ADR-0003 learns from.
CONNECTED_FOR = timedelta(days=7)

# docs/upstream.md, "Apps and updates": one binary sensor per app of the
# Supervisor, disabled by default, `on` only while the app is started. Nothing
# says whether an app starts by itself, so only one that ran for 7 days is
# watched. Assumptions of the owner in #99 (ADR-0008, amendment 2026-12-31,
# section 3), not measured.
HASSIO = "hassio"
RUNNING = "running"
APP_RUNNING = Fault(
    Level.DAILY, timedelta(minutes=15), problem=frozenset({"off"}), learned=True
)


def _sensor(e: Entity, integration: str, *keys: str) -> bool:
    return (
        e.domain == "sensor"
        and e.integration == integration
        and e.translation_key in keys
    )


# First match wins; None means the sensor is not watched. The rows were set by
# the owner in #48 (docs/upstream.md, "Batteries and faults").
FAULT_RULES: tuple[tuple[Callable[[Entity], bool], Fault | None], ...] = (
    (
        lambda e: _of_class(e, *URGENT_CLASSES),
        Fault(Level.CRITICAL, _AT_ONCE, urgent=True),
    ),
    (lambda e: _of_class(e, "heat"), Fault(Level.CRITICAL, _AT_ONCE)),
    (
        lambda e: _binary(
            e, "unifiprotect", "smoke_alarm_detected", "co_alarm_detected"
        ),
        Fault(Level.CRITICAL, _AT_ONCE, urgent=True),
    ),
    (
        lambda e: _binary(e, "shelly", *_with_channel(*_SHELLY_URGENT)),
        Fault(Level.CRITICAL, _AT_ONCE, urgent=True),
    ),
    (
        lambda e: _binary(e, "shelly", *_with_channel(*_SHELLY_CRITICAL)),
        Fault(Level.CRITICAL, _AT_ONCE),
    ),
    (lambda e: _binary(e, "shelly", "restart_required"), Fault(Level.INFO, _HOUR)),
    # Measured over 10 days (#48): a lock reported `jammed` for less than 2
    # seconds four times while locking, and once for almost 8 hours.
    (
        lambda e: e.domain == "lock",
        Fault(Level.CRITICAL, timedelta(minutes=1), problem=frozenset({"jammed"})),
    ),
    (
        lambda e: _binary(
            e,
            "synology_dsm",
            "disk_exceed_bad_sector_thr",
            "disk_below_remain_life_thr",
        ),
        Fault(Level.CRITICAL, _FIVE_MINUTES),
    ),
    # Advice on settings, not a defect.
    (lambda e: _binary(e, "synology_dsm", "status"), Fault(Level.INFO, _HOUR)),
    (
        lambda e: e.integration == "brother" and _of_class(e, *FAULT_CLASSES),
        Fault(Level.INFO, _HOUR),
    ),
    # Also says that a programme has finished.
    (lambda e: _binary(e, "miele", "notification_active"), None),
    (
        lambda e: (
            e.integration in _PROBLEM_AFTER_FIVE_MINUTES and _of_class(e, "problem")
        ),
        Fault(Level.DAILY, _FIVE_MINUTES),
    ),
    (
        lambda e: _sensor(e, "dreame_vacuum", "error"),
        Fault(Level.DAILY, _FIVE_MINUTES, fine=frozenset({"no_error"})),
    ),
    (
        lambda e: _sensor(e, "husqvarna_automower", "error"),
        Fault(
            Level.DAILY, _FIVE_MINUTES, fine=frozenset({"no_error", "wait_updating"})
        ),
    ),
    (
        lambda e: _sensor(e, "huawei_solar", "alarm", "alarms"),
        Fault(Level.DAILY, _FIVE_MINUTES, fine=frozenset({"None"})),
    ),
    # A leak, or just rain.
    (lambda e: _of_class(e, "moisture"), UNSET),
    (lambda e: _of_class(e, "problem", "safety"), UNSET),
    (
        lambda e: (
            _of_class(e, CONNECTIVITY)
            and (
                e.integration in NO_CONNECTION_CHECK
                or e.translation_key in NOT_THE_DEVICE
            )
        ),
        None,
    ),
    # `critical` when another device hangs on it: the watcher knows (#98).
    (lambda e: _of_class(e, CONNECTIVITY), CONNECTION),
    (lambda e: e.integration == HASSIO and _of_class(e, RUNNING), APP_RUNNING),
)


def fault_default(entity: Entity) -> Fault | None:
    """The default of a fault sensor, `UNSET` without one.

    None when the entity is no fault sensor, or one that is not watched.
    """
    for matches, default in FAULT_RULES:
        if matches(entity):
            return default
    return None


def _above(daily: float, critical: float, after: timedelta) -> value.Rule:
    return value.Rule(
        value.ABOVE,
        (
            value.Step(Level.DAILY, daily, after),
            value.Step(Level.CRITICAL, critical, after),
        ),
    )


_TEN_MINUTES = timedelta(minutes=10)
_DREAME_LEFT = (
    "main_brush_left",
    "side_brush_left",
    "filter_left",
    "sensor_dirty_left",
    "wheel_dirty_left",
)

# (integration, translation key) -> (key of `value:<key>`, rule). Set by the
# owner in #54; the keys are read in docs/upstream.md, "System and value
# sensors".
VALUE_RULES: Mapping[tuple[str, str], tuple[str, value.Rule]] = {
    ("systemmonitor", "disk_use_percent"): ("disk", _above(85, 90, _FIVE_MINUTES)),
    ("systemmonitor", "memory_use_percent"): ("memory", _above(90, 95, _FIVE_MINUTES)),
    ("systemmonitor", "processor_temperature"): (
        "temperature",
        _above(75, 82, _FIVE_MINUTES),
    ),
    ("systemmonitor", "memory_pressure_some_avg60"): (
        "memory_pressure",
        _above(10, 20, _FIVE_MINUTES),
    ),
    ("systemmonitor", "io_pressure_some_avg60"): (
        "io_pressure",
        _above(30, 50, _TEN_MINUTES),
    ),
    ("systemmonitor", "cpu_pressure_some_avg60"): (
        "cpu_pressure",
        _above(30, 50, _TEN_MINUTES),
    ),
    ("smlight", "zigbee_temperature"): (
        "chip_temperature",
        _above(75, 85, _FIVE_MINUTES),
    ),
    ("backup", "last_successful_automatic_backup"): (
        "backup",
        value.Rule(
            value.OLDER_THAN,
            (value.Step(Level.DAILY, 36), value.Step(Level.CRITICAL, 72)),
        ),
    ),
    **{
        ("dreame_vacuum", key): (
            key,
            value.Rule(value.BELOW, (value.Step(Level.DAILY, 1, _HOUR),)),
        )
        for key in _DREAME_LEFT
    },
    ("dreame_vacuum", "detergent_status"): (
        "detergent",
        value.Rule(
            value.EQUAL, (value.Step(Level.DAILY, ("low_detergent",), _HOUR),)
        ),
    ),
}

# The condition of each built-in value check, by its key.
VALUE_CONDITIONS: Mapping[str, str] = {
    key: rule.condition for key, rule in VALUE_RULES.values()
}


def value_default(entity: Entity) -> tuple[str, value.Rule] | None:
    """The key and rule of a built-in value check; None when there is none."""
    if entity.domain != "sensor" or entity.translation_key is None:
        return None
    return VALUE_RULES.get((entity.integration, entity.translation_key))


# The time an install may take, by integration (ADR-0013 section 2, set by the
# owner; how each integration installs is in docs/upstream.md, "Update
# entities"). An integration is added when its source was read: an unknown one
# is never automatic.
UPDATE_LIMITS: Mapping[str, timedelta] = {
    "shelly": _HOUR,
    "esphome": _HOUR,
    "matter": _HALF_DAY,
    "zha": _HALF_DAY,
    "zwave_js": _HALF_DAY,
}


def update_limit(kind: Kind) -> timedelta | None:
    """How long an install of this device may take; None when its updates are
    never automatic. Of `mqtt` only the devices of Zigbee2MQTT count."""
    if _is_zigbee2mqtt_device(kind):
        return _HALF_DAY
    if kind.integration == ZIGBEE2MQTT_PLATFORM:
        return None
    return UPDATE_LIMITS.get(kind.integration)
