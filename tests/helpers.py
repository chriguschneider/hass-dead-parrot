"""Registry and statistics helpers shared by the integration tests."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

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
    translation_key: str | None = None,
    identifier: str | None = None,
) -> er.RegistryEntry:
    """A device with one sensor, registered the way an integration does."""
    n = next(_counter)
    source = MockConfigEntry(domain=platform)
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id,
        identifiers={(platform, identifier or f"device_{n}")},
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
        translation_key=translation_key,
    )


def add_device(
    hass: HomeAssistant,
    integration: str,
    entities: tuple[tuple[str, str | None] | tuple[str, str | None, str], ...] = (
        ("sensor", None),
    ),
    *,
    mac: str | None = None,
    source: MockConfigEntry | None = None,
    disabled_by: dr.DeviceEntryDisabler | None = None,
    entry_type: dr.DeviceEntryType | None = None,
    state: str | None = "on",
) -> dr.DeviceEntry:
    """A device of `integration` with entities `(domain, translation key)`,
    or `(domain, translation key, device class)`.

    Every entity gets `state`, None for none.
    """
    n = next(_counter)
    if source is None:
        source = MockConfigEntry(domain=integration)
        source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id,
        identifiers={(integration, f"device_{n}")},
        connections=set() if mac is None else {(dr.CONNECTION_NETWORK_MAC, mac)},
        name=f"Test device {n}",
        disabled_by=disabled_by,
        entry_type=entry_type,
    )
    ent_reg = er.async_get(hass)
    for i, (domain, key, *device_class) in enumerate(entities):
        entity = ent_reg.async_get_or_create(
            domain,
            integration,
            f"device_{n}_{i}",
            suggested_object_id=f"test_{n}_{i}",
            config_entry=source,
            device_id=device.id,
            translation_key=key,
            original_device_class=device_class[0] if device_class else None,
        )
        if state is not None:
            hass.states.async_set(entity.entity_id, state)
    return device


def device_entities(hass: HomeAssistant, device: dr.DeviceEntry) -> list[str]:
    """Entity ids of the device's own integration."""
    return sorted(
        e.entity_id
        for e in er.async_entries_for_device(er.async_get(hass), device.id)
        if e.config_entry_id == device.config_entry_id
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


class FakeBluetooth:
    """Stands in for `homeassistant.components.bluetooth`: what scanners hear.

    `heard` maps an address to the RSSI of each scanner that hears it now.
    """

    def __init__(self) -> None:
        self.heard: dict[str, list[int]] = {}

    def async_scanner_devices_by_address(
        self, hass: HomeAssistant, address: str, connectable: bool = True
    ) -> list[SimpleNamespace]:
        assert connectable is False
        return [
            SimpleNamespace(advertisement=SimpleNamespace(rssi=rssi))
            for rssi in self.heard.get(address, ())
        ]


def bluetooth_address(hass: HomeAssistant, sensor: er.RegistryEntry) -> str:
    """The address the Bluetooth manager knows the sensor's device by."""
    device = dr.async_get(hass).async_get(sensor.device_id)
    assert device is not None
    return next(v for k, v in device.connections if k == dr.CONNECTION_BLUETOOTH)


def import_means(
    hass: HomeAssistant,
    entity_id: str,
    rows: list[tuple[datetime, float]],
    unit: str = "dBm",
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
            "unit_of_measurement": unit,
        },
        [{"start": start, "mean": v, "min": v, "max": v} for start, v in rows],
    )
