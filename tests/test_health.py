"""The Health sensor on every watched device and the one for the house.

Time is frozen; every check is run by hand with `coordinator.async_refresh()`.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_STATE_REPORTED, STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot.const import CONF_EXCLUDED_DEVICES, DOMAIN

from .helpers import add_signal_sensor, import_means, mark_loaded

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.get_default_time_zone())

HOUSE = "sensor.dead_parrot_health"


@pytest.fixture(autouse=True)
async def _unmark_sources(hass: HomeAssistant):
    """Sources marked as loaded would be unloaded, and imported, at teardown."""
    yield
    for entry in hass.config_entries.async_entries():
        if entry.domain != DOMAIN and entry.state is ConfigEntryState.LOADED:
            entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


def _sensor(
    hass: HomeAssistant, name: str, level: float = -50.0, *, platform: str = "shelly"
) -> er.RegistryEntry:
    """30 days and the last 24 hours at `level`, and that as the value now."""
    entry = add_signal_sensor(hass, name, platform=platform)
    mark_loaded(hass, entry)
    hass.states.async_set(entry.entity_id, str(level))
    import_means(
        hass,
        entry.entity_id,
        [(T0.replace(hour=3) - timedelta(days=d), level) for d in range(1, 31)]
        + [(T0 - timedelta(hours=h), level) for h in range(1, 24)],
    )
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry):
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def _check_at(hass: HomeAssistant, entry: MockConfigEntry, freezer, minutes):
    freezer.move_to(T0 + timedelta(minutes=minutes))
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


def _health_id(hass: HomeAssistant, sensor: er.RegistryEntry) -> str | None:
    """Entity id of the Health sensor of the sensor's device, if registered."""
    return er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{sensor.device_id}_health"
    )


async def test_health_sits_on_the_existing_device(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "garden_sensor")
    dev_reg = dr.async_get(hass)
    devices_before = {d.id for d in dev_reg.devices}
    await _setup(hass, config_entry)

    entity_id = _health_id(hass, sensor)
    assert entity_id == "sensor.garden_sensor_health"
    entity = er.async_get(hass).async_get(entity_id)
    assert entity.device_id == sensor.device_id
    assert entity.config_entry_id == config_entry.entry_id
    # Our config entry is not added to the device, and no second device is
    # made; the only new devices are the service device of the entry and
    # the one of the device's group below it (ADR-0010).
    device = dev_reg.async_get(sensor.device_id)
    assert device.config_entry_id == sensor.config_entry_id
    new = [d for d in dev_reg.devices if d.id not in devices_before]
    assert {d.entry_type for d in new} == {dr.DeviceEntryType.SERVICE}
    main = dev_reg.async_get_device_by_identifier(
        (DOMAIN, config_entry.entry_id), config_entry.entry_id
    )
    assert sorted(d.via_device_id or "" for d in new) == ["", main.id]

    state = hass.states.get(entity_id)
    assert state.state == "ok"
    assert state.attributes["options"] == ["ok", "info", "daily", "critical"]
    assert state.attributes["checks"] == {
        "offline": {
            "answer": "ok",
            "level": None,
            "reason": None,
            "value": None,
            "since": None,
        },
        "signal": {
            "answer": "ok",
            "level": None,
            "reason": None,
            "value": -50.0,
            "since": None,
        },
    }

    house = hass.states.get(HOUSE)
    assert house.state == "ok"
    assert house.attributes["ok"] == 1
    assert house.attributes["unknown"] == 0


async def test_single_gone_waits_and_five_together_are_daily(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """`gone_after` belongs to the incidents only (#46)."""
    freezer.move_to(T0)
    single = _sensor(hass, "wifi_drop_1")
    fine = _sensor(hass, "wifi_fine_1")
    await _setup(hass, config_entry)
    hass.states.async_set(single.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, config_entry, freezer, 10)

    # Away for 10 minutes: the waiting time of `defaults.py` decides alone.
    state = hass.states.get(_health_id(hass, single))
    assert state.state == "ok"
    checks = state.attributes["checks"]
    assert checks["offline"]["answer"] == "ok"
    assert checks["offline"]["reason"] == "waiting"
    # No value: the signal cannot be judged.
    assert checks["signal"]["answer"] == "unknown"
    assert hass.states.get(HOUSE).state == "ok"

    # Five of one radio that vanish together are worth knowing at once.
    together = [_sensor(hass, f"wifi_drop_{n}") for n in range(2, 6)]
    await async_wait_recording_done(hass)
    await _check_at(hass, config_entry, freezer, 11)
    for sensor in together:
        hass.states.async_set(sensor.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, config_entry, freezer, 17)

    for sensor in (single, *together):
        state = hass.states.get(_health_id(hass, sensor))
        assert state.state == "daily"
        assert state.attributes["checks"]["offline"]["reason"] == "gone"
        assert state.attributes["checks"]["offline"]["level"] == "daily"
    assert hass.states.get(_health_id(hass, fine)).state == "ok"

    house = hass.states.get(HOUSE)
    assert house.state == "daily"
    assert house.attributes == house.attributes | {
        "critical": 0,
        "daily": 5,
        "info": 0,
        "ok": 1,
        "unknown": 0,
        "affected": 0,
    }


async def test_weak_is_info_without_an_incident(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_far_1", -80.0)
    coordinator = await _setup(hass, config_entry)
    state = hass.states.get(_health_id(hass, sensor))
    assert state.state == "info"
    assert state.attributes["checks"]["signal"] | {"value": None} == {
        "answer": "problem",
        "level": "info",
        "reason": "weak",
        "value": None,
        "since": None,
    }
    assert state.attributes["checks"]["signal"]["value"] == -80.0
    assert coordinator.incidents.incidents == []


def _weaker_sensor(hass: HomeAssistant, name: str) -> er.RegistryEntry:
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


@pytest.mark.parametrize(("count", "level"), [(1, "info"), (5, "daily")])
async def test_weaker_is_info_and_daily_when_shared(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    count: int,
    level: str,
) -> None:
    freezer.move_to(T0)
    sensors = [_weaker_sensor(hass, f"wifi_weak_{i}") for i in range(count)]
    coordinator = await _setup(hass, config_entry)
    (incident,) = coordinator.incidents.incidents
    assert incident.shared is (count == 5)
    for sensor in sensors:
        state = hass.states.get(_health_id(hass, sensor))
        assert state.state == level
        signal = state.attributes["checks"]["signal"]
        assert signal["reason"] == "weaker"
        assert signal["value"] == -70.0
        assert datetime.fromisoformat(signal["since"]) == T0
    assert hass.states.get(HOUSE).attributes[level] == count


async def test_unknown_for_bthome_and_while_learning(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    new = add_signal_sensor(hass, "wifi_new_1")
    mark_loaded(hass, new)
    hass.states.async_set(new.entity_id, "-50")
    await _setup(hass, config_entry)
    state = hass.states.get(_health_id(hass, new))
    # Offline is ok, but the signal is still learning: ok needs one check.
    assert state.state == "ok"
    assert state.attributes["checks"]["signal"]["answer"] == "unknown"

    # Away: `offline` waits, and the signal still says nothing (#46).
    hass.states.async_set(new.entity_id, STATE_UNAVAILABLE)
    await _check_at(hass, config_entry, freezer, 1)
    state = hass.states.get(_health_id(hass, new))
    assert state.state == "ok"
    assert state.attributes["checks"]["offline"]["reason"] == "waiting"
    assert state.attributes["checks"]["signal"]["answer"] == "unknown"


async def test_new_device_gets_its_sensor_without_a_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    sensor = _sensor(hass, "wifi_new_1")
    await async_wait_recording_done(hass)
    await _check_at(hass, config_entry, freezer, 5)
    entity_id = _health_id(hass, sensor)
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "ok"


async def test_left_out_device_loses_its_sensor(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    kept = _sensor(hass, "wifi_kept_1")
    left = _sensor(hass, "wifi_left_1")
    await _setup(hass, config_entry)
    left_id = _health_id(hass, left)
    assert left_id is not None

    hass.config_entries.async_update_entry(
        config_entry, options={CONF_EXCLUDED_DEVICES: [left.device_id]}
    )
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    assert _health_id(hass, left) is None
    assert hass.states.get(left_id) is None
    assert hass.states.get(_health_id(hass, kept)).state == "ok"


async def test_removed_signal_sensor_loses_the_health_sensor(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_gone_1")
    await _setup(hass, config_entry)
    health = _health_id(hass, sensor)
    er.async_get(hass).async_remove(sensor.entity_id)
    await _check_at(hass, config_entry, freezer, 5)
    assert _health_id(hass, sensor) is None
    assert hass.states.get(health) is None


async def test_disabled_sensor_stays_disabled(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_quiet_1")
    await _setup(hass, config_entry)
    entity_id = _health_id(hass, sensor)
    er.async_get(hass).async_update_entity(
        entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    await _check_at(hass, config_entry, freezer, 5)

    entity = er.async_get(hass).async_get(entity_id)
    assert entity is not None
    assert entity.disabled_by is er.RegistryEntryDisabler.USER
    assert hass.states.get(entity_id) is None
    # Still watched, so still counted.
    assert hass.states.get(HOUSE).attributes["ok"] == 1


async def test_checks_are_not_recorded(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry)
    entity_id = _health_id(hass, sensor)
    assert hass.states.get(entity_id).attributes["checks"]
    await async_wait_recording_done(hass)

    states = await hass.async_add_executor_job(
        get_significant_states, hass, T0 - timedelta(hours=1), None, [entity_id]
    )
    assert states[entity_id]
    for state in states[entity_id]:
        assert "checks" not in state.attributes


async def test_no_state_write_without_a_change(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry)
    watched = {_health_id(hass, sensor), HOUSE}
    writes: list[str] = []

    @callback
    def _ours(data) -> bool:
        return data["entity_id"] in watched

    @callback
    def _written(event: Event) -> None:
        writes.append(event.data["entity_id"])

    for event_type in ("state_changed", EVENT_STATE_REPORTED):
        hass.bus.async_listen(event_type, _written, event_filter=_ours)
    await _check_at(hass, config_entry, freezer, 5)
    await _check_at(hass, config_entry, freezer, 10)
    assert writes == []

    # Ten new values within the hour: the answer stays, nothing is written
    # (#61).
    for n in range(10):
        hass.states.async_set(sensor.entity_id, str(-51 - n % 2))
        await _check_at(hass, config_entry, freezer, 15 + 4 * n)
    assert writes == []
    assert (
        hass.states.get(_health_id(hass, sensor)).attributes["checks"]["signal"][
            "value"
        ]
        == -50.0
    )

    # An hour after the last write, the value is written, once.
    hass.states.async_set(sensor.entity_id, "-53")
    await _check_at(hass, config_entry, freezer, 65)
    await _check_at(hass, config_entry, freezer, 70)
    # The value is an attribute of the device; the house did not change.
    assert writes == [_health_id(hass, sensor)]
    assert (
        hass.states.get(_health_id(hass, sensor)).attributes["checks"]["signal"][
            "value"
        ]
        == -53.0
    )


async def test_a_new_answer_is_written_at_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    sensor = _sensor(hass, "wifi_drop_1")
    await _setup(hass, config_entry)
    entity_id = _health_id(hass, sensor)
    hass.states.async_set(sensor.entity_id, "-51")
    await _check_at(hass, config_entry, freezer, 5)
    assert hass.states.get(entity_id).attributes["checks"]["signal"]["value"] == -50.0

    # No value is no answer: written at once, with the current values.
    hass.states.async_set(sensor.entity_id, "unknown")
    await _check_at(hass, config_entry, freezer, 10)
    signal = hass.states.get(entity_id).attributes["checks"]["signal"]
    assert signal["answer"] == "unknown"
    assert signal["value"] is None
