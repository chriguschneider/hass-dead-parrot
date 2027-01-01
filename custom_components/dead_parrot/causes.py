"""What explains a problem: the device it hangs on (ADR-0008 section 5, #46).

Pure Python on purpose: nothing here imports Home Assistant. A device hangs on
its bridge (`via_device`) and on the access point last named by its network
client; the caller finds those. The problem of what it hangs on is the start
of its `offline` or `dropouts` problem or of a lost connection (#98), kept as
a span with an end once it is over. The incidents do not take the cause over;
that is planned with the new card in #11.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .checks import DROPOUTS, OFFLINE, SIGNAL
from .checks.fault import LOST
from .checks.offline import GONE
from .checks.signal import WEAKER
from .levels import Answer, CheckResult, Level

# Set by the owner in #46: a device's problem that began at most 30 minutes
# before that of what it hangs on is explained by it, and a cause that is over
# keeps explaining for 15 minutes, so that its devices have time to come back.
BEFORE = timedelta(minutes=30)
AFTER = timedelta(minutes=15)
# Set by the owner in #46: an integration that is not loaded for 15 minutes
# makes `offline` of its devices `unknown` with this reason.
INTEGRATION_AFTER = timedelta(minutes=15)
INTEGRATION = "integration"
# Set by the owner in #142: an integration whose entries with one device each
# are all not loaded is the cause once it has at least this many.
WHOLE = 3

# docs/upstream.md, "Config entries that do not load": the states of a config
# entry, by their value, that stay so without help. `not_loaded` is part of
# every start (#46).
NOT_LOADED = frozenset(
    {"setup_retry", "setup_error", "migration_error", "failed_unload"}
)
# Every new attempt passes through this state; after a state above it does
# not end the time an entry is not loaded (#142).
ATTEMPT = "setup_in_progress"

# The problems of what a device hangs on that explain the device's.
CAUSING = frozenset({OFFLINE, DROPOUTS})
# The problems that can be explained, by check and reason.
EXPLAINED = {OFFLINE: GONE, SIGNAL: WEAKER}


@dataclass(frozen=True, slots=True)
class Span:
    """The last problem of a device that others hang on; `end` once over."""

    start: datetime
    end: datetime | None = None

    def active(self, now: datetime) -> bool:
        """Open, or over for less than 15 minutes."""
        return self.end is None or now - self.end < AFTER

    def explains(self, since: datetime) -> bool:
        """A problem that began at most 30 minutes before, or during it."""
        if since < self.start - BEFORE:
            return False
        return self.end is None or since <= self.end + AFTER


def problem_start(results: Mapping[str, CheckResult]) -> datetime | None:
    """Start of the device's own problem that can explain others, if any.

    A lost connection explains too, like `offline` (#98).
    """
    return min(
        (
            r.since
            for name, r in results.items()
            if (name in CAUSING or r.reason == LOST)
            and r.answer is Answer.PROBLEM
            and r.since is not None
        ),
        default=None,
    )


def track(
    spans: Mapping[str, Span], starts: Mapping[str, datetime | None], now: datetime
) -> dict[str, Span]:
    """The spans after this moment; `starts` has every device that is there.

    A span that is over and no longer explains anything is dropped.
    """
    tracked: dict[str, Span] = {}
    for device_id, start in starts.items():
        old = spans.get(device_id)
        if start is not None:
            same = old is not None and old.end is None and old.start == start
            tracked[device_id] = old if same and old is not None else Span(start)
        elif old is not None:
            span = old if old.end is not None else Span(old.start, now)
            if span.active(now):
                tracked[device_id] = span
    return tracked


def not_loaded(state: str | None, since: datetime | None) -> bool:
    """Whether a config entry is not loaded; `state` is None for one that is
    removed or disabled, `since` the start kept of its time not loaded."""
    return state in NOT_LOADED or (state == ATTEMPT and since is not None)


def not_loaded_since(
    state: str | None, since: datetime | None, now: datetime
) -> datetime | None:
    """The start of the time a config entry is not loaded, None once over."""
    if not not_loaded(state, since):
        return None
    return now if since is None else since


def whole(entries: Iterable[tuple[str, datetime | None]]) -> dict[str, datetime]:
    """The domains of which every entry is not loaded, and since when all are.

    `entries` has, for each entry with one device and a checked `offline`,
    its domain and the start of its time not loaded (None while loaded).
    Fewer than three such entries are devices, not an integration (#142).
    """
    starts: dict[str, list[datetime | None]] = {}
    for domain, since in entries:
        starts.setdefault(domain, []).append(since)
    found = {}
    for domain, sinces in starts.items():
        known = [s for s in sinces if s is not None]
        if len(sinces) >= WHOLE and len(known) == len(sinces):
            found[domain] = max(known)
    return found


def integrations(
    entries: Iterable[tuple[str, datetime]], now: datetime
) -> list[tuple[str, datetime]]:
    """The integrations not loaded for 15 minutes, each once with its
    earliest start, by domain."""
    earliest: dict[str, datetime] = {}
    for domain, since in entries:
        if now - since >= INTEGRATION_AFTER:
            earliest[domain] = min(since, earliest.get(domain, since))
    return sorted(earliest.items())


@dataclass(frozen=True, slots=True)
class NotRunning:
    """An integration that is not loaded, from the first minute (ADR-0014
    section 5): its earliest start, whether `integrations` lists it already,
    and its config entries."""

    domain: str
    since: datetime
    listed: bool
    entries: tuple[str, ...]


def not_running(
    entries: Iterable[tuple[str, datetime, Iterable[str]]], now: datetime
) -> list[NotRunning]:
    """The integrations not loaded, by the rule of `integrations` but without
    its 15 minutes; `entries` has domain, start and config entry ids."""
    found: dict[str, tuple[datetime, set[str]]] = {}
    for domain, since, entry_ids in entries:
        earliest, ids = found.get(domain, (since, set()))
        found[domain] = (min(since, earliest), ids | set(entry_ids))
    return [
        NotRunning(domain, since, now - since >= INTEGRATION_AFTER, tuple(sorted(ids)))
        for domain, (since, ids) in sorted(found.items())
    ]


def explain(
    device_id: str,
    results: Mapping[str, CheckResult],
    parents: Iterable[str],
    spans: Mapping[str, Span],
    now: datetime,
) -> dict[str, CheckResult]:
    """The device's checks, those explained by a cause at level `info`."""
    explained = dict(results)
    candidates = sorted(set(parents) - {device_id})
    for name, result in results.items():
        if (
            result.answer is not Answer.PROBLEM
            or result.since is None
            or EXPLAINED.get(name) != result.reason
        ):
            continue
        for parent in candidates:
            span = spans.get(parent)
            if span is not None and span.active(now) and span.explains(result.since):
                explained[name] = replace(result, level=Level.INFO, cause=parent)
                break
    return explained
