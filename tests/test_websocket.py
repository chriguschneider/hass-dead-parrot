"""The page subscribes to the content of a tab (ADR-0014 section 3, #144)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.config_entries import (
    ConfigEntryDisabler,
    ConfigEntryState,
    ConfigFlow,
)
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_UNAVAILABLE
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    CLIENT_ID,
    MockConfigEntry,
    MockModule,
    async_fire_time_changed,
    async_mock_service,
    mock_config_flow,
    mock_integration,
    mock_platform,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.dead_parrot import causes, overview, texts, websocket
from custom_components.dead_parrot.checks import dropouts
from custom_components.dead_parrot.const import CONF_SUMMARY_TIME, CONF_TARGETS
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .helpers import add_device, device_entities
from .test_battery_page import _ids, _with_battery
from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    _loaded,
    _set_all,
    _setup,
    _unmark_sources,
)

SUBSCRIBE = "dead_parrot/subscribe"
LIGHT = ("light", None)
REASON = "Cannot reach the bridge at 192.0.2.7 as garden-user"


class Clock:
    """The frozen clock, from the real now: the access token of the test
    client is not valid before the moment it was made."""

    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass = hass
        self.freezer = freezer
        self.start = dt_util.utcnow().replace(microsecond=0)
        freezer.move_to(self.start)

    async def at(self, delta: timedelta) -> datetime:
        await self.hass.async_block_till_done()
        self.freezer.move_to(self.start + delta)
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()
        return self.start + delta


class Page:
    """One connection of the page, with the ids of its subscriptions."""

    def __init__(self, hass: HomeAssistant, client) -> None:
        self.hass = hass
        self.client = client
        self.tabs: dict[int, str] = {}
        # Contents of other subscriptions that came before a result.
        self._early: list[tuple[str, dict[str, Any]]] = []

    async def subscribe(self, tab: str = "overview", language: str = "en") -> int:
        await self.client.send_json_auto_id(
            {"type": SUBSCRIBE, "tab": tab, "language": language}
        )
        while (result := await self.client.receive_json())["type"] == "event":
            self._early.append((self.tabs[result["id"]], result["event"]))
        assert result["success"], result
        self.tabs[result["id"]] = tab
        return result["id"]

    async def unsubscribe(self, subscription: int) -> None:
        await self.client.send_json_auto_id(
            {"type": "unsubscribe_events", "subscription": subscription}
        )
        assert (await self.client.receive_json())["success"]

    async def received(self) -> list[tuple[str, dict[str, Any]]]:
        """Tab and content of what was sent so far. A timeout cannot tell:
        the clock is frozen, that of the event loop too. What was sent before
        the pong comes before it."""
        await self.hass.async_block_till_done()
        await self.client.send_json_auto_id({"type": "ping"})
        found, self._early = self._early, []
        while (msg := await self.client.receive_json())["type"] != "pong":
            found.append((self.tabs[msg["id"]], msg["event"]))
        return found

    async def contents(self, tab: str = "overview") -> list[dict[str, Any]]:
        return [content for t, content in await self.received() if t == tab]


async def _page(hass: HomeAssistant, hass_ws_client, *args: Any) -> Page:
    """Connected after the setup, which registers the paths of the frontend."""
    return Page(hass, await hass_ws_client(hass, *args))


def _entries(content: dict[str, Any], block: str) -> list[dict[str, Any]]:
    return content.get("blocks", {}).get(block, [])


def _ids_in(content: dict[str, Any], block: str) -> list[str]:
    return [e["id"] for e in _entries(content, block)]


def _registry_listeners(hass: HomeAssistant) -> dict[str, int]:
    found = hass.bus.async_listeners()
    return {
        event: found.get(event, 0)
        for event in (
            dr.EVENT_DEVICE_REGISTRY_UPDATED,
            ar.EVENT_AREA_REGISTRY_UPDATED,
            fr.EVENT_FLOOR_REGISTRY_UPDATED,
        )
    }


async def _battery(hass: HomeAssistant, device: dr.DeviceEntry, value: str) -> None:
    hass.states.async_set(_ids(hass, device)[1], value)
    await hass.async_block_till_done()


# --- pure ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([("setup_error", True)], texts.SIGN_IN),
        ([("setup_retry", False)], texts.RETRY),
        ([("setup_in_progress", False)], texts.RETRY),
        ([("failed_unload", False)], texts.STUCK),
        ([("migration_error", False)], texts.STUCK),
        ([("setup_error", False)], texts.FAILED),
        ([("setup_error", False), ("failed_unload", False)], texts.STUCK),
        ([("failed_unload", False), ("setup_retry", False)], texts.RETRY),
        ([("setup_retry", False), ("setup_error", True)], texts.SIGN_IN),
        ([], texts.FAILED),
    ],
)
def test_integration_state(entries: list[tuple[str, bool]], expected: str) -> None:
    assert overview.integration_state(entries) == expected


@pytest.mark.parametrize(
    ("lang", "title", "subtitle"),
    [
        (
            texts.DE,
            "Dead Parrot läuft gerade nicht",
            "Mehr steht unter Einstellungen, Geräte & Dienste.",
        ),
        (texts.EN, "Dead Parrot is not running", "See Settings, Devices & services."),
    ],
)
def test_not_loaded(lang: str, title: str, subtitle: str) -> None:
    assert overview.not_loaded(lang) == {
        "state": "not_loaded",
        "tone": "unknown",
        "title": title,
        "subtitle": subtitle,
        "needs_you": 0,
        "link": "/config/integrations/integration/dead_parrot",
    }


def test_not_running_from_the_first_minute() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=dt_util.UTC)
    found = causes.not_running(
        [
            ("hue", now - timedelta(minutes=1), ("b",)),
            ("hue", now - timedelta(minutes=16), ("a",)),
            ("shelly", now - timedelta(minutes=14), ("c", "d")),
        ],
        now,
    )
    assert found == [
        causes.NotRunning("hue", now - timedelta(minutes=16), True, ("a", "b")),
        causes.NotRunning("shelly", now - timedelta(minutes=14), False, ("c", "d")),
    ]


def test_the_reason_translated_or_as_given() -> None:
    entry = MockConfigEntry(domain="hue")
    object.__setattr__(entry, "reason", REASON)
    assert websocket._reason(entry, {}) == REASON
    object.__setattr__(entry, "error_reason_translation_key", "no_bridge")
    object.__setattr__(entry, "error_reason_translation_placeholders", {"host": "h"})
    key = "component.hue.exceptions.no_bridge.message"
    assert websocket._reason(entry, {key: "Keine Bridge unter {host}"}) == (
        "Keine Bridge unter h"
    )
    # A placeholder that is not given leaves the text as it is.
    assert websocket._reason(entry, {key: "Bridge {name}"}) == "Bridge {name}"
    assert websocket._reason(entry, {}) == REASON
    object.__setattr__(entry, "reason", None)
    assert websocket._reason(entry, {}) is None


# --- the subscription ---------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "title"),
    [("de-CH", "Alles in Ordnung"), ("fr", "Everything is fine")],
)
async def test_the_content_at_once_in_the_language(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_ws_client,
    language: str,
    title: str,
) -> None:
    Clock(hass, freezer)
    _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe(language=language)
    (content,) = await page.contents()
    assert content["state"] == "fine"
    assert content["title"] == title
    assert content["needs_you"] == 0


async def test_refused_for_a_user_who_is_no_administrator(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    hass_read_only_access_token: str,
) -> None:
    await _setup(hass, config_entry)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": SUBSCRIBE, "tab": "overview", "language": "en"}
    )
    result = await client.receive_json()
    assert not result["success"]
    assert result["error"]["code"] == "unauthorized"


async def test_an_unknown_tab_is_refused(
    hass: HomeAssistant, config_entry: MockConfigEntry, hass_ws_client
) -> None:
    await _setup(hass, config_entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": SUBSCRIBE, "tab": "attic", "language": "en"}
    )
    result = await client.receive_json()
    assert not result["success"]
    assert result["error"]["code"] == "not_found"
    assert not hass.data.get(websocket._HUB) or not hass.data[websocket._HUB]._feeds


async def test_another_tab_has_the_number_and_follows_it(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_ws_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = Clock(hass, freezer)
    monkeypatch.setitem(
        websocket.BUILDERS, "lamps", lambda page: {"lamps": len(page.house.health)}
    )
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe("overview")
    await page.subscribe("lamps")
    found = await page.received()
    assert dict(found) == {
        "overview": found[0][1],
        "lamps": {"lamps": 1, "needs_you": 0},
    }

    await clock.at(timedelta(seconds=5))
    await _battery(hass, sensor, "5")
    found = dict(await page.received())
    assert found["overview"]["needs_you"] == 1
    # Nothing else of it changed; it is sent because of the number.
    assert found["lamps"] == {"lamps": 1, "needs_you": 1}


async def test_a_burst_is_at_most_two_messages_and_ends_right(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    assert _ids_in((await page.contents())[0], overview.SOON) == []

    await clock.at(timedelta(seconds=5))
    # A new problem, then twenty changes within one second.
    await _battery(hass, sensor, "5")
    for n in range(20):
        freezer.tick(0.04)
        await _battery(hass, sensor, str(6 + n))
    found = await page.contents()
    await clock.at(timedelta(seconds=7))
    found += await page.contents()
    assert 1 <= len(found) <= 2
    last = found[-1]
    # 25 % is good to know, no longer to look at soon.
    assert _ids_in(last, overview.SOON) == []
    assert _ids_in(last, overview.KNOW) == [f"device:{sensor.id}"]
    assert "25" in json.dumps(last)


async def test_nothing_is_sent_when_nothing_visible_changed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    lamp = _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    assert len(await page.contents()) == 1

    # A healthy device is not named on the page.
    dr.async_get(hass).async_update_device(lamp.id, name_by_user="Hall lamp")
    await clock.at(timedelta(seconds=10))
    await clock.at(timedelta(minutes=2))
    assert await page.contents() == []


async def test_a_renamed_device_and_room_arrive(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "5")
    area = ar.async_get(hass).async_create("Shed")
    dev_reg = dr.async_get(hass)
    dev_reg.async_update_device(
        sensor.id, name_by_user="Garden sensor", area_id=area.id
    )
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    (content,) = await page.contents()
    (entry,) = _entries(content, overview.SOON)
    assert entry["title"] == "Garden sensor"
    assert entry["subtitle"].endswith("· Shed")

    await clock.at(timedelta(seconds=5))
    dev_reg.async_update_device(sensor.id, name_by_user="Pond sensor")
    (content,) = await page.contents()
    assert _entries(content, overview.SOON)[0]["title"] == "Pond sensor"

    await clock.at(timedelta(seconds=10))
    ar.async_get(hass).async_update(area.id, name="Barn")
    (content,) = await page.contents()
    assert _entries(content, overview.SOON)[0]["subtitle"].endswith("· Barn")


def _tiles(content: dict[str, Any]) -> list[list[str | None]]:
    return [[r["area_id"] for r in f["rooms"]] for f in content["floors"]]


async def test_the_house_follows_a_move_and_the_order_of_the_registries(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    floors = fr.async_get(hass)
    ground = floors.async_create("Ground floor")
    first = floors.async_create("First floor")
    areas = ar.async_get(hass)
    kitchen = areas.async_create("Kitchen", floor_id=ground.floor_id)
    hall = areas.async_create("Hall", floor_id=ground.floor_id)
    bedroom = areas.async_create("Bedroom", floor_id=first.floor_id)
    sensor = _with_battery(hass, "5")
    lamp = _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    dev_reg = dr.async_get(hass)
    dev_reg.async_update_device(sensor.id, area_id=kitchen.id)
    dev_reg.async_update_device(lamp.id, area_id=bedroom.id)
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe("house")
    (content,) = await page.contents("house")
    assert _tiles(content) == [[kitchen.id], [bedroom.id]]
    assert content["floors"][0]["rooms"][0]["tone"] == "notice"
    assert content["needs_you"] == 1

    await clock.at(timedelta(seconds=5))
    dev_reg.async_update_device(sensor.id, area_id=hall.id)
    (content,) = await page.contents("house")
    assert _tiles(content) == [[hall.id], [bedroom.id]]
    (device,) = content["floors"][0]["rooms"][0]["devices"]
    assert device["device_id"] == sensor.id

    await clock.at(timedelta(seconds=10))
    floors.async_reorder([first.floor_id, ground.floor_id])
    (content,) = await page.contents("house")
    assert _tiles(content) == [[bedroom.id], [hall.id]]

    await clock.at(timedelta(seconds=15))
    dev_reg.async_update_device(lamp.id, area_id=kitchen.id)
    await clock.at(timedelta(seconds=20))
    areas.async_reorder([hall.id, bedroom.id, kitchen.id])
    content = (await page.contents("house"))[-1]
    assert _tiles(content) == [[hall.id, kitchen.id]]


async def test_one_build_for_several_and_none_after_the_last(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_ws_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = Clock(hass, freezer)
    builds: list[str] = []
    build = websocket.BUILDERS["overview"]

    def counted(found: websocket.Page) -> Any:
        builds.append(found.lang)
        return build(found)

    monkeypatch.setitem(websocket.BUILDERS, "overview", counted)
    sensor = _with_battery(hass, "50")
    coordinator = await _setup(hass, config_entry)
    listeners = len(coordinator._listeners)
    bus = _registry_listeners(hass)
    one = await _page(hass, hass_ws_client)
    two = await _page(hass, hass_ws_client)
    first = await one.subscribe()
    await one.contents()
    second = await two.subscribe()
    # The second gets what was built for the first.
    assert len(await two.contents()) == 1
    assert builds == ["en"]

    await clock.at(timedelta(seconds=5))
    await _battery(hass, sensor, "5")
    assert len(await one.contents()) == 1
    assert len(await two.contents()) == 1
    assert builds == ["en", "en"]

    await one.unsubscribe(first)
    await two.unsubscribe(second)
    await clock.at(timedelta(seconds=10))
    await _battery(hass, sensor, "50")
    await clock.at(timedelta(minutes=2))
    assert builds == ["en", "en"]
    assert len(coordinator._listeners) == listeners
    assert _registry_listeners(hass) == bus
    hub = hass.data[websocket._HUB]
    assert hub._feeds == {}
    assert hub._unsubs == []
    assert hub._unsub_coordinator is None


async def test_a_reload_is_no_not_loaded_and_follows_the_new_coordinator(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    sensor = _with_battery(hass, "50")
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    await page.contents()

    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, CONF_SUMMARY_TIME: "07:30"}
    )
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    await clock.at(timedelta(seconds=20))
    assert all(c["state"] != "not_loaded" for c in await page.contents())

    await clock.at(timedelta(seconds=25))
    await _battery(hass, sensor, "5")
    (content,) = await page.contents()
    assert _ids_in(content, overview.SOON) == [f"device:{sensor.id}"]


async def test_a_disabled_entry_is_not_loaded_and_comes_back(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    _with_battery(hass, "5")
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    assert (await page.contents())[0]["needs_you"] == 1

    await hass.config_entries.async_set_disabled_by(
        config_entry.entry_id, ConfigEntryDisabler.USER
    )
    await clock.at(timedelta(seconds=5))
    assert await page.contents() == []
    await clock.at(timedelta(seconds=11))
    (content,) = await page.contents()
    assert content == overview.not_loaded(texts.EN)
    assert content["tone"] == "unknown"

    # A page opened now gets it at once.
    late = await _page(hass, hass_ws_client)
    await late.subscribe(language="de")
    assert (await late.contents())[0]["state"] == "not_loaded"

    await hass.config_entries.async_set_disabled_by(config_entry.entry_id, None)
    await hass.async_block_till_done()
    await clock.at(timedelta(seconds=20))
    (content,) = await page.contents()
    assert content["state"] == "problems"
    assert content["needs_you"] == 1


# --- what stands out (ADR-0014 section 5) --------------------------------------


def _hub(hass: HomeAssistant, domain: str = "hue") -> tuple[MockConfigEntry, list]:
    hub = MockConfigEntry(domain=domain)
    hub.add_to_hass(hass)
    hub.mock_state(hass, ConfigEntryState.LOADED)
    lamps = [add_device(hass, domain, (LIGHT,), source=hub) for _ in "abc"]
    return hub, lamps


async def test_an_integration_in_setup_retry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_ws_client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = Clock(hass, freezer)
    hub, lamps = _hub(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_TARGETS: ["notify.phone"]}
    )
    calls = async_mock_service(hass, "notify", "phone")
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    await page.contents()

    hub.mock_state(hass, ConfigEntryState.SETUP_RETRY, REASON)
    for lamp in lamps:
        _set_all(hass, lamp, STATE_UNAVAILABLE)
    await clock.at(timedelta(minutes=1))
    content = (await page.contents())[-1]
    (entry,) = _entries(content, overview.KNOW)
    assert entry["id"] == "integration:hue"
    assert entry["title"] == "Philips Hue"
    assert entry["level"] is None
    assert REASON in entry["text"]
    assert "keeps trying" in entry["text"]
    assert {d["device_id"] for d in entry["devices"]} == {d.id for d in lamps}
    assert entry["link"] == "/config/integrations/integration/hue"
    assert content["needs_you"] == 0

    await clock.at(timedelta(minutes=16))
    content = (await page.contents())[-1]
    assert _ids_in(content, overview.KNOW) == []
    (entry,) = _entries(content, overview.SOON)
    assert entry["id"] == "integration:hue"
    assert entry["level"] == "daily"
    assert REASON in entry["text"]
    assert content["needs_you"] == 1

    # The reason goes to the page only. The connection of Home Assistant
    # itself logs what it sends, at the level debug.
    await clock.at(timedelta(minutes=20))
    states = json.dumps([s.as_dict() for s in hass.states.async_all()], default=str)
    assert "192.0.2.7" not in states
    assert "192.0.2.7" not in json.dumps([c.data for c in calls], default=str)
    assert not [
        r
        for r in caplog.records
        if "192.0.2.7" in r.getMessage()
        and not r.name.startswith("homeassistant.components.websocket_api")
    ]
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert "192.0.2.7" not in json.dumps(diagnostics, default=str)

    # Loaded again: gone at once, not only with the next minute.
    await page.contents()
    hub.mock_state(hass, ConfigEntryState.LOADED)
    for lamp in lamps:
        _set_all(hass, lamp, "on")
    await clock.at(timedelta(minutes=20, seconds=5))
    content = (await page.contents())[-1]
    assert "integration:hue" not in json.dumps(content)


class _FlakyFlow(ConfigFlow, domain="flaky"):
    """An integration whose sign-in has expired."""

    VERSION = 1

    async def async_step_reauth(self, entry_data: dict[str, Any]):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        return self.async_show_form(step_id="reauth_confirm")


async def test_sign_in_failed_and_stuck(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    mock_integration(hass, MockModule("flaky"))
    mock_platform(hass, "flaky.config_flow", None)
    hub, _ = _hub(hass, "flaky")
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    await page.subscribe()
    await page.contents()

    def text() -> str:
        (entry,) = _entries(content, overview.KNOW)
        return entry["text"]

    hub.mock_state(hass, ConfigEntryState.SETUP_ERROR)
    with mock_config_flow("flaky", _FlakyFlow):
        hub.async_start_reauth(hass)
        await hass.async_block_till_done()
        await clock.at(timedelta(minutes=1))
        content = (await page.contents())[-1]
        assert text() == texts.INTEGRATION_STATES[texts.SIGN_IN][1]

        for flow in hass.config_entries.flow.async_progress_by_handler("flaky"):
            hass.config_entries.flow.async_abort(flow["flow_id"])
        await clock.at(timedelta(minutes=2))
        content = (await page.contents())[-1]
        assert text() == texts.INTEGRATION_STATES[texts.FAILED][1]

    hub.mock_state(hass, ConfigEntryState.FAILED_UNLOAD)
    await clock.at(timedelta(minutes=3))
    content = (await page.contents())[-1]
    assert text() == texts.INTEGRATION_STATES[texts.STUCK][1]


async def test_not_back_since_the_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer, hass_ws_client
) -> None:
    clock = Clock(hass, freezer)
    back = _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    before = _loaded(hass, add_device(hass, "shelly", (LIGHT,)))
    _set_all(hass, before, STATE_UNAVAILABLE)
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_TARGETS: ["notify.phone"]}
    )
    calls = async_mock_service(hass, "notify", "phone")
    await _setup(hass, config_entry)
    await clock.at(timedelta(minutes=1))

    # Home Assistant restarts; one lamp needs 12 minutes to come back.
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    freezer.move_to(clock.start + timedelta(minutes=2))
    _set_all(hass, back, STATE_UNAVAILABLE)
    hass.set_state(CoreState.starting)
    await _setup(hass, config_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    # A connection does not outlive the start; the access token is valid
    # for 30 minutes.
    page = await _page(hass, hass_ws_client)
    await page.subscribe()

    await clock.at(timedelta(minutes=3))
    content = (await page.contents())[-1]
    assert content["state"] == "starting"
    assert content["subtitle"].endswith("1 is not back yet.")
    assert _ids_in(content, overview.KNOW) == []

    await clock.at(timedelta(minutes=13))
    content = (await page.contents())[-1]
    (entry,) = _entries(content, overview.KNOW)
    assert entry["id"] == "missing"
    assert entry["title"] == "1 device is not back since the restart"
    assert [d["device_id"] for d in entry["devices"]] == [back.id]

    await clock.at(timedelta(minutes=14))
    _set_all(hass, back, "on")
    await clock.at(timedelta(minutes=14, seconds=5))
    content = (await page.contents())[-1]
    assert _ids_in(content, overview.KNOW) == []
    assert calls == []


# --- the dropouts of the last 24 hours (ADR-0014 section 6, #150) -------------

HISTORY = "dead_parrot/history"
ZURICH = ZoneInfo("Europe/Zurich")
HINT_NAMES = texts.Names(tz=ZURICH)
HINT_NOW = datetime(2026, 11, 20, 12, 0, tzinfo=ZURICH)
FIRST = HINT_NOW - timedelta(hours=24)


@pytest.mark.parametrize(
    ("started", "lang", "expected"),
    [
        (
            datetime(2026, 11, 4, 9, 0, tzinfo=ZURICH),
            texts.DE,
            "Kein Neustart seit dem 4. November, also war es nicht ohne Strom.",
        ),
        (
            datetime(2026, 11, 4, 9, 0, tzinfo=ZURICH),
            texts.EN,
            "It has not restarted since 4 November, so it was not without power.",
        ),
        (
            datetime(2026, 11, 20, 4, 12, tzinfo=ZURICH),
            texts.DE,
            "Neu gestartet heute um 04:12.",
        ),
        (
            datetime(2026, 11, 20, 4, 12, tzinfo=ZURICH),
            texts.EN,
            "It restarted today at 04:12.",
        ),
        (
            datetime(2026, 11, 19, 22, 5, tzinfo=ZURICH),
            texts.DE,
            "Neu gestartet gestern um 22:05.",
        ),
        (
            datetime(2026, 11, 19, 22, 5, tzinfo=ZURICH),
            texts.EN,
            "It restarted yesterday at 22:05.",
        ),
    ],
)
def test_restart_hint(started: datetime, lang: str, expected: str) -> None:
    assert texts.restart_hint(started, FIRST, lang, HINT_NOW, HINT_NAMES) == expected


def _network(
    hass: HomeAssistant, *, uptime: bool = False, state: str | None = "online"
) -> tuple[dr.DeviceEntry, str, str | None]:
    """A UniFi access point, with an `uptime` sensor when asked."""
    source = MockConfigEntry(domain="unifi")
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    entities: tuple[tuple[str, str | None] | tuple[str, str | None, str], ...] = (
        ("sensor", "device_state"),
    )
    if uptime:
        entities += (("sensor", None, "uptime"),)
    device = add_device(hass, "unifi", entities, source=source, state=state)
    found = device_entities(hass, device)
    return device, found[0], (found[1] if uptime else None)


async def _fresh_page(hass: HomeAssistant, hass_ws_client, user) -> Page:
    """A connection after the clock moved on: the access token of the
    fixture lasts 30 minutes, and its connection with it."""
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    token = hass.auth.async_create_access_token(refresh)
    return await _page(hass, hass_ws_client, token)


async def _history(page: Page, device_id: str, language: str = "en") -> dict[str, Any]:
    await page.client.send_json_auto_id(
        {"type": HISTORY, "device_id": device_id, "language": language}
    )
    return await page.client.receive_json()


async def test_history_counts_real_states(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    hass_admin_user,
    freezer,
) -> None:
    clock = Clock(hass, freezer)
    ap, state_id, _ = _network(hass)
    await _setup(hass, config_entry)
    # Two dropouts in one hour, and one with `unavailable` before it.
    for minutes, state in (
        (30, "disconnected"),
        (31, "online"),
        (40, "disconnected"),
        (41, "online"),
        (125, STATE_UNAVAILABLE),
        (126, "disconnected"),
        (127, "online"),
    ):
        await clock.at(timedelta(minutes=minutes))
        hass.states.async_set(state_id, state)
    await clock.at(timedelta(hours=3, minutes=30))
    await async_wait_recording_done(hass)

    page = await _fresh_page(hass, hass_ws_client, hass_admin_user)
    result = await _history(page, ap.id)
    assert result["success"], result
    # The first state is 20.5 hours after the start of the 24 hours: the
    # hours before it are not known.
    assert result["result"] == {
        "hours": [*[None] * 20, 0, 2, 1, 0],
        "start": (clock.start - timedelta(hours=20, minutes=30)).isoformat(),
        "total": 3,
        "hint": None,
    }


async def test_history_one_query_for_one_entity(
    hass: HomeAssistant, config_entry: MockConfigEntry, hass_ws_client, freezer
) -> None:
    Clock(hass, freezer)
    ap, state_id, _ = _network(hass)
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    original = websocket.history.state_changes_during_period
    with patch.object(
        websocket.history, "state_changes_during_period", wraps=original
    ) as query:
        assert (await _history(page, ap.id))["success"]
    query.assert_called_once()
    args, kwargs = query.call_args
    assert args[3] == state_id
    assert args[2] - args[1] == timedelta(hours=24)
    assert kwargs == {"no_attributes": True, "limit": websocket.HISTORY_LIMIT}


async def test_history_without_states_is_not_known(
    hass: HomeAssistant, config_entry: MockConfigEntry, hass_ws_client, freezer
) -> None:
    Clock(hass, freezer)
    ap, _, _ = _network(hass, state=None)
    excluded, excluded_id, _ = _network(hass)
    await _setup(hass, config_entry)
    await async_wait_recording_done(hass)
    page = await _page(hass, hass_ws_client)
    answer = (await _history(page, ap.id))["result"]
    assert answer["hours"] == [None] * 24
    assert answer["total"] is None

    # An entity the recorder leaves out: not a single hour is known.
    with patch.object(
        get_instance(hass), "entity_filter", lambda entity_id: entity_id != excluded_id
    ):
        answer = (await _history(page, excluded.id))["result"]
    assert answer["hours"] == [None] * 24


async def test_history_refused(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    hass_read_only_access_token: str,
    freezer,
) -> None:
    Clock(hass, freezer)
    ap, _, _ = _network(hass)
    lamp = add_device(hass, "hue", (LIGHT,))
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    for device_id in (lamp.id, "no_such_device"):
        result = await _history(page, device_id)
        assert not result["success"]
        assert result["error"]["code"] == "not_found"
    # Switched off, it has no check `dropouts`.
    await hass.services.async_call(
        "dead_parrot",
        "set_check",
        {"check": "dropouts", "device_id": ap.id, "level": "off"},
        blocking=True,
    )
    assert not (await _history(page, ap.id))["success"]

    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": HISTORY, "device_id": ap.id, "language": "en"}
    )
    result = await client.receive_json()
    assert not result["success"]
    assert result["error"]["code"] == "unauthorized"


@pytest.mark.parametrize("case", ["before", "within", "unknown", "none", "disabled"])
async def test_history_hint(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    freezer,
    case: str,
) -> None:
    clock = Clock(hass, freezer)
    ap, _, uptime = _network(hass, uptime=case != "none")
    tz = dt_util.get_default_time_zone()
    expected = None
    if case == "before":
        started = clock.start - timedelta(days=16)
        hass.states.async_set(uptime, started.isoformat())
        on = texts.day(started.astimezone(tz).date(), texts.EN, clock.start)
        expected = f"It has not restarted since {on}, so it was not without power."
    elif case == "within":
        started = clock.start - timedelta(minutes=5)
        hass.states.async_set(uptime, started.isoformat())
        local = started.astimezone(tz)
        today = local.date() == clock.start.astimezone(tz).date()
        when = "today" if today else "yesterday"
        expected = f"It restarted {when} at {local.strftime('%H:%M')}."
    elif case == "unknown":
        hass.states.async_set(uptime, "unknown")
    elif case == "disabled":
        hass.states.async_set(uptime, (clock.start - timedelta(days=3)).isoformat())
        er.async_get(hass).async_update_entity(
            uptime, disabled_by=er.RegistryEntryDisabler.USER
        )
    await _setup(hass, config_entry)
    page = await _page(hass, hass_ws_client)
    assert (await _history(page, ap.id))["result"]["hint"] == expected


async def test_history_and_the_entry_after_the_end(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    hass_admin_user,
    freezer,
) -> None:
    """Critical while it drops out; afterwards in *Good to know* with the
    bars, which still count the dropouts."""
    clock = Clock(hass, freezer)
    ap, state_id, _ = _network(hass)
    await _setup(hass, config_entry)
    for n in range(5):
        await clock.at(timedelta(minutes=10 + 2 * n))
        hass.states.async_set(state_id, "disconnected")
        await clock.at(timedelta(minutes=11 + 2 * n))
        hass.states.async_set(state_id, "online")
    page = await _fresh_page(hass, hass_ws_client, hass_admin_user)
    await page.subscribe()
    content = (await page.contents())[-1]
    (entry,) = _entries(content, overview.NOW)
    assert entry["history"] == ap.id

    last = clock.start + timedelta(minutes=18)
    await clock.at(timedelta(minutes=18 + 3 * 60))
    page = await _fresh_page(hass, hass_ws_client, hass_admin_user)
    await page.subscribe()
    content = (await page.contents())[-1]
    assert _ids_in(content, overview.NOW) == []
    (entry,) = _entries(content, overview.KNOW)
    assert entry["id"] == f"dropped:{ap.id}"
    assert entry["history"] == ap.id
    at = last.astimezone(dt_util.get_default_time_zone()).strftime("%H:%M")
    assert entry["subtitle"].startswith(f"Kept dropping out until {at}")
    await async_wait_recording_done(hass)
    answer = (await _history(page, ap.id))["result"]
    assert answer["total"] == 5
    assert len(answer["hours"]) == dropouts.HOURS
