"""Level and waiting time of `offline` from the library (#103, ADR-0012
section 3, ADR-0010 amendment).

Each field comes from the first that has it: device, group, all devices, the
library, the default of the automatic group. The models and entries are
invented; each test writes its own `devices.json`.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import library
from custom_components.dead_parrot.defaults import Default
from custom_components.dead_parrot.levels import Level
from custom_components.dead_parrot.settings import (
    ALL,
    DEVICE,
    GROUP,
    Key,
    Setting,
    Settings,
    offline_rule,
)

from .helpers import add_device
from .test_device_page import LIGHT, _call, _choose, _select
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _loaded,
    _restart,
    _set_all,
    _setup,
    _since,
    _unmark_sources,
)
from .test_notify import PHONE, _options, _phone, _with
from .test_offline_after import _number
from .test_own_groups import _add, _own

MINUTE = timedelta(minutes=1)
DOOR = ("Example", "Door 1")
AWAY = ("Example", "Away 1")
LAMP = ("Example", "Lamp 1")
PLAIN = ("Example", "Plain 1")


def _entry(model: tuple[str, str], **offline: Any) -> dict[str, Any]:
    manufacturer, name = model
    return {
        "match": {"manufacturer": manufacturer, "model": name},
        "source": "#103",
        "offline": offline,
    }


@pytest.fixture
def entries(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Write the `devices.json` the next read of the library finds."""
    path = tmp_path / "devices.json"
    path.write_text("[]", encoding="utf-8")
    original = library.read_all

    def _read_all(devices, own=None, notes=library.NOTES_FILE):
        return original(devices, path, notes)

    monkeypatch.setattr(library, "read_all", _read_all)

    def write(*found: dict[str, Any]) -> None:
        path.write_text(json.dumps(list(found)), encoding="utf-8")

    return write


def _of_model(hass: HomeAssistant, model: tuple[str, str]) -> dr.DeviceEntry:
    device = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    manufacturer, name = model
    return dr.async_get(hass).async_update_device(
        device.id, manufacturer=manufacturer, model=name
    )


# --- The order, pure -----------------------------------------------------------

DEFAULT = Default(timedelta(hours=12), Level.CRITICAL)
PLACES = (DEVICE, GROUP, ALL, "library", "default")


def _settings(places: tuple[str, ...], **by_place: Setting) -> tuple[Settings, Any]:
    found = Settings()
    for scope, key_id in ((DEVICE, "dev"), (GROUP, "g"), (ALL, None)):
        if scope in places:
            found.checks[Key("offline", scope, key_id)] = by_place[scope]
    return found, by_place["library"] if "library" in places else None


def _rule(places: tuple[str, ...], **by_place: Setting) -> Default | None:
    found, from_library = _settings(places, **by_place)
    return offline_rule(
        DEFAULT if "default" in places else None,
        found.resolve("offline", "dev", group_id="g", library=from_library),
        quick=found.quick("offline", "dev", group_id="g", library=from_library),
    )


@pytest.mark.parametrize(
    ("first", "level"),
    [
        (DEVICE, Level.INFO),
        (GROUP, Level.DAILY),
        (ALL, Level.INFO),
        ("library", None),
        ("default", Level.CRITICAL),
    ],
)
def test_the_level_comes_from_the_first_that_has_one(
    first: str, level: Level | None
) -> None:
    places = PLACES[PLACES.index(first) :]
    rule = _rule(
        places,
        device=Setting(level="info"),
        group=Setting(level="daily"),
        all=Setting(level="info"),
        # `off` from the library: a kind of device away most of the day.
        library=Setting(level="off"),
    )
    assert (None if rule is None else rule.level) == level


@pytest.mark.parametrize(
    ("first", "minutes"),
    [(DEVICE, 10), (GROUP, 20), (ALL, 30), ("library", 40), ("default", 720)],
)
def test_the_waiting_time_comes_from_the_first_that_has_one(
    first: str, minutes: int
) -> None:
    places = PLACES[PLACES.index(first) :]
    rule = _rule(
        places,
        **{
            place: Setting(after=timedelta(minutes=10 * (index + 1)))
            for index, place in enumerate(PLACES[:4])
        },
    )
    assert rule is not None
    assert rule.after == timedelta(minutes=minutes)
    # The level is the default's: no place sets one.
    assert rule.level is Level.CRITICAL


def test_each_field_on_its_own() -> None:
    """The library's waiting time goes with a level set for all devices."""
    found = Settings({Key("offline", ALL): Setting(level="info")})
    from_library = Setting(level="critical", after=timedelta(minutes=40))
    assert found.resolve("offline", "dev", library=from_library) == Setting(
        level="info", after=timedelta(minutes=40)
    )


def test_critical_is_quick_for_the_library_too() -> None:
    critical = Setting(level="critical")
    # Critical from the library without a waiting time: at most 15 minutes.
    assert Settings().quick("offline", "dev", library=critical)
    rule = _rule(("library", "default"), library=critical)
    assert rule is not None
    assert rule.after == timedelta(minutes=15)
    # A waiting time of the library wins.
    assert not Settings().quick(
        "offline", "dev", library=Setting(level="critical", after=timedelta(hours=1))
    )
    # A waiting time the user set goes first.
    found = Settings({Key("offline", ALL): Setting(after=timedelta(hours=2))})
    assert not found.quick("offline", "dev", library=critical)
    # A level the user set goes first too.
    found = Settings({Key("offline", DEVICE, "dev"): Setting(level="daily")})
    assert not found.quick("offline", "dev", library=critical)
    # Critical set by the user without a waiting time, the library's one
    # comes after it: quick.
    found = Settings({Key("offline", DEVICE, "dev"): critical})
    assert found.quick(
        "offline", "dev", library=Setting(after=timedelta(hours=1))
    )


def test_the_shipped_file_has_no_offline_yet() -> None:
    """Until an entry with a source says otherwise, no device changes."""
    assert all(entry.offline is None for entry in library.read().entries)


# --- On the device page --------------------------------------------------------


async def test_the_library_before_the_default_of_the_group(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, entries
) -> None:
    freezer.move_to(T0)
    entries(
        _entry(DOOR, level="critical"),
        _entry(AWAY, level="off"),
        _entry(LAMP, after=60),
    )
    door, away = _of_model(hass, DOOR), _of_model(hass, AWAY)
    lamp, plain = _of_model(hass, LAMP), _of_model(hass, PLAIN)
    await _setup(hass, config_entry)

    # Critical from the library, quick: 15 minutes.
    assert _select(hass, door).state == "default_critical"
    assert _select(hass, door).attributes["source"] == "library"
    assert _number(hass, door).state == "15"
    # Off from the library.
    assert _select(hass, away).state == "default_off"
    assert _number(hass, away).state == STATE_UNAVAILABLE
    # A waiting time only: the level of the group stays.
    assert _select(hass, lamp).state == "default_daily"
    assert _select(hass, lamp).attributes["source"] == "library"
    assert _number(hass, lamp).state == "60"
    # Nothing in the library: the default of the group.
    assert _select(hass, plain).state == "default_daily"
    assert _select(hass, plain).attributes["source"] == "default"
    assert _number(hass, plain).state == "720"

    # A level of the device wins; the default brings the library's back.
    await _choose(hass, door, "info")
    assert _select(hass, door).state == "info"
    assert _number(hass, door).state == "720"
    await _choose(hass, door, "default_critical")
    assert _select(hass, door).state == "default_critical"
    assert _number(hass, door).state == "15"
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=30)
    assert _number(hass, lamp).state == "30"
    await _choose(hass, lamp, "default_daily")
    assert _number(hass, lamp).state == "60"

    # A value set for the group is the user's and wins over the library.
    await _call(hass, "set_check", check="offline", group_id="other", level="info")
    assert _select(hass, door).state == "default_info"
    assert _select(hass, door).attributes["source"] == "default"
    assert _select(hass, away).state == "default_info"
    # The library's waiting time still applies where the group sets none.
    assert _select(hass, lamp).attributes["source"] == "library"
    assert _number(hass, lamp).state == "60"
    await _call(hass, "set_check", check="offline", group_id="other", after=90)
    assert _number(hass, lamp).state == "90"
    assert _select(hass, lamp).attributes["source"] == "default"
    await _call(hass, "reset_check", check="offline", group_id="other")
    assert _select(hass, door).state == "default_critical"

    # The group of a device does not change.
    coordinator = config_entry.runtime_data.coordinator
    assert {coordinator.devices.raw[d.id].group for d in (door, away, lamp)} == {
        "other"
    }

    # `get_settings` shows the library as the default a setting replaces.
    await _call(hass, "set_check", check="offline", device_id=lamp.id, after=30)
    await _call(hass, "set_check", check="offline", device_id=plain.id, after=30)
    response = await _call(hass, "get_settings")
    found = {c["device_id"]: c["default"] for c in response["checks"]}
    assert found[lamp.id] == {"level": "daily", "after": 60, "source": "library"}
    assert found[plain.id] == {"level": "daily", "after": 720}

    # Off from the library: a waiting time alone does not switch it on.
    with pytest.raises(ServiceValidationError):
        await _call(hass, "set_check", check="offline", device_id=away.id, after=30)
    await _call(hass, "set_check", check="offline", device_id=away.id, level="daily")
    assert _number(hass, away).state == "720"


async def test_the_library_before_the_default_of_a_group_of_ones_own(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, entries
) -> None:
    freezer.move_to(T0)
    entries(_entry(DOOR, level="critical"))
    door, plain = _of_model(hass, DOOR), _of_model(hass, PLAIN)
    tv = _loaded(hass, add_device(hass, "cast", (LIGHT,)))
    await _setup(hass, config_entry)
    assert _select(hass, tv).state == "default_off"

    await _add(hass, config_entry, "Garden", [door.id, plain.id, tv.id])
    garden = _own(config_entry)["Garden"].subentry_id
    # Nothing set for the group: the library, then the default of the group.
    assert _select(hass, door).state == "default_critical"
    assert _select(hass, door).attributes["source"] == "library"
    assert _number(hass, door).state == "15"
    assert _select(hass, plain).state == "default_daily"
    assert _select(hass, plain).attributes["source"] == "default"
    # The group switches the check on, so a waiting time alone is enough.
    assert _select(hass, tv).state == "default_daily"
    await _call(hass, "set_check", check="offline", device_id=tv.id, after=30)
    assert _number(hass, tv).state == "30"

    # What is set for the group is the user's and wins over the library.
    await _call(hass, "set_check", check="offline", group_id=garden, level="info")
    await _call(hass, "set_check", check="offline", group_id=garden, after=90)
    assert _select(hass, door).state == "default_info"
    assert _select(hass, door).attributes["source"] == "default"
    assert _number(hass, door).state == "90"


async def test_the_shipped_library_changes_no_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device = _of_model(hass, DOOR)
    await _setup(hass, config_entry)
    assert _select(hass, device).state == "default_daily"
    assert _select(hass, device).attributes["source"] == "default"
    assert _number(hass, device).state == "720"


async def test_a_new_release_applies_a_value_without_a_second_message(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, entries
) -> None:
    freezer.move_to(T0)
    phone = _phone(hass)
    entries(_entry(DOOR, level="critical", after=20))
    door = _of_model(hass, DOOR)
    await _with(hass, config_entry, _options(PHONE))
    _set_all(hass, door, STATE_UNAVAILABLE)
    await _at(hass, freezer, timedelta(minutes=19))
    assert _health(hass, door).state == "ok"
    await _at(hass, freezer, timedelta(minutes=21))
    assert _health(hass, door).state == "critical"
    # Sent after the 30 seconds that gather critical problems.
    await _at(hass, freezer, timedelta(minutes=22))
    assert len(phone) == 1

    # The next release waits longer: the problem is the same one.
    entries(_entry(DOOR, level="critical", after=30))
    await _restart(hass, config_entry, freezer, timedelta(hours=1))
    assert _number(hass, door).state == "30"
    for minutes in (62, 75, 90):
        await _at(hass, freezer, timedelta(minutes=minutes))
    assert _health(hass, door).state == "critical"
    assert _since(hass, door) == T0
    assert len(phone) == 1
