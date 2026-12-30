"""Shared pytest fixtures.

``enable_custom_integrations`` (autouse) makes every test that requests the
``hass`` fixture load the custom component from the repo tree. Tests that
do not use ``hass`` (pure-Python and metadata tests) are unaffected.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wireless_baseline.const import DOMAIN

from .helpers import FakeBluetooth


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """Load custom_components/ from this repo in every hass test.

    The integration depends on the recorder. ``recorder_mock`` has to be set up
    before ``hass``, so it comes first here.
    """
    return


@pytest.fixture
def bluetooth(hass) -> Iterator[FakeBluetooth]:
    """A loaded Bluetooth integration whose scanners the test controls.

    The real one cannot be imported here: its requirements are not installed.
    """
    fake = FakeBluetooth()
    hass.config.components.add("bluetooth")
    with patch.dict(sys.modules, {"homeassistant.components.bluetooth": fake}):
        yield fake
    hass.config.components.remove("bluetooth")


@pytest.fixture
def config_entry(hass) -> MockConfigEntry:
    """A config entry as the config flow creates it, added but not set up."""
    entry = MockConfigEntry(domain=DOMAIN, title="Wireless Baseline", data={})
    entry.add_to_hass(hass)
    return entry
