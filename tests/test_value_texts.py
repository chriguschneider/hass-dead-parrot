"""The words of the messages for value and own checks, pure (#54)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot import texts
from custom_components.dead_parrot.defaults import VALUE_RULES
from custom_components.dead_parrot.levels import Level
from custom_components.dead_parrot.messages import (
    CRITICAL,
    OVER,
    SUMMARY,
    Ended,
    Message,
    Problem,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
DISK = "sensor.home_server_disk"
NAMES = texts.Names(
    devices={"server": ("Home server", "systemmonitor"), "box": ("Freezer", "zha")},
    entities={DISK: "Disk use /"},
    units={DISK: "%", "sensor.cpu": "°C"},
    checks={"own:a1": "Freezer too warm", "own:b2": "Zigbee silent"},
)


def _problem(check: str, **more: object) -> Problem:
    return Problem(device_id="server", check=check, level=Level.CRITICAL, **more)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("problem", "de", "en"),
    [
        (
            _problem("value:disk", value=91.0, entity=DISK, reason="above"),
            "Speicherplatz zu 91 % belegt",
            "disk 91 % full",
        ),
        # A second mount point: the registry id is not part of the text.
        (
            _problem("value:disk:0123abcd", value=95.5, entity=DISK),
            "Speicherplatz zu 95.5 % belegt",
            "disk 95.5 % full",
        ),
        (
            _problem("value:temperature", value=83.0, entity="sensor.cpu"),
            "Prozessor bei 83 °C",
            "processor at 83 °C",
        ),
        # Without a unit the number alone.
        (
            _problem("value:memory", value=96.0, entity="sensor.memory"),
            "Arbeitsspeicher zu 96 belegt",
            "memory 96 in use",
        ),
        (
            _problem("value:backup", value=40.0, since=NOW - timedelta(hours=40)),
            "letztes Backup vor 40 Stunden",
            "last backup 40 hours ago",
        ),
        (
            _problem("value:backup", value=80.0, since=NOW - timedelta(days=3)),
            "letztes Backup vor 3 Tagen",
            "last backup 3 days ago",
        ),
        (
            _problem("value:detergent", since=NOW - timedelta(hours=2)),
            "Reinigungsmittel fast leer, seit 2 Stunden",
            "detergent low, for 2 hours",
        ),
        # An own check by its name, with the value when it is a number.
        (
            _problem("own:a1", value=-9.5, reason="above"),
            "Freezer too warm: -9.5",
            "Freezer too warm: -9.5",
        ),
        (
            _problem("own:b2", since=NOW - timedelta(minutes=45)),
            "Zigbee silent, seit 45 Minuten",
            "Zigbee silent, for 45 minutes",
        ),
    ],
)
def test_phrase(problem: Problem, de: str, en: str) -> None:
    assert texts.phrase(problem, texts.DE, NOW, NAMES) == de
    assert texts.phrase(problem, texts.EN, NOW, NAMES) == en


def test_every_row_of_the_table_has_a_text() -> None:
    for key, _ in VALUE_RULES.values():
        assert key in texts.VALUES, key
        (label_de, label_en), with_value = texts.VALUES[key]
        assert label_de and label_en
        assert "ß" not in label_de
        if with_value is not None:
            assert all("{v}" in text and "ß" not in text for text in with_value)


def test_whole_messages() -> None:
    disk = _problem("value:disk", value=91.0, entity=DISK)
    title, text = texts.render(Message(CRITICAL, "t", (disk,)), texts.DE, NOW, NAMES)
    assert (title, text) == ("Home server", "Speicherplatz zu 91 % belegt.")

    own = Problem(
        "box", "own:a1", Level.DAILY, since=NOW - timedelta(hours=3), value=-9.5
    )
    _, text = texts.render(Message(SUMMARY, problems=(own,)), texts.EN, NOW, NAMES)
    assert text == "Freezer: Freezer too warm: -9.5"

    ended = Ended(own, NOW)
    title, text = texts.render(Message(OVER, "t", ended=(ended,)), texts.DE, NOW, NAMES)
    assert (title, text) == (
        "Wieder in Ordnung: Freezer",
        "Freezer too warm, 3 Stunden lang.",
    )
    backup = _problem("value:backup", since=NOW - timedelta(hours=50))
    _, text = texts.render(
        Message(OVER, "t", ended=(Ended(backup, NOW),)), texts.EN, NOW, NAMES
    )
    assert text == "No recent backup for 2 days."


def test_two_disks_of_five_servers_are_one_line() -> None:
    devices = {f"s{i}": (f"Server {i}", "systemmonitor") for i in range(5)}
    names = texts.Names(devices=devices, units={DISK: "%"})
    problems = tuple(
        Problem(f"s{i}", f"value:disk:{i}", Level.DAILY, value=90.0, entity=DISK)
        for i in range(5)
    )
    _, text = texts.render(Message(SUMMARY, problems=problems), texts.EN, NOW, names)
    assert text == (
        "5 devices (systemmonitor): disk space low, e.g. Server 0, Server 1"
    )
