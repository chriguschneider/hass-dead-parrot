"""What the tab Today of the page says (ADR-0014 sections 3, 4, 5, #143). Pure."""

from __future__ import annotations

import ast
import re
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from custom_components.dead_parrot import levels, overview, texts
from custom_components.dead_parrot.batteries import Question
from custom_components.dead_parrot.checks import BATTERY, DROPOUTS, OFFLINE, SIGNAL
from custom_components.dead_parrot.incidents import Incident, Member
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.overview import Device, House, Integration
from custom_components.dead_parrot.settings import FOREVER
from custom_components.dead_parrot.texts import DE, EN, LANGUAGES, Names

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
NAMES = Names(checks={"own:pool": "Pool pump"}, tz=UTC)
SMOKE = "fault:smoke:abc"
OWN = "own:pool"

OK = CheckResult(Answer.OK)
UNKNOWN = CheckResult(Answer.UNKNOWN)


def problem(
    level: Level, reason: str, since: datetime | None = None, **kw: Any
) -> CheckResult:
    return CheckResult(Answer.PROBLEM, level, reason, since=since or NOW - HOUR, **kw)


def muted(result: CheckResult) -> CheckResult:
    return replace(result, muted_until=FOREVER)


LOW = problem(Level.DAILY, "low", value=8.0)
LOW_INFO = problem(Level.INFO, "low", value=25.0)
GONE = problem(Level.DAILY, "gone")
GONE_CRITICAL = problem(Level.CRITICAL, "gone")
FIRE = problem(Level.CRITICAL, "fault")
WEAKER = problem(Level.DAILY, "weaker", value=-80.0)
WEAK = problem(Level.INFO, "weak", value=-80.0)


def explained(cause: str) -> CheckResult:
    return problem(Level.INFO, "gone", cause=cause)


def house(health: dict[str, dict[str, CheckResult]], **kw: Any) -> House:
    # These tests are about the content without expressions, the same as
    # before them (#185); `test_quips.py` has the others.
    kw.setdefault("plain", True)
    devices = kw.pop("devices", None)
    if devices is None:
        devices = {d: Device(d.replace("_", " ").title()) for d in health}
    return House(health, devices, **kw)


def build(found: House, lang: str = EN, now: datetime = NOW) -> dict[str, Any]:
    return overview.overview(found, now, lang, NAMES)


def block(content: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return content["blocks"].get(name, [])


def ids(content: dict[str, Any], name: str) -> list[str]:
    return [entry["id"] for entry in block(content, name)]


def listed(content: dict[str, Any], name: str) -> list[str]:
    return [
        device["device_id"]
        for entry in block(content, name)
        for device in entry["devices"]
    ]


def calls(content: dict[str, Any]) -> list[dict[str, Any]]:
    found = []
    for entries in content["blocks"].values():
        for entry in entries:
            actions = list(entry["actions"])
            for device in entry["devices"]:
                actions += device["actions"]
            for action in actions:
                found += action["calls"] + (action["undo"] or [])
    return found


def many(count: int, result: CheckResult, **device: Any) -> House:
    health = {f"d{i}": {BATTERY: result} for i in range(count)}
    return house(health, devices={d: Device(f"Sensor {d}", **device) for d in health})


# Every house of these tests: `attention` and the texts are checked on all.
HOUSES: list[House] = []


def keep(found: House) -> House:
    HOUSES.append(found)
    return found


MODEL = "Acme TH1"
ROOM = "Kitchen"

keep(house({}))
keep(house({"a": {OFFLINE: OK}}))
keep(house({"a": {OFFLINE: UNKNOWN}, "b": {SIGNAL: UNKNOWN}}))
keep(house({"a": {OFFLINE: OK}}, grace=True, grace_end=NOW + HOUR))
keep(house({"a": {OFFLINE: OK, BATTERY: LOW}, "b": {OFFLINE: UNKNOWN}}))
keep(house({"a": {SMOKE: FIRE}, "b": {BATTERY: LOW}}, grace=True))
keep(house({"a": {SIGNAL: muted(WEAK), SMOKE: FIRE}, "b": {BATTERY: muted(LOW)}}))
keep(house({"a": {BATTERY: LOW_INFO}, "b": {OFFLINE: OK}}))
keep(many(4, LOW, model=MODEL))
keep(many(3, LOW_INFO, room=ROOM))
keep(many(2, FIRE, model=MODEL))
keep(
    house(
        {
            "bridge": {OFFLINE: GONE},
            "lamp": {OFFLINE: explained("bridge")},
            "plug": {OFFLINE: explained("bridge"), BATTERY: LOW},
            "lost": {OFFLINE: explained("gone_bridge")},
            "gone_bridge": {OFFLINE: OK},
            "quiet": {BATTERY: muted(LOW)},
            "new": {OFFLINE: UNKNOWN},
        }
    )
)
# An own check without a device is named by its check.
keep(house({OWN: {OWN: problem(Level.DAILY, "above", value=3.0)}}, devices={}))
# A `dropouts` problem that is over (#150).
LAST = datetime(2026, 12, 10, 6, 40, tzinfo=UTC)
OVER = {"switch": (LAST - 6 * HOUR, LAST)}
keep(house({"switch": {OFFLINE: OK, DROPOUTS: OK}}, dropouts_over=OVER))


# --- the state and the tone -------------------------------------------------


def test_empty_house() -> None:
    content = build(house({}))
    assert content["state"] == overview.EMPTY
    assert content["tone"] == overview.UNKNOWN
    assert content["link"] == "/config/integrations/dashboard"
    assert content["title"] == "Nothing to watch yet"
    assert content["blocks"] == {}
    assert content["needs_you"] == 0


def test_fine_with_know_only_is_ok() -> None:
    content = build(house({"a": {BATTERY: LOW_INFO}, "b": {OFFLINE: OK}}))
    assert content["state"] == overview.FINE
    assert content["tone"] == overview.OK
    assert content["link"] is None
    assert content["title"] == "Everything is fine"
    assert content["subtitle"] == "1 thing good to know."
    assert content["needs_you"] == 0
    assert list(content["blocks"]) == [overview.KNOW]


def test_fine_without_anything_counts_the_devices() -> None:
    content = build(house({"a": {OFFLINE: OK}, "b": {OFFLINE: UNKNOWN}}))
    assert content["tone"] == overview.OK
    assert content["subtitle"] == "1 device checked. 1 cannot be judged."


def test_daily_is_a_notice() -> None:
    content = build(house({"a": {OFFLINE: OK, BATTERY: LOW}, "b": {OFFLINE: OK}}))
    assert content["state"] == overview.PROBLEMS
    assert content["tone"] == overview.NOTICE
    assert content["title"] == "Nothing urgent"
    assert content["subtitle"] == "1 device to look at today."


def test_all_unknown_is_never_fine() -> None:
    for lang in LANGUAGES:
        content = build(house({"a": {OFFLINE: UNKNOWN}, "b": {SIGNAL: UNKNOWN}}), lang)
        assert content["state"] == overview.UNKNOWN
        assert content["tone"] == overview.UNKNOWN
        assert content["title"] not in ("Everything is fine", "Alles in Ordnung")


def test_startup_grace_is_never_fine() -> None:
    found = house({"a": {OFFLINE: OK}}, grace=True, grace_end=NOW + HOUR)
    for lang in LANGUAGES:
        content = build(found, lang)
        assert content["state"] == overview.STARTING
        assert content["tone"] == overview.UNKNOWN
        assert content["title"] not in ("Everything is fine", "Alles in Ordnung")
    assert build(found)["subtitle"] == "Devices are judged from 13:00 on."


def test_startup_grace_with_a_daily_problem_is_not_known() -> None:
    found = house({"a": {BATTERY: LOW}}, grace=True)
    content = build(found)
    assert content["tone"] == overview.UNKNOWN
    assert content["needs_you"] == 1
    assert content["subtitle"] == "Devices are judged in a moment."


def test_critical_during_startup_grace_comes_first() -> None:
    found = house({"a": {SMOKE: FIRE}, "b": {BATTERY: LOW}}, grace=True)
    for lang, title in (
        (EN, "1 device needs you now"),
        (DE, "1 Gerät braucht dich jetzt"),
    ):
        content = build(found, lang)
        assert content["state"] == overview.PROBLEMS
        assert content["tone"] == overview.PROBLEM
        assert content["title"] == title
    assert build(found)["subtitle"] == "You can look at 1 more today."


# --- blocks and counts ------------------------------------------------------


def test_blocks_count_as_the_sensor() -> None:
    found = HOUSES[11]
    found = replace(
        found,
        health={
            **found.health,
            "smoke": {SMOKE: FIRE, BATTERY: LOW},
            "mixed": {SIGNAL: muted(WEAKER), BATTERY: LOW_INFO},
        },
    )
    content = build(found)
    states = [
        state
        for results in found.health.values()
        if (state := levels.house_entry(results.values())) is not None
    ]
    counts = levels.house_counts(states)
    for name, level in ((overview.NOW, Level.CRITICAL), (overview.SOON, Level.DAILY)):
        levels_in = [
            device["level"]
            for entry in block(content, name)
            for device in entry["devices"]
            if device["level"] is not None
        ]
        assert levels_in == [level.value] * counts[level.value]
    info = [
        device["level"]
        for entry in block(content, overview.KNOW)
        for device in entry["devices"]
        if device["level"] is not None
    ]
    assert info == [Level.INFO.value] * counts[Level.INFO.value]


def test_muted_weak_signal_and_smoke_is_now() -> None:
    content = build(HOUSES[6])
    assert listed(content, overview.NOW) == ["a"]
    assert "b" not in listed(content, overview.SOON)
    assert content["muted"] == 2
    assert content["needs_you"] == 1


def test_only_muted_problem_is_in_no_block() -> None:
    content = build(house({"b": {BATTERY: muted(LOW)}, "c": {OFFLINE: OK}}))
    assert content["blocks"] == {}
    assert content["muted"] == 1
    assert content["needs_you"] == 0


def test_fine_says_how_many_devices_are_muted() -> None:
    found = house(
        {
            "quiet": {BATTERY: muted(LOW), SIGNAL: muted(WEAKER), OFFLINE: OK},
            "hushed": {OFFLINE: muted(GONE)},
            "calm": {OFFLINE: muted(OK)},
            "fine": {OFFLINE: OK},
        }
    )
    for lang, subtitle in (
        (EN, "4 devices checked. 2 muted."),
        (DE, "4 Geräte geprüft. 2 stumm."),
    ):
        content = build(found, lang)
        assert content["title"] in ("Everything is fine", "Alles in Ordnung")
        assert content["tone"] == overview.OK
        assert content["needs_you"] == 0
        assert content["subtitle"] == subtitle
    # The field and the sentence both count devices, each once (#184).
    assert build(found)["muted"] == 2


def test_muted_device_is_counted_once_and_is_not_cannot_be_judged() -> None:
    found = house(
        {
            # In *Good to know* already.
            "weak": {SIGNAL: LOW_INFO, BATTERY: muted(LOW)},
            # Hidden by the integration that is not running.
            "mower": {OFFLINE: OK, BATTERY: muted(LOW)},
            "new": {OFFLINE: UNKNOWN},
            "quiet": {BATTERY: muted(LOW)},
            # Not judged, but with a problem hidden by a mute: muted (#201).
            "both": {OFFLINE: UNKNOWN, BATTERY: muted(LOW)},
            "fine": {OFFLINE: OK},
        },
        integrations=[
            Integration(
                "acme",
                "Acme Cloud",
                NOW - timedelta(minutes=13),
                False,
                texts.RETRY,
                (),
                ("mower",),
            )
        ],
    )
    content = build(found)
    assert content["title"] == "Everything is fine"
    assert content["subtitle"] == "2 things good to know. 1 cannot be judged, 4 muted."
    assert build(found, DE)["subtitle"] == (
        "2 Dinge gut zu wissen. 1 nicht beurteilbar, 4 stumm."
    )
    # The line below the blocks says the same number (#201).
    assert content["muted"] == 4


def test_device_is_listed_once_with_its_other_problems() -> None:
    content = build(house({"a": {SMOKE: FIRE, BATTERY: LOW, SIGNAL: WEAKER}}))
    assert ids(content, overview.NOW) == ["device:a"]
    assert overview.SOON not in content["blocks"]
    (entry,) = block(content, overview.NOW)
    sentences = entry["devices"][0]["sentences"]
    assert len(sentences) == 3
    assert sentences[0].startswith("Smoke detected")
    assert entry["subtitle"] == "Smoke detected"
    assert entry["link"] == "/config/devices/device/a"
    # Mute mutes what the entry shows, not the device.
    assert entry["actions"][0]["calls"] == [
        {"action": "dead_parrot.mute", "data": {"device_id": "a", "check": SMOKE}}
    ]
    assert entry["devices"][0]["actions"][0]["kind"] == overview.ACCEPT


def test_now_is_newest_first_and_the_rest_by_name() -> None:
    found = house(
        {
            "old": {SMOKE: problem(Level.CRITICAL, "fault", NOW - 5 * HOUR)},
            "new": {SMOKE: problem(Level.CRITICAL, "fault", NOW - HOUR)},
            "zed": {BATTERY: LOW},
            "amy": {BATTERY: LOW},
        },
        integrations=[
            Integration("vac", "Vacuums", NOW - HOUR, True, texts.RETRY, (), ("x",))
        ],
    )
    content = build(found)
    assert ids(content, overview.NOW) == ["device:new", "device:old"]
    assert ids(content, overview.SOON) == [
        "integration:vac",
        "device:amy",
        "device:zed",
    ]


def test_dropouts_have_history() -> None:
    content = build(house({"sw": {DROPOUTS: problem(Level.DAILY, DROPOUTS, value=9)}}))
    assert block(content, overview.SOON)[0]["history"] == "sw"
    content = build(house({"a": {BATTERY: LOW}}))
    assert block(content, overview.SOON)[0]["history"] is None


# --- merging ----------------------------------------------------------------


def test_model_needs_three() -> None:
    assert len(block(build(many(2, LOW, model=MODEL)), overview.SOON)) == 2
    content = build(many(3, LOW, model=MODEL))
    (entry,) = block(content, overview.SOON)
    assert entry["title"] == MODEL
    assert entry["subtitle"] == "Battery low · 3 devices"
    assert content["needs_you"] == 3


def test_room_needs_three() -> None:
    assert len(block(build(many(2, LOW, room=ROOM)), overview.SOON)) == 2
    (entry,) = block(build(many(3, LOW, room=ROOM)), overview.SOON)
    assert entry["title"] == ROOM
    assert entry["id"].startswith("room:")


def test_model_wins_over_room() -> None:
    content = build(many(3, LOW, model=MODEL, room=ROOM))
    (entry,) = block(content, overview.SOON)
    assert entry["id"].startswith("model:")


def test_know_merges_two() -> None:
    assert len(block(build(many(1, LOW_INFO)), overview.KNOW)) == 1
    content = build(many(2, LOW_INFO))
    (entry,) = block(content, overview.KNOW)
    assert entry["title"] == "Battery low"
    assert entry["subtitle"] == "2 devices"
    # Not in Soon: two daily ones stay two.
    assert len(block(build(many(2, LOW)), overview.SOON)) == 2


def test_critical_is_never_merged_by_model_or_room() -> None:
    content = build(many(4, FIRE, model=MODEL, room=ROOM))
    assert len(block(content, overview.NOW)) == 4
    assert content["needs_you"] == 4


def test_different_reasons_are_not_merged() -> None:
    health = {f"d{i}": {OFFLINE: GONE} for i in range(2)}
    health |= {f"e{i}": {BATTERY: LOW} for i in range(2)}
    found = house(health, devices={d: Device(d, model=MODEL) for d in health})
    assert len(block(build(found), overview.SOON)) == 4


def test_fault_keys_of_different_sensors_merge() -> None:
    health = {
        f"d{i}": {f"fault:overheating:{i}": problem(Level.DAILY, "fault")}
        for i in range(3)
    }
    found = house(health, devices={d: Device(d, model=MODEL) for d in health})
    (entry,) = block(build(found), overview.SOON)
    assert [c["data"]["check"] for c in entry["actions"][0]["calls"]] == [
        f"fault:overheating:{i}" for i in range(3)
    ]


def test_four_merged_are_four_in_needs_you() -> None:
    content = build(many(4, LOW, model=MODEL))
    assert content["needs_you"] == 4
    # The sentence on top counts devices too.
    assert content["subtitle"] == "4 devices to look at today."


def test_mute_of_merged_entry_names_check_and_devices() -> None:
    health = {f"d{i}": {BATTERY: LOW} for i in range(3)}
    health["d0"] = {BATTERY: LOW, SIGNAL: problem(Level.INFO, "weak", value=-80)}
    found = house(health, devices={d: Device(d, model=MODEL) for d in health})
    (entry,) = block(build(found), overview.SOON)
    (action,) = entry["actions"]
    assert action["kind"] == overview.MUTE
    targets = [{"device_id": f"d{i}", "check": BATTERY} for i in range(3)]
    assert action["calls"] == [
        {"action": "dead_parrot.mute", "data": t} for t in targets
    ]
    assert action["undo"] == [
        {"action": "dead_parrot.unmute", "data": t} for t in targets
    ]


def test_shared_incident_is_one_entry_and_wins_over_model() -> None:
    members = {f"d{i}": Member("weaker", NOW - HOUR) for i in range(5)}
    incident = Incident("7", "zigbee", NOW - HOUR, shared=True, members=members)
    health = {d: {SIGNAL: WEAKER} for d in members}
    found = house(
        health,
        devices={d: Device(d, model=MODEL) for d in health},
        incidents=[incident],
    )
    content = build(found)
    (entry,) = block(content, overview.SOON)
    assert entry["id"] == "incident:7:daily"
    assert entry["title"] == "Signal weaker than usual"
    assert entry["subtitle"] == "5 devices · at the same time"
    assert all(d["actions"][0]["kind"] == overview.ACCEPT for d in entry["devices"])


def test_a_single_incident_is_no_merged_entry() -> None:
    incident = Incident("1", "zigbee", NOW, members={"a": Member("weaker", NOW - HOUR)})
    content = build(house({"a": {SIGNAL: WEAKER}}, incidents=[incident]))
    assert ids(content, overview.SOON) == ["device:a"]


# --- causes -----------------------------------------------------------------


def test_what_hangs_on_a_device_is_in_its_entry() -> None:
    content = build(HOUSES[11])
    soon = block(content, overview.SOON)
    bridge = next(e for e in soon if e["id"] == "device:bridge")
    assert [d["device_id"] for d in bridge["devices"]] == ["bridge", "lamp"]
    # The plug's offline is explained by the bridge too.
    assert bridge["devices"][0]["sentences"][0].endswith("2 devices are affected.")
    # The plug has a problem of its own: it is listed there, once.
    assert "device:plug" in ids(content, overview.SOON)
    assert listed(content, overview.SOON).count("plug") == 1
    # Muting the bridge mutes the bridge only.
    assert bridge["actions"][0]["calls"] == [
        {
            "action": "dead_parrot.mute",
            "data": {"device_id": "bridge", "check": OFFLINE},
        }
    ]


def test_cause_that_is_over_is_not_back_yet() -> None:
    content = build(HOUSES[11])
    know = block(content, overview.KNOW)
    lost = next(e for e in know if e["id"] == "device:lost")
    assert lost["subtitle"] == "Not back yet"
    assert lost["actions"] == []


def test_cause_that_is_muted_takes_its_devices_along() -> None:
    found = house(
        {"bridge": {OFFLINE: muted(GONE)}, "lamp": {OFFLINE: explained("bridge")}}
    )
    content = build(found)
    assert content["blocks"] == {}


# --- own checks, questions --------------------------------------------------


def test_own_check_without_device_can_be_muted() -> None:
    content = build(HOUSES[12])
    (entry,) = block(content, overview.SOON)
    assert entry["devices"][0]["device_id"] is None
    assert entry["title"] == "Pool pump"
    assert entry["link"] is None
    (action,) = entry["actions"]
    assert action["calls"] == [{"action": "dead_parrot.mute", "data": {"check": OWN}}]
    assert action["undo"] == [{"action": "dead_parrot.unmute", "data": {"check": OWN}}]


def test_battery_question_is_in_know() -> None:
    question = Question(
        "q1",
        "a",
        datetime(2026, 11, 3, 9, tzinfo=UTC),
        True,
        NOW,
        before=12.0,
        level=100.0,
    )
    found = keep(house({"a": {BATTERY: OK}}, questions=[question]))
    content = build(found)
    (entry,) = block(content, overview.KNOW)
    assert entry["id"] == "question:q1"
    assert entry["level"] is None
    assert entry["subtitle"] == "Battery replaced on 3 November?"
    assert entry["text"] == "It went from 12 to 100 %."
    assert [a["kind"] for a in entry["actions"]] == [overview.YES, overview.NO]
    assert entry["actions"][0]["calls"][0]["data"] == {
        "device_id": "a",
        "changed": True,
    }
    assert content["needs_you"] == 0
    de = build(found, DE)
    (entry,) = block(de, overview.KNOW)
    assert entry["subtitle"] == "Batterie am 3. November gewechselt?"
    assert entry["text"] == "Sie stieg von 12 auf 100 %."


# --- an integration that is not loaded ---------------------------------------


def _vacuums(listed_: bool, lock: CheckResult = OK) -> House:
    health = {
        "vac1": {OFFLINE: UNKNOWN},
        "vac2": {OFFLINE: UNKNOWN, BATTERY: LOW},
        "lock": {SMOKE: lock},
        "lamp": {OFFLINE: OK},
    }
    integration = Integration(
        "acme",
        "Acme Cloud",
        NOW - timedelta(minutes=13),
        listed_,
        texts.SIGN_IN,
        ("token expired", "token expired", "x" * 300, "second", "third"),
        ("vac1", "vac2", "lock"),
    )
    return keep(house(health, integrations=[integration]))


def test_integration_is_first_in_know() -> None:
    content = build(_vacuums(False))
    (entry,) = block(content, overview.KNOW)
    assert entry["id"] == "integration:acme"
    assert entry["level"] is None
    assert entry["title"] == "Acme Cloud"
    assert (
        entry["subtitle"] == "integration is not running · 3 devices · for 13 minutes"
    )
    assert entry["link"] == "/config/integrations/integration/acme"
    assert entry["actions"] == []
    assert [d["device_id"] for d in entry["devices"]] == ["vac1", "vac2", "lock"]
    assert overview.SOON not in content["blocks"]
    assert content["needs_you"] == 0
    assert entry["text"] == (
        "Home Assistant asks for a new sign-in. "
        'Reason given by Home Assistant: "token expired" '
        f'Reason given by Home Assistant: "{"x" * 200}" '
        'Reason given by Home Assistant: "second"'
    )


def test_integration_later_in_soon() -> None:
    content = build(_vacuums(True))
    assert ids(content, overview.SOON) == ["integration:acme"]
    assert content["needs_you"] == 1
    assert content["subtitle"] == "1 integration is not running."
    de = build(_vacuums(True), DE)
    assert de["subtitle"] == "1 Integration läuft nicht."
    (entry,) = block(de, overview.SOON)
    assert entry["subtitle"] == "Integration läuft nicht · 3 Geräte · seit 13 Minuten"


def test_critical_device_of_an_integration_is_in_now() -> None:
    content = build(_vacuums(True, FIRE))
    assert ids(content, overview.NOW) == ["device:lock"]
    (entry,) = block(content, overview.SOON)
    assert [d["device_id"] for d in entry["devices"]] == ["vac1", "vac2"]
    assert content["subtitle"] == "1 integration is not running."


@pytest.mark.parametrize(
    ("state", "english"),
    [
        (texts.RETRY, "Home Assistant cannot start the integration and keeps trying."),
        (
            texts.FAILED,
            "Home Assistant could not start the integration and does not try "
            "again by itself.",
        ),
        (
            texts.STUCK,
            "The integration is stuck. Only a restart of Home Assistant tries again.",
        ),
        (texts.SIGN_IN, "Home Assistant asks for a new sign-in."),
    ],
)
def test_integration_states(state: str, english: str) -> None:
    assert texts.integration_text(state, (), EN) == english
    assert texts.integration_text(state, (), DE) == texts.INTEGRATION_STATES[state][0]


# --- not back since the restart ---------------------------------------------


def _restart(grace: bool, missing: list[str]) -> House:
    health = {d: {OFFLINE: UNKNOWN} for d in ("a", "b", "vac")}
    health["c"] = {OFFLINE: OK, BATTERY: LOW_INFO}
    integration = Integration(
        "acme", "Acme", NOW - HOUR, False, texts.RETRY, (), ("vac",)
    )
    return keep(
        house(
            health,
            devices={
                "a": Device("Lamp", ROOM),
                "b": Device("Plug"),
                "c": Device("Sensor"),
                "vac": Device("Vacuum"),
            },
            missing=missing,
            started=NOW - timedelta(minutes=20),
            grace=grace,
            grace_end=NOW + timedelta(minutes=5) if grace else None,
            integrations=[integration],
        )
    )


def test_not_back_counted_during_the_grace() -> None:
    content = build(_restart(True, ["a", "b", "vac"]))
    assert "missing" not in ids(content, overview.KNOW)
    assert (
        content["subtitle"] == "Devices are judged from 12:05 on. 2 are not back yet."
    )
    de = build(_restart(True, ["a"]), DE)
    assert (
        de["subtitle"]
        == "Geräte werden ab 12:05 beurteilt. 1 ist noch nicht wieder da."
    )


def test_not_back_one_entry_after_the_grace() -> None:
    content = build(_restart(False, ["a", "b", "vac", "c", "a"]))
    entry = next(e for e in block(content, overview.KNOW) if e["id"] == "missing")
    # The vacuum is in its integration, the sensor in an entry of its own.
    assert [(d["device_id"], d["room"]) for d in entry["devices"]] == [
        ("a", ROOM),
        ("b", None),
    ]
    assert entry["title"] == "2 devices are not back since the restart"
    assert entry["subtitle"] == "Home Assistant started at 11:40"
    assert entry["actions"] == []
    every = listed(content, overview.KNOW)
    assert len(every) == len(set(every))
    de = build(_restart(False, ["a", "b"]), DE)
    entry = next(e for e in block(de, overview.KNOW) if e["id"] == "missing")
    assert entry["title"] == "2 Geräte sind seit dem Neustart noch nicht wieder da"


def test_not_back_gone_when_empty() -> None:
    content = build(_restart(False, []))
    assert "missing" not in ids(content, overview.KNOW)


def test_not_back_singular() -> None:
    assert texts.missing_title(1, EN) == "1 device is not back since the restart"
    assert texts.missing_title(1, DE) == (
        "1 Gerät ist seit dem Neustart noch nicht wieder da"
    )


# --- every house ------------------------------------------------------------


def test_attention_is_the_tone_and_needs_you_of_the_content() -> None:
    assert len(HOUSES) > 10
    for found in HOUSES:
        content = build(found)
        found_attention = overview.attention(found)
        assert found_attention["tone"] == content["tone"]
        assert found_attention["needs_you"] == content["needs_you"]
        assert isinstance(found_attention["alarm"], bool)


def test_attention_is_fast_for_450_devices() -> None:
    health: dict[str, dict[str, CheckResult]] = {}
    devices = {}
    results = (OK, LOW, LOW_INFO, GONE, FIRE, WEAKER, UNKNOWN, muted(LOW))
    for i in range(450):
        health[f"d{i}"] = {OFFLINE: results[i % len(results)], SIGNAL: OK}
        devices[f"d{i}"] = Device(f"Device {i}", f"Room {i % 20}", f"Model {i % 7}")
    found = House(health, devices)
    overview.attention(found)
    start = time.perf_counter()
    overview.attention(found)
    assert time.perf_counter() - start < 0.02


# --- the entry in the sidebar (ADR-0014 section 13, #148) --------------------


@pytest.mark.parametrize(
    ("tone", "needs_you", "title", "icon"),
    [
        ("problem", 6, "Ex-parrot (6)", "dead-parrot:problem"),
        ("problem", 1, "Ex-parrot (1)", "dead-parrot:problem"),
        ("notice", 6, "Just stunned (6)", "dead-parrot:notice"),
        ("notice", 1, "Just stunned (1)", "dead-parrot:notice"),
        ("ok", 0, "Dead Parrot", "dead-parrot:ok"),
        ("unknown", 0, "Dead Parrot (?)", "mdi:bird"),
        ("unknown", 6, "Dead Parrot (6)", "mdi:bird"),
        ("unknown", 1, "Dead Parrot (1)", "mdi:bird"),
    ],
)
def test_the_rows_of_the_sidebar(
    tone: str, needs_you: int, title: str, icon: str
) -> None:
    assert overview.sidebar(tone, needs_you, True) == (title, icon)
    # Without our symbols only the bird.
    assert overview.sidebar(tone, needs_you, False) == (title, "mdi:bird")


@pytest.mark.parametrize(
    ("tone", "needs_you", "plain", "alarm", "title"),
    [
        ("problem", 6, False, False, "Ex-Papagei (6)"),
        ("problem", 1, False, False, "Ex-Papagei (1)"),
        ("notice", 6, False, False, "Nur betäubt (6)"),
        ("notice", 1, False, False, "Nur betäubt (1)"),
        ("ok", 0, False, False, "Dead Parrot"),
        ("unknown", 0, False, False, "Dead Parrot (?)"),
        ("unknown", 6, False, False, "Dead Parrot (6)"),
        ("problem", 6, True, False, "Dead Parrot (6)"),
        ("notice", 1, True, False, "Dead Parrot (1)"),
        ("ok", 0, True, False, "Dead Parrot"),
        ("problem", 1, False, True, "Dead Parrot (1)"),
        ("notice", 1, False, True, "Dead Parrot (1)"),
    ],
)
def test_the_name_in_german(
    tone: str, needs_you: int, plain: bool, alarm: bool, title: str
) -> None:
    assert overview.sidebar(tone, needs_you, True, plain, alarm, DE)[0] == title
    # The same rows in English, the words of `plain` and of an alarm aside.
    english = overview.sidebar(tone, needs_you, True, plain, alarm, EN)[0]
    assert (english == title) is (plain or alarm or tone in ("ok", "unknown"))


FAULT_MOISTURE = "fault:moisture:abc"
WET = problem(Level.DAILY, "fault")


def test_an_alarm_is_smoke_alone_or_beside_other_problems() -> None:
    assert overview.attention(house({"a": {SMOKE: FIRE}}))["alarm"] is True
    found = house({"a": {SMOKE: FIRE}, "b": {OFFLINE: GONE_CRITICAL}})
    assert overview.attention(found)["alarm"] is True
    # Also when another problem of the same device is the main one.
    both = house({"a": {SMOKE: FIRE, OFFLINE: GONE_CRITICAL, BATTERY: LOW}})
    assert overview.attention(both)["alarm"] is True
    assert _sidebar(found) == ("Dead Parrot (2)", "dead-parrot:problem")


def test_a_moisture_sensor_is_an_alarm_at_any_level() -> None:
    found = house({"a": {FAULT_MOISTURE: WET}})
    assert overview.attention(found)["alarm"] is True
    assert _sidebar(found) == ("Dead Parrot (1)", "dead-parrot:notice")
    # Beside a main problem of the same device, too.
    beside = house({"a": {FAULT_MOISTURE: WET, OFFLINE: GONE_CRITICAL}})
    assert overview.attention(beside)["alarm"] is True


def test_a_muted_smoke_problem_is_no_alarm() -> None:
    found = house({"a": {SMOKE: muted(FIRE)}, "b": {OFFLINE: GONE_CRITICAL}})
    assert overview.attention(found)["alarm"] is False
    assert _sidebar(found) == ("Ex-parrot (1)", "dead-parrot:problem")


def test_a_fault_that_is_no_moisture_at_daily_is_no_alarm() -> None:
    found = house({"a": {"fault:problem:abc": WET}})
    assert overview.attention(found)["alarm"] is False
    assert _sidebar(found) == ("Just stunned (1)", "dead-parrot:notice")
    assert overview.attention(house({"a": {OFFLINE: GONE}}))["alarm"] is False


def test_the_sidebar_is_never_in_order_while_not_known() -> None:
    for found in HOUSES:
        attention = overview.attention(found)
        for own in (True, False):
            title, icon = overview.sidebar(
                attention["tone"], attention["needs_you"], own
            )
            if attention["tone"] == overview.UNKNOWN:
                assert title != "Dead Parrot"
                assert icon == "mdi:bird"
            if attention["needs_you"]:
                assert title.endswith(f"({attention['needs_you']})")


def _sidebar(found: House) -> tuple[str, str]:
    attention = overview.attention(found)
    return overview.sidebar(
        attention["tone"], attention["needs_you"], True, False, attention["alarm"]
    )


def test_the_sidebar_after_a_start() -> None:
    fine = {"a": {OFFLINE: OK}}
    assert _sidebar(house(fine, grace=True, grace_end=NOW + HOUR)) == (
        "Dead Parrot (?)",
        "mdi:bird",
    )
    assert _sidebar(house(fine)) == ("Dead Parrot", "dead-parrot:ok")
    # A critical problem shows at once, a daily one only with its number.
    assert _sidebar(house({"a": {SMOKE: FIRE}, "b": {BATTERY: LOW}}, grace=True)) == (
        "Dead Parrot (2)",
        "dead-parrot:problem",
    )
    assert _sidebar(house({"b": {BATTERY: LOW}}, grace=True)) == (
        "Dead Parrot (1)",
        "mdi:bird",
    )


def test_the_sidebar_counts_devices() -> None:
    assert _sidebar(many(4, LOW, model=MODEL)) == (
        "Just stunned (4)",
        "dead-parrot:notice",
    )
    quiet = many(4, muted(LOW), model=MODEL)
    assert _sidebar(quiet) == ("Dead Parrot", "dead-parrot:ok")
    # Critical is never merged.
    assert _sidebar(many(2, FIRE, model=MODEL)) == (
        "Ex-parrot (2)",
        "dead-parrot:problem",
    )


def test_every_action_is_one_of_dead_parrot() -> None:
    found = [c for h in HOUSES for c in calls(build(h))]
    assert found
    assert all(c["action"].startswith("dead_parrot.") for c in found)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def test_no_sharp_s() -> None:
    for found in HOUSES:
        assert not [s for s in _strings(build(found, DE)) if "ß" in s]


def test_id_does_not_follow_a_duration() -> None:
    for found in HOUSES:
        early, late = build(found), build(found, now=NOW + 3 * HOUR)
        for name in overview.BLOCKS:
            assert ids(early, name) == ids(late, name)


def test_content_is_plain_json() -> None:
    import json

    for found in HOUSES:
        json.dumps(build(found))


# --- dropouts that are over (ADR-0014 section 5, #150) -----------------------


def test_dropouts_over_is_good_to_know() -> None:
    found = house({"switch": {OFFLINE: OK, DROPOUTS: OK}}, dropouts_over=OVER)
    content = build(found)
    assert ids(content, "know") == ["dropped:switch"]
    (entry,) = block(content, "know")
    assert entry["level"] is None
    assert entry["actions"] == []
    assert entry["history"] == "switch"
    assert entry["subtitle"] == "Kept dropping out until 06:40"
    assert entry["link"] == "/config/devices/device/switch"
    assert content["tone"] == "ok"
    assert content["needs_you"] == 0
    assert overview.attention(found) == {"tone": "ok", "needs_you": 0, "alarm": False}
    assert content["subtitle"] == "1 thing good to know."
    german = block(build(found, DE), "know")[0]
    assert german["subtitle"] == "Fiel bis 06:40 oft kurz aus"


def test_dropouts_over_yesterday_says_so() -> None:
    found = house({"switch": {DROPOUTS: OK}}, dropouts_over=OVER)
    later = NOW + 14 * HOUR
    assert block(build(found, now=later), "know")[0]["subtitle"] == (
        "Kept dropping out until 06:40 yesterday"
    )
    assert block(build(found, DE, now=later), "know")[0]["subtitle"] == (
        "Fiel bis gestern 06:40 oft kurz aus"
    )


def test_dropouts_over_not_while_muted_or_with_a_new_problem() -> None:
    muted_ok = replace(OK, muted_until=FOREVER)
    content = build(house({"switch": {DROPOUTS: muted_ok}}, dropouts_over=OVER))
    assert content["blocks"] == {}
    # A new problem is one entry, in *Now*.
    dropping = problem(Level.CRITICAL, DROPOUTS, value=5.0)
    content = build(house({"switch": {DROPOUTS: dropping}}, dropouts_over=OVER))
    assert ids(content, "now") == ["device:switch"]
    assert "know" not in content["blocks"]
    # Without the check (switched off) there is nothing to show.
    content = build(house({"switch": {OFFLINE: OK}}, dropouts_over=OVER))
    assert content["blocks"] == {}


def test_dropouts_over_in_the_entry_of_another_problem() -> None:
    found = house({"switch": {OFFLINE: GONE, DROPOUTS: OK}}, dropouts_over=OVER)
    content = build(found)
    assert ids(content, "soon") == ["device:switch"]
    assert "know" not in content["blocks"]
    (entry,) = block(content, "soon")
    assert entry["history"] == "switch"
    assert entry["devices"][0]["sentences"] == [
        "Offline for 1 hour.",
        "Kept dropping out until 06:40.",
    ]


def test_overview_imports_nothing_from_home_assistant() -> None:
    path = Path(overview.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level > 0 or not (node.module or "").startswith("homeassistant")
        elif isinstance(node, ast.Import):
            assert not any(a.name.startswith("homeassistant") for a in node.names)


# --- the number of devices (#184) -------------------------------------------


def test_shared_incident_counts_its_devices() -> None:
    members = {f"d{i}": Member("weaker", NOW - HOUR) for i in range(5)}
    incident = Incident("7", "zigbee", NOW - HOUR, shared=True, members=members)
    found = house({d: {SIGNAL: WEAKER} for d in members}, incidents=[incident])
    assert len(block(build(found), overview.SOON)) == 1
    assert build(found)["needs_you"] == 5


def test_room_counts_its_devices() -> None:
    content = build(many(3, LOW, room=ROOM))
    assert len(block(content, overview.SOON)) == 1
    assert content["needs_you"] == 3


def test_an_integration_counts_one_not_its_devices() -> None:
    assert build(_vacuums(True))["needs_you"] == 1


def test_a_device_with_two_problems_counts_one() -> None:
    content = build(house({"a": {OFFLINE: GONE, BATTERY: LOW, SIGNAL: WEAKER}}))
    assert content["needs_you"] == 1


def test_what_hangs_on_a_broken_device_counts_nothing() -> None:
    content = build(
        house(
            {
                "bridge": {OFFLINE: GONE},
                "lamp": {OFFLINE: explained("bridge")},
                "plug": {OFFLINE: explained("bridge")},
            }
        )
    )
    assert content["needs_you"] == 1


def test_muting_an_entry_of_four_takes_four_away() -> None:
    found = many(4, LOW, model=MODEL)
    assert build(found)["needs_you"] == 4
    quiet = many(4, muted(LOW), model=MODEL)
    assert build(quiet)["needs_you"] == 0
    assert build(quiet)["muted"] == 4
    assert overview.attention(quiet)["needs_you"] == 0
    # Undo: the same house as before, the number is back.
    assert overview.attention(found)["needs_you"] == 4


def test_the_number_is_the_sentence_on_top_for_every_house() -> None:
    # A battery question and a device that is not back yet are in *Good to
    # know*, so they make no difference to either side.
    numbers = re.compile(r"(\d+) (?:devices? need|more|devices? to look|integration)")
    for found in HOUSES:
        content = build(found)
        said = sum(
            int(n)
            for n in numbers.findall(content["title"] + " " + content["subtitle"])
        )
        assert content["needs_you"] == said
        assert overview.attention(found)["needs_you"] == said
