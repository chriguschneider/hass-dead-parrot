"""*Updates* on the device page of a group and of a device (#128, ADR-0013
section 1).

Time is frozen; the clock is moved to run what is due.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

import pytest
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot.const import DOMAIN

from .helpers import add_device
from .test_devices import T0, _at, _loaded, _setup, _unmark_sources  # noqa: F401
from .test_rollout import _device, _rollout


def _entity(hass: HomeAssistant, platform: str, unique_id: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)


def _select(hass: HomeAssistant, device: dr.DeviceEntry) -> str | None:
    return _entity(hass, "select", f"{device.id}_updates")


def _group_of(config_entry: MockConfigEntry, device: dr.DeviceEntry) -> str:
    group_id = config_entry.runtime_data.coordinator.devices.group_id(device.id)
    assert group_id is not None
    return group_id


def _group_select(hass: HomeAssistant, group_id: str) -> str | None:
    return _entity(hass, "select", f"{group_id}-group-updates")


def _group_number(hass: HomeAssistant, group_id: str) -> str | None:
    return _entity(hass, "number", f"{group_id}-group-update_waiting_time")


async def _choose(
    hass: HomeAssistant,
    entity_id: str,
    option: str,
    context: Context | None = None,
) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id, "option": option},
        blocking=True,
        context=context,
    )
    await hass.async_block_till_done()


async def test_only_a_device_that_can_be_automatic_has_the_select(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    dev_reg = dr.async_get(hass)
    plain, _ = _device(hass, "zwave_js")
    lock, _ = _device(hass, "zwave_js", extra=(("lock", None),))
    bridge, _ = _device(hass, "zwave_js")
    behind = add_device(hass, "zwave_js", (("sensor", None),))
    dev_reg.async_update_device(behind.id, via_device_id=bridge.id)
    network = add_device(
        hass, "unifi", (("sensor", "device_state"), ("update", None)), state="online"
    )
    _loaded(hass, network)
    await _setup(hass, config_entry)

    assert _select(hass, plain) is not None
    for device in (lock, bridge, network):
        assert _select(hass, device) is None
    state = hass.states.get(_select(hass, plain))
    assert state.state == "default_manual"
    assert state.attributes["options"] == ["default_manual", "automatic", "manual"]
    assert state.attributes["wait"] == 7

    zwave = _group_of(config_entry, plain)
    assert _group_select(hass, zwave) is not None
    assert _group_number(hass, zwave) is not None
    # No device of the group `network` can be automatic: neither control.
    other = _group_of(config_entry, network)
    assert other != zwave
    assert _group_select(hass, other) is None
    assert _group_number(hass, other) is None


async def test_the_page_of_a_group_says_what_can_be_chosen(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#246: the groups of the tab *Setup* say what applies and why not."""
    from custom_components.dead_parrot import websocket

    freezer.move_to(T0)
    plain, _ = _device(hass, "zwave_js")
    lock, _ = _device(hass, "zwave_js", extra=(("lock", None),))
    network = add_device(
        hass, "unifi", (("sensor", "device_state"), ("update", None)), state="online"
    )
    _loaded(hass, network)
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator

    def by_id() -> dict[str, dict]:
        found = websocket._groups(hass, coordinator, "en")
        return {g["group_id"]: g["updates"] for g in found}

    zwave = _group_of(config_entry, plain)
    locks = _group_of(config_entry, lock)
    other = _group_of(config_entry, network)
    found = by_id()
    assert found[zwave] == {
        "can": True,
        "install": "manual",
        "install_set": False,
        "wait": 7,
        "wait_set": False,
        "waits": [0, 1, 3, 7, 14, 30, 60],
        "default": {"install": "manual", "wait": 7},
    }
    assert found[locks] == {"can": False, "why": "kind"}
    assert found[other]["can"] is False
    # Every group that is not in the table of update entities says `none`.
    assert all(u["can"] or u["why"] for u in found.values())

    await hass.services.async_call(
        DOMAIN,
        "set_check",
        {"check": "update", "group_id": zwave, "install": "automatic", "wait": 5},
        blocking=True,
    )
    changed = by_id()[zwave]
    assert changed["install"] == "automatic"
    assert changed["install_set"] is True
    assert changed["wait"] == 5
    assert changed["waits"] == [0, 1, 3, 5, 7, 14, 30, 60]

    await hass.services.async_call(
        DOMAIN,
        "reset_check",
        {"check": "update", "group_id": zwave, "fields": ["install", "wait"]},
        blocking=True,
    )
    assert by_id()[zwave]["install"] == "manual"
    assert by_id()[zwave]["install_set"] is False


async def test_device_page_and_action_show_the_same(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    entity = _select(hass, device)
    settings = config_entry.runtime_data.coordinator.devices

    await _choose(hass, entity, "automatic")
    assert hass.states.get(entity).state == "automatic"
    await hass.services.async_call(
        DOMAIN,
        "get_updates",
        {},
        blocking=True,
        return_response=True,
    )

    # The action changes what the page shows.
    await hass.services.async_call(
        DOMAIN,
        "set_check",
        {"check": "update", "device_id": device.id, "install": "manual", "wait": 3},
        blocking=True,
    )
    await hass.async_block_till_done()
    state = hass.states.get(entity)
    assert state.state == "manual"
    assert state.attributes["wait"] == 3

    # The default option takes back `install`, the waiting time stays.
    await _choose(hass, entity, "default_manual")
    state = hass.states.get(entity)
    assert state.state == "default_manual"
    assert state.attributes["wait"] == 3
    setting = next(
        s for k, s in settings.settings.checks.items() if k.check == "update"
    )
    assert (setting.install, setting.wait) == (None, 3)

    await hass.services.async_call(
        DOMAIN,
        "set_check",
        {"check": "update", "device_id": device.id, "install": "automatic"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity).state == "automatic"


async def test_a_change_on_a_group_changes_the_default_of_its_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    first, _ = _device(hass, "zwave_js")
    second, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    group_id = _group_of(config_entry, first)
    group = _group_select(hass, group_id)
    number = _group_number(hass, group_id)
    assert hass.states.get(group).state == "default_manual"
    assert hass.states.get(number).state == "7"

    await _choose(hass, group, "automatic")
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": number, "value": 0},
        blocking=True,
    )
    await hass.async_block_till_done()
    for device in (first, second):
        state = hass.states.get(_select(hass, device))
        assert state.state == "default_automatic"
        assert state.attributes["options"][0] == "default_automatic"
        assert state.attributes["wait"] == 0
    # The device differs.
    await _choose(hass, _select(hass, second), "manual")
    assert hass.states.get(_select(hass, first)).state == "default_automatic"
    assert hass.states.get(_select(hass, second)).state == "manual"

    # The default takes back `install` and `wait` of the group.
    await _choose(hass, group, "default_manual")
    assert hass.states.get(group).state == "default_manual"
    assert hass.states.get(number).state == "7"
    assert hass.states.get(_select(hass, first)).state == "default_manual"

    with pytest.raises(Exception, match="whole number"):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": number, "value": 1.5},
            blocking=True,
        )


async def test_the_select_goes_with_a_valve_and_comes_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    device, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    entity = _select(hass, device)
    await _choose(hass, entity, "automatic")
    setting = config_entry.runtime_data.coordinator.devices.settings

    ent_reg = er.async_get(hass)
    valve = ent_reg.async_get_or_create(
        "valve",
        "zwave_js",
        "water",
        config_entry=hass.config_entries.async_get_entry(device.config_entry_id),
        device_id=device.id,
    )
    await _at(hass, freezer, timedelta(minutes=1))
    assert _select(hass, device) is None
    assert hass.states.get(entity) is None
    # The setting stays stored and has no effect meanwhile.
    assert config_entry.runtime_data.coordinator.devices.settings is setting
    assert any(
        k.check == "update" and s.install == "automatic"
        for k, s in setting.checks.items()
    )
    plan = _rollout(hass, config_entry).plan()
    assert not plan.ordered
    assert not plan.waiting

    ent_reg.async_remove(valve.entity_id)
    await _at(hass, freezer, timedelta(minutes=2))
    entity = _select(hass, device)
    assert entity is not None
    assert hass.states.get(entity).state == "automatic"


async def test_the_controls_of_a_group_come_with_its_first_device_and_go_with_the_last(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    first, _ = _device(hass, "zwave_js")
    second, _ = _device(hass, "zwave_js", extra=(("lock", None),))
    await _setup(hass, config_entry)
    group_id = _group_of(config_entry, first)
    assert _group_select(hass, group_id) is not None

    ent_reg = er.async_get(hass)
    lock_entry = config_entry.runtime_data.coordinator.hass.config_entries
    valve = ent_reg.async_get_or_create(
        "valve",
        "zwave_js",
        "water",
        config_entry=lock_entry.async_get_entry(first.config_entry_id),
        device_id=first.id,
    )
    await _at(hass, freezer, timedelta(minutes=1))
    assert _select(hass, first) is None
    assert _group_select(hass, group_id) is None
    assert _group_number(hass, group_id) is None

    ent_reg.async_remove(valve.entity_id)
    await _at(hass, freezer, timedelta(minutes=2))
    assert _group_select(hass, group_id) is not None
    assert _group_number(hass, group_id) is not None
    assert _select(hass, second) is None


async def test_the_controls_of_a_group_without_a_device_go_after_a_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    """#249: what an earlier run left in the registry is removed too."""
    freezer.move_to(T0)
    first, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    group_id = _group_of(config_entry, first)
    assert _group_select(hass, group_id) is not None

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    valve = ent_reg.async_get_or_create(
        "valve",
        "zwave_js",
        "water",
        config_entry=hass.config_entries.async_get_entry(first.config_entry_id),
        device_id=first.id,
    )
    await _setup(hass, config_entry)
    await _at(hass, freezer, timedelta(minutes=1))
    assert _group_select(hass, group_id) is None
    assert _group_number(hass, group_id) is None

    ent_reg.async_remove(valve.entity_id)
    await _at(hass, freezer, timedelta(minutes=2))
    assert _group_select(hass, group_id) is not None
    assert _group_number(hass, group_id) is not None


async def test_a_change_does_not_reload_the_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    freezer.move_to(T0)
    device, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    reloads: list[str] = []

    async def _reload(entry_id: str) -> None:
        reloads.append(entry_id)

    monkeypatch.setattr(hass.config_entries, "async_reload", _reload)
    group = _group_select(hass, _group_of(config_entry, device))
    await _choose(hass, _select(hass, device), "automatic")
    await _choose(hass, group, "automatic")
    await hass.services.async_call(
        "number",
        "set_value",
        {
            "entity_id": _group_number(hass, _group_of(config_entry, device)),
            "value": 2,
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert reloads == []


async def test_only_an_administrator_may_change_it(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_read_only_user,
    hass_admin_user,
) -> None:
    freezer.move_to(T0)
    device, _ = _device(hass, "zwave_js")
    await _setup(hass, config_entry)
    group_id = _group_of(config_entry, device)
    read_only = Context(user_id=hass_read_only_user.id)
    for entity in (_select(hass, device), _group_select(hass, group_id)):
        with pytest.raises(Unauthorized):
            await _choose(hass, entity, "automatic", read_only)
        assert hass.states.get(entity).state == "default_manual"
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": _group_number(hass, group_id), "value": 3},
            blocking=True,
            context=read_only,
        )
    assert hass.states.get(_group_number(hass, group_id)).state == "7"
    await _choose(
        hass,
        _select(hass, device),
        "automatic",
        Context(user_id=hass_admin_user.id),
    )
    assert hass.states.get(_select(hass, device)).state == "automatic"
    for entity in (_select(hass, device), _group_select(hass, group_id)):
        assert er.async_get(hass).async_get(entity).entity_category == "config"


DEVICES = 200


async def test_each_entity_is_written_once_with_many_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    devices = [_device(hass, "zwave_js")[0] for _ in range(DEVICES)]
    writes: Counter[str] = Counter()

    @callback
    def _written(event: Event) -> None:
        writes[event.data["entity_id"]] += 1

    hass.bus.async_listen("state_changed", _written)
    await _setup(hass, config_entry)
    group_id = _group_of(config_entry, devices[0])
    for entity in (
        *(_select(hass, d) for d in devices),
        _group_select(hass, group_id),
        _group_number(hass, group_id),
    ):
        assert entity is not None
        assert writes[entity] == 1

    # A change in one device writes that device only, and a change of the
    # group the default options of all of them, once each.
    writes.clear()
    await _choose(hass, _select(hass, devices[0]), "automatic")
    assert sum(writes[_select(hass, d)] for d in devices) == 1
    writes.clear()
    await _choose(hass, _group_select(hass, group_id), "automatic")
    for device in devices:
        assert writes[_select(hass, device)] == 1
    assert writes[_group_select(hass, group_id)] == 1
