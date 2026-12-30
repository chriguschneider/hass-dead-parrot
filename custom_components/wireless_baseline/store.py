"""Open incidents and accepted moments in `.storage/wireless_baseline`.

Nothing else is stored: levels come from long-term statistics (ADR-0002).
Devices are keyed by entity registry id, so a rename keeps them.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from . import incidents
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
# Several changes in one check, or a few checks in a row, make one write.
SAVE_DELAY = 10


class IncidentStore:
    """Load and save the incident state and accepted moments."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)

    async def async_load(self) -> tuple[incidents.State, dict[str, datetime]]:
        """The stored state; anything unreadable gives an empty one."""
        try:
            data = await self._store.async_load()
        except (
            HomeAssistantError,
            NotImplementedError,
            KeyError,
            TypeError,
            ValueError,
        ) as err:
            # A JSON syntax error is handled by Store itself (it keeps the file
            # aside and returns None); this is for anything else.
            _LOGGER.warning("Stored incidents are unreadable, starting empty: %s", err)
            return incidents.State(), {}
        if not isinstance(data, dict):
            return incidents.State(), {}
        return incidents.from_json(data.get("incidents")), _accepted_from_json(
            data.get("accepted")
        )

    @callback
    def async_delay_save(
        self, state: incidents.State, accepted: dict[str, datetime]
    ) -> None:
        """Save a little later; Store also writes a pending save at stop."""
        data = _to_json(state, accepted)
        self._store.async_delay_save(lambda: data, SAVE_DELAY)

    async def async_save(
        self, state: incidents.State, accepted: dict[str, datetime]
    ) -> None:
        """Save now, replacing a pending delayed save."""
        await self._store.async_save(_to_json(state, accepted))

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()


def _to_json(state: incidents.State, accepted: dict[str, datetime]) -> dict[str, Any]:
    return {
        "incidents": incidents.to_json(state),
        "accepted": {d: t.isoformat() for d, t in accepted.items()},
    }


def _accepted_from_json(data: Any) -> dict[str, datetime]:
    if not isinstance(data, dict):
        return {}
    accepted: dict[str, datetime] = {}
    for device, value in data.items():
        try:
            moment = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            moment = None
        if moment is None or moment.tzinfo is None:
            _LOGGER.warning("Dropping an unreadable accepted moment")
            continue
        accepted[str(device)] = moment
    return accepted
