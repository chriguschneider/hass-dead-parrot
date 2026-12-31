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
    Battery,
    Invalid,
    Library,
    Model,
    Offline,
    check,
    load,
    read,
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
