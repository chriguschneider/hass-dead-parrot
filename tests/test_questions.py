"""Questions about a battery change, answers, when to stop asking (#94). Pure."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot import batteries, questions
from custom_components.dead_parrot.batteries import Batteries, Battery
from custom_components.dead_parrot.questions import Change

NOW = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)
CHANGED = NOW - timedelta(days=2)
MODEL = ("Acme", "Door sensor 2")


IDS = itertools.count(1)


def _detect(
    data: Batteries,
    *changes: Change,
    now: datetime = NOW,
    models: dict[str, tuple[str, str] | None] | None = None,
) -> questions.Outcome:
    return questions.detect(
        data, changes, models or {}, now, new_id=lambda: f"q{next(IDS)}"
    )


def _ask_and_answer(data: Batteries, device: str, yes: bool, now: datetime) -> None:
    outcome = _detect(data, Change(device, now - timedelta(days=1), True), now=now)
    (question,) = outcome.asked
    assert questions.answer(data, question.id, yes, now)


def _learn(data: Batteries, start: datetime = NOW) -> datetime:
    """Five Yes in a row to `sure` questions, on five devices."""
    for n in range(5):
        _ask_and_answer(data, f"learn_{n}", True, start + timedelta(days=n))
    return start + timedelta(days=5)


def test_a_change_is_asked_and_nothing_is_entered() -> None:
    data = Batteries()
    outcome = _detect(data, Change("garden", CHANGED, True))
    (question,) = outcome.asked
    assert outcome.entered == []
    assert question.device == "garden"
    assert question.moment == CHANGED
    assert question.sure
    assert question.start == NOW
    assert data.get("garden").replaced == ()


def test_yes_enters_the_detected_moment_no_enters_nothing() -> None:
    data = Batteries()
    (yes,) = _detect(data, Change("garden", CHANGED, True)).asked
    (no,) = _detect(data, Change("cellar", CHANGED, False)).asked
    assert questions.answer(data, yes.id, True, NOW + timedelta(hours=1))
    assert questions.answer(data, no.id, False, NOW + timedelta(hours=1))
    assert data.get("garden").replaced == (CHANGED,)
    assert data.get("garden").detected == ()
    assert data.get("cellar").replaced == ()
    assert data.questions == {}
    # Answered once only.
    assert not questions.answer(data, yes.id, True, NOW + timedelta(hours=2))


def test_a_question_closes_after_14_days_and_does_not_count() -> None:
    data = Batteries(streak=4)
    (question,) = _detect(data, Change("garden", CHANGED, True)).asked
    later = NOW + timedelta(days=14)
    assert not questions.answer(data, question.id, True, later)
    assert data.get("garden").replaced == ()
    assert data.streak == 4
    assert data.questions == {}


def test_expire_closes_unanswered_questions() -> None:
    data = Batteries(streak=4)
    _detect(data, Change("garden", CHANGED, True))
    assert not questions.expire(data, NOW + timedelta(days=13))
    assert questions.expire(data, NOW + timedelta(days=14))
    assert data.questions == {}
    assert data.quiet == {}
    assert data.streak == 4


def test_five_yes_then_a_sure_change_is_entered_without_a_question() -> None:
    data = Batteries()
    now = _learn(data)
    assert data.streak == 5
    assert questions.learned(data)
    outcome = _detect(data, Change("garden", now - timedelta(days=1), True), now=now)
    assert outcome.asked == []
    assert outcome.entered == [("garden", now - timedelta(days=1))]
    battery = data.get("garden")
    assert battery.replaced == (now - timedelta(days=1),)
    assert battery.detected == battery.replaced


def test_four_yes_and_a_no_start_again_at_0() -> None:
    data = Batteries()
    for n in range(4):
        _ask_and_answer(data, f"yes_{n}", True, NOW + timedelta(days=n))
    _ask_and_answer(data, "no", False, NOW + timedelta(days=4))
    assert data.streak == 0
    now = NOW + timedelta(days=5)
    outcome = _detect(data, Change("garden", now - timedelta(days=1), True), now=now)
    assert len(outcome.asked) == 1
    assert outcome.entered == []


def test_a_detected_entry_taken_back_starts_again_at_0() -> None:
    data = Batteries()
    now = _learn(data)
    _detect(data, Change("garden", now - timedelta(days=1), True), now=now)
    assert questions.take_back(data, "garden", now + timedelta(days=1))
    assert data.streak == 0
    assert data.get("garden").replaced == ()
    assert data.get("garden").detected == ()
    # Nothing more to take back.
    assert not questions.take_back(data, "garden", now + timedelta(days=1))


def test_a_detected_entry_is_taken_back_for_30_days_only() -> None:
    data = Batteries()
    now = _learn(data)
    moment = now - timedelta(days=1)
    _detect(data, Change("garden", moment, True), now=now)
    assert not questions.take_back(data, "garden", moment + timedelta(days=31))
    assert data.streak == 5


def test_an_entry_by_hand_is_never_taken_back() -> None:
    data = Batteries(streak=5)
    questions.by_hand(data, "garden", CHANGED, NOW)
    assert not questions.take_back(data, "garden", NOW)
    assert data.get("garden").replaced == (CHANGED,)
    assert data.streak == 5


def test_an_unsure_change_is_asked_also_when_learned() -> None:
    data = Batteries()
    now = _learn(data)
    outcome = _detect(data, Change("garden", now - timedelta(days=1), False), now=now)
    (question,) = outcome.asked
    assert not question.sure
    assert outcome.entered == []


def test_answers_to_unsure_questions_do_not_count() -> None:
    data = Batteries(streak=3)
    (question,) = _detect(data, Change("garden", CHANGED, False)).asked
    questions.answer(data, question.id, False, NOW)
    assert data.streak == 3
    (question,) = _detect(data, Change("cellar", CHANGED, False)).asked
    questions.answer(data, question.id, True, NOW)
    assert data.streak == 3


def test_the_button_before_the_detection_is_the_same_change() -> None:
    data = Batteries()
    pressed = CHANGED + timedelta(hours=5)
    questions.by_hand(data, "garden", pressed, pressed)
    outcome = _detect(data, Change("garden", CHANGED, True))
    assert outcome.asked == []
    assert outcome.entered == []
    assert data.get("garden").replaced == (pressed,)


def test_the_button_before_the_detection_also_when_learned() -> None:
    data = Batteries()
    now = _learn(data)
    moment = now - timedelta(days=2)
    questions.by_hand(data, "garden", now - timedelta(days=1), now)
    outcome = _detect(data, Change("garden", moment, True), now=now)
    assert outcome.entered == []
    assert data.get("garden").replaced == (now - timedelta(days=1),)


def test_the_button_while_the_question_is_open_closes_it_as_yes() -> None:
    data = Batteries()
    (question,) = _detect(data, Change("garden", CHANGED, True)).asked
    pressed = NOW + timedelta(hours=3)
    questions.by_hand(data, "garden", pressed, pressed)
    assert data.questions == {}
    # One change, at the detected moment.
    assert data.get("garden").replaced == (CHANGED,)
    assert data.streak == 1
    assert not questions.answer(data, question.id, True, pressed)


def test_a_button_more_than_3_days_later_is_its_own_change() -> None:
    data = Batteries(streak=2)
    _detect(data, Change("garden", CHANGED, True))
    pressed = CHANGED + timedelta(days=3, minutes=1)
    questions.by_hand(data, "garden", pressed, pressed)
    assert data.questions == {}
    assert data.get("garden").replaced == (pressed,)
    assert data.streak == 2


def test_the_button_after_an_entry_without_a_question_is_the_same_change() -> None:
    data = Batteries()
    now = _learn(data)
    moment = now - timedelta(days=1)
    _detect(data, Change("garden", moment, True), now=now)
    questions.by_hand(data, "garden", now, now)
    assert data.get("garden").replaced == (moment,)
    # Four days later it is a change of its own.
    later = moment + timedelta(days=4)
    questions.by_hand(data, "garden", later, later)
    assert data.get("garden").replaced == (moment, later)


def test_yes_after_a_change_entered_otherwise_enters_nothing_twice() -> None:
    data = Batteries()
    (question,) = _detect(data, Change("garden", CHANGED, True)).asked
    # As `set_battery` does it, without `by_hand`.
    data.set("garden", batteries.with_change(Battery(), CHANGED + timedelta(hours=2)))
    questions.answer(data, question.id, True, NOW)
    assert data.get("garden").replaced == (CHANGED + timedelta(hours=2),)


def test_a_device_is_left_alone_for_14_days() -> None:
    data = Batteries()
    (question,) = _detect(data, Change("garden", CHANGED, True)).asked
    questions.answer(data, question.id, False, NOW)
    later = NOW + timedelta(days=13)
    assert (
        _detect(
            data, Change("garden", later - timedelta(days=1), True), now=later
        ).asked
        == []
    )
    later = NOW + timedelta(days=14)
    assert (
        len(
            _detect(
                data, Change("garden", later - timedelta(days=1), True), now=later
            ).asked
        )
        == 1
    )


def test_a_device_with_an_entry_is_left_alone_for_14_days() -> None:
    data = Batteries()
    now = _learn(data)
    _detect(data, Change("garden", now - timedelta(days=1), True), now=now)
    later = now + timedelta(days=5)
    outcome = _detect(
        data, Change("garden", later - timedelta(hours=5), True), now=later
    )
    assert outcome.asked == []
    assert outcome.entered == []


@pytest.mark.parametrize("learned", [False, True])
def test_three_of_one_model_within_24_hours_are_asked_and_do_not_count(
    learned: bool,
) -> None:
    data = Batteries(streak=5 if learned else 0)
    models = {"a": MODEL, "b": MODEL, "c": MODEL, "d": ("Acme", "Motion")}
    outcome = _detect(
        data,
        Change("a", CHANGED, True),
        Change("b", CHANGED + timedelta(hours=10), True),
        Change("c", CHANGED + timedelta(hours=23), True),
        Change("d", CHANGED, True),
        models=models,
    )
    asked = {q.device: q for q in outcome.asked}
    assert {"a", "b", "c"} <= set(asked)
    assert not any(asked[d].counts for d in "abc")
    # Another model is not part of the round.
    if learned:
        assert outcome.entered == [("d", CHANGED)]
    else:
        assert asked["d"].counts
    for device in "abc":
        questions.answer(data, asked[device].id, True, NOW)
    assert data.streak == (5 if learned else 0)
    assert data.get("a").replaced == (CHANGED,)
    assert data.get("a").detected == ()


def test_two_of_one_model_or_three_over_more_than_24_hours_are_no_round() -> None:
    data = Batteries()
    models = {"a": MODEL, "b": MODEL, "c": MODEL}
    outcome = _detect(
        data,
        Change("a", CHANGED - timedelta(hours=13), True),
        Change("b", CHANGED, True),
        Change("c", CHANGED + timedelta(hours=13), True),
        models=models,
    )
    # a and c are 26 hours apart: each has only one other within 24 hours...
    counts = {q.device: q.counts for q in outcome.asked}
    assert counts["a"] and counts["c"]
    # ...but b has both.
    assert not counts["b"]


def test_an_open_question_joins_a_round_found_later() -> None:
    data = Batteries()
    models = {"a": MODEL, "b": MODEL, "c": MODEL}
    (first,) = _detect(data, Change("a", CHANGED, True), models=models).asked
    assert first.counts
    later = NOW + timedelta(days=1)
    _detect(
        data,
        Change("b", CHANGED + timedelta(hours=4), True),
        Change("c", CHANGED + timedelta(hours=8), True),
        now=later,
        models=models,
    )
    assert not data.questions[first.id].counts
    questions.answer(data, first.id, True, later)
    assert data.streak == 0


def test_a_new_main_entry_keeps_its_question() -> None:
    data = Batteries()
    (question,) = _detect(data, Change("old", CHANGED, True)).asked
    assert data.move("old", "new")
    assert data.questions[question.id].device == "new"
    assert "new" in data.quiet and "old" not in data.quiet
    assert questions.open_question(data, "new", NOW) == data.questions[question.id]
    questions.answer(data, question.id, True, NOW)
    assert data.get("new").replaced == (CHANGED,)


def test_a_move_keeps_the_detected_changes() -> None:
    data = Batteries(streak=5)
    moment = NOW - timedelta(days=1)
    _detect(data, Change("old", moment, True))
    data.set("new", Battery(type="AAA"))
    data.move("old", "new")
    assert data.get("new").detected == (moment,)
    assert questions.take_back(data, "new", NOW)


def test_questions_count_and_quiet_are_stored_and_read_back() -> None:
    data = Batteries(streak=3)
    models = {"a": MODEL, "b": MODEL, "c": MODEL}
    _detect(
        data,
        Change("a", CHANGED, True),
        Change("b", CHANGED, False),
        Change("c", CHANGED, True),
        models=models,
    )
    data.streak = 5
    _detect(data, Change("d", CHANGED, True))
    stored = data.to_json()
    assert stored["streak"] == 5
    assert set(stored["quiet"]) == {"a", "b", "c", "d"}
    assert stored["devices"]["d"]["detected"] == [CHANGED.isoformat()]
    read = batteries.from_json(stored)
    assert read == data
    assert read.to_json() == stored


# `.storage/dead_parrot.batteries` as 0.1.0-beta.2 wrote it.
BETA_2 = {
    "devices": {
        "garden": {
            "type": "CR2032",
            "quantity": 2,
            "note": "Under the cover",
            "replaced": ["2026-11-01T10:00:00+00:00"],
        },
        "cellar": {
            "replaced": [],
            "type": "AAA",
            "deleted": "2026-12-01T00:00:00+00:00",
        },
    }
}


def test_a_store_of_0_1_0_beta_2_loads_unchanged() -> None:
    data = batteries.from_json(BETA_2)
    assert data.questions == {}
    assert data.streak == 0
    assert data.quiet == {}
    assert data.to_json() == {
        "devices": {
            "cellar": BETA_2["devices"]["cellar"],
            "garden": BETA_2["devices"]["garden"],
        }
    }


@pytest.mark.parametrize(
    "question",
    [
        None,
        [],
        {"device": "a", "moment": "2026-12-08T18:00:00+00:00", "sure": True},
        {
            "device": 1,
            "moment": "2026-12-08T18:00:00+00:00",
            "sure": True,
            "start": "2026-12-10T18:00:00+00:00",
        },
        {
            "device": "a",
            "moment": "yesterday",
            "sure": True,
            "start": "2026-12-10T18:00:00+00:00",
        },
        {
            "device": "a",
            "moment": "2026-12-08T18:00:00",
            "sure": True,
            "start": "2026-12-10T18:00:00+00:00",
        },
        {
            "device": "a",
            "moment": "2026-12-08T18:00:00+00:00",
            "sure": "yes",
            "start": "2026-12-10T18:00:00+00:00",
        },
        {
            "device": "a",
            "moment": "2026-12-08T18:00:00+00:00",
            "sure": True,
            "start": "2026-12-10T18:00:00+00:00",
            "counts": 0,
        },
    ],
)
def test_unreadable_questions_are_dropped_one_by_one(question: object) -> None:
    good = {
        "device": "b",
        "moment": "2026-12-08T18:00:00+00:00",
        "sure": False,
        "start": "2026-12-10T18:00:00+00:00",
    }
    data = batteries.from_json(
        {
            "devices": BETA_2["devices"],
            "questions": {"bad": question, "good": good},
            "quiet": {"a": "never", "b": "2026-12-10T18:00:00+00:00"},
            "streak": 2,
        }
    )
    assert set(data.questions) == {"good"}
    assert data.questions["good"].device == "b"
    assert set(data.quiet) == {"b"}
    assert data.streak == 2
    assert set(data.devices) == {"garden", "cellar"}


@pytest.mark.parametrize("streak", [-1, "5", True, 2.5, None])
def test_an_unreadable_count_starts_at_0(streak: object) -> None:
    data = batteries.from_json({"devices": {}, "streak": streak})
    assert data.streak == 0


@pytest.mark.parametrize("detected", ["2026-11-01T10:00:00+00:00", ["soon"]])
def test_an_unreadable_detected_list_drops_its_device_only(detected: object) -> None:
    devices = dict(BETA_2["devices"])
    devices["bad"] = {"replaced": ["2026-11-01T10:00:00+00:00"], "detected": detected}
    assert set(batteries.from_json({"devices": devices}).devices) == {
        "garden",
        "cellar",
    }


def test_a_detected_change_corrected_by_hand_is_no_longer_detected() -> None:
    data = Batteries(streak=5)
    _detect(data, Change("garden", CHANGED, True))
    corrected = batteries.with_last(data.get("garden"), CHANGED - timedelta(days=1))
    data.set("garden", corrected)
    assert "detected" not in data.to_json()["devices"]["garden"]
    assert batteries.from_json(data.to_json()).get("garden").detected == ()
    assert not questions.take_back(data, "garden", NOW)


def test_a_press_near_the_old_moment_of_a_corrected_change_is_recorded() -> None:
    data = Batteries(streak=5)
    _detect(data, Change("garden", CHANGED, True))
    earlier = CHANGED - timedelta(days=10)
    data.set("garden", batteries.with_last(data.get("garden"), earlier))
    assert data.get("garden").detected == ()

    questions.by_hand(data, "garden", CHANGED + timedelta(days=1), NOW)
    assert data.get("garden").replaced == (earlier, CHANGED + timedelta(days=1))


def test_correcting_a_change_to_an_existing_date_leaves_no_duplicate() -> None:
    earlier = CHANGED - timedelta(days=10)
    battery = Battery(replaced=(earlier, CHANGED), detected=(CHANGED,))
    corrected = batteries.with_last(battery, earlier)
    assert corrected.replaced == (earlier,)
    assert corrected.detected == ()


def test_the_question_of_a_device_no_longer_checked_is_closed() -> None:
    data = Batteries()
    _detect(data, Change("garden", CHANGED, True), Change("cellar", CHANGED, True))
    assert not data.close_questions(lambda device_id: True)
    assert data.close_questions({"cellar"}.__contains__)
    assert [q.device for q in data.questions.values()] == ["cellar"]
    assert data.answers == {}


def test_answers_and_entries_are_counted() -> None:
    data = Batteries()
    (asked,) = _detect(data, Change("garden", CHANGED, True)).asked
    questions.answer(data, asked.id, False, NOW)
    _detect(data, Change("cellar", CHANGED, False))
    questions.expire(data, NOW + questions.OPEN)
    data.streak = 5
    _detect(data, Change("shed", CHANGED, True), now=NOW + timedelta(days=1))
    questions.take_back(data, "shed", NOW + timedelta(days=2))
    assert data.answers == {
        "sure_no": 1,
        "unsure_none": 1,
        "entered": 1,
        "taken_back": 1,
    }
    assert batteries.from_json(data.to_json()).answers == data.answers


def test_leaving_out_a_detected_change_takes_it_back() -> None:
    data = Batteries(streak=5)
    _detect(data, Change("garden", CHANGED, True))
    assert questions.can_take_back(data, "garden", NOW)
    earlier = CHANGED - timedelta(days=100)
    questions.replaced_by_hand(data, "garden", (earlier, CHANGED), NOW)
    assert data.streak == 5
    questions.replaced_by_hand(data, "garden", (earlier,), NOW)
    assert (data.streak, data.answers["taken_back"]) == (0, 1)
    assert data.get("garden").replaced == (earlier,)
    assert not questions.can_take_back(data, "garden", NOW)


def test_new_firmware_is_kept_14_days_and_moves() -> None:
    data = Batteries()
    questions.new_firmware(data, "garden", NOW)
    data.last_run = NOW
    stored = batteries.from_json(data.to_json())
    assert (stored.firmware, stored.last_run) == ({"garden": NOW}, NOW)
    assert data.move("garden", "garden_2")
    assert data.firmware == {"garden_2": NOW}
    questions.expire(data, NOW + questions.FIRMWARE_KEPT - timedelta(minutes=1))
    assert data.firmware == {"garden_2": NOW}
    questions.expire(data, NOW + questions.FIRMWARE_KEPT)
    assert data.firmware == {}
