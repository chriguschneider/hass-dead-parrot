"""Battery type and changes (#74). Pure."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot import batteries
from custom_components.dead_parrot.batteries import (
    SAME_MODEL,
    SENSOR,
    Batteries,
    Battery,
    Kind,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
MODEL = ("Acme", "Door sensor 2")


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("AAA", (None, "AAA")),
        ("2x AAA", (2, "AAA")),
        ("2 x AAA", (2, "AAA")),
        ("2×AAA", (2, "AAA")),
        ("2 × AAA", (2, "AAA")),
        ("  4X AA  ", (4, "AA")),
        ("CR2032", (None, "CR2032")),
        ("Rechargeable", (None, "Rechargeable")),
        # Other text is kept as the type.
        ("0x AAA", (None, "0x AAA")),
        ("101x AAA", (None, "101x AAA")),
        ("2x", (None, "2x")),
        ("", (None, None)),
        ("   ", (None, None)),
        (None, (None, None)),
    ],
)
def test_quantity_and_type_are_kept_apart(
    given: str | None, expected: tuple[int | None, str | None]
) -> None:
    assert batteries.parse(given) == expected


def test_the_type_as_shown() -> None:
    assert batteries.text(2, "AAA") == "2× AAA"
    assert batteries.text(None, "CR2032") == "CR2032"
    assert batteries.text(3, None) == ""
    # One battery is the usual case: no `1×`, whatever the source.
    assert batteries.text(1, "CR2032") == "CR2032"
    assert batteries.Kind("AAA", 1, batteries.SENSOR).text == "AAA"
    # What is shown reads back the same.
    assert batteries.parse(batteries.text(2, "AAA")) == (2, "AAA")


def test_every_change_is_kept_newest_last() -> None:
    first, second = NOW - timedelta(days=300), NOW - timedelta(days=30)
    battery = batteries.with_change(Battery(), second)
    battery = batteries.with_change(battery, first)
    battery = batteries.with_change(battery, NOW)
    assert battery.replaced == (first, second, NOW)
    assert battery.last == NOW

    # A correction replaces the newest one only.
    corrected = batteries.with_last(battery, NOW - timedelta(days=1))
    assert corrected.replaced == (first, second, NOW - timedelta(days=1))
    # Without a change it is the first one.
    assert batteries.with_last(Battery(), first).replaced == (first,)


def test_an_empty_battery_is_not_kept() -> None:
    found = Batteries()
    found.set("d", Battery(type="AAA"))
    found.set("d", Battery())
    assert found.devices == {}
    assert found.get("d") == Battery()


def test_a_move_keeps_what_the_new_entry_has_and_every_change() -> None:
    old_change, new_change = NOW - timedelta(days=100), NOW - timedelta(days=5)
    found = Batteries(
        {
            "old": Battery("AAA", 2, "under the shelf", (old_change,)),
            "new": Battery(replaced=(new_change,)),
        }
    )
    assert found.move("old", "new")
    assert found.devices == {
        "new": Battery("AAA", 2, "under the shelf", (old_change, new_change))
    }
    assert not found.move("old", "new")

    found = Batteries({"old": Battery("AAA", 2), "new": Battery("CR2032")})
    found.move("old", "new")
    # Type and quantity go together.
    assert found.devices["new"] == Battery("CR2032")


def test_a_deleted_device_keeps_its_data_for_30_days() -> None:
    found = Batteries({"d": Battery("AAA"), "e": Battery("AA")})
    there = {"e"}
    assert found.forget(there.__contains__, NOW)
    assert found.devices["d"].deleted == NOW
    assert not found.forget(there.__contains__, NOW + timedelta(days=30))
    assert "d" in found.devices

    # Back with the same id: kept, and no longer marked.
    there.add("d")
    assert found.forget(there.__contains__, NOW + timedelta(days=30))
    assert found.devices["d"] == Battery("AAA")

    there.discard("d")
    found.forget(there.__contains__, NOW + timedelta(days=40))
    assert found.forget(there.__contains__, NOW + timedelta(days=70, seconds=1))
    assert found.devices == {"e": Battery("AA")}


def test_stored_and_read_back() -> None:
    found = Batteries(
        {
            "d": Battery(
                "AAA", 2, "Note", (NOW - timedelta(days=1), NOW), deleted=NOW
            ),
            "e": Battery(replaced=(NOW,)),
        }
    )
    data = found.to_json()
    assert data == {
        "devices": {
            "d": {
                "type": "AAA",
                "quantity": 2,
                "note": "Note",
                "replaced": [(NOW - timedelta(days=1)).isoformat(), NOW.isoformat()],
                "deleted": NOW.isoformat(),
            },
            "e": {"replaced": [NOW.isoformat()]},
        }
    }
    assert batteries.from_json(data) == found


@pytest.mark.parametrize(
    "record",
    [
        "AAA",
        {"type": 5},
        {"quantity": 0},
        {"quantity": True},
        {"quantity": "2"},
        {"note": ["a"]},
        {"replaced": "2026-01-01T00:00:00+00:00"},
        {"replaced": ["2026-01-01T00:00:00"]},
        {"replaced": ["yesterday"]},
        {"type": "AAA", "deleted": "2026-01-01"},
    ],
)
def test_unreadable_data_are_dropped_one_by_one(record: object) -> None:
    data = {"devices": {"bad": record, "good": {"type": "AA", "replaced": []}}}
    assert batteries.from_json(data).devices == {"good": Battery("AA")}


@pytest.mark.parametrize("data", [None, [], {"devices": []}, {"devices": None}])
def test_nothing_readable_is_empty(data: object) -> None:
    assert batteries.from_json(data) == Batteries()


def test_changes_need_a_time_zone_and_no_future() -> None:
    earlier = NOW - timedelta(days=2)
    assert batteries.changes([NOW, earlier, NOW], NOW) == (earlier, NOW)
    with pytest.raises(batteries.Invalid) as err:
        batteries.changes([datetime(2026, 1, 1)], NOW)
    assert err.value.key == "needs_time_zone"
    with pytest.raises(batteries.Invalid) as err:
        batteries.changes([NOW + timedelta(minutes=1)], NOW)
    assert err.value.key == "in_the_future"


def test_the_type_of_the_same_model_is_the_one_entered_most() -> None:
    models = {
        "a": MODEL,
        "b": MODEL,
        "c": MODEL,
        "d": ("Acme", "Plug"),
        "e": None,
    }
    found = Batteries(
        {
            "a": Battery("AAA", 2),
            "b": Battery("AAA", 2),
            "c": Battery("CR2032"),
            "d": Battery(note="no type"),
            "e": Battery("AA"),
        }
    )
    assert batteries.same_model(models, found) == {
        MODEL: Kind("AAA", 2, SAME_MODEL)
    }
    # A tie: the first by text.
    found.devices["b"] = Battery("CR2450")
    assert batteries.same_model(models, found)[MODEL] == Kind("AAA", 2, SAME_MODEL)
    # A deleted device does not count.
    found.devices["a"] = Battery("AAA", 2, deleted=NOW)
    assert batteries.same_model(models, found)[MODEL] == Kind(
        "CR2032", None, SAME_MODEL
    )
    del found.devices["b"]
    assert batteries.same_model(models, found)[MODEL].type == "CR2032"


def test_entered_before_the_device_before_the_same_model() -> None:
    models = {MODEL: Kind("AAA", 2, SAME_MODEL)}
    assert batteries.kind_of(Battery("CR2450"), "CR2032", MODEL, models) == Kind(
        "CR2450"
    )
    assert batteries.kind_of(Battery(), "2x CR2032", MODEL, models) == Kind(
        "CR2032", 2, SENSOR
    )
    assert batteries.kind_of(Battery(), None, MODEL, models) == Kind(
        "AAA", 2, SAME_MODEL
    )
    assert batteries.kind_of(Battery(), "  ", MODEL, models) == Kind(
        "AAA", 2, SAME_MODEL
    )
    assert batteries.kind_of(Battery(), None, ("Acme", "Plug"), models) is None
    # Entered notes alone do not make a type.
    assert batteries.kind_of(Battery(note="x"), None, None, models) is None


def test_an_entered_quantity_goes_with_the_type_found() -> None:
    """The quantity is a control of its own on the device page (#82)."""
    models = {MODEL: Kind("AAA", 2, SAME_MODEL)}
    assert batteries.kind_of(Battery(quantity=3), None, MODEL, models) == Kind(
        "AAA", 3, SAME_MODEL
    )
    assert batteries.kind_of(Battery(quantity=3), "2x CR2", MODEL, models) == Kind(
        "CR2", 3, SENSOR
    )
    assert batteries.kind_of(Battery(quantity=3), None, None, models) is None


def test_the_library_comes_last() -> None:
    """Entered, the device's own sensor, the same model, then the library
    (#102)."""
    models = {MODEL: Kind("AAA", 2, SAME_MODEL)}
    found = Kind("CR2450", 1, batteries.LIBRARY)
    assert batteries.kind_of(Battery("CR2"), "CR2032", MODEL, models, None, found) == (
        Kind("CR2")
    )
    assert batteries.kind_of(Battery(), "CR2032", MODEL, models, None, found) == Kind(
        "CR2032", None, SENSOR
    )
    assert batteries.kind_of(Battery(), None, MODEL, models, None, found) == Kind(
        "AAA", 2, SAME_MODEL
    )
    plug = ("Acme", "Plug")
    assert batteries.kind_of(Battery(), None, plug, models, None, found) == found
    assert batteries.kind_of(Battery(), None, None, {}, None, found) == found
    # A quantity entered alone goes with the library's type.
    assert batteries.kind_of(Battery(quantity=3), None, None, {}, None, found) == Kind(
        "CR2450", 3, batteries.LIBRARY
    )


def test_the_options_are_the_usual_types_then_those_of_the_house() -> None:
    usual = [*batteries.USUAL, batteries.RECHARGEABLE]
    assert batteries.options([]) == usual
    assert batteries.options(["mignon", "AAA", "LR6", "Mignon", "Rechargeable"]) == [
        *usual,
        "LR6",
        "Mignon",
        "mignon",
    ]
