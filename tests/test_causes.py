"""What explains a problem, pure (#46)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.dead_parrot import causes
from custom_components.dead_parrot.levels import (
    Answer,
    CheckResult,
    Level,
    house_entry,
)

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
AP = "ap_1"


def _gone(since: datetime, level: Level = Level.DAILY) -> CheckResult:
    return CheckResult(Answer.PROBLEM, level, "gone", since=since)


def _explain(results, spans, now=T0 + timedelta(hours=1), parents=(AP,)):
    return causes.explain("client_1", results, parents, spans, now)


def test_problem_start_of_offline_or_dropouts() -> None:
    assert causes.problem_start({"offline": CheckResult(Answer.OK)}) is None
    assert causes.problem_start({"offline": _gone(T0)}) == T0
    dropout = CheckResult(Answer.PROBLEM, Level.CRITICAL, "dropouts", 5, T0)
    assert causes.problem_start({"dropouts": dropout, "offline": _gone(T0)}) == T0
    # A weak signal of the access point explains nothing.
    weak = CheckResult(Answer.PROBLEM, Level.INFO, "weak", -80.0)
    assert causes.problem_start({"signal": weak}) is None


def test_problem_start_of_a_lost_connection() -> None:
    """A lost connection explains like `offline` (#98); another fault does not."""
    lost = CheckResult(Answer.PROBLEM, Level.CRITICAL, "connection_lost", since=T0)
    assert causes.problem_start({"fault:connectivity": lost}) == T0
    smoke = CheckResult(Answer.PROBLEM, Level.CRITICAL, "fault", since=T0)
    assert causes.problem_start({"fault:smoke": smoke}) is None
    waiting = CheckResult(Answer.OK, reason="waiting", since=T0)
    assert causes.problem_start({"fault:connectivity": waiting}) is None


def test_track_keeps_an_ended_span_for_15_minutes() -> None:
    spans = causes.track({}, {AP: T0}, T0)
    assert spans == {AP: causes.Span(T0)}
    end = T0 + timedelta(hours=1)
    spans = causes.track(spans, {AP: None}, end)
    assert spans == {AP: causes.Span(T0, end)}
    spans = causes.track(spans, {AP: None}, end + timedelta(minutes=14))
    assert spans == {AP: causes.Span(T0, end)}
    assert causes.track(spans, {AP: None}, end + timedelta(minutes=15)) == {}
    # A device that is no longer there leaves.
    assert causes.track({AP: causes.Span(T0)}, {}, end) == {}


def test_explained_from_30_minutes_before() -> None:
    spans = {AP: causes.Span(T0)}
    result = _explain({"offline": _gone(T0 - timedelta(minutes=30))}, spans)
    assert result["offline"] == CheckResult(
        Answer.PROBLEM,
        Level.INFO,
        "gone",
        since=T0 - timedelta(minutes=30),
        cause=AP,
    )
    # Earlier: its own problem.
    own = _gone(T0 - timedelta(minutes=31))
    assert _explain({"offline": own}, spans)["offline"] == own


def test_explained_during_and_15_minutes_after() -> None:
    end = T0 + timedelta(hours=1)
    spans = {AP: causes.Span(T0, end)}
    now = end + timedelta(minutes=10)
    during = _gone(T0 + timedelta(minutes=40))
    assert _explain({"offline": during}, spans, now)["offline"].cause == AP
    after = _gone(end + timedelta(minutes=15))
    assert _explain({"offline": after}, spans, now)["offline"].cause == AP
    later = _gone(end + timedelta(minutes=16))
    assert _explain({"offline": later}, spans, now)["offline"].cause is None
    # Over for 15 minutes: no longer explained.
    now = end + timedelta(minutes=15)
    assert _explain({"offline": during}, spans, now)["offline"].cause is None


def test_only_offline_and_weaker_are_explained() -> None:
    spans = {AP: causes.Span(T0)}
    weaker = CheckResult(Answer.PROBLEM, Level.DAILY, "weaker", -70.0, T0)
    weak = CheckResult(Answer.PROBLEM, Level.INFO, "weak", -80.0, T0)
    result = _explain({"signal": weaker}, spans)
    assert result["signal"].cause == AP
    assert result["signal"].level is Level.INFO
    assert _explain({"signal": weak}, spans)["signal"].cause is None
    waiting = CheckResult(Answer.OK, reason="waiting", since=T0)
    assert _explain({"offline": waiting}, spans)["offline"] == waiting


def test_not_by_something_it_does_not_hang_on() -> None:
    spans = {"ap_2": causes.Span(T0)}
    assert _explain({"offline": _gone(T0)}, spans)["offline"].cause is None
    # Never by itself.
    spans = {"client_1": causes.Span(T0)}
    result = _explain({"offline": _gone(T0)}, spans, parents=("client_1",))
    assert result["offline"].cause is None


def test_an_own_problem_still_counts_in_the_house() -> None:
    spans = {AP: causes.Span(T0)}
    # Weaker since the day before: its own; gone with the access point: not.
    weaker = CheckResult(
        Answer.PROBLEM, Level.INFO, "weaker", -70.0, T0 - timedelta(days=1)
    )
    result = _explain({"offline": _gone(T0), "signal": weaker}, spans)
    assert result["offline"].cause == AP
    assert result["signal"].cause is None
    assert house_entry(result.values()) is Level.INFO

    # Only explained problems: affected, under no level.
    alone = _explain({"offline": _gone(T0)}, spans)
    assert house_entry(alone.values()) is None
    unknown = CheckResult(Answer.UNKNOWN)
    assert house_entry([alone["offline"], unknown]) is None
    assert house_entry([CheckResult(Answer.OK)]) is Answer.OK


def test_an_attempt_keeps_the_time_not_loaded() -> None:
    """`setup_in_progress` after a failed setup is an attempt (#142)."""
    later = T0 + timedelta(minutes=5)
    assert causes.not_loaded_since("setup_retry", None, T0) == T0
    assert causes.not_loaded_since("setup_in_progress", T0, later) == T0
    assert causes.not_loaded_since("setup_retry", T0, later) == T0
    assert causes.not_loaded_since("migration_error", None, T0) == T0
    # Every start passes through it without a failure before.
    assert causes.not_loaded_since("setup_in_progress", None, T0) is None
    for over in ("loaded", "not_loaded", "unload_in_progress", None):
        assert causes.not_loaded_since(over, T0, later) is None


def test_every_entry_of_an_integration() -> None:
    """Three or more entries with one device, all not loaded (#142)."""
    one = T0 + timedelta(minutes=1)
    two = T0 + timedelta(minutes=2)
    assert causes.whole([("roborock", T0), ("roborock", two), ("roborock", one)]) == {
        "roborock": two
    }
    assert causes.whole([("roborock", T0), ("roborock", T0), ("roborock", None)]) == {}
    assert causes.whole([("roborock", T0), ("roborock", T0)]) == {}
    relays = [("shelly", None)] * 135 + [("shelly", T0)] * 3
    assert causes.whole(relays) == {}


def test_an_integration_is_listed_once_with_its_earliest_start() -> None:
    now = T0 + timedelta(minutes=20)
    late = now - timedelta(minutes=14)
    found = [("hue", T0 + timedelta(minutes=3)), ("hue", T0), ("zha", late)]
    assert causes.integrations(found, now) == [("hue", T0)]
    assert causes.integrations(found, now + timedelta(minutes=1)) == [
        ("hue", T0),
        ("zha", late),
    ]
