"""`set_check` with a waiting time alone on a device whose level comes from
its group (#119): accepted as the device takes the level of its group, still
refused without a level on the sensor, the device, its group or all."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .helpers import add_device
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    T0,
    _loaded,
    _offline,
    _setup,
    _unmark_sources,
)
from .test_groups import _choose_group
from .test_offline_after import _number
from .test_offline_library import AWAY, _entry, _of_model, entries  # noqa: F401
from .test_own_groups import _add, _own
from .test_set_check import _call

TV = ("media_player", None)


async def _refused(hass: HomeAssistant, **data) -> None:
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "set_check", check="offline", **data)
    assert err.value.translation_key == "needs_level"


async def test_a_waiting_time_alone_in_an_automatic_group(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    tv = _loaded(hass, add_device(hass, "cast", (TV,)))
    await _setup(hass, config_entry)
    # Often off is not checked: no level anywhere.
    await _refused(hass, device_id=tv.id, after=30)

    await _choose_group(hass, "often_off", "daily")
    await _call(hass, "set_check", check="offline", device_id=tv.id, after=30)
    assert _number(hass, tv).state == "30"
    assert _offline(hass, tv)["adjusted"] is True

    # The group back to its default: the device has no level again, so a
    # new waiting time alone is refused once more.
    await _call(hass, "reset_check", check="offline", device_id=tv.id)
    await _choose_group(hass, "often_off", "default_off")
    await _refused(hass, device_id=tv.id, after=30)
    # A level for all devices is a level too.
    await _call(hass, "set_check", check="offline", level="info")
    await _call(hass, "set_check", check="offline", device_id=tv.id, after=30)
    assert _number(hass, tv).state == "30"


async def test_a_waiting_time_alone_in_a_group_of_ones_own(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    entries,  # noqa: F811  (the fixture imported above)
) -> None:
    freezer.move_to(T0)
    # A device the library switches off (#103): a waiting time alone does
    # not switch it on.
    entries(_entry(AWAY, level="off"))
    away = _of_model(hass, AWAY)
    tv = _loaded(hass, add_device(hass, "cast", (TV,)))
    await _setup(hass, config_entry)
    await _refused(hass, device_id=away.id, after=30)

    await _add(hass, config_entry, "Garden", [away.id, tv.id], "info")
    await _call(hass, "set_check", check="offline", device_id=away.id, after=30)
    assert _number(hass, away).state == "30"
    # The TV goes by the group of one's own, not by Often off.
    await _call(hass, "set_check", check="offline", device_id=tv.id, after=45)
    assert _number(hass, tv).state == "45"

    # Without a setting a group of one's own is as Other devices, daily
    # after 12 hours: the library's off still needs a level.
    await _add(hass, config_entry, "Porch", [away.id, tv.id])
    assert list(_own(config_entry)["Porch"].data["devices"]) == [away.id, tv.id]
    await _call(hass, "reset_check", check="offline", device_id=away.id)
    await _call(hass, "reset_check", check="offline", device_id=tv.id)
    await _refused(hass, device_id=away.id, after=30)
    await _call(hass, "set_check", check="offline", device_id=tv.id, after=30)
    assert _number(hass, tv).state == "30"
