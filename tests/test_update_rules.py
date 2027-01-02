"""The rules of ADR-0013 without Home Assistant (#125)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.dead_parrot import updates as u
from custom_components.dead_parrot.defaults import Kind, update_limit

T0 = datetime(2027, 1, 2, 10, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)
Z2M = frozenset({("mqtt", "zigbee2mqtt_0x00158d0001")})


def make(**kw) -> u.OpenUpdate:
    base = {
        "entity_id": "e1",
        "name": "Garden relay",
        "installed": "1.0.0",
        "latest": "1.1.0",
        "integration": "shelly",
        "model": "Relay One",
        "manufacturer": "Acme",
    }
    return u.OpenUpdate(**{**base, **kw})


def test_limits_table():
    assert update_limit(Kind("shelly")) == timedelta(hours=1)
    assert update_limit(Kind("esphome")) == timedelta(hours=1)
    for integration in ("matter", "zha", "zwave_js"):
        assert update_limit(Kind(integration)) == timedelta(hours=12)
    assert update_limit(Kind("mqtt", identifiers=Z2M)) == timedelta(hours=12)
    assert update_limit(Kind("mqtt")) is None
    assert update_limit(Kind("unifi")) is None


@pytest.mark.parametrize(
    ("reason", "kw"),
    [
        (u.INTEGRATION, {"integration": "unifi"}),
        (u.INTEGRATION, {"integration": "mqtt"}),
        (u.HANGS_ON_IT, {"hangs_on_it": True}),
        (u.KIND, {"never": frozenset({("lock", None)})}),
        (u.KIND, {"never": frozenset({("valve", "water")})}),
        (u.KIND, {"never": frozenset({("climate", None)})}),
        (u.KIND, {"never": frozenset({("water_heater", None)})}),
        (u.KIND, {"never": frozenset({("cover", "garage")})}),
        (u.KIND, {"never": frozenset({("cover", "gate")})}),
        (u.KIND, {"never": frozenset({("cover", "door")})}),
        (u.CANNOT_INSTALL, {"can_install": False}),
        (u.UPDATES_ITSELF, {"auto_update": True}),
        (u.BETA, {"latest": "2.0.0-beta1"}),
        (u.BETA, {"translation_key": "beta_firmware"}),
        (u.NOT_NEWER, {"latest": "2.2.2", "installed": "2.3.99-custom1"}),
        (None, {}),
        (None, {"integration": "mqtt", "identifiers": Z2M}),
        (None, {"never": frozenset({("cover", "blind"), ("switch", None)})}),
        (None, {"integration": "matter", "model": None}),
    ],
)
def test_why_not(reason, kw):
    assert u.why_not(make(**kw)) == reason


def test_why_not_gives_the_first_reason():
    both = make(
        integration="unifi",
        hangs_on_it=True,
        can_install=False,
        latest="1.0-beta",
    )
    assert u.why_not(both) == u.INTEGRATION
    both = make(hangs_on_it=True, never=frozenset({("lock", None)}))
    assert u.why_not(both) == u.HANGS_ON_IT
    both = make(never=frozenset({("lock", None)}), can_install=False)
    assert u.why_not(both) == u.KIND
    both = make(can_install=False, auto_update=True, latest="1.1-rc1")
    assert u.why_not(both) == u.CANNOT_INSTALL
    both = make(auto_update=True, latest="0.5-rc1", installed="1.0")
    assert u.why_not(both) == u.UPDATES_ITSELF
    both = make(latest="0.5-rc1", installed="1.0")
    assert u.why_not(both) == u.BETA


@pytest.mark.parametrize(
    "version",
    [
        "2.3.0-beta1",
        "2026.12.0b1",
        "1.0.0-rc2",
        "2.0.0.dev1",
        "20231107-162609/v1.14.1-rc1-g0617c15",
        "1.0-alpha",
        "3.1 nightly",
        "1.0-pre",
    ],
)
def test_beta_versions(version):
    assert u.is_beta(version)


@pytest.mark.parametrize(
    "version", ["2.2.2", "16787973", "20230913-111730/v1.14.0-gcb84623"]
)
def test_not_beta_versions(version):
    assert not u.is_beta(version)


def test_beta_translation_key():
    assert u.is_beta("2.2.2", "beta_firmware")
    assert not u.is_beta("2.2.2", "firmware")


def test_not_newer():
    assert u.is_not_newer("2.2.2", "2.3.99-custom1")
    assert u.is_not_newer("2.3", "2.3.1")
    assert not u.is_not_newer("2.3.1", "2.3")
    assert not u.is_not_newer("2.4.0", "2.3.99")
    # Left to Home Assistant: equal numbers, whole numbers, dates.
    assert not u.is_not_newer("1.0 (123)", "1.0")
    assert not u.is_not_newer("16787972", "16787973")
    assert not u.is_not_newer("20230913-111730/v1.14.0", "20231107-162609/v1.14.1")


def test_first_seen():
    a = make(entity_id="a")
    b = make(entity_id="b")  # a second device of the model
    seen = u.record_seen({}, [a], T0)
    later = T0 + timedelta(days=2)
    seen = u.record_seen(seen, [a, b], later)
    assert seen[u.seen_key(b)] == T0
    assert len(seen) == 1
    # A newer version waits from the start.
    newer = make(entity_id="a", latest="1.2.0")
    seen = u.record_seen(seen, [newer], later)
    assert seen[u.seen_key(newer)] == later
    # Without a model the entity is the key.
    assert u.seen_key(make(model=None, entity_id="a")) != u.seen_key(
        make(model=None, entity_id="b")
    )
    # A wait of 0 days is due at once; a changed wait counts from the same moment.
    assert u.is_due(T0, 0, T0)
    assert not u.is_due(T0, 7, T0 + timedelta(days=6, hours=23))
    assert u.is_due(T0, 7, T0 + timedelta(days=7))
    assert u.is_due(T0, 3, T0 + timedelta(days=3))
    assert u.due_at(T0, 3) == T0 + timedelta(days=3)


def test_first_seen_is_dropped_after_a_year_when_not_offered():
    a = make(entity_id="a")
    old = T0 - timedelta(days=366)
    seen = {u.seen_key(a): old, "gone": old, "recent": T0 - timedelta(days=10)}
    kept = u.record_seen(seen, [a], T0)
    assert set(kept) == {u.seen_key(a), "recent"}
    assert kept[u.seen_key(a)] == old


def due(name, integration, days_ago, entity=None):
    update = make(entity_id=entity or name, name=name, integration=integration)
    return u.Due(update, u.time_limit(update), T0 - timedelta(days=days_ago))


def test_order():
    wifi_today = due("Wifi", "shelly", 0)
    matter_week = due("Matter", "matter", 7)
    assert [d.update.name for d in u.order([matter_week, wifi_today])] == [
        "Wifi",
        "Matter",
    ]
    older = due("Zed", "shelly", 3)
    newer = due("Abe", "shelly", 1)
    assert u.order([newer, older])[0] is older
    same_a = due("Anna", "esphome", 2)
    same_b = due("Bert", "esphome", 2)
    assert u.order([same_b, same_a]) == [same_a, same_b]


def run(limit=timedelta(hours=1)):
    return u.Run("e1", "1.0.0", "1.1.0", T0, limit)


def sample(minutes, *, there=True, busy=False, installed="1.0.0", offered="1.1.0"):
    return u.Sample(T0 + minutes * MIN, there, busy, installed, offered)


def at(minutes):
    return T0 + minutes * MIN


def test_judgement_finished_only_after_five_minutes():
    samples = [sample(0, busy=True), sample(8, installed="1.1.0", offered=None)]
    assert u.judge(run(), samples, at(12)).state == u.RUNNING
    assert u.judge(run(), samples, at(13)).state == u.FINISHED
    # No offer left counts too, also with the old version.
    samples = [sample(0, busy=True), sample(8, offered=None)]
    assert u.judge(run(), samples, at(13)).state == u.FINISHED


def test_judgement_gone_for_fifty_minutes_and_back():
    samples = [
        sample(0, busy=True),
        sample(2, there=False),
        sample(52, installed="1.1.0", offered=None),
    ]
    assert u.judge(run(), samples, at(50)) == u.Judgement(u.RUNNING)
    assert u.judge(run(), samples, at(57)).state == u.FINISHED


def test_judgement_stays_away():
    samples = [sample(0, busy=True), sample(2, there=False)]
    assert u.judge(run(), samples, at(60)).state == u.RUNNING
    assert u.judge(run(), samples, at(61)) == u.Judgement(u.STUCK, u.NOT_BACK)


def test_judgement_hangs():
    samples = [sample(0, busy=True)]
    assert u.judge(run(), samples, at(59)).state == u.RUNNING
    assert u.judge(run(), samples, at(61)) == u.Judgement(u.STUCK, u.HANGS)


def test_judgement_stuck_still_ends():
    samples = [sample(0, busy=True), sample(70, installed="1.1.0", offered=None)]
    assert u.judge(run(), samples, at(72)).state == u.RUNNING
    assert u.judge(run(), samples, at(76)).state == u.FINISHED
    samples = [sample(0, busy=True), sample(70)]
    assert u.judge(run(), samples, at(84)).state == u.RUNNING
    assert u.judge(run(), samples, at(85)) == u.Judgement(u.FAILED, u.FAILED)


def test_judgement_failed_after_fifteen_minutes_with_the_old_version():
    samples = [sample(0, busy=True), sample(10)]
    assert u.judge(run(), samples, at(24)).state == u.RUNNING
    assert u.judge(run(), samples, at(25)) == u.Judgement(u.FAILED, u.FAILED)


def test_judgement_newer_version_offered_while_installing():
    # The device took the offered version; a newer one is offered already.
    samples = [sample(0, busy=True), sample(6, installed="1.1.0", offered="1.2.0")]
    assert u.judge(run(), samples, at(11)).state == u.FINISHED
    # It is still on the old version and is offered the newer one: failed.
    samples = [sample(0, busy=True), sample(6, offered="1.2.0")]
    assert u.judge(run(), samples, at(21)).state == u.FAILED


def test_judgement_offer_is_gone():
    samples = [sample(0, busy=True), sample(3, offered=None)]
    assert u.judge(run(), samples, at(8)).state == u.FINISHED


def test_judgement_restart_within_five_minutes_is_not_finished():
    samples = [
        sample(0, busy=True),
        sample(4, installed="1.1.0", offered=None),
        sample(7, there=False),
        sample(9, installed="1.1.0", offered=None),
    ]
    assert u.judge(run(), samples, at(13)).state == u.RUNNING
    assert u.judge(run(), samples, at(14)).state == u.FINISHED


def test_judgement_without_samples_is_running():
    assert u.judge(run(), [], at(500)).state == u.RUNNING


def _failed(queue, entity="a", version="1.1.0", minute=0):
    r = u.Run(entity, "1.0.0", version, T0, timedelta(hours=1))
    return queue.settle(r, u.Judgement(u.FAILED, u.FAILED), at(minute))


def test_failure_stops_the_queue():
    a, b = due("Anna", "shelly", 3, "a"), due("Bert", "shelly", 1, "b")
    queue = u.Queue()
    assert queue.pick(u.order([b, a]), T0) is a
    queue = _failed(queue)
    assert queue.stop.reason == u.FAILED
    # Nothing else is chosen; the failed one only after 24 hours.
    assert queue.pick(u.order([a, b]), at(60)) is None
    assert queue.pick(u.order([b]), at(24 * 60 + 1)) is None
    assert queue.pick(u.order([a, b]), at(24 * 60 - 1)) is None
    assert queue.pick(u.order([b, a]), at(24 * 60)) is a


def test_success_lets_the_queue_go_on():
    b = due("Bert", "shelly", 1, "b")
    queue = _failed(u.Queue())
    r = u.Run("a", "1.0.0", "1.1.0", at(24 * 60), timedelta(hours=1))
    queue = queue.settle(r, u.Judgement(u.FINISHED), at(24 * 60 + 10))
    assert queue.stop is None
    assert "a" not in queue.failures
    assert queue.pick(u.order([b]), at(24 * 60 + 11)) is b


def test_three_failures_stop_it_for_good():
    a, b = due("Anna", "shelly", 3, "a"), due("Bert", "shelly", 1, "b")
    queue = u.Queue()
    for day in range(3):
        queue = _failed(queue, minute=day * 24 * 60)
    assert queue.failures["a"].count == 3
    assert queue.stop is not None
    later = at(10 * 24 * 60)
    assert queue.pick(u.order([a, b]), later) is None
    assert queue.pick(u.order([a]), later) is None


def test_a_stuck_one_stops_and_is_not_retried():
    queue = u.Queue().settle(
        u.Run("a", "1.0.0", "1.1.0", T0, timedelta(hours=1)),
        u.Judgement(u.STUCK, u.NOT_BACK),
        at(61),
    )
    assert queue.stop.reason == u.NOT_BACK
    assert queue.attempts("a", "1.1.0") == 0
    a = due("Anna", "shelly", 3, "a")
    assert queue.pick([a], at(10 * 24 * 60)) is None


def test_a_stop_ends_by_itself_or_by_the_owner():
    queue = _failed(u.Queue())
    offer = u.Offer("1.1.0", True)
    assert queue.refresh({"a": offer}).stop is not None
    # Installed by hand or skipped: nothing is offered.
    assert queue.refresh({"a": u.Offer(None, True)}).stop is None
    # Set to Manual.
    assert queue.refresh({"a": u.Offer("1.1.0", False)}).stop is None
    # Disabled, left out or deleted.
    assert queue.refresh({}).stop is None
    # A newer version.
    assert queue.refresh({"a": u.Offer("1.2.0", True)}).stop is None


def test_the_count_starts_again():
    queue = u.Queue()
    for day in range(3):
        queue = _failed(queue, minute=day * 24 * 60)
    a = due("Anna", "shelly", 3, "a")
    assert queue.exhausted("a", "1.1.0")
    # Still the same offer: the count and the stop stay.
    same = queue.refresh({"a": u.Offer("1.1.0", True)})
    assert same.exhausted("a", "1.1.0")
    assert same.stop is not None
    # A newer version starts the count again.
    newer = queue.refresh({"a": u.Offer("1.2.0", True)})
    assert newer.attempts("a", "1.1.0") == 0
    assert newer.stop is None
    # An install by hand too.
    assert queue.refresh({"a": u.Offer(None, True)}).failures == {}
    # Setting Updates anew.
    assert not queue.reset("a").exhausted("a", "1.1.0")
    assert queue.reset("a").pick([a], at(10 * 24 * 60)) is a
    # Another version of the entity counts from one.
    again = _failed(queue, version="1.2.0", minute=4 * 24 * 60)
    assert again.attempts("a", "1.2.0") == 1


def test_a_success_in_between_resets_the_count():
    queue = _failed(u.Queue())
    queue = _failed(queue, minute=24 * 60)
    assert queue.attempts("a", "1.1.0") == 2
    r = u.Run("a", "1.0.0", "1.1.0", at(48 * 60), timedelta(hours=1))
    queue = queue.settle(r, u.Judgement(u.FINISHED), at(48 * 60 + 10))
    assert queue.attempts("a", "1.1.0") == 0
