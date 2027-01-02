"""The texts of the messages, in German and English (#52).

Pure Python on purpose: nothing here imports Home Assistant. Plain facts, no
jokes (ADR-0008 section 7): what, where, since when. Only the page has a few
expressions, in `QUIPS`, and can switch them off. German uses Swiss
spelling: "ss", never the sharp s. Any other language gets English.

A phrase is written as it stands after a device's name ("Garden Sensor:
seit 12 Stunden nicht erreichbar"), German nouns capitalized; a sentence
capitalizes its first letter.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo

from .batteries import Question
from .checks import BATTERY, DROPOUTS, FAULT, OFFLINE, OWN, SIGNAL, UPDATE, VALUE
from .checks.battery import LOW
from .checks.fault import LOST
from .checks.offline import GONE
from .checks.signal import WEAK, WEAKER
from .checks.update import FAILED, HANGS, NOT_BACK
from .checks.value import NOT_REPORTED, OLDER_THAN
from .messages import CRITICAL, OVER, QUESTION, SUMMARY, Ended, Message, Problem

DE = "de"
EN = "en"
LANGUAGES = (DE, EN)

# A critical message names this many devices, a summary this many lines
# (#52).
MAX_DEVICES = 5
MAX_LINES = 8
# This many devices with the same check, reason and integration are one line
# of the summary, with two of them as examples (#52).
GROUP_MIN = 5
EXAMPLES = 2

# Shelly adds this to the key of a protection with a channel (#48).
_CHANNEL_SUFFIX = "_with_channel_name"


def language(code: str | None) -> str:
    """German for any German, English for everything else."""
    if code and code.replace("_", "-").split("-")[0].lower() == DE:
        return DE
    return EN


def display_name(name: str, area: str | None) -> str:
    """The name as the user set it, with its area unless it names it."""
    if area and area.casefold() not in name.casefold():
        return f"{name} ({area})"
    return name


def device_name(
    name: str | None,
    manufacturer: str | None,
    model: str | None,
    entity_name: str | None,
    integration: str,
    lang: str,
) -> str:
    """The name of a device; without one its manufacturer and model, then the
    name of one of its entities, then its integration with "device" ("MQTT
    device"). The registry id never is a name (#201)."""
    if name:
        return name
    if made := made_by(manufacturer, model):
        return made
    if entity_name:
        return entity_name
    if not integration:
        return _pick(("Gerät", "Device"), lang)
    return _pick(("{}-Gerät", "{} device"), lang).format(integration)


def made_by(manufacturer: str | None, model: str | None) -> str:
    """Manufacturer and model as one name; the manufacturer is left out when
    the model starts with it as a whole word, whatever the case ("Shelly
    Shelly 1PM" is "Shelly 1PM", "Shell" and "Shelly 1" stay apart)."""
    if manufacturer and model:
        head = model[: len(manufacturer)]
        rest = model[len(manufacturer) :]
        if head.casefold() == manufacturer.casefold() and (
            not rest or not rest[0].isalnum()
        ):
            return model
    return " ".join(part for part in (manufacturer, model) if part)


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


@dataclass(frozen=True, slots=True)
class Names:
    """What the texts need to know beyond the problems.

    `devices` maps a device registry id to its display name and integration,
    `entities` an entity id to the name of the sensor, `units` to its unit.
    `checks` maps the key of an own check to its name (#54); an own check
    without a device is in `devices` under its key. `batteries` maps a
    device to the battery it needs (`2× AAA`, empty when unknown) and the
    local day it was last changed (#74). `tz` is the time zone of the days
    of a battery change (#96).
    """

    devices: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    entities: Mapping[str, str] = field(default_factory=dict)
    units: Mapping[str, str] = field(default_factory=dict)
    checks: Mapping[str, str] = field(default_factory=dict)
    batteries: Mapping[str, tuple[str, date | None]] = field(default_factory=dict)
    tz: tzinfo | None = None

    def device(self, device_id: str) -> str:
        return self.devices.get(device_id, (device_id, ""))[0]

    def local_day(self, moment: datetime) -> date:
        return (moment if self.tz is None else moment.astimezone(self.tz)).date()

    def integration(self, device_id: str) -> str:
        return self.devices.get(device_id, ("", ""))[1]

    def sort_key(self, device_id: str) -> tuple[str, str]:
        return (self.device(device_id).casefold(), device_id)


# --- durations --------------------------------------------------------------

# unit: (singular, plural, plural after German "seit")
_UNITS = {
    DE: {
        "minute": ("Minute", "Minuten", "Minuten"),
        "hour": ("Stunde", "Stunden", "Stunden"),
        "day": ("Tag", "Tage", "Tagen"),
    },
    EN: {
        "minute": ("minute", "minutes", "minutes"),
        "hour": ("hour", "hours", "hours"),
        "day": ("day", "days", "days"),
    },
}


def duration(delta: timedelta, lang: str, *, since: bool = False) -> str:
    """A duration in words, rounded down: minutes below an hour, hours below
    two days, then days. `since` gives the German dative ("seit 2 Tagen")."""
    minutes = max(1, int(delta.total_seconds() // 60))
    if minutes < 60:
        count, unit = minutes, "minute"
    elif minutes < 48 * 60:
        count, unit = minutes // 60, "hour"
    else:
        count, unit = minutes // (24 * 60), "day"
    one, many, many_since = _UNITS[lang][unit]
    return f"{count} {one if count == 1 else (many_since if since else many)}"


# --- what a problem is ------------------------------------------------------

# The fault keys of the table in `defaults.py` (#48) and the device classes of
# fault sensors, as (German, English). A lock without a translation key or
# device class gets the key `lock`.
FAULTS: Mapping[str, tuple[str, str]] = {
    "smoke": ("Rauch erkannt", "smoke detected"),
    "smoke_alarm_detected": ("Rauch erkannt", "smoke detected"),
    "gas": ("Gas erkannt", "gas detected"),
    "carbon_monoxide": ("Kohlenmonoxid erkannt", "carbon monoxide detected"),
    "co_alarm_detected": ("Kohlenmonoxid erkannt", "carbon monoxide detected"),
    "heat": ("Hitze erkannt", "heat detected"),
    "moisture": ("Feuchtigkeit erkannt", "moisture detected"),
    "problem": ("meldet eine Störung", "reports a problem"),
    "safety": ("meldet ein Sicherheitsproblem", "reports a safety problem"),
    "overheating": ("überhitzt", "overheating"),
    "overpowering": ("überlastet", "overloaded"),
    "overcurrent": ("Überstrom", "overcurrent"),
    "overvoltage": ("Überspannung", "overvoltage"),
    "restart_required": ("Neustart nötig", "restart required"),
    "lock": ("klemmt", "jammed"),
    "disk_exceed_bad_sector_thr": (
        "Festplatte mit zu vielen defekten Sektoren",
        "disk with too many bad sectors",
    ),
    "disk_below_remain_life_thr": (
        "Festplatte am Ende ihrer Lebensdauer",
        "disk near the end of its life",
    ),
    "status": ("meldet einen Sicherheitshinweis", "reports security advice"),
    "error": ("meldet einen Fehler", "reports an error"),
    "alarm": ("meldet einen Alarm", "reports an alarm"),
    "alarms": ("meldet einen Alarm", "reports an alarm"),
    "weak_panel": ("meldet ein schwaches Modul", "reports a weak panel"),
    # An app of the Supervisor that has stopped (#99).
    "running": ("läuft nicht", "is not running"),
}
_RUNNING = "running"

# What a check found, without a time, by (check, reason).
LABELS: Mapping[tuple[str, str], tuple[str, str]] = {
    (OFFLINE, GONE): ("nicht erreichbar", "offline"),
    (DROPOUTS, DROPOUTS): ("fällt oft kurz aus", "keeps dropping out"),
    (BATTERY, LOW): ("Batterie schwach", "battery low"),
    (SIGNAL, WEAKER): ("Signal schwächer als üblich", "signal weaker than usual"),
    (SIGNAL, WEAK): ("Signal schwach", "signal weak"),
    # Updates that stopped the queue (ADR-0013 section 6).
    (UPDATE, FAILED): ("Update fehlgeschlagen", "update failed"),
    (UPDATE, NOT_BACK): (
        "nach einem Update nicht zurück, kein weiteres Gerät wird aktualisiert,"
        " bis es wieder da ist",
        "not back after an update, no further device is updated until it is",
    ),
    (UPDATE, HANGS): (
        "hängt bei einem Update, kein weiteres Gerät wird aktualisiert,"
        " bis es durch ist",
        "hangs on an update, no further device is updated until it is through",
    ),
}
_UNKNOWN = ("Problem", "problem")
# Whatever the key of a connection sensor (#98).
_LOST = ("Verbindung verloren", "connection lost")

# The checks of the value table in `defaults.py` (#54): what is wrong, and the
# same with its value and unit in `{v}`, as (German, English). The backup is
# said with the time since it was made.
BACKUP = "backup"
VALUES: Mapping[str, tuple[tuple[str, str], tuple[str, str] | None]] = {
    "disk": (
        ("Speicherplatz knapp", "disk space low"),
        ("Speicherplatz zu {v} belegt", "disk {v} full"),
    ),
    "memory": (
        ("Arbeitsspeicher knapp", "memory low"),
        ("Arbeitsspeicher zu {v} belegt", "memory {v} in use"),
    ),
    "temperature": (
        ("Prozessor zu heiss", "processor too hot"),
        ("Prozessor bei {v}", "processor at {v}"),
    ),
    "memory_pressure": (
        ("Speicher unter Druck", "memory under pressure"),
        ("Speicherdruck {v}", "memory pressure {v}"),
    ),
    "io_pressure": (
        ("Datenträger unter Druck", "disk I/O under pressure"),
        ("E/A-Druck {v}", "I/O pressure {v}"),
    ),
    "cpu_pressure": (
        ("Prozessor unter Druck", "processor under pressure"),
        ("Prozessordruck {v}", "CPU pressure {v}"),
    ),
    "chip_temperature": (
        ("Zigbee-Chip zu heiss", "Zigbee chip too hot"),
        ("Zigbee-Chip bei {v}", "Zigbee chip at {v}"),
    ),
    BACKUP: (("kein aktuelles Backup", "no recent backup"), None),
    "main_brush_left": (
        ("Hauptbürste ersetzen", "replace the main brush"),
        ("Hauptbürste ersetzen: noch {v}", "replace the main brush: {v} left"),
    ),
    "side_brush_left": (
        ("Seitenbürste ersetzen", "replace the side brush"),
        ("Seitenbürste ersetzen: noch {v}", "replace the side brush: {v} left"),
    ),
    "filter_left": (
        ("Filter ersetzen", "replace the filter"),
        ("Filter ersetzen: noch {v}", "replace the filter: {v} left"),
    ),
    "sensor_dirty_left": (
        ("Sensoren reinigen", "clean the sensors"),
        ("Sensoren reinigen: noch {v}", "clean the sensors: {v} left"),
    ),
    "wheel_dirty_left": (
        ("Rad reinigen", "clean the wheel"),
        ("Rad reinigen: noch {v}", "clean the wheel: {v} left"),
    ),
    "detergent": (("Reinigungsmittel fast leer", "detergent low"), None),
}


def fault_key(check: str) -> str | None:
    """The key of a `fault:<key>` check, without a registry id or channel."""
    kind, _, rest = check.partition(":")
    if kind != FAULT or not rest:
        return None
    return rest.split(":")[0].removesuffix(_CHANNEL_SUFFIX)


def value_key(check: str) -> str | None:
    """The key of a `value:<key>` check, without a registry id."""
    kind, _, rest = check.partition(":")
    if kind != VALUE or not rest:
        return None
    return rest.split(":")[0]


def _is_own(check: str) -> bool:
    return check.startswith(f"{OWN}:")


def _pick(pair: tuple[str, str], lang: str) -> str:
    return pair[0] if lang == DE else pair[1]


def label(problem: Problem, lang: str, names: Names) -> str:
    """What the problem is, without a time: "Batterie schwach"."""
    if _is_own(problem.check):
        # An own check is named by its name (#54).
        return names.checks.get(problem.check, problem.check)
    if (key := value_key(problem.check)) is not None:
        if key in VALUES:
            return _pick(VALUES[key][0], lang)
        return names.entities.get(problem.entity or "", key)
    if problem.reason == LOST:
        return _pick(_LOST, lang)
    if (key := fault_key(problem.check)) is not None:
        if key in FAULTS:
            return _pick(FAULTS[key], lang)
        # An unknown fault key: the name of its sensor.
        if problem.entity is not None:
            return names.entities.get(problem.entity, problem.entity)
        return key
    if problem.reason is None:
        return _pick(_UNKNOWN, lang)
    return _pick(LABELS.get((problem.check, problem.reason), _UNKNOWN), lang)


def _number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def _with_unit(value: float, unit: str | None) -> str:
    return f"{_number(value)} {unit}" if unit else _number(value)


def _value_phrase(
    problem: Problem, lang: str, now: datetime, names: Names
) -> str | None:
    """A value check with its value: "Speicherplatz zu 91 % belegt"."""
    if _is_own(problem.check):
        if problem.value is None:
            return None
        return f"{label(problem, lang, names)}: {_number(problem.value)}"
    key = value_key(problem.check)
    if key is None:
        return None
    if key == BACKUP and problem.since is not None:
        d = duration(now - problem.since, lang, since=True)
        return f"letztes Backup vor {d}" if lang == DE else f"last backup {d} ago"
    texts = VALUES.get(key, (None, None))[1]
    if texts is None or problem.value is None:
        return None
    unit = names.units.get(problem.entity or "")
    return _pick(texts, lang).format(v=_with_unit(problem.value, unit))


_MONTHS = {
    DE: (
        "Januar",
        "Februar",
        "März",
        "April",
        "Mai",
        "Juni",
        "Juli",
        "August",
        "September",
        "Oktober",
        "November",
        "Dezember",
    ),
    EN: (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),
}


def day(value: date, lang: str, now: datetime) -> str:
    """A day in words, with its year only when it is not this year:
    "3. November", "3 November 2025"."""
    month = _MONTHS[lang][value.month - 1]
    text = f"{value.day}. {month}" if lang == DE else f"{value.day} {month}"
    return text if value.year == now.year else f"{text} {value.year}"


def _battery_phrase(problem: Problem, lang: str, now: datetime, names: Names) -> str:
    """What is needed: "battery 8 %, needs 2× AAA, last changed on 3
    November"; the parts that are unknown are left out (#74)."""
    de = lang == DE
    if problem.value is None:
        parts = [label(problem, lang, names)]
    else:
        parts = [f"{'Batterie' if de else 'battery'} {_number(problem.value)} %"]
    kind, last = names.batteries.get(problem.device_id, ("", None))
    if kind:
        parts.append(f"braucht {kind}" if de else f"needs {kind}")
    if last is not None:
        when = day(last, lang, now)
        parts.append(
            f"zuletzt gewechselt am {when}" if de else f"last changed on {when}"
        )
    return ", ".join(parts)


def phrase(problem: Problem, lang: str, now: datetime, names: Names) -> str:
    """What, and since when: "seit 15 Minuten nicht erreichbar"."""
    de = lang == DE
    if (text := _value_phrase(problem, lang, now, names)) is not None:
        return text
    what = (problem.check, problem.reason)
    if what == (DROPOUTS, DROPOUTS) and problem.value is not None:
        n = _number(problem.value)
        if de:
            return f"fällt oft kurz aus: {n}-mal in der letzten Stunde"
        return f"keeps dropping out: {n} times in the last hour"
    if what == (UPDATE, FAILED) and problem.value is not None:
        n = _number(problem.value)
        return (
            f"{n}-mal beim Update fehlgeschlagen"
            if de
            else f"failed {n} times to update"
        )
    if problem.check == UPDATE:
        # The time is not said: the words name what holds the queue.
        return label(problem, lang, names)
    text = label(problem, lang, names)
    if what == (BATTERY, LOW):
        return _battery_phrase(problem, lang, now, names)
    if what == (SIGNAL, WEAK) and problem.value is not None:
        return f"{text}: {_number(problem.value)} dBm"
    if problem.since is None:
        return text
    d = duration(now - problem.since, lang, since=True)
    if what == (OFFLINE, GONE):
        return f"seit {d} nicht erreichbar" if de else f"offline for {d}"
    if problem.reason == LOST:
        return f"seit {d} keine Verbindung" if de else f"connection lost for {d}"
    if fault_key(problem.check) == _RUNNING:
        return f"läuft seit {d} nicht" if de else f"not running for {d}"
    return f"{text}, seit {d}" if de else f"{text}, for {d}"


def _affected(count: int, lang: str, *, verb: bool) -> str:
    if lang == DE:
        noun = "1 Gerät" if count == 1 else f"{count} Geräte"
        return (
            f"{noun} {'ist' if count == 1 else 'sind'} betroffen"
            if verb
            else (f"{noun} betroffen")
        )
    noun = "1 device" if count == 1 else f"{count} devices"
    return (
        f"{noun} {'is' if count == 1 else 'are'} affected"
        if verb
        else (f"{noun} affected")
    )


def sentence(problem: Problem, lang: str, now: datetime, names: Names) -> str:
    """The problem as a sentence, with the devices it affects."""
    text = f"{_capitalized(phrase(problem, lang, now, names))}."
    if problem.affected:
        text += f" {_affected(problem.affected, lang, verb=True)}."
    return text


def _in_line(problem: Problem, lang: str, now: datetime, names: Names) -> str:
    text = phrase(problem, lang, now, names)
    if problem.affected:
        text += f", {_affected(problem.affected, lang, verb=False)}"
    return text


def line(problem: Problem, lang: str, now: datetime, names: Names) -> str:
    """One line: "Garden Sensor: seit 12 Stunden nicht erreichbar"."""
    return f"{names.device(problem.device_id)}: {_in_line(problem, lang, now, names)}"


def over_text(ended: Ended, lang: str, names: Names) -> str:
    """How long a problem that is over lasted: "war 2 Stunden nicht erreichbar"."""
    problem = ended.problem
    de = lang == DE
    what = (problem.check, problem.reason)
    if what == (DROPOUTS, DROPOUTS):
        text = "fiel oft kurz aus" if de else "kept dropping out"
    elif problem.check == UPDATE:
        return label(problem, lang, names)
    else:
        text = label(problem, lang, names)
    if problem.since is None:
        return text
    d = duration(ended.end - problem.since, lang)
    if what == (OFFLINE, GONE):
        return f"war {d} nicht erreichbar" if de else f"was offline for {d}"
    if problem.reason == LOST:
        return f"hatte {d} keine Verbindung" if de else f"had no connection for {d}"
    if fault_key(problem.check) == _RUNNING:
        return f"lief {d} nicht" if de else f"was not running for {d}"
    return f"{text}, {d} lang" if de else f"{text} for {d}"


# --- whole messages ---------------------------------------------------------


def _more(count: int, lang: str, *, devices: bool) -> str:
    if lang == DE:
        if devices:
            return (
                "und 1 weiteres Gerät" if count == 1 else f"und {count} weitere Geräte"
            )
        return "und 1 weiteres" if count == 1 else f"und {count} weitere"
    if devices:
        return "and 1 more device" if count == 1 else f"and {count} more devices"
    return f"and {count} more"


def _critical(
    message: Message, lang: str, now: datetime, names: Names
) -> tuple[str, str]:
    if len(message.problems) == 1:
        problem = message.problems[0]
        return names.device(problem.device_id), sentence(problem, lang, now, names)
    by_device: dict[str, list[Problem]] = {}
    for problem in message.problems:
        by_device.setdefault(problem.device_id, []).append(problem)
    devices = sorted(by_device, key=names.sort_key)
    count = len(message.problems)
    title = (
        f"{count} kritische Probleme" if lang == DE else f"{count} critical problems"
    )
    lines = [
        f"{names.device(device_id)}: "
        + "; ".join(_in_line(p, lang, now, names) for p in by_device[device_id])
        for device_id in devices[:MAX_DEVICES]
    ]
    if len(devices) > MAX_DEVICES:
        lines.append(_more(len(devices) - MAX_DEVICES, lang, devices=True))
    return title, "\n".join(lines)


def _over(message: Message, lang: str, names: Names) -> tuple[str, str]:
    by_device: dict[str, list[Ended]] = {}
    for ended in message.ended:
        by_device.setdefault(ended.problem.device_id, []).append(ended)
    devices = sorted(by_device, key=names.sort_key)
    again = "Wieder in Ordnung" if lang == DE else "OK again"
    if len(devices) == 1:
        texts = [over_text(e, lang, names) for e in by_device[devices[0]]]
        title = f"{again}: {names.device(devices[0])}"
        return title, " ".join(f"{_capitalized(t)}." for t in texts)
    count = len(devices)
    title = f"{again}: {count} Geräte" if lang == DE else f"{again}: {count} devices"
    lines = [
        f"{names.device(device_id)}: "
        + "; ".join(over_text(e, lang, names) for e in by_device[device_id])
        for device_id in devices[:MAX_DEVICES]
    ]
    if count > MAX_DEVICES:
        lines.append(_more(count - MAX_DEVICES, lang, devices=True))
    return title, "\n".join(lines)


def _group_key(problem: Problem, names: Names) -> tuple[str, str | None, str]:
    check = fault_key(problem.check) or value_key(problem.check) or problem.check
    return (check, problem.reason, names.integration(problem.device_id))


def _summary(
    message: Message, lang: str, now: datetime, names: Names
) -> tuple[str, str]:
    new = message.problems
    count = len(new)
    found = len(message.integrations)
    if not count and found:
        # Sent for an integration alone: no device problem to count.
        if lang == DE:
            title = (
                "1 Integration läuft nicht"
                if found == 1
                else f"{found} Integrationen laufen nicht"
            )
        else:
            title = (
                "1 integration is not running"
                if found == 1
                else f"{found} integrations are not running"
            )
    elif lang == DE:
        title = "1 neues Problem" if count == 1 else f"{count} neue Probleme"
    else:
        title = "1 new problem" if count == 1 else f"{count} new problems"
    groups: dict[tuple[str, str | None, str], set[str]] = {}
    for problem in new:
        groups.setdefault(_group_key(problem, names), set()).add(problem.device_id)
    lines: list[str] = []
    done: set[tuple[str, str | None, str]] = set()
    for problem in new:
        key = _group_key(problem, names)
        devices = sorted(groups[key], key=names.sort_key)
        if len(devices) < GROUP_MIN:
            lines.append(line(problem, lang, now, names))
            continue
        if key in done:
            continue
        done.add(key)
        examples = ", ".join(names.device(d) for d in devices[:EXAMPLES])
        what = label(problem, lang, names)
        n = len(devices)
        if lang == DE:
            lines.append(f"{n} Geräte ({key[2]}): {what}, z. B. {examples}")
        else:
            lines.append(f"{n} devices ({key[2]}): {what}, e.g. {examples}")
    for device_id, moment in message.entered:
        when = day(names.local_day(moment), lang, now)
        if lang == DE:
            what = f"Batteriewechsel am {when} ohne Rückfrage eingetragen"
        else:
            what = f"battery change on {when} entered without asking"
        lines.append(f"{names.device(device_id)}: {what}")
    tail = []
    if message.integrations:
        domains = ", ".join(domain for domain, _ in message.integrations)
        tail.append(
            f"Nicht geladen: {domains}" if lang == DE else f"Not loaded: {domains}"
        )
    if message.known:
        k = message.known
        if lang == DE:
            known = "1 bekanntes Problem" if k == 1 else f"{k} bekannte Probleme"
            tail.append(f"Weiterhin offen: {known}")
        else:
            known = "1 known problem" if k == 1 else f"{k} known problems"
            tail.append(f"Still open: {known}")
    room = MAX_LINES - len(tail)
    if len(lines) > room:
        cut = len(lines) - (room - 1)
        lines = [*lines[: room - 1], _more(cut, lang, devices=False)]
    return title, "\n".join(lines + tail)


def render(message: Message, lang: str, now: datetime, names: Names) -> tuple[str, str]:
    """Title and text of a message; a message that only clears has none."""
    if message.kind == CRITICAL:
        return _critical(message, lang, now, names)
    if message.kind == OVER:
        return _over(message, lang, names)
    if message.kind == SUMMARY:
        return _summary(message, lang, now, names)
    if message.kind == QUESTION:
        return _question(message, lang, now, names)
    return "", ""


def question_texts(
    question: Question, lang: str, now: datetime, names: Names
) -> tuple[str, str]:
    """The question and how the battery rose: ("Battery replaced on 3
    November?", "It went from 12 to 100 %."); the second is empty when the
    levels are not known."""
    de = lang == DE
    when = day(names.local_day(question.moment), lang, now)
    asked = f"Batterie am {when} gewechselt?" if de else f"Battery replaced on {when}?"
    if question.before is None or question.level is None:
        return asked, ""
    before, level = _number(round(question.before)), _number(round(question.level))
    rose = (
        f"Sie stieg von {before} auf {level} %."
        if de
        else f"It went from {before} to {level} %."
    )
    return asked, rose


def _question(
    message: Message, lang: str, now: datetime, names: Names
) -> tuple[str, str]:
    """One question: "Battery replaced on 3 November? It went from 12 to
    100 %."; four or more: how many, and the first three devices."""
    de = lang == DE
    if message.buttons:
        question = message.questions[0]
        asked, rose = question_texts(question, lang, now, names)
        text = f"{asked} {rose}" if rose else asked
        return names.device(question.device), text
    count = message.total
    devices = [names.device(q.device) for q in message.questions]
    listed = ", ".join(devices)
    if count > len(devices):
        # German puts no comma before "und"; English keeps its serial comma.
        more = _more(count - len(devices), lang, devices=True)
        listed += f" {more}" if de else f", {more}"
    if de:
        return (
            f"{count} Fragen zu Batterien",
            f"Batterie gewechselt? {listed}. Antwort auf den Geräteseiten.",
        )
    return (
        f"{count} questions about batteries",
        f"Battery replaced? {listed}. Answer on the device pages.",
    )


def answer_on_page(lang: str) -> str:
    """Added to a question for a target without buttons."""
    if lang == DE:
        return "Antwort auf der Geräteseite."
    return "Answer on the device page."


def buttons(lang: str) -> tuple[str, str]:
    """The titles of the buttons Yes and No."""
    return ("Ja", "Nein") if lang == DE else ("Yes", "No")


def for_test_message(lang: str, *, urgent: bool) -> tuple[str, str]:
    """The text of the action `test_message`, clearly marked as a test."""
    if lang == DE:
        text = "Dies ist eine Testnachricht von Dead Parrot. Es ist nichts kaputt."
        if urgent:
            text += " Sie ist dringend und kommt auch auf ein stummes Telefon."
        return "Dead Parrot: Testnachricht", text
    text = "This is a test message from Dead Parrot. Nothing is broken."
    if urgent:
        text += " It is urgent and also reaches a silent phone."
    return "Dead Parrot: test message", text


# --- the page (ADR-0014) ----------------------------------------------------

# Rows of the sentence on top; the first that fits wins (#143). A critical
# problem is the row `CRITICAL`.
EMPTY = "empty"
STARTING = "starting"
UNKNOWN = "unknown"
DAILY = "daily"
FINE = "fine"

# What Home Assistant does with an integration that is not loaded (#143).
RETRY = "retry"
FAILED = "failed"
STUCK = "stuck"
SIGN_IN = "sign_in"
INTEGRATION_STATES: Mapping[str, tuple[str, str]] = {
    RETRY: (
        "Home Assistant kann die Integration nicht starten und versucht es weiter.",
        "Home Assistant cannot start the integration and keeps trying.",
    ),
    FAILED: (
        "Home Assistant konnte die Integration nicht starten und versucht es "
        "nicht von selbst wieder.",
        "Home Assistant could not start the integration and does not try again "
        "by itself.",
    ),
    STUCK: (
        "Die Integration hängt. Erst ein Neustart von Home Assistant versucht es "
        "wieder.",
        "The integration is stuck. Only a restart of Home Assistant tries again.",
    ),
    SIGN_IN: (
        "Home Assistant verlangt eine neue Anmeldung.",
        "Home Assistant asks for a new sign-in.",
    ),
}
# Set in #143: at most this many different reasons, each cut at this length.
MAX_REASONS = 3
MAX_REASON = 200


def _counted(count: int, lang: str, de: tuple[str, str], en: tuple[str, str]) -> str:
    """The singular or plural text of the language, `{n}` the count."""
    one, many = de if lang == DE else en
    return (one if count == 1 else many).format(n=count)


def _devices(count: int, lang: str) -> str:
    return _counted(count, lang, ("1 Gerät", "{n} Geräte"), ("1 device", "{n} devices"))


def clock(moment: datetime, names: Names) -> str:
    """The local time of a moment: "08:12"."""
    local = moment if names.tz is None else moment.astimezone(names.tz)
    return local.strftime("%H:%M")


@dataclass(frozen=True, slots=True)
class Headline:
    """What the sentence on top says, in numbers of devices (#143).

    `row` is `EMPTY`, `CRITICAL`, `STARTING`, `UNKNOWN`, `DAILY` or `FINE`.
    `integrations` counts those in *Soon*; `things` the devices in *Good to
    know*, each once, and the integrations there. `judged_from` is the end of
    the startup grace, None when it is not known. `muted` counts every device
    with a problem that is hidden by a mute, each once (#201).
    """

    row: str
    critical: int = 0
    daily: int = 0
    integrations: int = 0
    judged_from: datetime | None = None
    missing: int = 0
    things: int = 0
    checked: int = 0
    unknown: int = 0
    muted: int = 0
    # The expressions of `QUIPS` on top: off with the setting `plain`. With
    # `offline_only`, every device in *Now* is `offline` (ADR-0014 section 10).
    quips: bool = False
    offline_only: bool = False


# The expressions that allude to the parrot of the name (ADR-0014 section 10,
# amendment 2027-01-01, decided by the owner in #185). They come in addition to
# the plain statement, never instead of it, and only on the page: messages,
# entities, diagnostics and the card stay plain (ADR-0008 section 7). These
# seven are all; nothing else, above all no `fault`, has one.
EX_PARROT = "ex_parrot"
STUNNED = "stunned"
FJORDS = "fjords"
SQUAWKING = "squawking"
RESTING = "resting"
PERCH = "perch"
PLUMAGE = "plumage"
QUIPS: Mapping[str, tuple[str, str]] = {
    EX_PARROT: ("Ex-Papagei", "Ex-parrot"),
    STUNNED: ("Nur betäubt", "Just stunned"),
    FJORDS: ("Sehnt sich nach den Fjorden", "Pining for the fjords"),
    SQUAWKING: ("Müde vom Krächzen", "Tired from squawking"),
    RESTING: ("Ruht sich nur aus", "Only resting"),
    PERCH: ("An die Stange genagelt", "Nailed to the perch"),
    PLUMAGE: ("Prächtiges Gefieder", "Beautiful plumage"),
}
# Value and own checks with these conditions are "nailed to the perch": a
# sensor that says nothing anymore.
_PERCH_REASONS = frozenset({OLDER_THAN, NOT_REPORTED})


def quip_key(check: str, level: str | None, reason: str | None) -> str | None:
    """The expression of a problem: a key of `QUIPS`, or None. `offline` has
    one only when it is `critical`. A muted problem is only resting: the row
    in *Muted* says so, not this function."""
    if level is None:
        return None
    if check == OFFLINE:
        return EX_PARROT if level == CRITICAL else None
    if check == DROPOUTS:
        return STUNNED
    if check == SIGNAL:
        return FJORDS
    if check == BATTERY:
        return SQUAWKING
    if (value_key(check) is not None or _is_own(check)) and reason in _PERCH_REASONS:
        return PERCH
    return None


def quip(key: str | None, lang: str) -> str | None:
    """The words of an expression in the language of the user."""
    return None if key is None else _pick(QUIPS[key], lang)


def _not_running(count: int, lang: str) -> str:
    return _counted(
        count,
        lang,
        ("1 Integration läuft nicht.", "{n} Integrationen laufen nicht."),
        ("1 integration is not running.", "{n} integrations are not running."),
    )


def _headline_critical(found: Headline, lang: str) -> tuple[str, str]:
    title = _counted(
        found.critical,
        lang,
        ("1 Gerät braucht dich jetzt", "{n} Geräte brauchen dich jetzt"),
        ("1 device needs you now", "{n} devices need you now"),
    )
    parts = []
    if found.daily:
        parts.append(
            _counted(
                found.daily,
                lang,
                (
                    "1 weiteres kannst du heute ansehen.",
                    "{n} weitere kannst du heute ansehen.",
                ),
                ("You can look at 1 more today.", "You can look at {n} more today."),
            )
        )
    if found.integrations:
        parts.append(_not_running(found.integrations, lang))
    if not parts:
        parts.append(
            "Sonst ist heute nichts zu tun."
            if lang == DE
            else "Nothing else to do today."
        )
    return title, " ".join(parts)


def _headline_starting(found: Headline, lang: str, names: Names) -> tuple[str, str]:
    de = lang == DE
    if found.judged_from is None:
        parts = [
            "Gleich werden die Geräte beurteilt."
            if de
            else "Devices are judged in a moment."
        ]
    else:
        at = clock(found.judged_from, names)
        parts = [
            f"Geräte werden ab {at} beurteilt."
            if de
            else f"Devices are judged from {at} on."
        ]
    if found.missing:
        parts.append(
            _counted(
                found.missing,
                lang,
                ("1 ist noch nicht wieder da.", "{n} sind noch nicht wieder da."),
                ("1 is not back yet.", "{n} are not back yet."),
            )
        )
    title = (
        "Home Assistant ist gerade gestartet"
        if de
        else "Home Assistant has just started"
    )
    return title, " ".join(parts)


def _headline_daily(found: Headline, lang: str) -> tuple[str, str]:
    parts = []
    if found.daily:
        parts.append(
            _counted(
                found.daily,
                lang,
                (
                    "1 Gerät solltest du heute ansehen.",
                    "{n} Geräte solltest du heute ansehen.",
                ),
                ("1 device to look at today.", "{n} devices to look at today."),
            )
        )
    if found.integrations:
        parts.append(_not_running(found.integrations, lang))
    return ("Nichts Dringendes" if lang == DE else "Nothing urgent"), " ".join(parts)


def _headline_fine(found: Headline, lang: str) -> tuple[str, str]:
    if found.things:
        parts = [
            _counted(
                found.things,
                lang,
                ("1 Ding gut zu wissen.", "{n} Dinge gut zu wissen."),
                ("1 thing good to know.", "{n} things good to know."),
            )
        ]
    else:
        parts = [
            _counted(
                found.checked,
                lang,
                ("1 Gerät geprüft.", "{n} Geräte geprüft."),
                ("1 device checked.", "{n} devices checked."),
            )
        ]
    # What "fine" does not cover, in one sentence (#169).
    de = lang == DE
    left = []
    if found.unknown:
        left.append(
            f"{found.unknown} nicht beurteilbar"
            if de
            else f"{found.unknown} cannot be judged"
        )
    if found.muted:
        left.append(f"{found.muted} stumm" if de else f"{found.muted} muted")
    if left:
        parts.append(", ".join(left) + ".")
    return ("Alles in Ordnung" if lang == DE else "Everything is fine"), " ".join(parts)


def headline(found: Headline, lang: str, names: Names) -> tuple[str, str]:
    """Title and subtitle of the sentence on top of the page."""
    if found.row == EMPTY:
        if lang == DE:
            return (
                "Noch nichts zu überwachen",
                "Sobald Home Assistant Geräte hat, erscheinen sie hier.",
            )
        return (
            "Nothing to watch yet",
            "Devices show here as soon as Home Assistant has some.",
        )
    if found.row == CRITICAL:
        title, subtitle = _headline_critical(found, lang)
        if found.quips and found.offline_only:
            # The plain title moves into the subtitle as a sentence.
            return (
                _counted(
                    found.critical,
                    lang,
                    ("1 Ex-Papagei", "{n} Ex-Papageien"),
                    ("1 ex-parrot", "{n} ex-parrots"),
                ),
                f"{title}. {subtitle}",
            )
        return title, subtitle
    if found.row == STARTING:
        return _headline_starting(found, lang, names)
    if found.row == UNKNOWN:
        if lang == DE:
            return (
                "Noch lässt sich kein Gerät beurteilen",
                "Das dauert nach dem Einrichten einen Moment.",
            )
        return "No device can be judged yet", "This takes a moment after setup."
    if found.row == DAILY:
        return _headline_daily(found, lang)
    title, subtitle = _headline_fine(found, lang)
    if found.quips:
        return quip(PLUMAGE, lang) or title, f"{title}. {subtitle}"
    return title, subtitle


def integration_subtitle(devices: int, delta: timedelta, lang: str) -> str:
    """The subtitle: "Integration läuft nicht · 3 Geräte · seit 13 Minuten"."""
    d = duration(delta, lang, since=True)
    if lang == DE:
        return f"Integration läuft nicht · {_devices(devices, lang)} · seit {d}"
    return f"integration is not running · {_devices(devices, lang)} · for {d}"


def integration_text(state: str, reasons: tuple[str, ...], lang: str) -> str:
    """What Home Assistant does, and at most three different reasons."""
    parts = []
    if state in INTEGRATION_STATES:
        parts.append(_pick(INTEGRATION_STATES[state], lang))
    seen: list[str] = []
    for reason in reasons:
        cut = reason.strip()[:MAX_REASON]
        if cut and cut not in seen:
            seen.append(cut)
    for reason in seen[:MAX_REASONS]:
        parts.append(
            f"Grund laut Home Assistant: «{reason}»"
            if lang == DE
            else f'Reason given by Home Assistant: "{reason}"'
        )
    return " ".join(parts)


def missing_title(count: int, lang: str) -> str:
    """The title: "6 Geräte sind seit dem Neustart noch nicht wieder da"."""
    return _counted(
        count,
        lang,
        (
            "1 Gerät ist seit dem Neustart noch nicht wieder da",
            "{n} Geräte sind seit dem Neustart noch nicht wieder da",
        ),
        (
            "1 device is not back since the restart",
            "{n} devices are not back since the restart",
        ),
    )


def started_at(moment: datetime, lang: str, now: datetime, names: Names) -> str:
    """When it started: "Home Assistant started at 08:02", with the day when
    not today."""
    at = clock(moment, names)
    if names.local_day(moment) != names.local_day(now):
        at = f"{day(names.local_day(moment), lang, now)}, {at}"
    if lang == DE:
        return f"Home Assistant startete um {at}"
    return f"Home Assistant started at {at}"


def not_loaded(lang: str) -> tuple[str, str]:
    """Title and subtitle while Dead Parrot itself is not running (#144)."""
    if lang == DE:
        return (
            "Dead Parrot läuft gerade nicht",
            "Mehr steht unter Einstellungen, Geräte & Dienste.",
        )
    return "Dead Parrot is not running", "See Settings, Devices & services."


def not_back(lang: str) -> str:
    """A device whose cause is over and that is not back yet."""
    return "Noch nicht wieder da" if lang == DE else "Not back yet"


def heading(problem: Problem, lang: str, names: Names) -> str:
    """What a problem is, as a heading: "Batterie schwach"."""
    return _capitalized(label(problem, lang, names))


def with_devices(what: str, count: int, lang: str) -> str:
    """With a count: "Batterie schwach · 4 Geräte"; without `what` the count
    alone."""
    return f"{what} · {_devices(count, lang)}" if what else _devices(count, lang)


def together(count: int, lang: str) -> tuple[str, str]:
    """Subtitle and text of a shared incident (ADR-0004)."""
    if lang == DE:
        return (
            f"{_devices(count, lang)} · gleichzeitig",
            "Sie haben gleichzeitig begonnen, wohl aus einem gemeinsamen Grund.",
        )
    return (
        f"{_devices(count, lang)} · at the same time",
        "They began together, probably for one reason.",
    )


def dropped_until(last: datetime, lang: str, now: datetime, names: Names) -> str:
    """A `dropouts` problem that is over: "fiel bis 06:40 oft kurz aus", with
    the day when that was yesterday (ADR-0014 section 5)."""
    at = clock(last, names)
    yesterday = names.local_day(last) != names.local_day(now)
    if lang == DE:
        return f"fiel bis {'gestern ' if yesterday else ''}{at} oft kurz aus"
    return f"kept dropping out until {at}{' yesterday' if yesterday else ''}"


def dropped_sentence(last: datetime, lang: str, now: datetime, names: Names) -> str:
    """The same as a sentence, among the other problems of the device."""
    return f"{_capitalized(dropped_until(last, lang, now, names))}."


def dropped_subtitle(last: datetime, lang: str, now: datetime, names: Names) -> str:
    """The same as the subtitle of its entry."""
    return _capitalized(dropped_until(last, lang, now, names))


def restart_hint(
    started: datetime, first: datetime, lang: str, now: datetime, names: Names
) -> str:
    """What the uptime sensor proves about the dropouts since `first`, the
    start of the first of the 24 hours (ADR-0014 section 6). Nothing about
    cables: that would be a guess."""
    if started < first:
        on = day(names.local_day(started), lang, now)
        if lang == DE:
            return f"Kein Neustart seit dem {on}, also war es nicht ohne Strom."
        return f"It has not restarted since {on}, so it was not without power."
    today = names.local_day(started) == names.local_day(now)
    at = clock(started, names)
    if lang == DE:
        return f"Neu gestartet {'heute' if today else 'gestern'} um {at}."
    return f"It restarted {'today' if today else 'yesterday'} at {at}."


# --- the tab *House* (ADR-0014 sections 5 and 7) -----------------------------

# Why a device is `unknown`; `house.why` picks the first that fits (#152).
WHY_INTEGRATION = "integration"
WHY_RESTART = "restart"
WHY_SILENT = "silent"
WHY_LEARNING = "learning"
WHY_NEVER_UNAVAILABLE = "never_unavailable"
WHY_CONTROLLER = "controller"
WHY_OFFLINE_OFF = "offline_off"
WHY_NO_STATE = "no_state"
WHY: Mapping[str, tuple[str, str]] = {
    WHY_INTEGRATION: (
        "Die Integration läuft nicht.",
        "Its integration is not running.",
    ),
    WHY_RESTART: (
        "Seit dem Neustart noch nicht wieder da.",
        "Not back since the restart.",
    ),
    WHY_SILENT: (
        "Hat nur Ereignisse, Tasten oder Updates, und die sagen nicht, ob es da ist.",
        "Has only events, buttons or updates, and they do not tell whether it "
        "is there.",
    ),
    WHY_LEARNING: (
        "Der übliche Empfang wird noch gelernt.",
        "Its usual signal is still being learned.",
    ),
    WHY_NEVER_UNAVAILABLE: (
        "Home Assistant merkt nicht, wenn es weg ist.",
        "Home Assistant does not notice when it is gone.",
    ),
    WHY_CONTROLLER: (
        "Sein Controller antwortet nicht.",
        "Its controller does not answer.",
    ),
    WHY_OFFLINE_OFF: (
        "Nicht erreichbar, aber diese Prüfung ist ausgeschaltet.",
        "Offline, but you switched that check off.",
    ),
    WHY_NO_STATE: ("Hat noch keinen Zustand.", "Has no state yet."),
}

# Why a device has no check at all, in the order of the box "Not checked".
LEFT_OUT = "left_out"
SWITCHED_OFF = "switched_off"
OFTEN_OFF = "often_off"
NOT_CHECKED: Mapping[str, tuple[str, str]] = {
    LEFT_OUT: ("In den Optionen ausgelassen", "Left out in the options"),
    SWITCHED_OFF: ("Du hast die Prüfung ausgeschaltet", "You switched the check off"),
    OFTEN_OFF: (
        "Diese Art Gerät ist oft ausgeschaltet",
        "This kind of device is often switched off",
    ),
}

# What a level asks of the user, after the sentence of a problem.
_NEEDS: Mapping[str, tuple[str, str]] = {
    "critical": ("Braucht dich jetzt.", "Needs you now."),
    "daily": ("Braucht dich bald.", "Needs you soon."),
    "info": ("Gut zu wissen.", "Good to know."),
}


def why(key: str, lang: str) -> str:
    """Why a device is `unknown`, as a sentence."""
    return _pick(WHY[key], lang)


def not_checked_title(key: str, lang: str) -> str:
    """The heading of one reason in the box "Not checked"."""
    return _pick(NOT_CHECKED[key], lang)


def with_level(text: str, level: str, lang: str) -> str:
    """The sentence of a problem and its level in words: "... Braucht dich
    bald."."""
    return f"{text} {_pick(_NEEDS[level], lang)}"


def muted_sentence(text: str, lang: str) -> str:
    """The sentence of a muted problem: "Stumm: ..."."""
    return f"{'Stumm' if lang == DE else 'Muted'}: {text}"


def room_words(now: int, soon: int, know: int, ok: int, unknown: int, lang: str) -> str:
    """What the colours of a tile say: "1 jetzt, 3 bald, 2 zu wissen"."""
    de = lang == DE
    parts = [
        f"{count} {word}"
        for count, word in (
            (now, "jetzt" if de else "now"),
            (soon, "bald" if de else "soon"),
            (know, "zu wissen" if de else "to know"),
        )
        if count
    ]
    if parts:
        return ", ".join(parts)
    if ok:
        return "in Ordnung" if de else "fine"
    if unknown:
        return "nicht beurteilt" if de else "not judged"
    # Only muted devices: they are not fine, and nothing to judge.
    return "stumm" if de else "muted"


def no_room(lang: str) -> str:
    """The name of the tile of the devices without a room."""
    return "Kein Raum" if lang == DE else "No room"


# --- the tab *Setup* (ADR-0014 section 8) -------------------------------------

# The German names of the automatic groups; the English ones are the titles
# of their subentries (`groups.TITLES`).
GROUP_TITLES_DE: Mapping[str, str] = {
    "pets": "Haustiere",
    "often_off": "Oft ausgeschaltet",
    "network": "Netzwerk",
    "locks": "Schlösser",
    "solar": "Solar",
    "bluetooth": "Bluetooth",
    "matter": "Matter",
    "zwave": "Z-Wave",
    "zigbee": "Zigbee",
    "wifi": "WLAN",
    "other": "Andere Geräte",
}

# What a mute is about when it is not a problem the texts name already.
_ABOUT: Mapping[str, tuple[str, str]] = {
    OFFLINE: ("Nicht erreichbar", "Offline"),
    DROPOUTS: ("Fällt oft kurz aus", "Keeps dropping out"),
    BATTERY: ("Batterie schwach", "Battery low"),
    SIGNAL: ("Signal schwächer als üblich", "Signal weaker than usual"),
    UPDATE: ("Update fehlgeschlagen", "Update failed"),
}
_EVERYTHING = ("Alle Prüfungen", "Every check")


def group_title(key: str, english: str, lang: str) -> str:
    """The name of an automatic group in the language of the user."""
    if lang == DE:
        return GROUP_TITLES_DE.get(key, english)
    return english


def mute_about(check: str | None, lang: str, names: Names) -> str:
    """What a mute is about: "Batterie schwach", "Alle Prüfungen"."""
    if check is None:
        return _pick(_EVERYTHING, lang)
    if check in _ABOUT:
        return _pick(_ABOUT[check], lang)
    if _is_own(check):
        return names.checks.get(check, check)
    if (key := value_key(check)) is not None:
        return _capitalized(_pick(VALUES[key][0], lang)) if key in VALUES else key
    if (key := fault_key(check)) is not None:
        return _capitalized(_pick(FAULTS[key], lang)) if key in FAULTS else key
    return _capitalized(_pick(_UNKNOWN, lang))


def messages_line(targets: int, summary: str, lang: str) -> str:
    """What is set for the messages: "1 Empfänger, Sammelmeldung um 08:00";
    `summary` is the local time of the summary."""
    if not targets:
        if lang == DE:
            return "kein Empfänger gewählt, es kommt keine Meldung"
        return "no recipient chosen, no message is sent"
    # A target is not always a phone: a tablet, a speaker, a notify action (#201).
    recipients = _counted(
        targets,
        lang,
        ("1 Empfänger", "{n} Empfänger"),
        ("1 recipient", "{n} recipients"),
    )
    if lang == DE:
        return f"{recipients}, Sammelmeldung um {summary}"
    return f"{recipients}, summary at {summary}"


def groups_line(count: int, own: int, lang: str) -> str:
    """What is set for the groups: "8 Gruppen, 1 eigene"."""
    if not count:
        return "keine Gruppe" if lang == DE else "no group"
    text = _counted(count, lang, ("1 Gruppe", "{n} Gruppen"), ("1 group", "{n} groups"))
    if own:
        text += ", " + _counted(
            own, lang, ("1 eigene", "{n} eigene"), ("1 of your own", "{n} of your own")
        )
    return text


def devices_line(checked: int, left_out: int, lang: str) -> str:
    """What is watched: "42 geprüft, 5 ausgelassen"."""
    if lang == DE:
        return f"{checked} geprüft, {left_out} ausgelassen"
    return f"{checked} checked, {left_out} left out"


def batteries_line(missing: int, lang: str) -> str:
    """What is missing of the battery types: "2 Typen fehlen"."""
    if not missing:
        return "alle Typen eingetragen" if lang == DE else "every type entered"
    return _counted(
        missing,
        lang,
        ("1 Typ fehlt", "{n} Typen fehlen"),
        ("1 type missing", "{n} types missing"),
    )


def muted_line(count: int, lang: str) -> str:
    """What is muted: "2 Probleme"; "nichts" without a mute."""
    if not count:
        return "nichts" if lang == DE else "nothing"
    return _counted(
        count, lang, ("1 Problem", "{n} Probleme"), ("1 problem", "{n} problems")
    )
