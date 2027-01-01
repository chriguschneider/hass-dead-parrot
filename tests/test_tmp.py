from datetime import timedelta

from .test_switch_off_and_on import _at, _critical_lock, _restart, _said
from .test_switch_off_and_on import _unmark_sources  # noqa: F401


async def test_plain(hass, config_entry, freezer):
    phone, lock = await _critical_lock(hass, config_entry, freezer)
    said = _said(phone)
    await _restart(hass, config_entry, freezer, timedelta(hours=30))
    await _at(hass, freezer, timedelta(hours=30, minutes=11))
    await _at(hass, freezer, timedelta(hours=30, minutes=30))
    assert _said(phone) == said
