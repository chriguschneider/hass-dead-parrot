"""The expressions for the parrot on the page (ADR-0014 section 10, #185).
Pure: the table, the entries, the sentence on top and the sidebar."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from custom_components.dead_parrot import overview, texts
from custom_components.dead_parrot.checks import BATTERY, DROPOUTS, OFFLINE, SIGNAL
from custom_components.dead_parrot.levels import CheckResult, Level
from custom_components.dead_parrot.texts import DE, EN

from .test_overview import (
    FIRE,
    GONE,
    GONE_CRITICAL,
    HOUR,
    LOW,
    NOW,
    OK,
    OWN,
    SMOKE,
    UNKNOWN,
    WEAK,
    WEAKER,
    build,
    many,
    muted,
    problem,
)
from .test_overview import house as plain_house


def house(health: dict[str, dict[str, CheckResult]], **kw: Any):
    """A house with expressions, unless `plain` is given."""
    kw.setdefault("plain", False)
    return plain_house(health, **kw)


OLDER = problem(Level.DAILY, "older_than", value=30.0)
NOT_REPORTED = problem(Level.CRITICAL, "not_reported")
ABOVE = problem(Level.DAILY, "above", value=95.0)
DROPS = problem(Level.DAILY, "dropouts")
VALUE = "value:disk_use"

# check, result, German, English
ROWS = [
    (OFFLINE, GONE_CRITICAL, "Ex-Papagei", "Ex-parrot"),
    (DROPOUTS, DROPS, "Nur betäubt", "Only stunned"),
    (SIGNAL, WEAKER, "Sehnt sich nach den Fjorden", "Pining for the fjords"),
    (SIGNAL, WEAK, "Sehnt sich nach den Fjorden", "Pining for the fjords"),
    (BATTERY, LOW, "Müde vom Krächzen", "Tired from squawking"),
    (VALUE, OLDER, "An die Stange genagelt", "Nailed to the perch"),
    (VALUE, NOT_REPORTED, "An die Stange genagelt", "Nailed to the perch"),
    (OWN, OLDER, "An die Stange genagelt", "Nailed to the perch"),
    (OWN, NOT_REPORTED, "An die Stange genagelt", "Nailed to the perch"),
]
NONE = [
    (OFFLINE, GONE),
    (SMOKE, FIRE),
    ("fault:water:abc", problem(Level.CRITICAL, "connection_lost")),
    (VALUE, ABOVE),
    (OWN, ABOVE),
    ("battery", OK),
]


def _key(check: str, result: CheckResult, is_muted: bool = False) -> str | None:
    return texts.quip_key(check, result.level, result.reason, is_muted)


@pytest.mark.parametrize(("check", "result", "de", "en"), ROWS)
def test_every_row_of_the_table(
    check: str, result: CheckResult, de: str, en: str
) -> None:
    assert texts.quip(_key(check, result), DE) == de
    assert texts.quip(_key(check, result), EN) == en


def test_a_muted_problem_is_only_resting_whatever_the_check() -> None:
    for check, result, _, _ in ROWS:
        assert texts.quip(_key(check, result, True), DE) == "Ruht sich nur aus"
        assert texts.quip(_key(check, result, True), EN) == "Only resting"
    assert texts.quip(_key(SMOKE, FIRE, True), EN) == "Only resting"


@pytest.mark.parametrize(("check", "result"), NONE)
def test_fault_and_everything_else_has_none(check: str, result: CheckResult) -> None:
    assert _key(check, result) is None


def test_the_table_has_seven_expressions_and_no_sharp_s() -> None:
    assert len(texts.QUIPS) == 7
    for de, en in texts.QUIPS.values():
        assert "ß" not in de
        assert de and en


# --- the entries -------------------------------------------------------------


def _quips(content: dict[str, Any], name: str) -> list[str | None]:
    return [entry["quip"] for entry in content["blocks"].get(name, [])]


def test_an_entry_has_the_expression_of_its_problem() -> None:
    found = house({"a": {OFFLINE: GONE_CRITICAL}, "b": {BATTERY: LOW}})
    content = build(found)
    assert _quips(content, "now") == ["Ex-parrot"]
    assert _quips(content, "soon") == ["Tired from squawking"]
    assert _quips(build(found, DE), "now") == ["Ex-Papagei"]
    # The plain statement stays.
    assert content["blocks"]["now"][0]["subtitle"].startswith("Offline")


def test_an_entry_without_an_expression_has_null() -> None:
    content = build(house({"a": {SMOKE: FIRE}, "b": {OFFLINE: GONE}}))
    assert _quips(content, "now") == [None]
    assert _quips(content, "soon") == [None]


def test_a_merged_entry_has_it_when_all_its_devices_have_the_same() -> None:
    content = build(replace(many(4, LOW, model="Acme TH1"), plain=False))
    assert [e["id"].split(":")[0] for e in content["blocks"]["soon"]] == ["model"]
    assert _quips(content, "soon") == ["Tired from squawking"]


def test_a_dropout_that_is_over_has_null() -> None:
    found = house({"a": {DROPOUTS: OK}}, dropouts_over={"a": (NOW - HOUR, NOW - HOUR)})
    assert _quips(build(found), "know") == [None]


def test_plain_has_no_expression_anywhere() -> None:
    health = {
        "a": {OFFLINE: GONE_CRITICAL},
        "b": {BATTERY: LOW},
        "c": {SIGNAL: WEAK},
        "d": {VALUE: OLDER},
    }
    shown = build(house(health))
    plain = build(house(health, plain=True))
    for name in ("now", "soon", "know"):
        assert all(e["quip"] is not None for e in shown["blocks"].get(name, []))
        assert all(e["quip"] is None for e in plain["blocks"].get(name, []))
    assert "quip" not in json.dumps(plain).replace('"quip": null', "")


def test_plain_is_the_content_as_before_except_the_new_field() -> None:
    health = {"a": {BATTERY: LOW}, "b": {SMOKE: FIRE}}
    with_quips = build(house(health))
    plain = build(house(health, plain=True))
    for content in (with_quips, plain):
        for entries in content["blocks"].values():
            for entry in entries:
                entry.pop("quip")
    # Smoke and a low battery: the sentence on top has no expression either
    # way, so the whole content is the same but for the field.
    assert plain == with_quips
    names = texts.Names(checks={"own:pool": "Pool pump"}, tz=NOW.tzinfo)
    assert (plain["title"], plain["subtitle"]) == texts.headline(
        texts.Headline(row=texts.CRITICAL, critical=1, daily=1), EN, names
    )


# --- the sentence on top ------------------------------------------------------


def _top(found: Any, lang: str = EN) -> tuple[str, str]:
    content = build(found, lang)
    return content["title"], content["subtitle"]


def test_one_offline_device_in_now() -> None:
    found = house({"a": {OFFLINE: GONE_CRITICAL}})
    assert _top(found) == (
        "1 ex-parrot",
        "1 device needs you now. Nothing else to do today.",
    )
    assert _top(found, DE) == (
        "1 Ex-Papagei",
        "1 Gerät braucht dich jetzt. Sonst ist heute nichts zu tun.",
    )


def test_several_offline_devices_in_now() -> None:
    health = {
        "a": {OFFLINE: GONE_CRITICAL},
        "b": {OFFLINE: GONE_CRITICAL},
        "c": {BATTERY: LOW},
    }
    assert _top(house(health)) == (
        "2 ex-parrots",
        "2 devices need you now. You can look at 1 more today.",
    )
    assert _top(house(health), DE) == (
        "2 Ex-Papageien",
        "2 Geräte brauchen dich jetzt. 1 weiteres kannst du heute ansehen.",
    )


def test_offline_with_a_smoke_alarm_stays_plain() -> None:
    found = house({"a": {OFFLINE: GONE_CRITICAL}, "b": {SMOKE: FIRE}})
    assert _top(found) == (
        "2 devices need you now",
        "Nothing else to do today.",
    )
    assert _top(found, DE)[0] == "2 Geräte brauchen dich jetzt"


def test_only_offline_counts_not_offline_merged_with_other_checks() -> None:
    found = house({"a": {OFFLINE: GONE_CRITICAL, BATTERY: LOW}})
    assert _top(found)[0] == "1 ex-parrot"
    found = house({"a": {BATTERY: problem(Level.CRITICAL, "low")}})
    assert _top(found)[0] == "1 device needs you now"


def test_fine_has_beautiful_plumage() -> None:
    found = house({f"d{i}": {OFFLINE: OK} for i in range(3)})
    assert _top(found) == (
        "Beautiful plumage",
        "Everything is fine. 3 devices checked.",
    )
    assert _top(found, DE) == (
        "Prächtiges Gefieder",
        "Alles in Ordnung. 3 Geräte geprüft.",
    )


def test_fine_with_the_numbers_behind_it() -> None:
    health: dict[str, dict[str, CheckResult]] = {
        "a": {OFFLINE: OK},
        "b": {OFFLINE: OK},
        "c": {OFFLINE: UNKNOWN},
        "d": {BATTERY: muted(LOW)},
    }
    assert _top(house(health)) == (
        "Beautiful plumage",
        "Everything is fine. 3 devices checked. 1 cannot be judged, 1 muted.",
    )
    assert _top(house(health), DE) == (
        "Prächtiges Gefieder",
        "Alles in Ordnung. 3 Geräte geprüft. 1 nicht beurteilbar, 1 stumm.",
    )


def test_every_other_row_stays_plain() -> None:
    rows = {
        "empty": house({}),
        "daily": house({"a": {BATTERY: LOW}}),
        "unknown": house({"a": {OFFLINE: UNKNOWN}}),
        "starting": house({"a": {OFFLINE: OK}}, grace=True, grace_end=NOW),
    }
    for name, found in rows.items():
        for lang in (EN, DE):
            assert _top(found, lang) == _top(replace(found, plain=True), lang)
            title = _top(found, lang)[0]
            assert not any(
                quip in title for quips in texts.QUIPS.values() for quip in quips
            ), name


def test_plain_fine_and_offline_are_the_sentences_of_today() -> None:
    fine = house({"a": {OFFLINE: OK}}, plain=True)
    assert _top(fine) == ("Everything is fine", "1 device checked.")
    off = house({"a": {OFFLINE: GONE_CRITICAL}}, plain=True)
    assert _top(off) == ("1 device needs you now", "Nothing else to do today.")
    assert _top(off, DE)[0] == "1 Gerät braucht dich jetzt"


# --- the sidebar ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("tone", "needs_you", "title", "icon"),
    [
        ("problem", 6, "Dead Parrot (6)", "mdi:close-circle"),
        ("notice", 5, "Dead Parrot (5)", "mdi:alert-circle"),
        ("ok", 0, "Dead Parrot", "mdi:check-circle"),
        ("unknown", 0, "Dead Parrot (?)", "mdi:help-circle"),
        ("unknown", 2, "Dead Parrot (2)", "mdi:help-circle"),
    ],
)
def test_the_four_symbols_with_plain(
    tone: str, needs_you: int, title: str, icon: str
) -> None:
    for own in (True, False):
        assert overview.sidebar(tone, needs_you, own, True) == (title, icon)
    # The name and the number are those of the parrot.
    assert overview.sidebar(tone, needs_you, True, False)[0] == title
    assert overview.sidebar(tone, needs_you, True, False)[1] != icon


def test_a_critical_problem_is_never_in_order_with_plain() -> None:
    attention = overview.attention(house({"a": {OFFLINE: GONE_CRITICAL}}))
    title, icon = overview.sidebar(
        attention["tone"], attention["needs_you"], True, True
    )
    assert (title, icon) == ("Dead Parrot (1)", "mdi:close-circle")
