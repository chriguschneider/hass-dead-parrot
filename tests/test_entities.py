"""Incidents sensor, incident event, accept-all button and the actions.

Time is frozen; every check is run by hand with `coordinator.async_refresh()`.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.auth.models import User
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_UNAVAILABLE
from homeassistant.core import Context, CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockUser,
    async_mock_service,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import sources
from custom_components.dead_parrot.const import DOMAIN

from .helpers import (
    add_device,
    add_signal_sensor,
    device_entities,
    import_means,
    mark_loaded,
)

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())

SENSOR = "sensor.dead_parrot_incidents"
EVENT = "event.dead_parrot_incident"
BUTTON = "button.dead_parrot_accept_all"


@pytest.fixture(autouse=True)
async def _unmark_sources(hass: HomeAssistant):
    """Sources marked as loaded would be unloaded, and imported, at teardown."""
    yield
    for entry in hass.config_entries.async_entries():
        if entry.domain != DOMAIN and entry.state is ConfigEntryState.LOADED:
            entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


def _sensor(hass: HomeAssistant, name: str, **kwargs: Any) -> er.RegistryEntry:
    entry = add_signal_sensor(hass, name, **kwargs)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, "-50")
    # 30 days at -50 dBm: usual level -50, spread 0, limit 10 dB.
    import_means(
        hass,
        entry.entity_id,
        [(T0.replace(hour=3) - timedelta(days=d), -50.0) for d in range(30)],
    )
    return entry


def _events(hass: HomeAssistant) -> list[tuple[str, dict[str, Any]]]:
    """Event type and attributes of every state the event entity writes."""
    seen: list[tuple[str, dict[str, Any]]] = []

    @callback
    def _changed(event: Event) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] != EVENT or new is None:
            return
        # After a reload the entity restores its last event over `unavailable`.
        old = event.data["old_state"]
        if old is not None and old.state == STATE_UNAVAILABLE:
            return
        # The first state, and `unavailable` at unload, carry no event.
        if (event_type := new.attributes.get("event_type")) is not None:
            seen.append((event_type, dict(new.attributes)))

    hass.bus.async_listen("state_changed", _changed)
    return seen


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, sensors: list[er.RegistryEntry]
):
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def _check_at(hass: HomeAssistant, freezer, minutes: float) -> None:
    freezer.move_to(T0 + timedelta(minutes=minutes))
    coordinator = next(
        iter(hass.config_entries.async_loaded_entries(DOMAIN))
    ).runtime_data.coordinator
    await coordinator.async_refresh()
    await hass.async_block_till_done()


def _drop(hass: HomeAssistant, sensors: list[er.RegistryEntry]) -> None:
    for sensor in sensors:
        hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)


async def test_entities_on_one_service_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry, [])
    registry = er.async_get(hass)
    device_ids = {registry.async_get(e).device_id for e in (SENSOR, EVENT, BUTTON)}
    assert len(device_ids) == 1
    device = dr.async_get(hass).async_get(device_ids.pop())
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    assert hass.states.get(SENSOR).state == "0"
    assert hass.states.get(SENSOR).attributes["incidents"] == []


async def test_five_drop_one_opened_and_one_closed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensors = [_sensor(hass, f"wifi_drop_{i}") for i in range(5)]
    events = _events(hass)
    await _setup(hass, config_entry, sensors)
    assert hass.states.get(SENSOR).attributes["watched"] == 5

    _drop(hass, sensors)
    await _check_at(hass, freezer, 6)
    assert [kind for kind, _ in events] == ["opened"]
    opened = events[0][1]
    assert opened["kind"] == "gone"
    assert opened["radio"] == "wifi"
    assert opened["end"] is None
    assert sorted(d["entity"] for d in opened["devices"]) == sorted(
        s.entity_id for s in sensors
    )
    state = hass.states.get(SENSOR)
    assert state.state == "1"
    (listed,) = state.attributes["incidents"]
    assert listed["id"] == opened["id"]
    assert listed["ongoing"] is False
    assert len(listed["devices"]) == 5

    for sensor in sensors:
        hass.states.async_set(sensor.entity_id, "-50")
    await _check_at(hass, freezer, 10)
    await _check_at(hass, freezer, 70)
    assert [kind for kind, _ in events] == ["opened", "closed"]
    closed = events[1][1]
    assert closed["id"] == opened["id"]
    assert datetime.fromisoformat(closed["end"]) == T0 + timedelta(minutes=70)
    assert len(closed["devices"]) == 5
    assert hass.states.get(SENSOR).state == "0"
    assert hass.states.get(SENSOR).attributes["incidents"] == []


async def test_ongoing_is_listed_but_not_counted(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry, [sensor])
    _drop(hass, [sensor])
    await _check_at(hass, freezer, 6)
    assert hass.states.get(SENSOR).state == "1"

    await _check_at(hass, freezer, 15 * 24 * 60)
    state = hass.states.get(SENSOR)
    assert state.state == "0"
    (listed,) = state.attributes["incidents"]
    assert listed["ongoing"] is True


async def test_names_are_read_when_built(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry, [sensor])
    _drop(hass, [sensor])
    await _check_at(hass, freezer, 6)
    (device,) = hass.states.get(SENSOR).attributes["incidents"][0]["devices"]
    assert device == {
        "device_id": sensor.device_id,
        "name": "wifi_drop_1",
        "area": None,
        "entity": sensor.entity_id,
        "usual": -50.0,
        "current": None,
        "kind": "gone",
        "since": dt_util.as_local(T0 + timedelta(minutes=6)).isoformat(),
        "recovered": False,
    }

    area = ar.async_get(hass).async_create("Garden")
    dr.async_get(hass).async_update_device(
        sensor.device_id, name_by_user="Garden sensor", area_id=area.id
    )
    await _check_at(hass, freezer, 11)
    (device,) = hass.states.get(SENSOR).attributes["incidents"][0]["devices"]
    assert device["name"] == "Garden sensor"
    assert device["area"] == "Garden"


@pytest.mark.parametrize("how", ["incident", "device", "button"])
async def test_accept_closes_and_relearns(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, how: str
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    events = _events(hass)
    coordinator = await _setup(hass, config_entry, [sensor])
    _drop(hass, [sensor])
    await _check_at(hass, freezer, 6)
    incident_id = events[0][1]["id"]

    if how == "incident":
        await hass.services.async_call(
            DOMAIN, "accept", {"incident_id": incident_id}, blocking=True
        )
    elif how == "device":
        await hass.services.async_call(
            DOMAIN, "accept", {"device_id": sensor.device_id}, blocking=True
        )
    else:
        await hass.services.async_call(
            "button", "press", {"entity_id": BUTTON}, blocking=True
        )
    await hass.async_block_till_done()

    assert [kind for kind, _ in events] == ["opened", "accepted"]
    assert events[1][1]["id"] == incident_id
    assert coordinator.incidents.incidents == []
    assert coordinator.data[sensor.id].status == "learning"
    assert hass.states.get(SENSOR).state == "0"


async def test_accept_all_button_is_for_administrators(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_admin_user: User,
) -> None:
    freezer.move_to(T0)
    # An ordinary user: Home Assistant lets this one control every entity.
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    ordinary = MockUser(groups=[group]).add_to_hass(hass)
    sensor = _sensor(hass, "wifi_drop_1")
    coordinator = await _setup(hass, config_entry, [sensor])
    _drop(hass, [sensor])
    await _check_at(hass, freezer, 6)

    async def _press(user: User) -> None:
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": BUTTON},
            blocking=True,
            context=Context(user_id=user.id),
        )

    with pytest.raises(Unauthorized):
        await _press(ordinary)
    assert len(coordinator.incidents.incidents) == 1

    await _press(hass_admin_user)
    assert coordinator.incidents.incidents == []


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"incident_id": "99"}, "unknown_incident"),
        ({"device_id": "not-a-device"}, "unknown_device"),
        ({"device_id": "WATCHED"}, "no_open_incident"),
    ],
)
async def test_accept_unknown_is_a_validation_error(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    data: dict[str, str],
    key: str,
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry, [sensor])
    if data.get("device_id") == "WATCHED":
        data = {"device_id": sensor.device_id}
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "accept", data, blocking=True)
    assert err.value.translation_key == key


MERGED = (dr.CONNECTION_NETWORK_MAC, "02:00:00:00:aa:01")


async def _merged_pair(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> tuple[er.RegistryEntry, er.RegistryEntry, Any]:
    """Two signal sensors on two registry entries of one device (#194)."""
    freezer.move_to(T0)
    first = _sensor(hass, "wifi_drop_1", platform="shelly", connection=MERGED)
    freezer.tick(1)
    second = _sensor(hass, "wifi_drop_2", platform="esphome", connection=MERGED)
    coordinator = await _setup(hass, config_entry, [first, second])
    main = coordinator.devices.main_of
    assert first.device_id != second.device_id
    assert main(first.device_id) == main(second.device_id)
    return first, second, coordinator


@pytest.mark.parametrize("dropped", [0, 1])
async def test_accept_by_the_main_device_finds_the_sensor_on_another_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, dropped: int
) -> None:
    sensors = await _merged_pair(hass, config_entry, freezer)
    coordinator = sensors[2]
    main = coordinator.devices.main_of(sensors[0].device_id)
    _drop(hass, [sensors[dropped]])
    await _check_at(hass, freezer, 6)
    assert coordinator.incidents.incidents

    # Whichever registry entry carries the sensor with the open incident.
    await hass.services.async_call(
        DOMAIN, "accept", {"device_id": main}, blocking=True
    )
    await hass.async_block_till_done()
    assert coordinator.incidents.incidents == []
    assert coordinator.data[sensors[dropped].id].status == "learning"


async def test_accept_by_the_main_device_without_an_open_incident(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    first, _, coordinator = await _merged_pair(hass, config_entry, freezer)
    main = coordinator.devices.main_of(first.device_id)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "accept", {"device_id": main}, blocking=True
        )
    assert err.value.translation_key == "no_open_incident"


async def test_accept_needs_exactly_one_target(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry, [])
    with pytest.raises(Exception, match="at least one"):
        await hass.services.async_call(DOMAIN, "accept", {}, blocking=True)
    with pytest.raises(Exception, match="exclusion"):
        await hass.services.async_call(
            DOMAIN, "accept", {"incident_id": "1", "device_id": "x"}, blocking=True
        )


async def test_actions_need_a_loaded_entry(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    await _setup(hass, config_entry, [])
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "get_devices", {}, blocking=True, return_response=True
        )
    assert err.value.translation_key == "not_loaded"


async def test_get_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """Every watched device, with what its Health sensor shows; the signal
    only for a device that has one (#62)."""
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    lock = add_device(hass, "zwave_js", (("lock", None),), state="locked")
    hass.config_entries.async_get_entry(lock.config_entry_id).mock_state(
        hass, ConfigEntryState.LOADED
    )
    await _setup(hass, config_entry, [sensor])
    response = await hass.services.async_call(
        DOMAIN, "get_devices", {}, blocking=True, return_response=True
    )
    ok = {"answer": "ok", "level": None, "reason": None, "since": None}
    assert response == {
        "devices": [
            {
                "device_id": lock.id,
                "name": lock.name,
                "area": None,
                "health": "ok",
                "new": False,
                "muted": False,
                "muted_until": None,
                "checks": {
                    "fault:lock": ok
                    | {"value": None, "entity": device_entities(hass, lock)[0]},
                    "offline": ok | {"value": None},
                },
            },
            {
                "device_id": sensor.device_id,
                "name": "wifi_drop_1",
                "area": None,
                "health": "ok",
                "new": False,
                "muted": False,
                "muted_until": None,
                "checks": {
                    "offline": ok | {"value": None},
                    "signal": ok | {"value": -50.0},
                },
                "signal": {
                    "radio": "wifi",
                    "entity": sensor.entity_id,
                    "usual": -50.0,
                    "spread": 0.0,
                    "current": -50.0,
                    "unit": "dBm",
                    "status": "normal",
                },
            },
        ]
    }


async def test_incident_list_is_not_recorded(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry, [sensor])
    _drop(hass, [sensor])
    await _check_at(hass, freezer, 6)
    assert hass.states.get(SENSOR).attributes["incidents"]
    assert hass.states.get(EVENT).attributes["devices"]
    await async_wait_recording_done(hass)

    states = await hass.async_add_executor_job(
        get_significant_states, hass, T0 - timedelta(hours=1), None, [SENSOR, EVENT]
    )
    sensor_states = states[SENSOR]
    assert sensor_states
    for state in sensor_states:
        assert "incidents" not in state.attributes
        assert "watched" in state.attributes
    for state in states[EVENT]:
        assert "devices" not in state.attributes


def _weak_sensor(hass: HomeAssistant, name: str) -> er.RegistryEntry:
    """Usually -50 dBm, at -70 dBm since midnight: weaker than usual."""
    entry = add_signal_sensor(hass, name)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, "-70")
    midnight = T0.replace(hour=0)
    import_means(
        hass,
        entry.entity_id,
        [(T0.replace(hour=3) - timedelta(days=d), -50.0) for d in range(1, 31)]
        + [(midnight + timedelta(hours=h), -70.0) for h in range(T0.hour)],
    )
    return entry


async def test_first_check_at_setup_sends_its_steps(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    events = _events(hass)
    await _setup(hass, config_entry, [sensor])

    assert [kind for kind, _ in events] == ["opened"]
    state = hass.states.get(EVENT)
    assert state.attributes["event_type"] == "opened"
    # The numbers of the check that opened the incident.
    (device,) = state.attributes["devices"]
    assert device["entity"] == sensor.entity_id
    assert device["usual"] == -50.0
    assert device["current"] == -70.0

    await _check_at(hass, freezer, 5)
    assert len(events) == 1


async def test_two_incidents_in_the_first_check_in_order(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensors = [_weak_sensor(hass, f"wifi_weak_{i}") for i in range(2)]
    events = _events(hass)
    await _setup(hass, config_entry, sensors)

    assert [(kind, a["id"]) for kind, a in events] == [
        ("opened", "1"),
        ("opened", "2"),
    ]
    assert hass.states.get(EVENT).attributes["id"] == "2"


async def test_first_check_after_a_reload_sends_its_steps(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    events = _events(hass)
    await _setup(hass, config_entry, [sensor])
    assert events == []

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    weak = _weak_sensor(hass, "wifi_weak_1")
    freezer.move_to(T0 + timedelta(minutes=5))
    await _setup(hass, config_entry, [sensor, weak])
    assert [kind for kind, _ in events] == ["opened"]
    assert hass.states.get(EVENT).attributes["event_type"] == "opened"
    (device,) = hass.states.get(EVENT).attributes["devices"]
    assert device["entity"] == weak.entity_id


async def test_stored_incident_without_change_sends_nothing_after_a_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    events = _events(hass)
    await _setup(hass, config_entry, [sensor])
    assert [kind for kind, _ in events] == ["opened"]

    freezer.move_to(T0 + timedelta(minutes=10))
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert [kind for kind, _ in events] == ["opened"]
    assert len(hass.states.get(SENSOR).attributes["incidents"]) == 1


async def test_recovered_while_unloaded_closes_in_the_first_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    events = _events(hass)
    await _setup(hass, config_entry, [sensor])
    hass.states.async_set(sensor.entity_id, "-50")
    # Back since minute 10: the hour of the recovery rule starts.
    await _check_at(hass, freezer, 10)
    assert [kind for kind, _ in events] == ["opened"]
    assert await hass.config_entries.async_unload(config_entry.entry_id)

    # Not yet an hour: the incident stays open and nothing is sent.
    freezer.move_to(T0 + timedelta(minutes=60))
    await _setup(hass, config_entry, [sensor])
    assert [kind for kind, _ in events] == ["opened"]
    assert await hass.config_entries.async_unload(config_entry.entry_id)

    freezer.move_to(T0 + timedelta(minutes=70))
    await _setup(hass, config_entry, [sensor])
    assert [kind for kind, _ in events] == ["opened", "closed"]
    state = hass.states.get(EVENT)
    assert state.attributes["event_type"] == "closed"
    assert state.attributes["id"] == events[0][1]["id"]
    assert hass.states.get(SENSOR).attributes["incidents"] == []


async def test_retried_setup_sends_the_steps_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _weak_sensor(hass, "wifi_weak_1")
    events = _events(hass)
    await async_wait_recording_done(hass)
    with patch.object(
        sources, "async_read_24h", side_effect=RuntimeError("recorder busy")
    ):
        assert not await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert events == []

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    assert [kind for kind, _ in events] == ["opened"]
    assert hass.states.get(EVENT).attributes["event_type"] == "opened"


@pytest.mark.parametrize("core_state", [CoreState.not_running, CoreState.starting])
async def test_first_check_during_a_restart_waits_for_the_start(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, core_state
) -> None:
    freezer.move_to(T0)
    hass.set_state(core_state)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    events = _events(hass)
    await _setup(hass, config_entry, [sensor])
    assert events == []

    hass.states.async_set(sensor.entity_id, "-50")
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert [kind for kind, _ in events] == ["opened"]
    # The numbers of the check that opened the incident, not of the start.
    (device,) = hass.states.get(EVENT).attributes["devices"]
    assert device["entity"] == sensor.entity_id
    assert device["current"] == -70.0

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert len(events) == 1


async def test_automation_set_up_before_the_start_runs_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.set_state(CoreState.not_running)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    calls = async_mock_service(hass, "test", "opened")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "triggers": {"trigger": "state", "entity_id": EVENT},
                "actions": {"action": "test.opened"},
            }
        },
    )
    await _setup(hass, config_entry, [sensor])

    await hass.async_start()
    await hass.async_block_till_done()
    assert hass.state is CoreState.running
    assert len(calls) == 1


async def test_second_check_before_the_start_comes_after_the_first(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.set_state(CoreState.starting)
    sensors = [_weak_sensor(hass, f"wifi_weak_{i}") for i in range(2)]
    # No value yet: the first check leaves the second device alone.
    hass.states.async_set(sensors[1].entity_id, STATE_UNAVAILABLE)
    events = _events(hass)
    await _setup(hass, config_entry, sensors)
    hass.states.async_set(sensors[1].entity_id, "-70")
    await _check_at(hass, freezer, 5)
    assert events == []

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert [(kind, a["devices"][0]["entity"]) for kind, a in events] == [
        ("opened", sensors[0].entity_id),
        ("opened", sensors[1].entity_id),
    ]


async def test_unload_before_the_start_sends_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    hass.set_state(CoreState.starting)
    _weak_sensor(hass, "wifi_weak_1")
    events = _events(hass)
    before = hass.bus.async_listeners().get(EVENT_HOMEASSISTANT_STARTED, 0)
    await _setup(hass, config_entry, [])
    assert hass.bus.async_listeners()[EVENT_HOMEASSISTANT_STARTED] > before
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert hass.bus.async_listeners().get(EVENT_HOMEASSISTANT_STARTED, 0) == before

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert events == []
