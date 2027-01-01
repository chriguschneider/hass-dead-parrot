"""The question about a battery change on the phone (#96, ADR-0011 section 4).

The pure parts (`messages.decide`, `texts`) first, then a running Home
Assistant: the daily look at 08:00 asks, the phone answers with the event
`mobile_app_notification_action`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dead_parrot import batteries, messages, texts
from custom_components.dead_parrot.batteries import Question
from custom_components.dead_parrot.const import CONF_LANGUAGE, CONF_TARGETS
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.messages import (
    CLEAR,
    QUESTION,
    SUMMARY,
    Message,
    Problem,
    State,
)
from custom_components.dead_parrot.notify import (
    CHANNEL_SUMMARY,
    EVENT_ACTION,
    parse_action,
)

from .test_battery_changes import (
    NO,
    RISE,
    RUN,
    YES,
    _at,
    _available,
    _history,
    _press,
    _restart,
    _setup,
    _utc,  # noqa: F401  (a fixture)
)
from .test_battery_page import REPLACED, _state, _with_battery
from .test_devices import _unmark_sources  # noqa: F401  (a fixture)

UTC = dt_util.UTC
T = datetime(2026, 11, 5, 8, 0, tzinfo=UTC)
PHONE = "notify.mobile_app_test_phone"
MAIL = "notify.test_mail"


def _question(key: str, device: str = "garden", **more: Any) -> Question:
    return Question(
        id=key,
        device=device,
        moment=datetime(2026, 11, 3, 14, 0, tzinfo=UTC),
        sure=True,
        start=T,
        **more,
    )


def _decide(state: State, now: datetime = T, **kw: Any) -> list[Message]:
    return messages.decide(state, {}, (), now, UTC, **kw).messages


# --- what is sent -------------------------------------------------------------


@pytest.mark.parametrize("count", [1, 3])
def test_up_to_three_questions_each_its_own(count: int) -> None:
    state = State()
    asked = [_question(f"q{i}", f"device{i}") for i in range(count)]
    sent = _decide(state, questions=asked)
    assert [m.kind for m in sent] == [QUESTION] * count
    assert all(m.buttons and m.total == 1 for m in sent)
    assert [m.questions[0].id for m in sent] == [q.id for q in asked]
    assert [m.tag for m in sent] == [f"dead_parrot_question_q{i}" for i in range(count)]
    # Once.
    assert _decide(state, T + timedelta(minutes=1), questions=asked) == []


def test_four_questions_are_one_without_buttons() -> None:
    state = State()
    asked = [_question(f"q{i}", f"device{i}") for i in range(4)]
    [sent] = _decide(state, questions=asked)
    assert (sent.kind, sent.total, sent.buttons) == (QUESTION, 4, False)
    assert [q.id for q in sent.questions] == ["q0", "q1", "q2"]
    # Cleared only when all four are closed.
    assert _decide(state, questions=asked[3:]) == []
    assert _decide(state, questions=[]) == [Message(CLEAR, sent.tag)]


def test_more_on_the_same_day_are_one_the_next_day_each_its_own() -> None:
    state = State()
    first = [_question("a", "d1"), _question("b", "d2")]
    assert len(_decide(state, questions=first)) == 2
    later = [*first, _question("c", "d3"), _question("d", "d4")]
    [sent] = _decide(state, T + timedelta(hours=1), questions=later)
    assert (sent.total, sent.buttons) == (2, False)
    next_day = [*later, _question("e", "d5")]
    [sent] = _decide(state, T + timedelta(days=1), questions=next_day)
    assert sent.buttons


def test_a_closed_question_is_cleared_once() -> None:
    state = State()
    garden = _question("q1")
    _decide(state, questions=[garden])
    assert _decide(state, questions=[]) == [
        Message(CLEAR, "dead_parrot_question_q1")
    ]
    assert _decide(state, questions=[]) == []


def test_asked_questions_are_kept_over_a_restart() -> None:
    state = State()
    asked = [_question(f"q{i}", f"device{i}") for i in range(5)]
    _decide(state, questions=asked[:1])
    _decide(state, questions=asked)
    again = messages.from_json(messages.to_json(state))
    assert again.asked == state.asked
    assert (again.asked_day, again.asked_today) == (T.date(), 3)
    assert _decide(again, questions=asked) == []


def test_an_entered_change_is_a_line_of_a_summary_sent_anyway() -> None:
    state = State()
    changed = [("garden", datetime(2026, 11, 3, 14, 0, tzinfo=UTC))]
    # No problem: no summary, the line waits.
    assert _decide(state, entered=changed) == []
    assert state.told == set()
    problem = {"lamp": {"offline": _daily()}}
    decision = messages.decide(
        state, problem, (), T + timedelta(days=1), UTC, entered=changed
    )
    [summary] = decision.messages
    assert summary.kind == SUMMARY
    assert summary.entered == tuple(changed)
    # Told once; kept over a restart, forgotten once it cannot be taken back.
    again = messages.from_json(messages.to_json(state))
    assert again.told == set(changed)
    messages.decide(again, {}, (), T + timedelta(days=2), UTC, entered=[])
    assert again.told == set()


def _daily() -> CheckResult:
    return CheckResult(
        answer=Answer.PROBLEM,
        level=Level.DAILY,
        reason="gone",
        since=T - timedelta(hours=2),
    )


def test_a_moved_device_keeps_what_was_told() -> None:
    state = State(told={("old", T)})
    messages.move(state, "old", "new")
    assert state.told == {("new", T)}


def test_unreadable_questions_on_the_phone_are_dropped() -> None:
    state = messages.from_json(
        {
            "asked": {"t1": ["q1"], "t2": [], "t3": [1], "t4": "q"},
            "asked_day": "nope",
            "told": [{"device": "a", "moment": "2026-11-03T14:00:00"}, {}],
        }
    )
    assert state.asked == {"t1": ("q1",)}
    assert (state.asked_day, state.asked_today) == (None, 0)
    assert state.told == set()


def test_the_levels_of_a_question_are_kept() -> None:
    data = batteries.Batteries()
    data.questions["q1"] = _question("q1", before=12.0, level=100.0)
    data.questions["q2"] = _question("q2")
    again = batteries.from_json(data.to_json())
    assert again.questions == data.questions
    record = data.to_json()
    record["questions"]["q2"]["level"] = "full"
    assert set(batteries.from_json(record).questions) == {"q1"}


# --- the words ----------------------------------------------------------------


def _names() -> texts.Names:
    return texts.Names(
        devices={f"device{i}": (f"Sensor {i}", "zha") for i in range(5)}
        | {"garden": ("Garden sensor", "zha")},
        tz=UTC,
    )


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("en", "Battery replaced on 3 November? It went from 12 to 100 %."),
        ("de", "Batterie am 3. November gewechselt? Sie stieg von 12 auf 100 %."),
    ],
)
def test_the_text_of_one_question(lang: str, expected: str) -> None:
    question = _question("q1", before=12.4, level=99.6)
    message = Message(QUESTION, "t", questions=(question,), total=1)
    assert texts.render(message, lang, T, _names()) == ("Garden sensor", expected)
    # Without the levels, only the question.
    message = Message(QUESTION, "t", questions=(_question("q1"),), total=1)
    assert texts.render(message, lang, T, _names())[1] == expected.split("?")[0] + "?"


@pytest.mark.parametrize(
    ("lang", "title", "text"),
    [
        (
            "en",
            "4 questions about batteries",
            "Battery replaced? Sensor 0, Sensor 1, Sensor 2, and 1 more device. "
            "Answer on the device pages.",
        ),
        (
            "de",
            "4 Fragen zu Batterien",
            # No comma before "und" in German (#134).
            "Batterie gewechselt? Sensor 0, Sensor 1, Sensor 2 und 1 weiteres "
            "Gerät. Antwort auf den Geräteseiten.",
        ),
    ],
)
def test_the_text_of_four_questions(lang: str, title: str, text: str) -> None:
    shown = tuple(_question(f"q{i}", f"device{i}") for i in range(3))
    message = Message(QUESTION, "t", questions=shown, total=4)
    assert texts.render(message, lang, T, _names()) == (title, text)


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("en", "Sensor 0, Sensor 1, Sensor 2, and 2 more devices."),
        ("de", "Sensor 0, Sensor 1, Sensor 2 und 2 weitere Geräte."),
    ],
)
def test_the_text_of_five_questions(lang: str, text: str) -> None:
    shown = tuple(_question(f"q{i}", f"device{i}") for i in range(3))
    message = Message(QUESTION, "t", questions=shown, total=5)
    assert text in texts.render(message, lang, T, _names())[1]


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("en", "Garden sensor: battery change on 3 November entered without asking"),
        (
            "de",
            "Garden sensor: Batteriewechsel am 3. November ohne Rückfrage "
            "eingetragen",
        ),
    ],
)
def test_the_line_of_an_entered_change(lang: str, expected: str) -> None:
    problem = Problem("device0", "offline", Level.DAILY, reason="gone")
    message = Message(
        SUMMARY,
        problems=(problem,),
        entered=(("garden", datetime(2026, 11, 3, 14, 0, tzinfo=UTC)),),
    )
    # The title counts problems only.
    title, text = texts.render(message, lang, T, _names())
    assert title in ("1 new problem", "1 neues Problem")
    assert text.splitlines()[-1] == expected


def test_the_words_of_the_buttons_and_the_page() -> None:
    assert texts.buttons("en") == ("Yes", "No")
    assert texts.buttons("de") == ("Ja", "Nein")
    assert texts.answer_on_page("de") == "Antwort auf der Geräteseite."
    for lang in ("de", "en"):
        for text in (*texts.buttons(lang), texts.answer_on_page(lang)):
            assert "ß" not in text


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("dead_parrot_yes_0a1b", ("0a1b", True)),
        ("dead_parrot_no_0a1b", ("0a1b", False)),
        ("dead_parrot_yes_", None),
        ("OPEN_GARAGE", None),
        (None, None),
        (7, None),
    ],
)
def test_parse_action(action: Any, expected: Any) -> None:
    assert parse_action(action) == expected


# --- in Home Assistant --------------------------------------------------------


def _targets(
    hass: HomeAssistant, entry: MockConfigEntry, *targets: str, **more: Any
) -> None:
    options = {CONF_TARGETS: list(targets), **more}
    hass.config_entries.async_update_entry(entry, options=options)


def _phone(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", "mobile_app_test_phone")


def _asked(calls: list[ServiceCall]) -> list[ServiceCall]:
    return [c for c in calls if c.data.get("message") != "clear_notification"]


def _cleared(calls: list[ServiceCall]) -> list[str]:
    return [
        c.data["data"]["tag"]
        for c in calls
        if c.data.get("message") == "clear_notification"
    ]


def _garden(hass: HomeAssistant) -> dr.DeviceEntry:
    device = _with_battery(hass)
    return dr.async_get(hass).async_update_device(
        device.id, name_by_user="Garden sensor"
    )


async def _tap(hass: HomeAssistant, action: str) -> None:
    hass.bus.async_fire(EVENT_ACTION, {"action": action})
    await hass.async_block_till_done()


def _id_of(call: ServiceCall) -> str:
    action = call.data["data"]["actions"][0]["action"]
    found = parse_action(action)
    assert found is not None
    return found[0]


async def test_yes_on_the_phone_enters_the_change_and_clears_it(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    mail = async_mock_service(hass, "notify", "test_mail")
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,PHONE, MAIL)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)

    [asked] = _asked(phone)
    key = _id_of(asked)
    assert asked.data["title"] == "Garden sensor"
    when = texts.day(RISE.date(), "en", RUN)
    assert asked.data["message"].startswith(f"Battery replaced on {when}? It went")
    data = asked.data["data"]
    page = f"/config/devices/device/{garden.id}"
    assert data == {
        "group": "dead_parrot",
        "tag": f"dead_parrot_question_{key}",
        "clickAction": page,
        "url": page,
        "channel": CHANNEL_SUMMARY,
        "actions": [
            {"action": f"dead_parrot_yes_{key}", "title": "Yes"},
            {"action": f"dead_parrot_no_{key}", "title": "No"},
        ],
    }
    # Never critical.
    assert "ttl" not in data
    assert "push" not in data
    # Another target: the text, and where to answer.
    [plain] = mail
    assert set(plain.data) == {"title", "message"}
    assert plain.data["message"] == (
        f"{asked.data['message']}\nAnswer on the device page."
    )

    await _tap(hass, f"dead_parrot_yes_{key}")
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()
    assert not _available(hass, garden, YES)
    await _at(hass, freezer, RUN + timedelta(minutes=1))
    assert _cleared(phone) == [data["tag"]]
    # Only the phone can take it back.
    assert len(mail) == 1

    # A second phone answers later: nothing changes, nothing is sent.
    await _tap(hass, f"dead_parrot_no_{key}")
    await _at(hass, freezer, RUN + timedelta(minutes=2))
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()
    assert len(phone) == 2
    answers = config_entry.runtime_data.coordinator.devices.batteries.answers
    assert answers == {"sure_yes": 1}


async def test_a_question_keeps_its_buttons_while_the_action_is_missing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry, PHONE)
    await _setup(hass, config_entry)
    # `mobile_app` is reloading: there is no action at the time of the question.
    await _at(hass, freezer, RUN)
    phone = _phone(hass)
    await _at(hass, freezer, RUN + timedelta(minutes=3))

    [asked] = _asked(phone)
    assert "device page" not in asked.data["message"]
    assert [a["title"] for a in asked.data["data"]["actions"]] == ["Yes", "No"]


async def test_no_on_the_phone_enters_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,PHONE, **{CONF_LANGUAGE: "de"})
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    [asked] = _asked(phone)
    assert [a["title"] for a in asked.data["data"]["actions"]] == ["Ja", "Nein"]
    assert asked.data["message"].startswith("Batterie am ")

    await _tap(hass, f"dead_parrot_no_{_id_of(asked)}")
    assert _state(hass, garden, REPLACED).state == "unknown"
    assert not _available(hass, garden, NO)
    await _at(hass, freezer, RUN + timedelta(minutes=1))
    assert len(_cleared(phone)) == 1


async def test_a_wrong_an_old_or_another_action_changes_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,PHONE)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    [asked] = _asked(phone)
    key = _id_of(asked)
    batteries = config_entry.runtime_data.coordinator.devices.batteries

    for action in ("dead_parrot_yes_0000000000000000", "OPEN_GARAGE", ""):
        await _tap(hass, action)
    hass.bus.async_fire(EVENT_ACTION, {})
    await hass.async_block_till_done()
    assert _available(hass, garden, YES)
    assert key in batteries.questions

    # After 14 days the question is closed: its id is old, and the
    # notification is gone from the phone.
    await _at(hass, freezer, RUN + timedelta(days=14, minutes=1))
    await _tap(hass, f"dead_parrot_yes_{key}")
    assert _state(hass, garden, REPLACED).state == "unknown"
    assert batteries.answers.get("sure_yes") is None
    await _at(hass, freezer, RUN + timedelta(days=14, minutes=2))
    assert _cleared(phone) == [f"dead_parrot_question_{key}"]


async def test_an_answer_on_the_page_clears_the_phone(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,PHONE)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    [asked] = _asked(phone)
    await _press(hass, garden, YES)
    await hass.async_block_till_done()
    assert _cleared(phone) == [asked.data["data"]["tag"]]


async def test_sent_once_over_a_reload_and_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,PHONE)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    assert len(_asked(phone)) == 1
    key = _id_of(phone[0])

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    await _at(hass, freezer, RUN + timedelta(minutes=5))
    await _restart(hass, config_entry, freezer, RUN + timedelta(hours=1))
    for minutes in (71, 90, 24 * 60 + 60):
        await _at(hass, freezer, RUN + timedelta(minutes=minutes))
    assert len(phone) == 1

    # The answer after the restart still counts.
    await _tap(hass, f"dead_parrot_yes_{key}")
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()


async def test_four_devices_on_one_day_are_one_notification(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    devices = [_with_battery(hass) for _ in range(4)]
    for device in devices:
        _history(hass, device)
    _targets(hass, config_entry,PHONE)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    [asked] = _asked(phone)
    assert asked.data["title"] == "4 questions about batteries"
    assert "actions" not in asked.data["data"]
    assert "clickAction" not in asked.data["data"]
    assert asked.data["message"].endswith(
        "and 1 more device. Answer on the device pages."
    )
    # Cleared once every question is answered on its page.
    for device in devices[:3]:
        await _press(hass, device, YES)
    assert _cleared(phone) == []
    await _press(hass, devices[3], NO)
    await hass.async_block_till_done()
    assert _cleared(phone) == [asked.data["data"]["tag"]]


async def test_three_devices_are_three_notifications(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    devices = [_with_battery(hass) for _ in range(3)]
    for device in devices:
        _history(hass, device)
    _targets(hass, config_entry,PHONE)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    asked = _asked(phone)
    assert len(asked) == 3
    assert all(len(c.data["data"]["actions"]) == 2 for c in asked)
    assert len({c.data["data"]["tag"] for c in asked}) == 3


async def test_without_a_target_nothing_is_sent_and_nobody_listens(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    garden = _garden(hass)
    _history(hass, garden)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    assert phone == []
    assert _available(hass, garden, YES)
    assert EVENT_ACTION not in hass.bus.async_listeners()
    assert config_entry.runtime_data.notifier.state.asked == {}


async def test_the_listener_goes_with_the_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    _phone(hass)
    _targets(hass, config_entry,PHONE)
    await _setup(hass, config_entry)
    assert hass.bus.async_listeners()[EVENT_ACTION] == 1
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.bus.async_listeners()[EVENT_ACTION] == 1
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert EVENT_ACTION not in hass.bus.async_listeners()


async def test_a_failing_target_is_tried_again_like_a_summary(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    tries: list[ServiceCall] = []

    async def _fail(call: ServiceCall) -> None:
        tries.append(call)
        raise ValueError("no such channel")

    hass.services.async_register("notify", "test_mail", _fail)
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,MAIL, PHONE)
    await _setup(hass, config_entry)
    await _at(hass, freezer, RUN)
    assert len(tries) == 1
    for minute in range(1, 80):
        await _at(hass, freezer, RUN + timedelta(minutes=minute, seconds=1))
    assert 59 <= len(tries) <= 62
    assert len(phone) == 1


async def test_a_change_entered_by_itself_waits_for_a_summary(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    garden = _garden(hass)
    _history(hass, garden)
    _targets(hass, config_entry,PHONE)
    coordinator = await _setup(hass, config_entry)
    coordinator.devices.batteries.streak = 5
    await _at(hass, freezer, RUN)
    assert _state(hass, garden, REPLACED).state == RISE.date().isoformat()
    # Entered, not asked, and no summary because of it.
    await _at(hass, freezer, RUN + timedelta(hours=1))
    assert phone == []

    # The next summary that is sent anyway names it.
    lamp = _with_battery(hass, value="5")
    dr.async_get(hass).async_update_device(lamp.id, name_by_user="Hall lamp")
    await _at(hass, freezer, RUN + timedelta(days=1))
    [summary] = _asked(phone)
    when = texts.day(RISE.date(), "en", RUN)
    assert (
        f"Garden sensor: battery change on {when} entered without asking"
        in summary.data["message"].splitlines()
    )
    await _at(hass, freezer, RUN + timedelta(days=2, hours=1))
    assert len(phone) == 1
    assert date.fromisoformat(_state(hass, garden, REPLACED).state) == RISE.date()
