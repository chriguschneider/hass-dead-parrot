"""The battery type from the library: `devices.json`, then Battery Notes
(#102, ADR-0012 sections 3 and 4).

The models are real entries of the shipped copy of Battery Notes; the devices
are invented.
"""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dead_parrot import library

from .test_battery_page import (
    QUANTITY,
    TYPE,
    _batteries,
    _call,
    _count,
    _enter,
    _shown,
    _sources,
    _state,
    _with_battery,
)
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _at,
    _health,
    _setup,
    _unmark_sources,
)
from .test_notify import PHONE, _options

# In the copy: `CR2450` without a quantity, `AA` twice, and a type that is
# none of the usual ones.
CR2450 = ("_TYZB01_hww2py6b", "TS1001")
TWO_AA = ("_TYST11_jeaxp72v", "eaxp72v")
LS14250 = ("Aeotec Ltd.", "ZWA008")


def _of_model(hass: HomeAssistant, model: tuple[str, str], value: str = "50"):
    device = _with_battery(hass, value)
    manufacturer, name = model
    return dr.async_get(hass).async_update_device(
        device.id, manufacturer=manufacturer, model=name
    )


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[bool, frozenset[Any]]]:
    """Each read of the library: on the event loop's thread, and for which
    models."""
    found: list[tuple[bool, frozenset[Any]]] = []
    original = library.read_all

    def _read_all(devices, *args):
        devices = frozenset(devices)
        found.append((threading.current_thread() is threading.main_thread(), devices))
        return original(devices, *args)

    monkeypatch.setattr(library, "read_all", _read_all)
    return found


async def test_a_type_nobody_entered_comes_from_the_library(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, reads
) -> None:
    freezer.move_to(T0)
    sensor = _of_model(hass, CR2450)
    pair = _of_model(hass, TWO_AA)
    siren = _of_model(hass, LS14250)
    unknown = _of_model(hass, ("Example", "Door 1"))
    await _setup(hass, config_entry)

    assert _shown(hass, sensor) == ("CR2450", "1")
    assert _sources(hass, sensor) == ("library", "library")
    assert _shown(hass, pair) == ("AA", "2")
    assert _shown(hass, unknown) == ("unknown", "unknown")
    # A type that is none of the usual ones is an option as written.
    assert _shown(hass, siren) == ("LS14250", "1")
    assert "LS14250" in _state(hass, siren, TYPE).attributes["options"]
    found = (await _batteries(hass))[sensor.id]
    assert (found["type"], found["quantity"], found["source"]) == (
        "CR2450",
        1,
        "library",
    )
    # Read once, in the executor, for the four models of the house.
    assert [on_loop for on_loop, _ in reads] == [False]
    assert len(reads[0][1]) == 4

    # Entered wins and is never changed; taken back, the library shows again.
    await _enter(hass, sensor, "AAA")
    await _count(hass, sensor, 3)
    assert _shown(hass, sensor) == ("AAA", "3")
    assert _sources(hass, sensor) == (None, None)
    await _at(hass, freezer, timedelta(minutes=5))
    assert _shown(hass, sensor) == ("AAA", "3")
    await _enter(hass, sensor, "not_entered")
    assert _shown(hass, sensor) == ("CR2450", "1")
    assert _sources(hass, sensor) == ("library", "library")
    # A quantity entered alone goes with the library's type.
    await _count(hass, pair, 4)
    assert _shown(hass, pair) == ("AA", "4")
    assert _sources(hass, pair) == ("library", None)
    assert len(reads) == 1


async def test_the_same_model_in_the_house_comes_first(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    first, second = _of_model(hass, CR2450), _of_model(hass, CR2450)
    await _setup(hass, config_entry)

    # Choosing a type keeps the quantity shown, the library's one.
    await _enter(hass, first, "CR2032")
    assert _shown(hass, first) == ("CR2032", "1")
    assert _shown(hass, second) == ("CR2032", "1")
    assert _sources(hass, second) == ("same_model", "same_model")
    await _enter(hass, first, "not_entered")
    assert _sources(hass, second) == ("library", "library")


async def test_a_new_model_reads_the_library_again(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, reads
) -> None:
    freezer.move_to(T0)
    _of_model(hass, CR2450)
    await _setup(hass, config_entry)
    assert len(reads) == 1

    # Another device of a model already read: nothing is read.
    _of_model(hass, CR2450)
    await _at(hass, freezer, timedelta(seconds=10))
    assert len(reads) == 1

    pair = _of_model(hass, TWO_AA)
    await _at(hass, freezer, timedelta(seconds=20))
    assert _shown(hass, pair) == ("AA", "2")
    assert [on_loop for on_loop, _ in reads] == [False, False]
    assert len(reads[1][1]) == 2


async def test_the_low_battery_message_names_the_type_of_the_library(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    phone = async_mock_service(hass, "notify", PHONE.removeprefix("notify."))
    sensor = _of_model(hass, TWO_AA, "8")
    hass.config_entries.async_update_entry(config_entry, options=_options(PHONE))
    await _setup(hass, config_entry)
    await _call(
        hass, "set_check", check="battery", device_id=sensor.id, level="critical"
    )
    await _at(hass, freezer, timedelta(minutes=11))
    await _at(hass, freezer, timedelta(minutes=12))

    assert _health(hass, sensor).state == "critical"
    assert _state(hass, sensor, QUANTITY).state == "2"
    assert [c.data["message"] for c in phone] == ["Battery 8 %, needs 2× AA."]
