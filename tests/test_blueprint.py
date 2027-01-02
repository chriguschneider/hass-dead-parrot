"""The blueprint of ADR-0013 section 8 installs what Dead Parrot hands out and
nothing else (#131). It is loaded with Home Assistant's own blueprint code;
`dead_parrot.take_update` and `update.install` are mocked."""

from __future__ import annotations

import asyncio
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "blueprints" / "automation" / "dead_parrot" / "install_updates.yaml"
SENSOR = "sensor.dead_parrot_next_update"
ENTITY = "update.garden_sensor_firmware"
ANSWER = {
    "entity_id": ENTITY,
    "device_id": "0123456789abcdef0123456789abcdef",
    "name": "Garden sensor",
    "installed_version": "1.0",
    "latest_version": "1.1",
    "reason": None,
}
NOTHING = dict.fromkeys(ANSWER) | {"reason": "nothing_due"}


@pytest.fixture(autouse=True)
async def _turn_off_automations(hass: HomeAssistant):
    """The time trigger would otherwise outlive the test as a lingering timer."""
    yield
    if hass.services.has_service("automation", "turn_off"):
        await hass.services.async_call(
            "automation", "turn_off", {"entity_id": "all"}, blocking=True
        )


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, 4, hour, minute, tzinfo=dt_util.get_default_time_zone())


def _copy(config: str) -> None:
    target = Path(config) / "blueprints" / "automation" / "dead_parrot"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy(SOURCE, target)


class _Calls:
    """Mocks of the two actions, and what they were called with."""

    def __init__(self, hass: HomeAssistant, answer: dict[str, Any]) -> None:
        self.taken = 0
        self.installed: list[Any] = []
        self.release = asyncio.Event()
        self.block = False

        async def take(call: ServiceCall) -> dict[str, Any]:
            self.taken += 1
            return answer

        async def install(call: ServiceCall) -> None:
            self.installed.append(call.data["entity_id"])
            if self.block:
                await self.release.wait()

        hass.services.async_register(
            "dead_parrot", "take_update", take, supports_response=SupportsResponse.ONLY
        )
        hass.services.async_register("update", "install", install)


async def _setup(
    hass: HomeAssistant, state: str = "due", answer: dict[str, Any] | None = None
) -> _Calls:
    await hass.config.async_set_time_zone("UTC")
    await hass.async_add_executor_job(_copy, hass.config.config_dir)
    calls = _Calls(hass, ANSWER if answer is None else answer)
    hass.states.async_set(SENSOR, state)
    assert await async_setup_component(
        hass,
        "automation",
        {"automation": {"use_blueprint": {"path": "dead_parrot/install_updates.yaml"}}},
    )
    await hass.async_block_till_done()
    return calls


async def _tick(
    hass: HomeAssistant, freezer: Any, when: datetime, running: bool = False
) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    if running:
        # block_till_done would wait for the install that is meant to run on.
        for _ in range(20):
            await asyncio.sleep(0)
    else:
        await hass.async_block_till_done()


def test_blueprint_is_not_inside_the_integration() -> None:
    # Home Assistant copies only the blueprints of its own integrations.
    assert SOURCE.is_file()
    assert not (ROOT / "custom_components" / "dead_parrot" / "blueprints").exists()


async def test_loads_without_inputs_and_is_on(hass: HomeAssistant) -> None:
    await _setup(hass)
    states = hass.states.async_all("automation")
    assert len(states) == 1
    assert states[0].state == "on"


async def test_installs_the_entity_of_the_answer(
    hass: HomeAssistant, freezer: Any
) -> None:
    calls = await _setup(hass)
    await _tick(hass, freezer, _at(10, 0))
    assert calls.taken == 1
    assert calls.installed == [[ENTITY]]


async def test_nothing_outside_the_time_window(
    hass: HomeAssistant, freezer: Any
) -> None:
    calls = await _setup(hass)
    for when in (_at(8, 55), _at(21, 5), _at(3, 0)):
        await _tick(hass, freezer, when)
    assert calls.taken == 0
    assert calls.installed == []


@pytest.mark.parametrize(
    "state", ["idle", "waiting", "running", "stopped", "unknown", "unavailable"]
)
async def test_nothing_while_the_sensor_is_not_due(
    hass: HomeAssistant, freezer: Any, state: str
) -> None:
    calls = await _setup(hass, state)
    await _tick(hass, freezer, _at(10, 0))
    assert calls.taken == 0
    assert calls.installed == []


async def test_nothing_when_the_answer_is_null(
    hass: HomeAssistant, freezer: Any
) -> None:
    calls = await _setup(hass, answer=NOTHING)
    await _tick(hass, freezer, _at(10, 0))
    assert calls.taken == 1
    assert calls.installed == []


async def test_no_second_install_while_one_runs(
    hass: HomeAssistant, freezer: Any
) -> None:
    calls = await _setup(hass)
    calls.block = True
    for minute in (0, 5, 10):
        await _tick(hass, freezer, _at(10, minute), running=True)
    assert len(calls.installed) == 1
    assert calls.taken == 1
    calls.release.set()
    await hass.async_block_till_done()


async def test_after_a_failure_nothing_is_installed(
    hass: HomeAssistant, freezer: Any
) -> None:
    calls = await _setup(hass)
    await _tick(hass, freezer, _at(10, 0))
    assert len(calls.installed) == 1
    # Dead Parrot stops the queue: the sensor leaves `due` until it says so.
    hass.states.async_set(SENSOR, "stopped", {"reason": "failed"})
    for step in range(1, 6):
        await _tick(hass, freezer, _at(10, 0) + timedelta(minutes=5 * step))
    assert calls.taken == 1
    assert len(calls.installed) == 1
    hass.states.async_set(SENSOR, "due")
    await _tick(hass, freezer, _at(11, 0))
    assert len(calls.installed) == 2
