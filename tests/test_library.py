"""The device library: format, loading and matching (#101, ADR-0012).

Every device here is invented. The first test checks the shipped file, so a
wrong entry fails CI.
"""

import ast
import json
import logging
from datetime import timedelta
from pathlib import Path

import pytest

from custom_components.dead_parrot import library
from custom_components.dead_parrot.library import (
    FILE,
    NOTES_FILE,
    NOTES_LICENSE,
    NOTES_SOURCE,
    Battery,
    Invalid,
    Known,
    Library,
    Model,
    Offline,
    check,
    check_notes,
    load,
    load_notes,
    read,
    read_all,
)

SOURCE = "https://example.com/manual"


def _entry(match, **fields):
    return {"match": match, "source": SOURCE, **fields}


def _library(*raw):
    return Library(tuple(check(item) for item in raw))


DOOR = Model(manufacturer="Example", model="Door 1", integrations=frozenset({"zha"}))


def test_shipped_file_is_valid():
    raw = json.loads(FILE.read_text(encoding="utf-8"))
    assert isinstance(raw, list)
    entries = [check(item) for item in raw]
    matches = [entry.match for entry in entries]
    assert len(matches) == len(set(matches)), "two entries with the same match"


def test_shipped_file_is_in_the_package():
    assert FILE.parent.parent == Path(library.__file__).parent
    assert FILE.is_file()


def test_no_homeassistant_import():
    tree = ast.parse(Path(library.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
        else:
            continue
        assert not any(m.split(".")[0] == "homeassistant" for m in mods)


def test_full_entry_is_read():
    entry = check(
        _entry(
            {"integration": "zha", "manufacturer": "Example", "model": "Door 1"},
            battery={"type": "CR2032", "quantity": 1},
            offline={"level": "daily", "after": 2880},
        )
    )
    assert entry.source == SOURCE
    assert entry.battery == Battery("CR2032", 1)
    assert entry.offline == Offline("daily", timedelta(minutes=2880))


@pytest.mark.parametrize(
    "raw",
    [
        "not an object",
        {"match": {"manufacturer": "A", "model": "B"}, "battery": {"type": "AA"}},
        _entry({"manufacturer": "A", "model": "B"}, battery={"type": "AA"}, x=1),
        _entry({"manufacturer": "A", "model": "B"}),
        _entry({"manufacturer": "A"}, battery={"type": "AA"}),
        _entry({"model": "B"}, battery={"type": "AA"}),
        _entry({"manufacturer": "A", "model": ""}, battery={"type": "AA"}),
        _entry(
            {"manufacturer": "A", "model": "B", "name": "C"}, battery={"type": "AA"}
        ),
        _entry(
            {"manufacturer": "A", "model": "B", "model_match_method": "regex"},
            battery={"type": "AA"},
        ),
        _entry({"manufacturer": "A", "model": "B"}, battery={}),
        _entry({"manufacturer": "A", "model": "B"}, battery={"type": "AA", "q": 1}),
        _entry(
            {"manufacturer": "A", "model": "B"}, battery={"type": "AA", "quantity": 0}
        ),
        _entry(
            {"manufacturer": "A", "model": "B"}, battery={"type": "AA", "quantity": 101}
        ),
        _entry(
            {"manufacturer": "A", "model": "B"},
            battery={"type": "AA", "quantity": True},
        ),
        _entry({"manufacturer": "A", "model": "B"}, offline={}),
        _entry({"manufacturer": "A", "model": "B"}, offline={"level": "loud"}),
        _entry({"manufacturer": "A", "model": "B"}, offline={"after": -1}),
        _entry(
            {"manufacturer": "A", "model": "B"}, offline={"after": 14 * 24 * 60 + 1}
        ),
        _entry({"manufacturer": "A", "model": "B"}, offline={"after": 1.5}),
        {
            **_entry({"manufacturer": "A", "model": "B"}, battery={"type": "AA"}),
            "source": "",
        },
        {
            **_entry({"manufacturer": "A", "model": "B"}, battery={"type": "AA"}),
            "source": "my neighbour",
        },
    ],
)
def test_wrong_entry_is_refused(raw):
    with pytest.raises(Invalid):
        check(raw)


@pytest.mark.parametrize("source", ["https://example.com/a", "#101"])
@pytest.mark.parametrize("offline", [{"level": "off"}, {"after": 0}, {"after": 20160}])
def test_limits_of_set_check_are_accepted(source, offline):
    entry = check(
        {
            **_entry({"manufacturer": "A", "model": "B"}, offline=offline),
            "source": source,
        }
    )
    assert entry.offline is not None


def test_upper_and_lower_case():
    lib = _library(
        _entry({"manufacturer": "EXAMPLE", "model": "door 1"}, battery={"type": "AA"})
    )
    assert lib.battery(DOOR) == Battery("AA")
    assert lib.battery(Model("example", "DOOR 1")) == Battery("AA")


@pytest.mark.parametrize(
    ("method", "wanted", "hit", "miss"),
    [
        ("startswith", "Door", "Door 1", "Big Door"),
        ("endswith", "1", "Door 1", "Door 12"),
        ("contains", "oor", "Door 1", "Window 1"),
    ],
)
def test_model_match_method(method, wanted, hit, miss):
    lib = _library(
        _entry(
            {"manufacturer": "Example", "model": wanted, "model_match_method": method},
            battery={"type": "AA"},
        )
    )
    assert lib.battery(Model("Example", hit)) == Battery("AA")
    assert lib.battery(Model("Example", miss)) is None


def test_exact_model_without_method():
    lib = _library(
        _entry({"manufacturer": "Example", "model": "Door"}, battery={"type": "AA"})
    )
    assert lib.battery(Model("Example", "Door 1")) is None


def test_model_id_and_hw_version():
    lib = _library(
        _entry(
            {"manufacturer": "Example", "model": "Door 1", "model_id": "D1-EU"},
            battery={"type": "AA"},
        ),
        _entry(
            {"manufacturer": "Example", "model": "Door 1", "hw_version": "2.0"},
            battery={"type": "AAA"},
        ),
    )
    assert lib.battery(Model("Example", "Door 1", model_id="d1-eu")) == Battery("AA")
    assert lib.battery(Model("Example", "Door 1", hw_version="2.0")) == Battery("AAA")
    assert lib.battery(Model("Example", "Door 1", model_id="D1-US")) is None
    assert lib.battery(Model("Example", "Door 1")) is None


def test_integration():
    lib = _library(
        _entry(
            {"manufacturer": "Example", "model": "Door 1", "integration": "ZHA"},
            battery={"type": "AA"},
        )
    )
    assert lib.battery(DOOR) == Battery("AA")
    assert (
        lib.battery(Model("Example", "Door 1", integrations=frozenset({"mqtt"})))
        is None
    )


def test_more_specific_entry_wins_field_by_field():
    lib = _library(
        _entry(
            {
                "manufacturer": "Example",
                "model": "Door",
                "model_match_method": "startswith",
            },
            battery={"type": "AA"},
            offline={"level": "daily"},
        ),
        _entry(
            {"manufacturer": "Example", "model": "Door 1"}, battery={"type": "CR2032"}
        ),
        _entry(
            {"manufacturer": "Example", "model": "Door 1", "integration": "zha"},
            battery={"type": "CR2450"},
        ),
    )
    assert lib.battery(DOOR) == Battery("CR2450")
    assert lib.battery(Model("Example", "Door 1")) == Battery("CR2032")
    assert lib.battery(Model("Example", "Door 2")) == Battery("AA")
    # Only the least specific entry knows `offline`, so it answers that field.
    assert lib.offline(DOOR) == Offline("daily")
    assert lib.find(DOOR, "offline").source == SOURCE


def test_two_that_contradict_each_other_give_no_answer():
    lib = _library(
        _entry(
            {"manufacturer": "Example", "model": "Door 1", "model_id": "D1"},
            battery={"type": "AA"},
            offline={"after": 60},
        ),
        _entry(
            {"manufacturer": "Example", "model": "Door 1", "hw_version": "2"},
            battery={"type": "AAA"},
            offline={"after": 60},
        ),
    )
    device = Model("Example", "Door 1", model_id="D1", hw_version="2")
    assert lib.battery(device) is None
    # The same answer twice is still an answer.
    assert lib.offline(device) == Offline(after=timedelta(minutes=60))


@pytest.mark.parametrize(
    "device",
    [
        Model(None, "Door 1"),
        Model("Example", None),
        Model("", "Door 1"),
        Model(None, None),
    ],
)
def test_device_without_manufacturer_or_model(device):
    lib = _library(
        _entry(
            {
                "manufacturer": "Example",
                "model": "Door",
                "model_match_method": "contains",
            },
            battery={"type": "AA"},
        )
    )
    assert lib.battery(device) is None
    assert lib.offline(device) is None


def test_unknown_field_name():
    with pytest.raises(KeyError):
        Library().find(DOOR, "name")


def test_wrong_entry_is_skipped_with_a_warning(caplog):
    text = json.dumps(
        [
            _entry(
                {"manufacturer": "Example", "model": "Door 1"}, battery={"type": "AA"}
            ),
            _entry({"manufacturer": "Example"}, battery={"type": "AAA"}),
        ]
    )
    with caplog.at_level(logging.WARNING):
        lib = load(text)
    assert len(lib.entries) == 1
    assert lib.battery(DOOR) == Battery("AA")
    assert "Entry 1" in caplog.text


@pytest.mark.parametrize("text", ["{not json", '{"match": {}}', ""])
def test_unreadable_text_is_an_empty_library(text, caplog):
    with caplog.at_level(logging.WARNING):
        assert load(text) == Library()
    assert caplog.records


def test_missing_or_damaged_file_is_an_empty_library(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        assert read(tmp_path / "missing.json") == Library()
        damaged = tmp_path / "devices.json"
        damaged.write_bytes(b"\xff\xfe\x00")
        assert read(damaged) == Library()
    assert len(caplog.records) == 2


def test_read_shipped_file():
    assert isinstance(read(), Library)


# The library of Battery Notes (#102, ADR-0012 section 4).


def _notes(*devices, ignored=("music_assistant", "unifi")):
    return json.dumps(
        {"version": 1, "ignored_domains": list(ignored), "devices": list(devices)}
    )


def _device(model="Door 1", battery_type="AA", **fields):
    return {
        "manufacturer": "Example",
        "model": model,
        "battery_type": battery_type,
        **fields,
    }


def _door(n, **kw):
    return Model("Example", f"Door {n}", **kw)


def test_whole_shipped_copy_is_read_without_a_warning(caplog):
    with caplog.at_level(logging.WARNING):
        known = load_notes(NOTES_FILE.read_text(encoding="utf-8"))
    assert not caplog.records
    # docs/upstream.md: 2,432 devices, `ignored_domains` music_assistant, unifi.
    assert len(known.notes.entries) == 2432
    assert known.ignored == {"music_assistant", "unifi"}
    assert {entry.source for entry in known.notes.entries} == {NOTES_SOURCE}
    # Real entries of the copy: `9v` and `CR123a` are the usual spelling,
    # `Manual` and `MANUAL` are no type, and a model id with a hardware
    # version matches.
    assert known.battery(Model("Allegion", "BE369")) == Battery("9V", 1)
    nortek = Model("Nortek Security & Control LLC", "WAPIRZ-1")
    assert known.battery(nortek) == Battery("CR123A", 1)
    assert known.battery(Model("Ecowitt", "GW3000B")) is None
    assert known.battery(Model("_TZ3000_dowj6gyi", "TS0201")) is None
    aqara = Model(
        "Aqara", "Aqara Climate Sensor W100", model_id="8196", hw_version="0.0.1.2"
    )
    assert known.battery(aqara) == Battery("CR2450", 2)


def test_the_licence_is_shipped_next_to_the_copy():
    assert NOTES_FILE.parent == FILE.parent
    text = NOTES_LICENSE.read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    assert "Andrew Jackson" in text


def test_manual_is_no_type():
    known = load_notes(
        _notes(
            _device("Door 1", "MANUAL"),
            _device("Door 2", "Manual"),
            _device("Door", "AA", model_match_method="startswith"),
        )
    )
    assert known.battery(_door(1)) is None
    assert known.battery(_door(2)) is None
    # `MANUAL` is more specific than the entry for every door: it wins there.
    assert known.battery(_door(3)) == Battery("AA", 1)


def test_no_quantity_is_one():
    known = load_notes(
        _notes(_device("Door 1", "AAA"), _device("Door 2", "AAA", battery_quantity=3))
    )
    assert known.battery(_door(1)) == Battery("AAA", 1)
    assert known.battery(_door(2)) == Battery("AAA", 3)


def test_a_usual_type_in_other_case_is_that_one():
    known = load_notes(
        _notes(
            _device("Door 1", "cr2032"),
            _device("Door 2", "rechargeable"),
            _device("Door 3", "IKEA BRAUNIT"),
            _device("Door 4", "CR123A Lithium"),
        )
    )
    shown = [known.battery(_door(n)).type for n in range(1, 5)]
    assert shown == ["CR2032", "Rechargeable", "IKEA BRAUNIT", "CR123A Lithium"]


def test_a_model_with_and_without_model_id_and_hw_version():
    known = load_notes(
        _notes(
            _device("Door 1", "AA"),
            _device("Door 1", "AAA", model_id="D1-EU"),
            _device("Door 1", "CR2", model_id="D1-EU", hw_version="2"),
            _device("Door 2", "CR2032", hw_version="3"),
            # An empty model id is none (one such entry in the copy).
            _device("Door 3", "D", model_id="", hw_version="10"),
        )
    )
    assert known.battery(_door(1)) == Battery("AA", 1)
    assert known.battery(_door(1, model_id="d1-eu")) == Battery("AAA", 1)
    assert known.battery(_door(1, model_id="D1-EU", hw_version="2")) == Battery(
        "CR2", 1
    )
    # An entry with a hardware version does not match a device without one.
    assert known.battery(_door(2)) is None
    assert known.battery(_door(2, hw_version="3")) == Battery("CR2032", 1)
    assert known.battery(_door(3, hw_version="10")) == Battery("D", 1)


def test_two_notes_that_contradict_each_other_give_no_type():
    known = load_notes(
        _notes(
            _device("Door 1", "AA", model_id="D1"),
            _device("Door 1", "AAA", hw_version="2"),
        )
    )
    assert known.battery(_door(1, model_id="D1", hw_version="2")) is None
    # `MANUAL` against a type of the same weight: no type either.
    known = load_notes(_notes(_device("Door 1", "AA"), _device("Door 1", "MANUAL")))
    assert known.battery(_door(1)) is None


def test_devices_json_comes_before_battery_notes():
    own = _library(
        _entry({"manufacturer": "Example", "model": "Door 1"}, battery={"type": "CR2"})
    )
    notes = load_notes(_notes(_device("Door 1", "AA"), _device("Door 2", "AAA")))
    known = Known(own, notes.notes, notes.ignored)
    assert known.battery(_door(1)) == Battery("CR2")
    assert known.battery(_door(2)) == Battery("AAA", 1)


def test_ignored_domains_apply_to_battery_notes_only():
    """`unifi` is in `ignored_domains`: its devices get no type from Battery
    Notes, while `devices.json` still answers."""
    notes = load_notes(_notes(_device("Door 1", "AA"), _device("Door 2", "AAA")))
    own = _library(
        _entry({"manufacturer": "Example", "model": "Door 2"}, battery={"type": "CR2"})
    )
    known = Known(own, notes.notes, notes.ignored)
    unifi = frozenset({"unifi"})
    assert known.battery(_door(1, integrations=unifi)) is None
    assert known.battery(_door(1, integrations=frozenset({"music_assistant"}))) is None
    assert known.battery(_door(1, integrations=frozenset({"zha"}))) == Battery("AA", 1)
    assert known.battery(_door(2, integrations=unifi)) == Battery("CR2")


@pytest.mark.parametrize(
    "raw",
    [
        "AA",
        {"manufacturer": "Example", "battery_type": "AA"},
        _device(battery_type=""),
        _device(battery_type=None),
        _device(battery_quantity=0),
        _device(battery_quantity="2"),
        _device(model_match_method="regex"),
        _device(colour="red"),
    ],
)
def test_wrong_device_of_battery_notes_is_refused(raw):
    with pytest.raises(Invalid):
        check_notes(raw)


def test_wrong_device_of_battery_notes_is_skipped_with_a_warning(caplog):
    with caplog.at_level(logging.WARNING):
        known = load_notes(_notes(_device("Door 1"), _device(battery_quantity=-1)))
    assert len(known.notes.entries) == 1
    assert "Device 1" in caplog.text


@pytest.mark.parametrize(
    "text", ["{not json", "[]", '{"devices": {}}', '{"ignored_domains": 1}']
)
def test_unreadable_battery_notes_is_empty(text, caplog):
    with caplog.at_level(logging.WARNING):
        assert load_notes(text) == Known()
    assert caplog.records


def test_only_what_matches_a_device_of_the_house_stays(tmp_path):
    own = tmp_path / "devices.json"
    own.write_text(
        json.dumps(
            [
                _entry(
                    {"manufacturer": "Example", "model": "Door 1"},
                    battery={"type": "CR2"},
                ),
                _entry(
                    {"manufacturer": "Other", "model": "Door 1"},
                    battery={"type": "CR2"},
                ),
            ]
        )
    )
    notes = tmp_path / "battery_notes.json"
    notes.write_text(
        _notes(
            _device("Door 1"),
            _device("Door", model_match_method="startswith"),
            _device("Plug"),
        )
    )
    known = read_all([_door(1)], own, notes)
    assert [e.match.manufacturer for e in known.own.entries] == ["example"]
    assert [e.match.model for e in known.notes.entries] == ["door 1", "door"]
    assert known.ignored == {"music_assistant", "unifi"}
    assert known.battery(_door(1)) == Battery("CR2")
    assert read_all([], own, notes) == Known(ignored=known.ignored)


def test_missing_battery_notes_is_a_warning(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        known = read_all([DOOR], FILE, tmp_path / "missing.json")
    assert known.notes == Library()
    assert "cannot be read" in caplog.text
