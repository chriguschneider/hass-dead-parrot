"""The texts of the messages, in German and English (#52). Pure."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from custom_components.dead_parrot import texts
from custom_components.dead_parrot.checks import BATTERY, DROPOUTS, OFFLINE, SIGNAL
from custom_components.dead_parrot.checks.fault import LOST
from custom_components.dead_parrot.defaults import FAULT_CLASSES
from custom_components.dead_parrot.levels import Level
from custom_components.dead_parrot.messages import (
    CRITICAL,
    OVER,
    SUMMARY,
    Ended,
    Message,
    Problem,
)
from custom_components.dead_parrot.texts import DE, EN, LANGUAGES, Names, render

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

# Every fault key of the table in defaults.py (#48, #52), as the devices name
# them; the device classes come from FAULT_CLASSES.
TABLE_KEYS = (
    "smoke_alarm_detected",
    "co_alarm_detected",
    "overheating",
    "overpowering",
    "overcurrent",
    "overvoltage",
    "overheating_with_channel_name",
    "overvoltage_with_channel_name",
    "restart_required",
    "lock",
    "disk_exceed_bad_sector_thr",
    "disk_below_remain_life_thr",
    "status",
    "error",
    "alarm",
    "alarms",
    "weak_panel",
)

# Every check and reason that can be `daily` or `critical`.
REASONS = (
    (OFFLINE, "gone", None),
    (DROPOUTS, "dropouts", 7.0),
    (BATTERY, "low", 8.0),
    (BATTERY, "low", None),
    (SIGNAL, "weaker", -70.0),
    (SIGNAL, "weak", -80.0),
)


def _problem(check: str, reason: str | None = None, **kw) -> Problem:
    kw.setdefault("since", NOW - timedelta(hours=3))
    return Problem("d", check, Level.CRITICAL, reason, **kw)


NAMES = Names(
    {
        "d": ("Garden Sensor", "shelly"),
        "ap": ("Access Point Attic", "unifi"),
        "lock": ("Front Door Lock", "zwave_js"),
    },
    {"binary_sensor.leak": "Leak Sensor"},
)


def _all_texts() -> list[str]:
    found = []
    problems = [_problem(c, r, value=v) for c, r, v in REASONS]
    problems += [
        _problem(f"fault:{key}", "fault")
        for key in (*TABLE_KEYS, *sorted(FAULT_CLASSES))
    ]
    for lang in LANGUAGES:
        for problem in problems:
            found.append(texts.sentence(problem, lang, NOW, NAMES))
            found.append(texts.line(problem, lang, NOW, NAMES))
            found.append(texts.over_text(Ended(problem, NOW), lang, NAMES))
        found += render(Message(CRITICAL, "t", tuple(problems)), lang, NOW, NAMES)
        found += render(
            Message(SUMMARY, problems=tuple(problems), known=3), lang, NOW, NAMES
        )
        found += texts.for_test_message(lang, urgent=True)
    return found


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize(("check", "reason", "value"), REASONS)
def test_every_check_and_reason_has_a_text(
    lang: str, check: str, reason: str, value: float | None
) -> None:
    problem = _problem(check, reason, value=value)
    assert texts.label(problem, lang, NAMES) == texts._pick(
        texts.LABELS[(check, reason)], lang
    )


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("key", [*TABLE_KEYS, *sorted(FAULT_CLASSES)])
def test_every_fault_of_the_table_has_a_text(lang: str, key: str) -> None:
    problem = _problem(f"fault:{key}", "fault", entity="binary_sensor.leak")
    assert texts.fault_key(problem.check) in texts.FAULTS
    assert texts.label(problem, lang, NAMES) != "Leak Sensor"


def test_an_unknown_fault_key_is_the_name_of_its_sensor() -> None:
    problem = _problem("fault:tank_empty:abc123", "fault", entity="binary_sensor.leak")
    for lang in LANGUAGES:
        assert texts.label(problem, lang, NAMES) == "Leak Sensor"


def test_swiss_spelling() -> None:
    for text in _all_texts():
        assert "ß" not in text


def test_german_and_english_differ() -> None:
    for (check, reason), (de, en) in texts.LABELS.items():
        assert de != en, (check, reason)


def test_the_examples_of_the_issue() -> None:
    dropouts = Problem(
        "ap", DROPOUTS, Level.CRITICAL, "dropouts", NOW, 7.0, affected=12
    )
    assert render(Message(CRITICAL, "t", (dropouts,)), DE, NOW, NAMES) == (
        "Access Point Attic",
        "Fällt oft kurz aus: 7-mal in der letzten Stunde. 12 Geräte sind betroffen.",
    )
    lock = Problem("lock", OFFLINE, Level.CRITICAL, "gone", NOW - timedelta(minutes=15))
    assert render(Message(CRITICAL, "t", (lock,)), DE, NOW, NAMES) == (
        "Front Door Lock",
        "Seit 15 Minuten nicht erreichbar.",
    )
    ended = Ended(lock, lock.since + timedelta(hours=2))
    assert render(Message(OVER, "t", ended=(ended,)), DE, NOW, NAMES) == (
        "Wieder in Ordnung: Front Door Lock",
        "War 2 Stunden nicht erreichbar.",
    )
    garden = Problem("d", OFFLINE, Level.DAILY, "gone", NOW - timedelta(hours=12))
    others = (
        Problem("ap", BATTERY, Level.DAILY, "low", value=8.0),
        Problem("lock", BATTERY, Level.DAILY, "low", value=9.5),
    )
    title, text = render(Message(SUMMARY, problems=(garden, *others)), DE, NOW, NAMES)
    assert title == "3 neue Probleme"
    assert text.splitlines() == [
        "Garden Sensor: seit 12 Stunden nicht erreichbar",
        # The battery as #74 says it; without a type or a change, no more.
        "Access Point Attic: Batterie 8 %",
        "Front Door Lock: Batterie 9.5 %",
    ]


@pytest.mark.parametrize("key", ["connectivity", "ethernet", "connection_state"])
def test_a_lost_connection_says_so(key: str) -> None:
    """Whatever the key of the sensor: the connection is lost (#98)."""
    bridge = Problem(
        "d",
        f"fault:{key}",
        Level.CRITICAL,
        LOST,
        NOW - timedelta(minutes=15),
        affected=10,
        entity="binary_sensor.leak",
    )
    assert render(Message(CRITICAL, "t", (bridge,)), DE, NOW, NAMES) == (
        "Garden Sensor",
        "Seit 15 Minuten keine Verbindung. 10 Geräte sind betroffen.",
    )
    assert render(Message(CRITICAL, "t", (bridge,)), EN, NOW, NAMES) == (
        "Garden Sensor",
        "Connection lost for 15 minutes. 10 devices are affected.",
    )
    ended = Ended(bridge, NOW + timedelta(minutes=45))
    assert texts.over_text(ended, DE, NAMES) == "hatte 1 Stunde keine Verbindung"
    assert texts.over_text(ended, EN, NAMES) == "had no connection for 1 hour"
    for lang in LANGUAGES:
        assert texts.label(bridge, lang, NAMES) == texts._pick(texts._LOST, lang)
        assert "problem" not in texts.line(bridge, lang, NOW, NAMES).lower()


def test_a_stopped_app_is_not_running() -> None:
    """An app of the Supervisor that has stopped (#99)."""
    app = Problem(
        "d",
        "fault:running",
        Level.DAILY,
        "fault",
        NOW - timedelta(minutes=15),
        entity="binary_sensor.leak",
    )
    assert render(Message(CRITICAL, "t", (app,)), DE, NOW, NAMES) == (
        "Garden Sensor",
        "Läuft seit 15 Minuten nicht.",
    )
    assert render(Message(CRITICAL, "t", (app,)), EN, NOW, NAMES) == (
        "Garden Sensor",
        "Not running for 15 minutes.",
    )
    assert texts.label(app, DE, NAMES) == "läuft nicht"
    assert texts.label(app, EN, NAMES) == "is not running"
    ended = Ended(app, NOW + timedelta(minutes=45))
    assert texts.over_text(ended, DE, NAMES) == "lief 1 Stunde nicht"
    assert texts.over_text(ended, EN, NAMES) == "was not running for 1 hour"


def test_a_battery_says_what_is_needed() -> None:
    """The example of #74; the parts that are unknown are left out."""
    names = Names(
        {"d": ("Garden Sensor", "zha"), "lock": ("Front Door Lock", "zwave_js")},
        batteries={
            "d": ("2× AAA", date(2026, 11, 3)),
            "lock": ("", date(2025, 6, 1)),
        },
    )
    low = Problem("d", BATTERY, Level.DAILY, "low", value=8.0)
    assert render(Message(SUMMARY, problems=(low,)), EN, NOW, names)[1] == (
        "Garden Sensor: battery 8 %, needs 2× AAA, last changed on 3 November"
    )
    assert render(Message(CRITICAL, "t", (low,)), DE, NOW, names)[1] == (
        "Batterie 8 %, braucht 2× AAA, zuletzt gewechselt am 3. November."
    )
    assert render(Message(CRITICAL, "t", (low,)), EN, NOW, names)[1] == (
        "Battery 8 %, needs 2× AAA, last changed on 3 November."
    )
    # No type, a change in another year, a binary sensor without a value.
    binary = Problem("lock", BATTERY, Level.DAILY, "low")
    assert texts.line(binary, DE, NOW, names) == (
        "Front Door Lock: Batterie schwach, zuletzt gewechselt am 1. Juni 2025"
    )
    assert texts.line(binary, EN, NOW, names) == (
        "Front Door Lock: battery low, last changed on 1 June 2025"
    )
    # Nothing known: the level alone.
    assert texts.line(low, EN, NOW, NAMES) == "Garden Sensor: battery 8 %"


def test_english() -> None:
    lock = Problem("lock", OFFLINE, Level.CRITICAL, "gone", NOW - timedelta(minutes=15))
    assert render(Message(CRITICAL, "t", (lock,)), EN, NOW, NAMES) == (
        "Front Door Lock",
        "Offline for 15 minutes.",
    )
    ended = Ended(lock, lock.since + timedelta(days=2, hours=1))
    assert render(Message(OVER, "t", ended=(ended,)), EN, NOW, NAMES) == (
        "OK again: Front Door Lock",
        "Was offline for 2 days.",
    )


@pytest.mark.parametrize(
    ("delta", "lang", "since", "expected"),
    [
        (timedelta(seconds=10), DE, True, "1 Minute"),
        (timedelta(minutes=15), DE, True, "15 Minuten"),
        (timedelta(hours=1, minutes=59), DE, True, "1 Stunde"),
        (timedelta(hours=3), DE, True, "3 Stunden"),
        (timedelta(hours=47), DE, True, "47 Stunden"),
        (timedelta(days=2), DE, True, "2 Tagen"),
        (timedelta(days=2), DE, False, "2 Tage"),
        (timedelta(days=1, hours=23), EN, False, "47 hours"),
        (timedelta(days=3), EN, True, "3 days"),
        (timedelta(minutes=1), EN, True, "1 minute"),
    ],
)
def test_durations_in_words(
    delta: timedelta, lang: str, since: bool, expected: str
) -> None:
    assert texts.duration(delta, lang, since=since) == expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [("de", DE), ("de-CH", DE), ("de_AT", DE), ("en", EN), ("fr", EN), (None, EN)],
)
def test_language(code: str | None, expected: str) -> None:
    assert texts.language(code) == expected


def test_the_area_is_added_unless_the_name_has_it() -> None:
    assert texts.display_name("Front Door Lock", "Hall") == "Front Door Lock (Hall)"
    assert texts.display_name("Garden Sensor", "Garden") == "Garden Sensor"
    assert texts.display_name("Garden Sensor", None) == "Garden Sensor"


@pytest.mark.parametrize(
    ("name", "manufacturer", "model", "expected"),
    [
        ("Garden Sensor", "Acme", "TH-1", "Garden Sensor"),
        (None, "Acme", "TH-1", "Acme TH-1"),
        ("", "Acme", None, "Acme"),
        (None, None, "TH-1", "TH-1"),
        (None, None, None, "abc123"),
        (None, "", "", "abc123"),
    ],
)
def test_a_device_without_a_name_is_named_by_its_make(
    name: str | None, manufacturer: str | None, model: str | None, expected: str
) -> None:
    assert texts.device_name(name, manufacturer, model, "abc123") == expected


def test_five_devices_of_one_kind_are_one_line() -> None:
    names = Names({f"s{n}": (f"Sensor {n}", "shelly") for n in range(6)})
    problems = tuple(
        Problem(f"s{n}", OFFLINE, Level.DAILY, "gone", NOW - timedelta(hours=2))
        for n in range(6)
    )
    _, text = render(Message(SUMMARY, problems=problems), DE, NOW, names)
    assert text.splitlines() == [
        "6 Geräte (shelly): nicht erreichbar, z. B. Sensor 0, Sensor 1"
    ]
    # Four are four lines.
    _, text = render(Message(SUMMARY, problems=problems[:4]), EN, NOW, names)
    assert len(text.splitlines()) == 4


def test_more_than_eight_lines_are_cut() -> None:
    names = Names({f"s{n}": (f"Sensor {n}", f"integration{n}") for n in range(12)})
    problems = tuple(
        Problem(f"s{n}", OFFLINE, Level.DAILY, "gone", NOW - timedelta(hours=2))
        for n in range(12)
    )
    message = Message(SUMMARY, problems=problems, known=2, integrations=(("hue", NOW),))
    _, text = render(message, DE, NOW, names)
    lines = text.splitlines()
    assert len(lines) == 8
    assert lines[5] == "und 7 weitere"
    assert lines[6:] == ["Nicht geladen: hue", "Weiterhin offen: 2 bekannte Probleme"]
