"""Registry and statistics helpers shared by the integration tests."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

# Locally administered addresses; the device number fills the last 16 bits.
WIFI = (dr.CONNECTION_NETWORK_MAC, "02:00:00:00:{:02x}:{:02x}")
BLUETOOTH = (dr.CONNECTION_BLUETOOTH, "02:00:00:01:{:02x}:{:02x}")

_counter = iter(range(1, 100_000))


def add_signal_sensor(
    hass: HomeAssistant,
    name: str,
    *,
    platform: str = "shelly",
    connection: tuple[str, str] | None = WIFI,
    unit: str = "dBm",
    device_class: str | None = "signal_strength",
    state_class: str | None = "measurement",
    disabled_by: er.RegistryEntryDisabler | None = None,
    device_name: str | None = None,
) -> er.RegistryEntry:
    """A device with one sensor, registered the way an integration does."""
    n = next(_counter)
    source = MockConfigEntry(domain=platform)
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id,
        identifiers={(platform, f"device_{n}")},
        connections=(
            set()
            if connection is None
            else {(connection[0], connection[1].format(n // 256 % 256, n % 256))}
        ),
        name=device_name or name,
    )
    return er.async_get(hass).async_get_or_create(
        "sensor",
        platform,
        f"{name}_{n}",
        suggested_object_id=name,
        config_entry=source,
        device_id=device.id,
        original_device_class=device_class,
        unit_of_measurement=unit,
        capabilities=None if state_class is None else {"state_class": state_class},
        disabled_by=disabled_by,
    )


def mark_loaded(
    hass: HomeAssistant,
    sensor: er.RegistryEntry,
    state: ConfigEntryState = ConfigEntryState.LOADED,
) -> None:
    """Set the state of the integration the sensor comes from."""
    source = hass.config_entries.async_get_entry(sensor.config_entry_id)
    assert isinstance(source, MockConfigEntry)
    source.mock_state(hass, state)


def import_means(
    hass: HomeAssistant, entity_id: str, rows: list[tuple[datetime, float]]
) -> None:
    """Hourly means as the recorder keeps them for a `measurement` sensor."""
    async_import_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.ARITHMETIC,
            "has_sum": False,
            "name": None,
            "source": "recorder",
            "statistic_id": entity_id,
            "unit_class": None,
            "unit_of_measurement": "dBm",
        },
        [{"start": start, "mean": v, "min": v, "max": v} for start, v in rows],
    )
