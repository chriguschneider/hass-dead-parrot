"""What is sent to the phone, and when: pure, with an invented clock (#52)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from custom_components.dead_parrot import messages
from custom_components.dead_parrot.checks import dropouts
from custom_components.dead_parrot.levels import Answer, CheckResult, Level
from custom_components.dead_parrot.messages import (
    CLEAR,
    CRITICAL,
    OVER,
    SUMMARY,
    Options,
    State,
    decide,
)
from custom_components.dead_parrot.texts import DE, Names, render

ZURICH = ZoneInfo("Europe/Zurich")
# 12:00 local time, after the summary time of that day.
T0 = datetime(2026, 12, 10, 11, 0, tzinfo=UTC)
OK = CheckResult(Answer.OK)


def _gone(since: datetime, level: Level = Level.CRITICAL, **kw) -> CheckResult:
    return CheckResult(Answer.PROBLEM, level, "gone", since=since, **kw)


def _decide(state: State, health, now: datetime, integrations=(), **options):
    return decide(state, health, integrations, now, ZURICH, Options(**options))


def _kinds(decision: messages.Decision) -> list[str]:
    return [m.kind for m in decision.messages]


def _at_local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=ZURICH).astimezone(UTC)


# --- at once ----------------------------------------------------------------


def test_a_critical_problem_is_sent_once_after_30_seconds() -> None:
    state = State()
    health = {"lock": {"offline": _gone(T0)}}
    first = _decide(state, health, T0)
    assert first.messages == []
    assert first.wake_at == T0 + timedelta(seconds=30)
    sent = _decide(state, health, T0 + timedelta(seconds=30))
    assert _kinds(sent) == [CRITICAL]
    [message] = sent.messages
    assert [p.key for p in message.problems] == [("lock", "offline")]
    assert sent.wake_at is None
    # Not repeated, also hours later.
    for minutes in range(1, 600, 7):
        assert _decide(state, health, T0 + timedelta(minutes=minutes)).messages == []


def test_a_device_that_moved_to_another_main_entry_is_not_sent_again() -> None:
    """#59: what was sent follows the device to its new main id."""
    state = State()
    _decide(state, {"old": {"offline": _gone(T0)}}, T0)
    _decide(state, {"old": {"offline": _gone(T0)}}, T0 + timedelta(seconds=30))
    messages.move(state, "old", "new")
    health = {"new": {"offline": _gone(T0)}}
    for minutes in (1, 2, 60):
        assert _decide(state, health, T0 + timedelta(minutes=minutes)).messages == []
    [sent] = state.sent.values()
    assert [p.device_id for p in sent.values()] == ["new"]


def test_problems_within_30_seconds_are_one_message() -> None:
    state = State()
    health: dict = {"a": {"offline": _gone(T0)}}
    assert _decide(state, health, T0).messages == []
    health["b"] = {"offline": _gone(T0)}
    assert _decide(state, health, T0 + timedelta(seconds=20)).messages == []
    [message] = _decide(state, health, T0 + timedelta(seconds=30)).messages
    assert {p.device_id for p in message.problems} == {"a", "b"}
    # One that comes later is a message of its own.
    health["c"] = {"offline": _gone(T0)}
    assert _decide(state, health, T0 + timedelta(seconds=40)).messages == []
    [later] = _decide(state, health, T0 + timedelta(seconds=70)).messages
    assert [p.device_id for p in later.problems] == ["c"]
    assert later.tag != message.tag


def test_daily_info_muted_and_explained_are_not_sent_at_once() -> None:
    state = State()
    until = T0 + timedelta(days=1)
    health = {
        "lamp": {"offline": _gone(T0, Level.DAILY)},
        "weak": {"signal": CheckResult(Answer.PROBLEM, Level.INFO, "weak", -80.0)},
        "muted": {"offline": _gone(T0, muted_until=until)},
        "client": {"offline": _gone(T0, Level.INFO, cause="ap")},
    }
    for seconds in (0, 30, 60):
        assert _decide(state, health, T0 + timedelta(seconds=seconds)).messages == []


def test_more_than_five_devices_name_five() -> None:
    state = State()
    health = {f"d{n}": {"offline": _gone(T0)} for n in range(7)}
    _decide(state, health, T0)
    [message] = _decide(state, health, T0 + timedelta(seconds=30)).messages
    names = Names({f"d{n}": (f"Sensor {n}", "shelly") for n in range(7)})
    title, text = render(message, DE, T0 + timedelta(seconds=30), names)
    assert title == "7 kritische Probleme"
    assert text.splitlines() == [
        *(f"Sensor {n}: seit 1 Minute nicht erreichbar" for n in range(5)),
        "und 2 weitere Geräte",
    ]


def test_a_cause_names_the_devices_it_affects() -> None:
    state = State()
    health = {
        "ap": {
            "dropouts": CheckResult(Answer.PROBLEM, Level.CRITICAL, "dropouts", 7, T0)
        },
        **{
            f"client{n}": {"offline": _gone(T0, Level.INFO, cause="ap")}
            for n in range(12)
        },
    }
    _decide(state, health, T0)
    [message] = _decide(state, health, T0 + timedelta(seconds=30)).messages
    assert [(p.device_id, p.affected) for p in message.problems] == [("ap", 12)]


def test_over_replaces_the_same_notification() -> None:
    state = State()
    health = {"lock": {"offline": _gone(T0)}}
    _decide(state, health, T0)
    [sent] = _decide(state, health, T0 + timedelta(seconds=30)).messages
    end = T0 + timedelta(hours=2)
    [over] = _decide(state, {"lock": {"offline": OK}}, end).messages
    assert over.kind == OVER
    assert over.tag == sent.tag
    names = Names({"lock": ("Front Door Lock", "zwave_js")})
    assert render(over, DE, end, names) == (
        "Wieder in Ordnung: Front Door Lock",
        "War 2 Stunden nicht erreichbar.",
    )
    assert state.sent == {}
    assert (
        _decide(state, {"lock": {"offline": OK}}, end + timedelta(minutes=1)).messages
        == []
    )


def test_over_waits_for_every_problem_of_the_message() -> None:
    state = State()
    health = {"a": {"offline": _gone(T0)}, "b": {"offline": _gone(T0)}}
    _decide(state, health, T0)
    [sent] = _decide(state, health, T0 + timedelta(seconds=30)).messages
    health["a"] = {"offline": OK}
    assert _decide(state, health, T0 + timedelta(hours=1)).messages == []
    health["b"] = {"offline": OK}
    [over] = _decide(state, health, T0 + timedelta(hours=2)).messages
    assert over.tag == sent.tag
    assert {e.problem.device_id: e.end - T0 for e in over.ended} == {
        "a": timedelta(hours=1),
        "b": timedelta(hours=2),
    }


def test_not_knowing_is_no_all_clear() -> None:
    # A relay overheats and then goes offline: its fault answers `unknown`.
    state = State()
    hot = CheckResult(Answer.PROBLEM, Level.CRITICAL, "fault", since=T0, urgent=True)
    health = {"relay": {"fault:overheating": hot}}
    _decide(state, health, T0)
    assert _kinds(_decide(state, health, T0 + timedelta(seconds=30))) == [CRITICAL]
    health["relay"] = {"fault:overheating": CheckResult(Answer.UNKNOWN)}
    for minutes in range(1, 200, 9):
        assert _decide(state, health, T0 + timedelta(minutes=minutes)).messages == []
    # Still the same problem when it is back, and over only when it says so.
    health["relay"] = {"fault:overheating": hot}
    assert _decide(state, health, T0 + timedelta(hours=4)).messages == []
    health["relay"] = {"fault:overheating": OK}
    assert _kinds(_decide(state, health, T0 + timedelta(hours=5))) == [OVER]


def test_muted_in_between_is_only_cleared() -> None:
    state = State()
    health = {"lock": {"offline": _gone(T0)}}
    _decide(state, health, T0)
    [sent] = _decide(state, health, T0 + timedelta(seconds=30)).messages
    until = T0 + timedelta(days=1)
    muted = {"lock": {"offline": _gone(T0, muted_until=until)}}
    [cleared] = _decide(state, muted, T0 + timedelta(minutes=5)).messages
    assert (cleared.kind, cleared.tag) == (CLEAR, sent.tag)
    assert render(cleared, DE, T0, Names()) == ("", "")
    # Its end says nothing any more.
    assert (
        _decide(state, {"lock": {"offline": OK}}, T0 + timedelta(hours=1)).messages
        == []
    )


def test_unmuted_while_still_open_is_sent_again() -> None:
    state = State()
    until = T0 + timedelta(days=1)
    muted = {"lock": {"offline": _gone(T0, muted_until=until)}}
    assert _decide(state, muted, T0).messages == []
    health = {"lock": {"offline": _gone(T0)}}
    _decide(state, health, T0 + timedelta(hours=1))
    assert _kinds(_decide(state, health, T0 + timedelta(hours=1, seconds=30))) == [
        CRITICAL
    ]


def test_switched_off_or_removed_is_only_cleared() -> None:
    for after in ({"lock": {}}, {}):
        state = State()
        health = {"lock": {"offline": _gone(T0)}}
        _decide(state, health, T0)
        _decide(state, health, T0 + timedelta(seconds=30))
        assert _kinds(_decide(state, after, T0 + timedelta(minutes=5))) == [CLEAR]


def test_explained_later_is_only_cleared() -> None:
    state = State()
    health = {"lamp": {"offline": _gone(T0)}}
    _decide(state, health, T0)
    _decide(state, health, T0 + timedelta(seconds=30))
    explained = {"lamp": {"offline": _gone(T0, Level.INFO, cause="ap")}}
    assert _kinds(_decide(state, explained, T0 + timedelta(minutes=1))) == [CLEAR]


def test_without_over_it_is_only_cleared() -> None:
    state = State()
    health = {"lock": {"offline": _gone(T0)}}
    _decide(state, health, T0, over=False)
    _decide(state, health, T0 + timedelta(seconds=30), over=False)
    ok = {"lock": {"offline": OK}}
    assert _kinds(_decide(state, ok, T0 + timedelta(hours=1), over=False)) == [CLEAR]


def test_a_problem_that_comes_back_is_sent_again() -> None:
    state = State()
    health = {"lock": {"offline": _gone(T0)}}
    _decide(state, health, T0)
    _decide(state, health, T0 + timedelta(seconds=30))
    _decide(state, {"lock": {"offline": OK}}, T0 + timedelta(hours=1))
    again = T0 + timedelta(hours=2)
    health = {"lock": {"offline": _gone(again)}}
    _decide(state, health, again)
    assert _kinds(_decide(state, health, again + timedelta(seconds=30))) == [CRITICAL]


def test_urgent_only_with_the_switch() -> None:
    health = {
        "hall": {
            "fault:smoke": CheckResult(
                Answer.PROBLEM, Level.CRITICAL, "fault", since=T0, urgent=True
            )
        }
    }
    for switch in (True, False):
        state = State()
        _decide(state, health, T0, urgent=switch)
        [message] = _decide(
            state, health, T0 + timedelta(seconds=30), urgent=switch
        ).messages
        assert message.urgent is switch


# --- the replay of #46 ------------------------------------------------------


def test_replay_of_an_access_point_with_12_clients() -> None:
    """7 dropouts an hour for a day, 12 clients hanging on it: one critical
    message and one "is over"."""
    offsets = (0, 8, 17, 25, 34, 42, 51)
    moments: list[datetime] = []
    since = None
    state = State()
    sent: list[messages.Message] = []
    for minute in range(27 * 60):
        now = T0 + timedelta(minutes=minute)
        if minute < 24 * 60 and minute % 60 in offsets:
            moments = [*dropouts.recent(moments, now), now]
        since = dropouts.problem_since(moments, since, now)
        moments = dropouts.recent(moments, now)
        ap = dropouts.check(moments=moments, since=since, now=now, available=True)
        clients = {
            f"client{n}": {
                "offline": (
                    _gone(T0, Level.INFO, cause="ap")
                    if ap.answer is Answer.PROBLEM
                    else OK
                )
            }
            for n in range(12)
        }
        health = {"ap": {"dropouts": ap}, **clients}
        # Every minute, and once more half a minute later.
        for seconds in (0, 30):
            sent += _decide(state, health, now + timedelta(seconds=seconds)).messages
    # The summary of the next morning names it once more; that is the daily
    # rule, not a second message about it.
    at_once = [m for m in sent if m.kind != SUMMARY]
    assert [m.kind for m in at_once] == [CRITICAL, OVER]
    critical, over = at_once
    assert over.tag == critical.tag
    names = Names(
        {"ap": ("Access Point Attic", "unifi")}
        | {f"client{n}": (f"Client {n}", "shelly") for n in range(12)}
    )
    problem = critical.problems[0]
    assert render(critical, DE, problem.since + timedelta(hours=1), names) == (
        "Access Point Attic",
        "Fällt oft kurz aus: 5-mal in der letzten Stunde. 12 Geräte sind betroffen.",
    )


# --- once a day -------------------------------------------------------------


def _summaries(decisions: list[messages.Decision]) -> list[messages.Message]:
    return [m for d in decisions for m in d.messages if m.kind == SUMMARY]


def test_a_week_with_the_same_broken_lamp_gives_one_summary() -> None:
    state = State()
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    decisions = [
        _decide(state, health, T0 + timedelta(minutes=10 * n))
        for n in range(7 * 24 * 6)
    ]
    [summary] = _summaries(decisions)
    assert [p.key for p in summary.problems] == [("lamp", "offline")]
    # Sent at 08:00 local time the next day, not at once.
    sent_at = next(
        T0 + timedelta(minutes=10 * n) for n, d in enumerate(decisions) if d.messages
    )
    assert sent_at == _at_local(date(2026, 12, 11), 8)


def test_a_problem_that_ended_and_comes_back_is_new() -> None:
    state = State()
    day1 = _at_local(date(2026, 12, 11), 8)
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    assert len(_summaries([_decide(state, health, day1)])) == 1
    _decide(state, {"lamp": {"offline": OK}}, day1 + timedelta(hours=1))
    back = day1 + timedelta(hours=5)
    health = {"lamp": {"offline": _gone(back, Level.DAILY)}}
    _decide(state, health, back)
    [summary] = _summaries([_decide(state, health, day1 + timedelta(days=1))])
    assert summary.known == 0
    assert [p.since for p in summary.problems] == [back]


def test_not_knowing_for_a_while_is_not_new() -> None:
    state = State()
    day = date(2026, 12, 14)
    low = CheckResult(Answer.PROBLEM, Level.DAILY, "low", 7.0)
    hub = [("hub", _at_local(day, 1))]
    decided = _decide(state, {"s": {"battery": low}}, _at_local(day, 8), hub)
    assert len(_summaries([decided])) == 1
    # A restart: the battery has no value yet, the integration a new start.
    unknown = {"s": {"battery": CheckResult(Answer.UNKNOWN)}}
    hub = [("hub", _at_local(day, 14))]
    _decide(state, unknown, _at_local(day, 14), hub)
    health = {"s": {"battery": low}}
    _decide(state, health, _at_local(day, 15), hub)
    decided = _decide(state, health, _at_local(day + timedelta(days=1), 8), hub)
    assert _summaries([decided]) == []


def test_new_first_then_the_number_of_known_ones() -> None:
    state = State()
    day1 = _at_local(date(2026, 12, 11), 8)
    health: dict = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    _decide(state, health, day1)
    health["remote"] = {"battery": CheckResult(Answer.PROBLEM, Level.DAILY, "low", 7.0)}
    [summary] = _summaries([_decide(state, health, day1 + timedelta(days=1))])
    assert [p.device_id for p in summary.problems] == ["remote"]
    assert summary.known == 1


def test_info_muted_and_affected_are_never_in_the_summary() -> None:
    state = State()
    until = T0 + timedelta(days=30)
    health = {
        "weak": {"signal": CheckResult(Answer.PROBLEM, Level.INFO, "weak", -80.0)},
        "muted": {"offline": _gone(T0, Level.DAILY, muted_until=until)},
        "client": {"offline": _gone(T0, Level.INFO, cause="ap")},
    }
    day1 = _at_local(date(2026, 12, 11), 8)
    assert _decide(state, health, day1).messages == []


def test_critical_problems_are_in_the_summary_too() -> None:
    state = State()
    health = {"lock": {"offline": _gone(T0)}}
    day1 = _at_local(date(2026, 12, 11), 8)
    [summary] = _summaries([_decide(state, health, day1)])
    assert [p.level for p in summary.problems] == [Level.CRITICAL]


def test_integrations_that_are_not_loaded() -> None:
    state = State()
    day1 = _at_local(date(2026, 12, 11), 8)
    integrations = [("hue", T0)]
    [summary] = _summaries([_decide(state, {}, day1, integrations)])
    assert summary.integrations == (("hue", T0),)
    assert summary.problems == ()
    # Known the next day: no summary for it alone.
    assert _decide(state, {}, day1 + timedelta(days=1), integrations).messages == []


def test_a_missed_summary_is_sent_until_noon() -> None:
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    day1 = date(2026, 12, 11)
    state = State()
    assert len(_summaries([_decide(state, health, _at_local(day1, 11, 50))])) == 1
    state = State()
    assert _decide(state, health, _at_local(day1, 12, 0)).messages == []
    # Then the next day.
    assert (
        len(
            _summaries([_decide(state, health, _at_local(day1, 8) + timedelta(days=1))])
        )
        == 1
    )


def test_a_summary_missed_before_midnight_is_sent_after_it_once() -> None:
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    day1 = date(2026, 12, 11)
    at = time(22, 0)
    state = State()
    start = _at_local(day1, 0, 30) + timedelta(days=1)
    assert len(_summaries([_decide(state, health, start, summary_time=at)])) == 1
    assert state.summary_day == day1
    later = _at_local(day1, 2, 30) + timedelta(days=1)
    assert _decide(state, health, later, summary_time=at).messages == []


def test_a_late_summary_is_too_late_after_four_hours() -> None:
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    at = time(22, 0)
    now = _at_local(date(2026, 12, 12), 2, 30)
    assert _decide(State(), health, now, summary_time=at).messages == []


def test_the_summary_of_the_new_day_is_sent_at_its_own_time() -> None:
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    day1 = date(2026, 12, 11)
    at = time(22, 0)
    state = State()
    assert (
        len(_summaries([_decide(state, health, _at_local(day1, 22), summary_time=at)]))
        == 1
    )
    health["cam"] = {"offline": _gone(T0, Level.DAILY)}
    assert _decide(state, health, _at_local(day1, 23), summary_time=at).messages == []
    day2 = _at_local(day1, 22) + timedelta(days=1)
    [summary] = _summaries([_decide(state, health, day2, summary_time=at)])
    assert [p.device_id for p in summary.problems] == ["cam"]


def test_the_time_of_the_summary_is_an_option() -> None:
    state = State()
    health = {"lamp": {"offline": _gone(T0, Level.DAILY)}}
    day1 = date(2026, 12, 11)
    at = time(19, 30)
    assert _decide(state, health, _at_local(day1, 8), summary_time=at).messages == []
    assert (
        len(
            _summaries(
                [_decide(state, health, _at_local(day1, 19, 30), summary_time=at)]
            )
        )
        == 1
    )


def test_daylight_saving_time_gives_one_summary_a_day() -> None:
    for first in (date(2026, 3, 28), date(2026, 10, 24)):
        state = State()
        start = _at_local(first, 0)
        sent: dict[date, list[datetime]] = {}
        for n in range(3 * 24 * 12):
            now = start + timedelta(minutes=5 * n)
            local = now.astimezone(ZURICH)
            # A new problem every day, so that every summary has something.
            health = {
                f"lamp{d}": {
                    "offline": _gone(
                        _at_local(first, 1) + timedelta(days=d), Level.DAILY
                    )
                }
                for d in range(3)
                if now >= _at_local(first, 1) + timedelta(days=d)
            }
            if _summaries([_decide(state, health, now)]):
                sent.setdefault(local.date(), []).append(local)
        assert sorted(sent) == [first + timedelta(days=d) for d in range(3)]
        for moments in sent.values():
            assert [(m.hour, m.minute) for m in moments] == [(8, 0)]


# --- kept over a restart ----------------------------------------------------


def test_a_restart_sends_nothing_twice_and_still_sends_over() -> None:
    state = State()
    health = {
        "lock": {"offline": _gone(T0)},
        "lamp": {"offline": _gone(T0, Level.DAILY)},
    }
    _decide(state, health, T0)
    assert _kinds(_decide(state, health, T0 + timedelta(seconds=30))) == [CRITICAL]
    day1 = _at_local(date(2026, 12, 11), 8)
    assert _kinds(_decide(state, health, day1)) == [SUMMARY]

    restored = messages.from_json(messages.to_json(state))
    assert messages.to_json(restored) == messages.to_json(state)
    later = day1 + timedelta(hours=1)
    assert _decide(restored, health, later).messages == []
    assert _decide(restored, health, later + timedelta(minutes=1)).messages == []
    health["lock"] = {"offline": OK}
    [over] = _decide(restored, health, later + timedelta(minutes=2)).messages
    assert over.kind == OVER
    assert over.tag == next(iter(state.sent))


def test_unreadable_parts_are_dropped_one_by_one() -> None:
    state = messages.from_json(
        {
            "sent": {
                "good": [{"device": "a", "check": "offline", "level": "critical"}],
                "bad": [{"device": "b", "check": "offline", "level": "loud"}],
                "worse": "nothing",
            },
            "ended": {"good": [{"device": "c"}]},
            "summarized": [
                {"device": "a", "check": "offline", "since": None},
                {"device": "b", "check": "offline", "since": "yesterday"},
                "x",
            ],
            "summary_day": "someday",
        }
    )
    assert list(state.sent) == ["good"]
    assert state.ended == {}
    assert state.summarized == {("a", "offline"): None}
    assert state.summary_day is None
    assert messages.from_json(None) == State()
    assert messages.from_json([]) == State()
