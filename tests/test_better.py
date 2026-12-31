"""Better than usual (ADR-0003) and what the card reads (ADR-0005).

Time is frozen; every check is run by hand with `coordinator.async_refresh()`.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot.const import DOMAIN
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .helpers import add_signal_sensor, import_means, mark_loaded
from .test_entities import (
    SENSOR,
    T0,
    _check_at,
    _drop,
    _events,
    _sensor,
    _setup,
    _unmark_sources,  # noqa: F401  (autouse fixture)
    _weak_sensor,
)


def _better_sensor(
    hass: HomeAssistant, name: str, run: int = 0
) -> er.RegistryEntry:
    """Usually -60 dBm, at -45 dBm since midnight and on the last `run` days.

    Days are local days; one row at 01:00 is older than the last 24 hours.
    """
    entry = add_signal_sensor(hass, name)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, "-45")
    now = dt_util.as_local(T0)
    midnight = now.replace(hour=0)
    early = now.replace(hour=1)
    import_means(
        hass,
        entry.entity_id,
        [(early - timedelta(days=d), -45.0) for d in range(1, run + 1)]
        + [(early - timedelta(days=d), -60.0) for d in range(run + 1, run + 31)]
        + [(midnight + timedelta(hours=h), -45.0) for h in range(now.hour)],
    )
    return entry


def _new_sensor(hass: HomeAssistant, name: str) -> er.RegistryEntry:
    """A device without history: `learning`."""
    entry = add_signal_sensor(hass, name)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, "-50")
    return entry


async def _get_devices(hass: HomeAssistant) -> dict[str, dict]:
    response = await hass.services.async_call(
        DOMAIN, "get_devices", {}, blocking=True, return_response=True
    )
    """The signal of each device with one, by its signal sensor (#62)."""
    return {
        d["signal"]["entity"]: d["signal"] | {"device_id": d["device_id"]}
        for d in response["devices"]
        if "signal" in d
    }


async def test_better_device_is_listed_without_a_warning(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _better_sensor(hass, "wifi_better_1")
    events = _events(hass)
    coordinator = await _setup(hass, config_entry, [sensor])
    await _check_at(hass, freezer, 5)

    state = hass.states.get(SENSOR)
    assert state.state == "0"
    assert events == []
    assert coordinator.incidents.incidents == []
    # The incidents see a normal device.
    assert coordinator.data[sensor.id].status == "normal"
    assert state.attributes["better"] == [
        {
            "device_id": sensor.device_id,
            "name": "wifi_better_1",
            "area": None,
            "entity": sensor.entity_id,
            "usual": -60.0,
            "current": -45.0,
            "since": dt_util.as_local(T0).date().isoformat(),
        }
    ]
    assert state.attributes["normal"] == 0
    assert state.attributes["learning"] == 0
    assert state.attributes["watched"] == 1

    device = (await _get_devices(hass))[sensor.entity_id]
    assert device["status"] == "better"
    assert device["device_id"] == sensor.device_id


@pytest.mark.parametrize(("run", "since_days"), [(3, 3), (13, 13), (14, None)])
async def test_better_since_the_first_day_of_the_run(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    run: int,
    since_days: int | None,
) -> None:
    freezer.move_to(T0)
    sensor = _better_sensor(hass, "wifi_better_1", run)
    coordinator = await _setup(hass, config_entry, [sensor])

    check = coordinator.data[sensor.id]
    assert check.result.usual == -60.0
    state = hass.states.get(SENSOR)
    devices = await _get_devices(hass)
    if since_days is None:
        # After 14 days it is no news any more: a normal device.
        assert check.better_since is None
        assert state.attributes["better"] == []
        assert state.attributes["normal"] == 1
        assert devices[sensor.entity_id]["status"] == "normal"
    else:
        today = dt_util.as_local(T0).date()
        assert check.better_since == today - timedelta(days=since_days)
        (listed,) = state.attributes["better"]
        assert listed["since"] == check.better_since.isoformat()
        assert devices[sensor.entity_id]["status"] == "better"


async def test_better_sorted_by_improvement_then_name(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensors = [_better_sensor(hass, n) for n in ("wifi_b", "wifi_a", "wifi_c")]
    hass.states.async_set(sensors[2].entity_id, "-40")
    await _setup(hass, config_entry, sensors)
    listed = hass.states.get(SENSOR).attributes["better"]
    assert [d["name"] for d in listed] == ["wifi_c", "wifi_a", "wifi_b"]


async def test_accepted_weaker_device_is_learning_not_better(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    coordinator = await _setup(hass, config_entry, [sensor])
    assert coordinator.incidents.open_problem(sensor.id) is not None

    hass.states.async_set(sensor.entity_id, "-30")
    await hass.services.async_call(
        DOMAIN, "accept", {"device_id": sensor.device_id}, blocking=True
    )
    await hass.async_block_till_done()

    check = coordinator.data[sensor.id]
    assert check.status == "learning"
    assert check.better_since is None
    attributes = hass.states.get(SENSOR).attributes
    assert attributes["better"] == []
    assert attributes["learning"] == 1
    assert (await _get_devices(hass))[sensor.entity_id]["status"] == "learning"


async def test_open_problem_without_a_value_is_no_learning_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """`get_devices` says what the incidents sensor counts (#62)."""
    freezer.move_to(T0)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    coordinator = await _setup(hass, config_entry, [sensor])
    assert coordinator.incidents.open_problem(sensor.id) is not None

    hass.states.async_set(sensor.entity_id, "unknown")
    await _check_at(hass, freezer, 5)
    assert coordinator.data[sensor.id].status == "learning"
    attributes = hass.states.get(SENSOR).attributes
    assert attributes["learning"] == 0
    assert attributes["normal"] == 0
    assert (await _get_devices(hass))[sensor.entity_id]["status"] == "weaker"


async def test_shared_incident_with_one_recovered_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensors = [_sensor(hass, f"wifi_drop_{i}") for i in range(5)]
    events = _events(hass)
    await _setup(hass, config_entry, sensors)
    _drop(hass, sensors)
    await _check_at(hass, freezer, 6)

    (_, opened) = events[0]
    assert opened["shared"] is True
    for device in opened["devices"]:
        assert device["kind"] == "gone"
        assert device["recovered"] is False
        assert datetime.fromisoformat(device["since"]) == T0 + timedelta(minutes=6)
    assert {d["device_id"] for d in opened["devices"]} == {
        s.device_id for s in sensors
    }

    hass.states.async_set(sensors[0].entity_id, "-50")
    await _check_at(hass, freezer, 10)
    await _check_at(hass, freezer, 70)
    (incident,) = hass.states.get(SENSOR).attributes["incidents"]
    assert incident["shared"] is True
    recovered = {d["entity"]: d["recovered"] for d in incident["devices"]}
    assert recovered == {
        s.entity_id: s is sensors[0] for s in sensors
    }

    # Closed, the devices that ended with the incident did not recover.
    for sensor in sensors[1:]:
        hass.states.async_set(sensor.entity_id, "-50")
    await _check_at(hass, freezer, 75)
    await _check_at(hass, freezer, 135)
    kind, closed = events[-1]
    assert kind == "closed"
    recovered = {d["entity"]: d["recovered"] for d in closed["devices"]}
    assert recovered == {s.entity_id: s is sensors[0] for s in sensors}


async def test_single_incident_is_not_shared(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _weak_sensor(hass, "wifi_weak_1")
    await _setup(hass, config_entry, [sensor])
    (incident,) = hass.states.get(SENSOR).attributes["incidents"]
    assert incident["shared"] is False
    (device,) = incident["devices"]
    assert device["kind"] == "weaker"
    assert datetime.fromisoformat(device["since"]) == T0
    assert device["recovered"] is False


async def test_watched_is_the_sum_of_all_groups(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    normal = _sensor(hass, "wifi_normal_1")
    learning = _new_sensor(hass, "wifi_new_1")
    better = _better_sensor(hass, "wifi_better_1")
    weaker = _weak_sensor(hass, "wifi_weak_1")
    gone = _sensor(hass, "wifi_gone_1")
    coordinator = await _setup(hass, config_entry, [normal, learning, better, weaker])
    _drop(hass, [gone])
    await _check_at(hass, freezer, 6)
    # An open problem without a current value: not `learning`.
    hass.states.async_set(weaker.entity_id, "unknown")
    await _check_at(hass, freezer, 11)
    assert coordinator.data[weaker.id].current is None
    assert coordinator.data[weaker.id].status == "learning"

    attributes = hass.states.get(SENSOR).attributes
    problems = sum(
        not d["recovered"] for i in attributes["incidents"] for d in i["devices"]
    )
    assert attributes["normal"] == 1
    assert attributes["learning"] == 1
    assert len(attributes["better"]) == 1
    assert problems == 2
    assert attributes["watched"] == 5
    assert attributes["watched"] == (
        attributes["normal"]
        + attributes["learning"]
        + len(attributes["better"])
        + problems
    )


async def test_better_list_is_not_recorded(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _better_sensor(hass, "wifi_better_1")
    await _setup(hass, config_entry, [sensor])
    assert hass.states.get(SENSOR).attributes["better"]
    await async_wait_recording_done(hass)

    states = await hass.async_add_executor_job(
        get_significant_states, hass, T0 - timedelta(hours=1), None, [SENSOR]
    )
    assert states[SENSOR]
    for state in states[SENSOR]:
        assert "better" not in state.attributes
        assert "normal" in state.attributes


async def test_diagnostics_count_better_devices_without_names(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    better = _better_sensor(hass, "wifi_better_1")
    normal = _sensor(hass, "wifi_normal_1")
    await _setup(hass, config_entry, [better, normal])

    # Called directly: the HTTP client's token is not valid at frozen time.
    result = await async_get_config_entry_diagnostics(hass, config_entry)
    assert result["better_by_radio"] == {"wifi": 1}
    dumped = str(result)
    for entry in (better, normal):
        assert entry.device_id not in dumped
        assert entry.entity_id not in dumped
