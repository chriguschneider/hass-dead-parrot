"""A check that goes away and comes back is not the end of a problem
(#200): pure, with an invented clock."""

from __future__ import annotations

from datetime import timedelta

from custom_components.dead_parrot import messages
from custom_components.dead_parrot.levels import Level
from custom_components.dead_parrot.messages import CLEAR, CRITICAL, OVER, State

from .test_messages import OK, T0, _decide, _gone, _kinds

LOCK = "lock"


def _sent(state: State):
    health = {LOCK: {"offline": _gone(T0)}}
    _decide(state, health, T0)
    _decide(state, health, T0 + timedelta(seconds=30))
    assert len(state.sent) == 1
    return health


def test_a_check_that_is_off_ends_nothing() -> None:
    state = State()
    _sent(state)
    # The check is gone from the health: taken back, not "fine again".
    later = T0 + timedelta(minutes=1)
    assert _kinds(_decide(state, {LOCK: {"battery": OK}}, later)) == [CLEAR]
    assert (LOCK, "offline") in state.silenced


def test_the_same_problem_after_off_and_on_is_not_sent_again() -> None:
    state = State()
    health = _sent(state)
    _decide(state, {}, T0 + timedelta(minutes=1))
    back = T0 + timedelta(hours=5)
    assert _decide(state, health, back).messages == []
    assert _decide(state, health, back + timedelta(minutes=5)).messages == []
    assert not state.silenced
    # Its real end is reported.
    [over] = _decide(state, {LOCK: {"offline": OK}}, back + timedelta(hours=1)).messages
    assert over.kind == OVER


def test_a_new_outage_after_off_and_on_is_sent() -> None:
    state = State()
    _sent(state)
    _decide(state, {}, T0 + timedelta(minutes=1))
    newer = {LOCK: {"offline": _gone(T0 + timedelta(hours=4))}}
    _decide(state, newer, T0 + timedelta(hours=5))
    assert _kinds(_decide(state, newer, T0 + timedelta(hours=5, seconds=30))) == [
        CRITICAL
    ]


def test_a_daily_problem_already_in_a_summary_stays_known() -> None:
    state = State()
    morning = T0 - timedelta(hours=1)
    health = {LOCK: {"offline": _gone(T0 - timedelta(hours=5), Level.DAILY)}}
    assert _kinds(_decide(state, health, morning)) == ["summary"]
    _decide(state, {}, morning + timedelta(minutes=1))
    assert (LOCK, "offline") in state.summarized
    # The next day's summary names nothing new.
    assert _decide(state, health, morning + timedelta(days=1)).messages == []


def test_what_is_remembered_is_forgotten_with_the_device_and_over_time() -> None:
    state = State()
    _sent(state)
    _decide(state, {}, T0 + timedelta(minutes=1))
    messages.forget(state, lambda device_id: False)
    assert state.silenced == {}

    _sent(state)
    _decide(state, {}, T0 + timedelta(minutes=1))
    _decide(state, {}, T0 + timedelta(days=31))
    assert state.silenced == {}


def test_what_is_remembered_survives_a_restart() -> None:
    state = State()
    _sent(state)
    _decide(state, {}, T0 + timedelta(minutes=1))
    assert messages.from_json(messages.to_json(state)).silenced == state.silenced
