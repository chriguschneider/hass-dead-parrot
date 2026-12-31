"""Entity ids do not depend on the language of Home Assistant (#62).

Home Assistant builds an id from the translated name; the guides, the example
dashboard and the card name the English ones.
"""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot.const import DOMAIN

from .helpers import add_signal_sensor, mark_loaded

NAMES = {
    "de": ("Vorfälle", "Zustand", "Vorfall", "Alle akzeptieren"),
    "en": ("Incidents", "Health", "Incident", "Accept all"),
}


@pytest.fixture(autouse=True)
async def _unmark_sources(hass: HomeAssistant):
    """Sources marked as loaded would be unloaded at teardown."""
    yield
    for entry in hass.config_entries.async_entries():
        if entry.domain != DOMAIN and entry.state is ConfigEntryState.LOADED:
            entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


@pytest.mark.parametrize("language", ["de", "en"])
async def test_english_ids_in_every_language(
    hass: HomeAssistant, config_entry: MockConfigEntry, language: str
) -> None:
    hass.config.language = language
    sensor = add_signal_sensor(hass, "garden_sensor")
    mark_loaded(hass, sensor)
    hass.states.async_set(sensor.entity_id, "-50")
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    ids = (
        "sensor.dead_parrot_incidents",
        "sensor.dead_parrot_health",
        "event.dead_parrot_incident",
        "button.dead_parrot_accept_all",
    )
    # The shown names stay translated.
    for entity_id, name in zip(ids, NAMES[language], strict=True):
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert state.name == f"Dead Parrot {name}"

    health = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{sensor.device_id}_health"
    )
    assert health == "sensor.garden_sensor_health"
    assert hass.states.get(health).name.endswith(NAMES[language][1])
