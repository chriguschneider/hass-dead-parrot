"""The actions the page needs and an automation can use too (ADR-0014
section 9, #145): `mute` and `unmute` for several devices, `reset_check`
with `fields`, `answer_battery_change`, and `set_messages` (#155)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dead_parrot import questions, settings
from custom_components.dead_parrot.const import (
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_LANGUAGE,
    CONF_RADIOS_OFF,
    CONF_SAY_WHEN_OVER,
    CONF_SHARED_MIN_DEVICES,
    CONF_SUMMARY_TIME,
    CONF_TARGETS,
    CONF_URGENT_BREAKS_THROUGH,
    DOMAIN,
)
from custom_components.dead_parrot.settings import DEVICE, GROUP, Key, Setting

from .helpers import add_device
from .test_battery_changes import (
    NO,
    RUN,
    YES,
    _at,
    _history,
    _press,
    _utc,  # noqa: F401  (a fixture)
)
from .test_battery_changes import _setup as _setup_at_run
from .test_battery_page import REPLACED, _state, _with_battery
from .test_battery_questions_on_phone import (
    PHONE,
    _asked,
    _cleared,
    _id_of,
    _phone,
    _tap,
    _targets,
)
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    MAC,
    T0,
    _loaded,
    _setup,
    _unmark_sources,
)

LIGHT = ("light", None)
SENSOR = ("sensor", None)


async def _call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, service, data, blocking=True)


def _counted(coordinator: Any) -> list[None]:
    """Every recompute of the house from now on."""
    calls: list[None] = []
    recompute = coordinator.async_recompute_now

    def _count(*args: Any, **kwargs: Any) -> Any:
        calls.append(None)
        return recompute(*args, **kwargs)

    coordinator.async_recompute_now = _count
    return calls


# --- mute and unmute ----------------------------------------------------------


async def test_three_devices_muted_with_one_check(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    devices = [_with_battery(hass) for _ in range(4)]
    coordinator = await _setup(hass, config_entry)
    found = coordinator.devices.settings

    await _call(
        hass, "mute", device_id=[d.id for d in devices[:3]], check="battery"
    )
    assert found.mutes == {(d.id, "battery"): settings.FOREVER for d in devices[:3]}

    # One device as before, as a text.
    await _call(hass, "mute", device_id=devices[3].id, check="offline")
    assert found.mutes[(devices[3].id, "offline")] == settings.FOREVER
    assert len(found.mutes) == 4

    # Unmuted in one go, the other check stays.
    await _call(
        hass, "unmute", device_id=[d.id for d in devices[:3]], check="battery"
    )
    assert found.mutes == {(devices[3].id, "offline"): settings.FOREVER}
    await _call(hass, "unmute", device_id=[devices[3].id, "gone"])
    assert found.mutes == {}


@pytest.mark.parametrize(
    ("check", "key", "placeholders"),
    [
        (None, "unknown_device", {"device_id": "nope"}),
        ("battery", "check_not_on_device", None),
    ],
)
async def test_one_wrong_device_mutes_nothing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    check: str | None,
    key: str,
    placeholders: dict[str, str] | None,
) -> None:
    freezer.move_to(T0)
    garden = _with_battery(hass)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    coordinator = await _setup(hass, config_entry)
    calls = _counted(coordinator)
    # The wrong one last: the ones before it are not muted either.
    wrong = "nope" if check is None else lamp.id
    data: dict[str, Any] = {"device_id": [garden.id, wrong]}
    if check is not None:
        data["check"] = check

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "mute", data, blocking=True)
    assert err.value.translation_key == key
    expected = placeholders or {"device_id": lamp.id, "check": "battery"}
    assert err.value.translation_placeholders == expected
    assert coordinator.devices.settings.mutes == {}
    assert calls == []


async def test_a_moment_in_the_past_mutes_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamps = [_loaded(hass, add_device(hass, "hue", (LIGHT,))) for _ in range(2)]
    coordinator = await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError) as err:
        await _call(
            hass,
            "mute",
            device_id=[d.id for d in lamps],
            until=(T0 - timedelta(days=1)).isoformat(),
        )
    assert err.value.translation_key == "in_the_past"
    assert coordinator.devices.settings.mutes == {}


async def test_two_entries_of_one_device_are_muted_once(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    main = _loaded(hass, add_device(hass, "shelly", (LIGHT,), mac=MAC))
    freezer.tick(1)
    other = _loaded(hass, add_device(hass, "esphome", (SENSOR,), mac=MAC))
    coordinator = await _setup(hass, config_entry)
    assert coordinator.devices.main_of(other.id) == main.id
    calls = _counted(coordinator)

    await _call(hass, "mute", device_id=[main.id, other.id])
    assert coordinator.devices.settings.mutes == {(main.id, None): settings.FOREVER}
    assert len(calls) == 1
    await _call(hass, "unmute", device_id=[other.id, main.id])
    assert coordinator.devices.settings.mutes == {}


async def test_two_hundred_devices_are_one_recompute(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamps = [_loaded(hass, add_device(hass, "hue", (LIGHT,))) for _ in range(200)]
    coordinator = await _setup(hass, config_entry)
    calls = _counted(coordinator)

    await _call(hass, "mute", device_id=[d.id for d in lamps])
    assert len(coordinator.devices.settings.mutes) == 200
    assert len(calls) == 1
    await _call(hass, "unmute", device_id=[d.id for d in lamps])
    assert coordinator.devices.settings.mutes == {}
    assert len(calls) == 2


# --- reset_check with fields --------------------------------------------------


async def test_reset_only_the_level(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    coordinator = await _setup(hass, config_entry)
    # The automatic group of the lamp, by the id of its subentry.
    group = coordinator.devices.group_of(lamp.id)[0]
    assert group is not None
    device_key = Key("offline", DEVICE, lamp.id)
    group_key = Key("offline", GROUP, group)
    two_days = timedelta(minutes=2880)

    await _call(
        hass, "set_check", check="offline", device_id=lamp.id, level="info", after=2880
    )
    await _call(
        hass, "set_check", check="offline", group_id=group, level="critical", after=60
    )

    await _call(hass, "reset_check", check="offline", device_id=lamp.id, fields="level")
    await _call(
        hass, "reset_check", check="offline", group_id=group, fields=["level"]
    )
    found = coordinator.devices.settings
    assert found.checks[device_key] == Setting(after=two_days)
    assert found.checks[group_key] == Setting(after=timedelta(minutes=60))

    # A field that is not set changes nothing, not even a recompute.
    calls = _counted(coordinator)
    for data in (
        {"device_id": lamp.id, "fields": ["level"]},
        {"group_id": group, "fields": ["level"]},
        {"fields": ["after"]},
    ):
        await _call(hass, "reset_check", check="offline", **data)
    assert calls == []
    assert coordinator.devices.settings.checks[device_key] == Setting(after=two_days)

    # The last field takes the whole setting; without `fields` everything.
    await _call(
        hass, "reset_check", check="offline", device_id=lamp.id, fields=["after"]
    )
    await _call(hass, "reset_check", check="offline", group_id=group)
    assert coordinator.devices.settings.checks == {}
    assert len(calls) == 2


async def test_reset_refuses_an_unknown_field(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    await _setup(hass, config_entry)
    for fields in (["limits"], []):
        with pytest.raises(Exception, match="fields"):
            await _call(hass, "reset_check", check="offline", fields=fields)


# --- answer_battery_change ----------------------------------------------------


@pytest.mark.parametrize("changed", [True, False])
async def test_the_answer_is_that_of_the_buttons_and_the_phone(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, changed: bool
) -> None:
    """Three devices with the same history and a question each: answered by
    the action, the button and the phone, they end the same."""
    freezer.move_to(RUN - timedelta(hours=1))
    phone = _phone(hass)
    devices = [_with_battery(hass) for _ in range(3)]
    for device in devices:
        _history(hass, device)
    _targets(hass, config_entry, PHONE)
    coordinator = await _setup_at_run(hass, config_entry)
    await _at(hass, freezer, RUN)
    asked = _asked(phone)
    assert len(asked) == 3
    by_device = {
        c.data["data"]["clickAction"].rsplit("/", 1)[1]: c for c in asked
    }
    action, button, tapped = devices

    await _call(
        hass, "answer_battery_change", device_id=action.id, changed=changed
    )
    await _press(hass, button, YES if changed else NO)
    word = "yes" if changed else "no"
    await _tap(hass, f"dead_parrot_{word}_{_id_of(by_device[tapped.id])}")
    await _at(hass, freezer, RUN + timedelta(minutes=1))

    data = coordinator.devices.batteries
    now = RUN + timedelta(minutes=1)
    assert [questions.open_question(data, d.id, now) for d in devices] == [None] * 3
    first, *rest = (data.get(d.id) for d in devices)
    assert rest == [first, first]
    assert (first.last is not None) is changed
    replaced = {_state(hass, d, REPLACED).state for d in devices}
    assert len(replaced) == 1
    assert (replaced != {"unknown"}) is changed
    [(kind, count)] = data.answers.items()
    assert kind.endswith(f"_{word}")
    assert count == 3
    # Taken off the phone, each question.
    assert sorted(_cleared(phone)) == sorted(
        c.data["data"]["tag"] for c in asked
    )


async def test_refused_without_a_question_or_a_device(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    garden = _with_battery(hass)
    coordinator = await _setup(hass, config_entry)
    # A change entered without asking is not taken back by the action.
    questions.by_hand(coordinator.devices.batteries, garden.id, T0, T0)
    before = coordinator.devices.batteries.get(garden.id)

    for device_id, key in (
        (garden.id, "no_open_question"),
        ("nope", "unknown_device"),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await _call(
                hass, "answer_battery_change", device_id=device_id, changed=False
            )
        assert err.value.translation_key == key
        assert err.value.translation_placeholders == {"device_id": device_id}
    assert coordinator.devices.batteries.get(garden.id) == before

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "answer_battery_change",
            {"device_id": garden.id, "changed": True},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )


async def test_a_device_without_a_battery_is_refused(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    lamp = _loaded(hass, add_device(hass, "hue", (LIGHT,)))
    await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, "answer_battery_change", device_id=lamp.id, changed=True)
    assert err.value.translation_key == "no_open_question"


# --- set_messages (#155) ------------------------------------------------------

GONE = "notify.mobile_app_old_phone"
# Options that are not about messages, set in the gear.
OTHERS = {
    CONF_RADIOS_OFF: ["zigbee"],
    CONF_EXCLUDED_DEVICES: ["garden_device"],
    CONF_GONE_AFTER: 7,
    CONF_SHARED_MIN_DEVICES: 4,
}


async def _with_options(
    hass: HomeAssistant, entry: MockConfigEntry, **options: Any
) -> Any:
    hass.config_entries.async_update_entry(entry, options={**OTHERS, **options})
    return await _setup(hass, entry)


async def test_only_the_time_changes(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _phone(hass)
    coordinator = await _with_options(
        hass, config_entry, **{CONF_TARGETS: [PHONE], CONF_LANGUAGE: "de"}
    )
    before = dict(config_entry.options)

    await _call(hass, "set_messages", summary_time="07:30")
    await hass.async_block_till_done()
    assert dict(config_entry.options) == before | {CONF_SUMMARY_TIME: "07:30:00"}
    # Reloaded, as saving the gear does.
    assert config_entry.runtime_data.coordinator is not coordinator


async def test_the_same_values_do_not_reload(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _phone(hass)
    coordinator = await _with_options(
        hass,
        config_entry,
        **{CONF_TARGETS: [PHONE], CONF_SUMMARY_TIME: "08:00:00"},
    )
    before = dict(config_entry.options)
    await _call(
        hass,
        "set_messages",
        targets=[PHONE],
        summary_time="08:00",
        language="auto",
    )
    await hass.async_block_till_done()
    assert dict(config_entry.options) == before
    assert config_entry.runtime_data.coordinator is coordinator


async def test_auto_is_a_missing_key_and_no_target_is_no_messages(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer
) -> None:
    freezer.move_to(T0)
    _phone(hass)
    await _with_options(
        hass, config_entry, **{CONF_TARGETS: [PHONE], CONF_LANGUAGE: "de"}
    )
    await _call(
        hass,
        "set_messages",
        language="auto",
        targets=[],
        urgent_breaks_through=False,
        say_when_over=False,
    )
    await hass.async_block_till_done()
    assert dict(config_entry.options) == OTHERS | {
        CONF_TARGETS: [],
        CONF_URGENT_BREAKS_THROUGH: False,
        CONF_SAY_WHEN_OVER: False,
    }
    assert config_entry.runtime_data.notifier.targets == ()


async def test_a_target_must_exist_unless_chosen_already(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_read_only_user: User,
    freezer,
) -> None:
    freezer.move_to(T0)
    _phone(hass)
    # Chosen once, gone since: it may stay chosen.
    await _with_options(hass, config_entry, **{CONF_TARGETS: [GONE]})
    before = dict(config_entry.options)

    for data, key in (
        ({}, "no_message_field"),
        ({"targets": [PHONE, "notify.nope"]}, "unknown_target"),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(DOMAIN, "set_messages", data, blocking=True)
        assert err.value.translation_key == key
    assert err.value.translation_placeholders == {"target": "notify.nope"}
    with pytest.raises(Exception, match="language"):
        await _call(hass, "set_messages", language="fr")
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "set_messages",
            {"targets": [PHONE]},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
    assert dict(config_entry.options) == before

    await _call(hass, "set_messages", targets=[GONE, PHONE, PHONE])
    await hass.async_block_till_done()
    assert config_entry.options[CONF_TARGETS] == [GONE, PHONE]
