"""What the tab House of the page says (ADR-0014 sections 5 and 7, #152).

The rules are pure; every reason of the table is also found for a device that
Home Assistant registers like that (`tests/helpers.py`).
"""

from __future__ import annotations

import ast
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import house as house_tab
from custom_components.dead_parrot import levels, texts, websocket
from custom_components.dead_parrot.causes import INTEGRATION
from custom_components.dead_parrot.checks import BATTERY, OFFLINE, SIGNAL
from custom_components.dead_parrot.checks.signal import LEARNING_RULE
from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES
from custom_components.dead_parrot.house import Area, Facts, Floor, Layout
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.notify import device_name_of, names_of
from custom_components.dead_parrot.overview import Device, House
from custom_components.dead_parrot.settings import FOREVER
from custom_components.dead_parrot.texts import DE, EN, Names

from .helpers import add_device, add_signal_sensor, mark_loaded
from .test_connection_offline import SENSOR, STATUS, _esphome, _set
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    MAC,
    T0,
    _at,
    _loaded,
    _set_all,
    _setup,
    _unmark_sources,
)
from .test_own_checks import _call
from .test_websocket import LIGHT, _hub

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
NAMES = Names(checks={"own:pool": "Pool pump"}, tz=UTC)

OK = CheckResult(Answer.OK)
UNKNOWN = CheckResult(Answer.UNKNOWN)


def problem(level: Level, reason: str, **kw: Any) -> CheckResult:
    return CheckResult(Answer.PROBLEM, level, reason, since=NOW - HOUR, **kw)


LOW = problem(Level.DAILY, "low", value=8.0)
LOW_INFO = problem(Level.INFO, "low", value=25.0)
GONE = problem(Level.DAILY, "gone")
FIRE = problem(Level.CRITICAL, "gone")


def muted(result: CheckResult) -> CheckResult:
    return replace(result, muted_until=FOREVER)


def explained(cause: str) -> CheckResult:
    return problem(Level.INFO, "gone", cause=cause)


FLOORS = (Floor("ground", "Ground floor"), Floor("first", "First floor"))
AREAS = (
    Area("kitchen", "Kitchen", "ground"),
    Area("bedroom", "Bedroom", "first"),
    Area("hall", "Hall", "ground"),
    Area("garden", "Garden"),
    Area("attic", "Attic", "first"),
)


def build(
    health: dict[str, dict[str, CheckResult]],
    rooms: dict[str, str | None] | None = None,
    lang: str = EN,
    **kw: Any,
) -> dict[str, Any]:
    devices = {
        d: Device(d.replace("_", " ").title())
        for d in health
        if not d.startswith("own:")
    }
    layout = Layout(
        floors=kw.pop("floors", FLOORS),
        areas=kw.pop("areas", AREAS),
        rooms=rooms or {},
        **kw,
    )
    return house_tab.house(House(health, devices), layout, NOW, lang, NAMES)


def rooms_of(content: dict[str, Any]) -> list[dict[str, Any]]:
    found = [room for floor in content["floors"] for room in floor["rooms"]]
    if content["no_room"] is not None:
        found.append(content["no_room"])
    return found


def room(content: dict[str, Any], area_id: str | None) -> dict[str, Any]:
    if area_id is None:
        return content["no_room"]
    return next(r for r in rooms_of(content) if r["area_id"] == area_id)


# --- rooms and floors ---------------------------------------------------------


def test_floors_and_rooms_in_the_order_of_the_registries() -> None:
    health = {d: {OFFLINE: OK} for d in ("a", "b", "c", "d", "e")}
    content = build(
        health,
        {"a": "attic", "b": "hall", "c": "kitchen", "d": "garden", "e": "bedroom"},
    )
    assert [(f["floor_id"], f["name"]) for f in content["floors"]] == [
        ("ground", "Ground floor"),
        ("first", "First floor"),
        (None, None),
    ]
    assert [[r["area_id"] for r in f["rooms"]] for f in content["floors"]] == [
        ["kitchen", "hall"],
        ["bedroom", "attic"],
        ["garden"],
    ]
    assert content["no_room"] is None
    assert content["has_rooms"] is True

    # The user moved the first floor up and the hall before the kitchen.
    content = build(
        health,
        {"a": "attic", "b": "hall", "c": "kitchen", "d": "garden", "e": "bedroom"},
        floors=FLOORS[::-1],
        areas=(AREAS[2], *AREAS[:2], *AREAS[3:]),
    )
    assert [[r["area_id"] for r in f["rooms"]] for f in content["floors"]] == [
        ["bedroom", "attic"],
        ["hall", "kitchen"],
        ["garden"],
    ]


def test_floors_highest_level_first_then_those_without_a_level() -> None:
    floors = (
        Floor("none_a", "Loft"),
        Floor("cellar", "Cellar", -1),
        Floor("ground", "Ground floor", 0),
        Floor("none_b", "Shed"),
        Floor("top", "Top floor", 2),
    )
    areas = tuple(Area(f"room_{f.id}", f"Room {f.id}", f.id) for f in floors)
    areas = (*areas, Area("garden", "Garden"))
    health = {f"d{i}": {OFFLINE: OK} for i in range(len(areas))}
    rooms = {f"d{i}": area.id for i, area in enumerate(areas)}
    content = build(health, rooms, floors=floors, areas=areas)
    assert [f["floor_id"] for f in content["floors"]] == [
        "top",
        "ground",
        "cellar",
        "none_a",
        "none_b",
        None,
    ]


def test_rooms_and_floors_without_a_watched_device_are_left_out() -> None:
    content = build({"a": {OFFLINE: OK}}, {"a": "garden"})
    assert content["floors"] == [
        {"floor_id": None, "name": None, "rooms": [room(content, "garden")]}
    ]


def test_no_floors() -> None:
    content = build({"a": {OFFLINE: OK}}, {"a": "kitchen"}, floors=())
    # A floor that is not there is no floor: its rooms come without one.
    assert [(f["floor_id"], f["name"]) for f in content["floors"]] == [(None, None)]
    assert [r["area_id"] for r in content["floors"][0]["rooms"]] == ["kitchen"]


def test_no_rooms() -> None:
    content = build({"a": {OFFLINE: OK}, "b": {OFFLINE: LOW}}, areas=(), floors=())
    assert content["has_rooms"] is False
    assert content["floors"] == []
    no_room = content["no_room"]
    assert no_room["area_id"] is None
    assert no_room["name"] == "No room"
    assert no_room["total"] == 2
    assert build({"a": {OFFLINE: OK}}, areas=(), lang=DE)["no_room"]["name"] == (
        "Kein Raum"
    )


def test_a_device_in_a_room_that_is_gone_has_no_room() -> None:
    content = build({"a": {OFFLINE: OK}}, {"a": "cellar"})
    assert content["floors"] == []
    assert content["no_room"]["total"] == 1


def test_no_devices() -> None:
    content = build({})
    assert content["floors"] == []
    assert content["no_room"] is None
    assert content["has_rooms"] is True


# --- counts, tone, words ------------------------------------------------------

HEALTHS = [
    {"ok": {OFFLINE: OK}},
    {"unknown": {OFFLINE: UNKNOWN}},
    {
        "fire": {OFFLINE: FIRE},
        "low": {BATTERY: LOW, OFFLINE: OK},
        "weak": {SIGNAL: LOW_INFO},
        "quiet": {BATTERY: muted(LOW)},
        "bridge": {OFFLINE: FIRE},
        "lamp": {OFFLINE: explained("bridge")},
        "both": {OFFLINE: explained("bridge"), BATTERY: LOW},
        "what": {OFFLINE: UNKNOWN},
        "fine": {OFFLINE: OK, BATTERY: muted(LOW)},
    },
]
ROOMS = {"fire": "kitchen", "low": "kitchen", "weak": "hall", "quiet": "hall"}


@pytest.mark.parametrize("health", HEALTHS)
def test_counts_add_up_to_the_house(health: dict[str, dict[str, CheckResult]]) -> None:
    content = build(health, ROOMS)
    found = dict.fromkeys(house_tab.COUNTS, 0)
    for one in rooms_of(content):
        assert one["total"] == sum(one["counts"].values())
        for key, count in one["counts"].items():
            found[key] += count
    entries = [levels.house_entry(r.values()) for r in health.values()]
    expected = levels.house_counts(e for e in entries if e is not None)
    assert {k: found[k] for k in expected} == expected
    affected = sum(levels.is_affected(r.values()) for r in health.values())
    assert found["affected"] == affected
    assert sum(found.values()) == len(health)


def test_every_tone() -> None:
    content = build(
        {
            "fire": {OFFLINE: FIRE},
            "low": {BATTERY: LOW},
            "weak": {SIGNAL: LOW_INFO},
            "what": {OFFLINE: UNKNOWN},
            "ok": {OFFLINE: OK},
        },
        {
            "fire": "kitchen",
            "low": "hall",
            "weak": "bedroom",
            "what": "attic",
            "ok": "garden",
        },
    )
    assert room(content, "kitchen")["tone"] == "problem"
    assert room(content, "hall")["tone"] == "notice"
    assert room(content, "bedroom")["tone"] is None
    assert room(content, "attic")["tone"] == "unknown"
    assert room(content, "garden")["tone"] is None


def test_one_fine_and_five_unknown_have_no_tone() -> None:
    health = {"ok": {OFFLINE: OK}} | {f"u{i}": {OFFLINE: UNKNOWN} for i in range(5)}
    content = build(health, dict.fromkeys(health, "kitchen"))
    kitchen = room(content, "kitchen")
    assert kitchen["tone"] is None
    assert kitchen["counts"]["unknown"] == 5
    assert kitchen["words"] == "fine"


@pytest.mark.parametrize(
    ("lang", "words", "fine", "not_judged"),
    [
        (DE, "1 jetzt, 3 bald, 2 zu wissen", "in Ordnung", "nicht beurteilt"),
        (EN, "1 now, 3 soon, 2 to know", "fine", "not judged"),
    ],
)
def test_words(lang: str, words: str, fine: str, not_judged: str) -> None:
    health = {
        "fire": {OFFLINE: FIRE},
        **{f"low{i}": {BATTERY: LOW} for i in range(3)},
        "weak": {SIGNAL: LOW_INFO},
        "lamp": {OFFLINE: explained("fire")},
        "ok": {OFFLINE: OK},
    }
    assert (
        room(build(health, dict.fromkeys(health, "kitchen"), lang), "kitchen")["words"]
        == words
    )
    assert (
        room(build({"ok": {OFFLINE: OK}}, {"ok": "hall"}, lang), "hall")["words"]
        == fine
    )
    assert (
        room(build({"u": {OFFLINE: UNKNOWN}}, {"u": "hall"}, lang), "hall")["words"]
        == not_judged
    )


def test_a_bridge_that_is_down_with_50_devices() -> None:
    health: dict[str, dict[str, CheckResult]] = {"bridge": {OFFLINE: FIRE}}
    health |= {f"lamp{i:02}": {OFFLINE: explained("bridge")} for i in range(50)}
    content = build(health, dict.fromkeys(health, "kitchen"))
    kitchen = room(content, "kitchen")
    assert kitchen["counts"] | {"affected": 0} == dict.fromkeys(house_tab.COUNTS, 0) | {
        "critical": 1
    }
    assert kitchen["counts"]["affected"] == 50
    assert kitchen["tone"] == "problem"
    first = kitchen["devices"][0]
    assert first["device_id"] == "bridge"
    assert first["sentences"] == [
        "Offline for 1 hour. 50 devices are affected. Needs you now."
    ]
    assert {d["state"] for d in kitchen["devices"][1:]} == {"affected"}
    assert kitchen["devices"][1]["sentences"] == ["Offline for 1 hour. Good to know."]


# --- the devices of a room ----------------------------------------------------


def test_only_devices_that_are_not_simply_ok_worst_first_then_by_name() -> None:
    health = {
        "zeta_fire": {OFFLINE: FIRE},
        "beta_low": {BATTERY: LOW, OFFLINE: OK},
        "alpha_low": {BATTERY: LOW},
        "what": {OFFLINE: UNKNOWN},
        "quiet": {BATTERY: muted(LOW)},
        "ok": {OFFLINE: OK},
        "weak": {SIGNAL: LOW_INFO},
    }
    kitchen = room(build(health, dict.fromkeys(health, "kitchen")), "kitchen")
    assert [(d["device_id"], d["state"]) for d in kitchen["devices"]] == [
        ("zeta_fire", "critical"),
        ("alpha_low", "daily"),
        ("beta_low", "daily"),
        ("weak", "info"),
        ("quiet", "muted"),
        ("what", "unknown"),
    ]
    assert kitchen["devices"][0]["name"] == "Zeta Fire"
    assert kitchen["more_unknown"] == 0


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        (
            DE,
            [
                "Seit 1 Stunde nicht erreichbar. Braucht dich jetzt.",
                "Batterie 8 %. Braucht dich bald.",
                "Stumm: Batterie 25 %.",
            ],
        ),
        (
            EN,
            [
                "Offline for 1 hour. Needs you now.",
                "Battery 8 %. Needs you soon.",
                "Muted: Battery 25 %.",
            ],
        ),
    ],
)
def test_sentences_with_their_level_and_muted(lang: str, expected: list[str]) -> None:
    health = {
        "device": {OFFLINE: FIRE, BATTERY: LOW, "fault:x": muted(LOW_INFO)},
    }
    found = build(health, {"device": "kitchen"}, lang)
    (device,) = room(found, "kitchen")["devices"]
    assert device["state"] == "critical"
    # The muted one shows a battery sentence too: its words come from its
    # reason, not from its name.
    assert device["sentences"][:2] == expected[:2]
    assert device["sentences"][2].startswith(expected[2].split(":")[0] + ":")


def test_a_muted_device_begins_with_muted() -> None:
    found = build({"quiet": {BATTERY: muted(LOW)}}, {"quiet": "hall"}, DE)
    (device,) = room(found, "hall")["devices"]
    assert device["state"] == "muted"
    assert device["sentences"] == ["Stumm: Batterie 8 %."]
    assert room(found, "hall")["words"] == "stumm"


def test_an_own_check_without_a_device() -> None:
    own = "own:pool"
    content = build(
        {own: {own: problem(Level.DAILY, "value", value=3.0)}}, {own: "garden"}
    )
    (device,) = room(content, "garden")["devices"]
    assert device["device_id"] is None
    assert device["name"] == "Pool pump"


def test_a_house_where_all_is_unknown() -> None:
    health = {f"u{i:02}": {OFFLINE: UNKNOWN} for i in range(25)}
    rooms = {d: ("kitchen" if i < 14 else "hall") for i, d in enumerate(health)}
    rooms["u24"] = None
    content = build(health, rooms)
    for one in rooms_of(content):
        assert one["words"] == "not judged"
        assert one["tone"] == "unknown"
        assert len(one["devices"]) <= house_tab.MAX_UNKNOWN
    assert len(room(content, "kitchen")["devices"]) == 10
    assert room(content, "kitchen")["more_unknown"] == 4
    assert room(content, "hall")["more_unknown"] == 0
    assert "fine" not in json.dumps(content)


def test_450_devices_24_with_a_problem_below_15_kb() -> None:
    results = (FIRE, LOW, LOW_INFO, muted(LOW), GONE, UNKNOWN)
    health: dict[str, dict[str, CheckResult]] = {}
    for i in range(450):
        found = results[i % len(results)] if i < 24 else OK
        health[f"{i:032x}"] = {OFFLINE: found, SIGNAL: OK}
    areas = tuple(Area(f"room{i}", f"Room {i}", FLOORS[i % 2].id) for i in range(30))
    rooms = {d: f"room{i % 30}" for i, d in enumerate(health)}
    content = build(health, rooms, areas=areas)
    content["needs_you"] = 20
    assert len(json.dumps(content).encode()) < 15_000
    assert sum(r["total"] for r in rooms_of(content)) == 450


# --- why a device is unknown --------------------------------------------------

OFFLINE_INTEGRATION = CheckResult(Answer.UNKNOWN, reason=INTEGRATION)
LEARNING = CheckResult(Answer.UNKNOWN, value=-61.0)
RULE_LEARNING = CheckResult(Answer.UNKNOWN, reason=LEARNING_RULE, value=120.0)
CONNECTION = CheckResult(Answer.UNKNOWN, reason=OFFLINE, entity="binary_sensor.s")


@pytest.mark.parametrize(
    ("results", "facts", "expected"),
    [
        ({OFFLINE: OFFLINE_INTEGRATION}, Facts(pending=True), texts.WHY_INTEGRATION),
        ({OFFLINE: UNKNOWN}, Facts(pending=True, silent=True), texts.WHY_RESTART),
        ({OFFLINE: UNKNOWN}, Facts(silent=True), texts.WHY_SILENT),
        ({OFFLINE: UNKNOWN, SIGNAL: LEARNING}, Facts(), texts.WHY_LEARNING),
        ({SIGNAL: RULE_LEARNING}, Facts(), texts.WHY_LEARNING),
        (
            {OFFLINE: UNKNOWN, SIGNAL: LEARNING},
            Facts(never_unavailable=True),
            texts.WHY_LEARNING,
        ),
        (
            {OFFLINE: UNKNOWN, SIGNAL: UNKNOWN},
            Facts(never_unavailable=True),
            texts.WHY_NEVER_UNAVAILABLE,
        ),
        ({OFFLINE: UNKNOWN}, Facts(controller_gone=True), texts.WHY_CONTROLLER),
        (
            {"fault:connectivity": CONNECTION},
            Facts(offline_off=True),
            texts.WHY_OFFLINE_OFF,
        ),
        # With `offline` checked, it speaks for itself.
        ({"fault:connectivity": CONNECTION}, Facts(), texts.WHY_NO_STATE),
        ({OFFLINE: UNKNOWN}, Facts(), texts.WHY_NO_STATE),
        ({}, Facts(), texts.WHY_NO_STATE),
    ],
)
def test_why(results: dict[str, CheckResult], facts: Facts, expected: str) -> None:
    assert house_tab.why(results, facts) == expected


@pytest.mark.parametrize(
    ("key", "de", "en"),
    [
        (
            texts.WHY_INTEGRATION,
            "Die Integration läuft nicht.",
            "Its integration is not running.",
        ),
        (
            texts.WHY_RESTART,
            "Seit dem Neustart noch nicht wieder da.",
            "Not back since the restart.",
        ),
        (
            texts.WHY_SILENT,
            "Hat nur Ereignisse, Tasten oder Updates, und die sagen nicht, ob es "
            "da ist.",
            "Has only events, buttons or updates, and they do not tell whether "
            "it is there.",
        ),
        (
            texts.WHY_LEARNING,
            "Der übliche Empfang wird noch gelernt.",
            "Its usual signal is still being learned.",
        ),
        (
            texts.WHY_NEVER_UNAVAILABLE,
            "Home Assistant merkt nicht, wenn es weg ist.",
            "Home Assistant does not notice when it is gone.",
        ),
        (
            texts.WHY_CONTROLLER,
            "Sein Controller antwortet nicht.",
            "Its controller does not answer.",
        ),
        (
            texts.WHY_OFFLINE_OFF,
            "Nicht erreichbar, aber diese Prüfung ist ausgeschaltet.",
            "Offline, but you switched that check off.",
        ),
        (texts.WHY_NO_STATE, "Hat noch keinen Zustand.", "Has no state yet."),
    ],
)
def test_the_reason_is_the_sentence_of_an_unknown_device(
    key: str, de: str, en: str
) -> None:
    assert set(texts.WHY) == {
        texts.WHY_INTEGRATION,
        texts.WHY_RESTART,
        texts.WHY_SILENT,
        texts.WHY_LEARNING,
        texts.WHY_NEVER_UNAVAILABLE,
        texts.WHY_CONTROLLER,
        texts.WHY_OFFLINE_OFF,
        texts.WHY_NO_STATE,
    }
    facts = {
        texts.WHY_INTEGRATION: Facts(),
        texts.WHY_RESTART: Facts(pending=True),
        texts.WHY_SILENT: Facts(silent=True),
        texts.WHY_LEARNING: Facts(),
        texts.WHY_NEVER_UNAVAILABLE: Facts(never_unavailable=True),
        texts.WHY_CONTROLLER: Facts(controller_gone=True),
        texts.WHY_OFFLINE_OFF: Facts(offline_off=True),
        texts.WHY_NO_STATE: Facts(),
    }[key]
    results = {
        texts.WHY_INTEGRATION: {OFFLINE: OFFLINE_INTEGRATION},
        texts.WHY_LEARNING: {SIGNAL: LEARNING},
        texts.WHY_OFFLINE_OFF: {"fault:connectivity": CONNECTION},
    }.get(key, {OFFLINE: UNKNOWN})
    for lang, expected in ((DE, de), (EN, en)):
        content = build({"d": results}, {"d": "kitchen"}, lang, facts={"d": facts})
        (device,) = room(content, "kitchen")["devices"]
        assert device["state"] == "unknown"
        assert device["sentences"] == [expected]


# --- not checked --------------------------------------------------------------


def test_not_checked_by_reason() -> None:
    unchecked = [(texts.LEFT_OUT, f"Left {i:02}") for i in range(12)]
    unchecked += [(texts.OFTEN_OFF, "Television"), (texts.SWITCHED_OFF, "Lamp")]
    content = build({}, unchecked=unchecked, others=7)
    assert content["not_checked"] == [
        {
            "reason": "left_out",
            "title": "Left out in the options",
            "names": [f"Left {i:02}" for i in range(10)],
            "more": 2,
        },
        {
            "reason": "switched_off",
            "title": "You switched the check off",
            "names": ["Lamp"],
            "more": 0,
        },
        {
            "reason": "often_off",
            "title": "This kind of device is often switched off",
            "names": ["Television"],
            "more": 0,
        },
    ]
    assert content["others"] == 7
    german = build({}, unchecked=unchecked, lang=DE)["not_checked"]
    assert [r["title"] for r in german] == [
        "In den Optionen ausgelassen",
        "Du hast die Prüfung ausgeschaltet",
        "Diese Art Gerät ist oft ausgeschaltet",
    ]


def test_not_checked_reason() -> None:
    assert house_tab.not_checked_reason("often_off", False) == texts.OFTEN_OFF
    assert house_tab.not_checked_reason("often_off", True) == texts.SWITCHED_OFF
    assert house_tab.not_checked_reason("wifi", False) == texts.SWITCHED_OFF


# --- plain -------------------------------------------------------------------


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def test_no_sharp_s() -> None:
    for health in HEALTHS:
        content = build(health, ROOMS, DE, unchecked=[(texts.LEFT_OUT, "x")])
        assert not [s for s in _strings(content) if "ß" in s]
    assert not [s for pair in texts.WHY.values() for s in pair if "ß" in s]


def test_house_imports_nothing_from_home_assistant() -> None:
    path = Path(house_tab.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level > 0 or not (node.module or "").startswith("homeassistant")
        elif isinstance(node, ast.Import):
            assert not any(a.name.startswith("homeassistant") for a in node.names)


# --- in Home Assistant --------------------------------------------------------

WEEK = timedelta(days=7)


async def _content(
    hass: HomeAssistant, coordinator: Any, lang: str = EN
) -> dict[str, Any]:
    return await websocket.async_content(hass, coordinator, "house", lang)


def _device(content: dict[str, Any], device: dr.DeviceEntry) -> dict[str, Any] | None:
    named = (d for r in rooms_of(content) for d in r["devices"])
    return next((d for d in named if d["device_id"] == device.id), None)


def _why(content: dict[str, Any], device: dr.DeviceEntry) -> str:
    found = _device(content, device)
    assert found is not None
    assert found["state"] == "unknown"
    (sentence,) = found["sentences"]
    return sentence


def _not_checked(content: dict[str, Any]) -> dict[str, list[str]]:
    return {r["reason"]: r["names"] for r in content["not_checked"]}


def _named(hass: HomeAssistant, device: dr.DeviceEntry, name: str) -> dr.DeviceEntry:
    found = dr.async_get(hass).async_update_device(device.id, name_by_user=name)
    assert found is not None
    return found


async def test_an_integration_that_does_not_run_and_not_back_yet(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hub, lamps = _hub(hass)
    coordinator = await _setup(hass, config_entry)
    hub.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    for lamp in lamps:
        _set_all(hass, lamp, STATE_UNAVAILABLE)

    # Offline, but not judged while the integration is not loaded.
    await _at(hass, freezer, timedelta(minutes=1))
    content = await _content(hass, coordinator)
    assert _why(content, lamps[0]) == "Not back since the restart."
    content = await _content(hass, coordinator, DE)
    assert _why(content, lamps[0]) == "Seit dem Neustart noch nicht wieder da."

    await _at(hass, freezer, timedelta(minutes=16))
    content = await _content(hass, coordinator)
    assert [_why(content, lamp) for lamp in lamps] == [
        "Its integration is not running."
    ] * 3
    content = await _content(hass, coordinator, DE)
    assert _why(content, lamps[0]) == "Die Integration läuft nicht."


@pytest.mark.parametrize(
    "entities",
    [
        # A remote with only an `event` entity.
        (("event", None),),
        # A device with only its firmware.
        (("update", "firmware"),),
        (("button", None), ("event", None), ("scene", None)),
    ],
)
async def test_only_events_buttons_or_updates(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, entities
) -> None:
    freezer.move_to(T0)
    device = _loaded(hass, add_device(hass, "hue", entities))
    coordinator = await _setup(hass, config_entry)
    content = await _content(hass, coordinator)
    assert _why(content, device) == (
        "Has only events, buttons or updates, and they do not tell whether it is there."
    )
    assert _why(await _content(hass, coordinator, DE), device) == (
        "Hat nur Ereignisse, Tasten oder Updates, und die sagen nicht, ob es da ist."
    )


async def test_its_usual_signal_is_still_learned(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = add_signal_sensor(hass, "garden_rssi")
    hass.states.async_set(sensor.entity_id, "-61")
    mark_loaded(hass, sensor)
    coordinator = await _setup(hass, config_entry)
    device = dr.async_get(hass).async_get(sensor.device_id)
    assert device is not None
    # With `offline` the device is fine; without, only its signal tells.
    await _call(hass, "set_check", check="offline", device_id=device.id, level="off")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    content = await _content(hass, coordinator)
    assert _why(content, device) == "Its usual signal is still being learned."
    assert _why(await _content(hass, coordinator, DE), device) == (
        "Der übliche Empfang wird noch gelernt."
    )


async def test_home_assistant_does_not_notice_when_it_is_gone(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device = _loaded(
        hass, add_device(hass, "bthome", (("sensor", None, "temperature"),))
    )
    coordinator = await _setup(hass, config_entry)
    assert _why(await _content(hass, coordinator), device) == (
        "Home Assistant does not notice when it is gone."
    )
    assert _why(await _content(hass, coordinator, DE), device) == (
        "Home Assistant merkt nicht, wenn es weg ist."
    )


async def test_its_controller_does_not_answer(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device = _loaded(
        hass,
        add_device(
            hass, "unifi", (("sensor", "device_state"),), state=STATE_UNAVAILABLE
        ),
    )
    coordinator = await _setup(hass, config_entry)
    assert _why(await _content(hass, coordinator), device) == (
        "Its controller does not answer."
    )
    assert _why(await _content(hass, coordinator, DE), device) == (
        "Sein Controller antwortet nicht."
    )


async def test_offline_but_that_check_is_off(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """ESPHome: the status sensor `off` and the rest `unavailable` while
    `offline` is off (#132)."""
    freezer.move_to(T0)
    device, status, others = _esphome(hass, STATUS, SENSOR)
    coordinator = await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", device_id=device.id, level="off")
    await _at(hass, freezer, WEEK)
    await _set(hass, {status: "off"} | dict.fromkeys(others, STATE_UNAVAILABLE))
    await _at(hass, freezer, WEEK + timedelta(minutes=16))
    assert _why(await _content(hass, coordinator), device) == (
        "Offline, but you switched that check off."
    )
    assert _why(await _content(hass, coordinator, DE), device) == (
        "Nicht erreichbar, aber diese Prüfung ist ausgeschaltet."
    )


async def test_no_state_yet(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device = _loaded(hass, add_device(hass, "shelly", (("light", None),), state=None))
    coordinator = await _setup(hass, config_entry)
    assert _why(await _content(hass, coordinator), device) == "Has no state yet."
    assert _why(await _content(hass, coordinator, DE), device) == (
        "Hat noch keinen Zustand."
    )


async def test_a_television_is_often_off_until_a_level_is_set(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    area = ar.async_get(hass).async_create("Living room")
    tv = _loaded(hass, add_device(hass, "samsungtv", (("media_player", None),)))
    tv = _named(hass, tv, "Television")
    dr.async_get(hass).async_update_device(tv.id, area_id=area.id)
    coordinator = await _setup(hass, config_entry)
    content = await _content(hass, coordinator)
    assert _not_checked(content) == {"often_off": ["Television"]}
    assert content["floors"] == []

    await _call(hass, "set_check", check="offline", device_id=tv.id, level="daily")
    content = await _content(hass, coordinator)
    assert _not_checked(content) == {}
    ((floor),) = content["floors"]
    (living,) = floor["rooms"]
    assert living["area_id"] == area.id
    assert living["counts"]["ok"] == 1


async def test_switched_off_and_left_out_have_different_reasons(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)

    def lamp(name: str) -> dr.DeviceEntry:
        return _named(hass, _loaded(hass, add_device(hass, "shelly", (LIGHT,))), name)

    off = lamp("Porch")
    left = [lamp(f"Lamp {i:02}") for i in range(12)]
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_EXCLUDED_DEVICES: [d.id for d in left]}
    )
    coordinator = await _setup(hass, config_entry)
    await _call(hass, "set_check", check="offline", device_id=off.id, level="off")
    content = await _content(hass, coordinator)
    by_reason = {r["reason"]: r for r in content["not_checked"]}
    assert by_reason["switched_off"]["names"] == ["Porch"]
    assert by_reason["switched_off"]["more"] == 0
    assert by_reason["left_out"]["names"] == [f"Lamp {i:02}" for i in range(10)]
    assert by_reason["left_out"]["more"] == 2
    assert content["floors"] == []
    assert content["no_room"] is None


async def test_others_are_no_devices_to_watch(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "shelly", (LIGHT,), mac=MAC))
    # The network client of the same lamp is the lamp.
    add_device(hass, "unifi", (("device_tracker", None),), mac=MAC)
    add_device(hass, "unifi", (("device_tracker", None),), mac="02:00:00:00:aa:02")
    add_device(hass, "mobile_app", (("sensor", None),))
    add_device(hass, "shelly", (LIGHT,), entry_type=dr.DeviceEntryType.SERVICE)
    add_device(hass, "shelly", ())
    add_device(hass, "shelly", (LIGHT,), disabled_by=dr.DeviceEntryDisabler.USER)
    coordinator = await _setup(hass, config_entry)
    content = await _content(hass, coordinator)
    # Tracker, phone, service, one without entities; not the lamp, its
    # client, the disabled device or Dead Parrot's own.
    assert content["others"] == 4
    assert content["not_checked"] == []
    assert content["no_room"]["counts"]["ok"] == 1
    assert _device(content, lamp) is None


async def test_no_room_at_all(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    coordinator = await _setup(hass, config_entry)
    content = await _content(hass, coordinator)
    assert content["has_rooms"] is False
    assert content["floors"] == []
    assert content["no_room"]["total"] == 1
    assert content["needs_you"] == 0


# --- the expressions (#201) ---------------------------------------------------


@pytest.mark.parametrize(("lang", "words"), [(EN, "Ex-parrot"), (DE, "Ex-Papagei")])
def test_a_room_has_the_expressions_of_the_tab_today(lang: str, words: str) -> None:
    health = {
        "bridge": {OFFLINE: FIRE},
        # A fault has none, whatever its level.
        "smoke_alarm": {"fault:smoke": problem(Level.CRITICAL, "on")},
        "lamp": {OFFLINE: GONE},
        "sensor": {BATTERY: muted(LOW)},
        "fine": {OFFLINE: OK},
    }
    content = build(health, dict.fromkeys(health, "kitchen"), lang)
    found = {d["device_id"]: d["quip"] for d in room(content, "kitchen")["devices"]}
    assert found == {
        "bridge": words,
        "smoke_alarm": None,
        "lamp": None,
        "sensor": None,
    }


@pytest.mark.parametrize(
    ("language", "without", "entity"),
    [
        ("en", "shelly device", "Garden lamp"),
        ("de", "shelly-Gerät", "Garden lamp"),
    ],
)
# The integration is not loaded in the test: its domain stands for its name.
async def test_a_device_without_a_name_never_shows_its_id(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    language: str,
    without: str,
    entity: str,
) -> None:
    freezer.move_to(T0)
    hass.config_entries.async_update_entry(config_entry, options={"language": language})
    named = add_device(hass, "shelly", (LIGHT,))
    bare = add_device(hass, "shelly", (LIGHT,))
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    for device in (named, bare):
        dev_reg.async_update_device(device.id, name=None)
    (lamp,) = er.async_entries_for_device(ent_reg, named.id)
    ent_reg.async_update_entity(lamp.entity_id, name=entity)
    _loaded(hass, named)
    _loaded(hass, bare)
    coordinator = await _setup(hass, config_entry)

    found = {
        device.id: device_name_of(hass, coordinator, device.id).name
        for device in (named, bare)
    }
    assert found == {named.id: entity, bare.id: without}
    names = names_of(hass, coordinator, [named.id, bare.id], [])
    assert {n for n, _ in names.devices.values()} == {entity, without}
    content = await _content(hass, coordinator, language)
    assert {d["name"] for d in content["no_room"]["devices"]} <= {entity, without}


def test_a_room_has_no_expression_with_plain() -> None:
    health = {"bridge": {OFFLINE: FIRE}}
    devices = {"bridge": Device("Bridge")}
    layout = Layout(floors=FLOORS, areas=AREAS, rooms={"bridge": "kitchen"})
    content = house_tab.house(
        House(health, devices, plain=True), layout, NOW, EN, NAMES
    )
    assert room(content, "kitchen")["devices"][0]["quip"] is None
