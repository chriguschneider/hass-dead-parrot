"""Who sees the page (#224): the lock on the server, the content to read, and
the entry in the sidebar of everybody who may not see it."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.auth.models import User
from homeassistant.components import frontend
from homeassistant.components.frontend.storage import async_user_store
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import CLIENT_ID, MockConfigEntry

from custom_components.dead_parrot import overview, viewers
from custom_components.dead_parrot.const import (
    CONF_PLAIN,
    CONF_SHOW_IN_SIDEBAR,
    CONF_VIEWERS,
    DOMAIN,
    SIGNAL_HEALTH,
)
from custom_components.dead_parrot.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .test_devices import (  # noqa: F401  (`_unmark_sources` is a fixture)
    _set_all,
    _setup,
    _unmark_sources,
)
from .test_websocket import REASON, SUBSCRIBE, Clock, Page, _entries, _hub

PANEL = "dead_parrot"
# Of Home Assistant's frontend, kept as they were (docs/upstream.md, "Panels").
ORDER = ["lovelace", "energy", PANEL, "map"]


async def _user(hass: HomeAssistant, name: str, admin: bool = False) -> User:
    return await hass.auth.async_create_user(
        name, group_ids=[GROUP_ID_ADMIN if admin else GROUP_ID_USER]
    )


async def _client(hass: HomeAssistant, hass_ws_client, user: User):
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return await hass_ws_client(hass, hass.auth.async_create_access_token(refresh))


async def _ask(client, message: dict[str, Any]) -> dict[str, Any]:
    await client.send_json_auto_id(message)
    while (result := await client.receive_json())["type"] == "event":
        pass
    return result


async def _sidebar(hass: HomeAssistant, user: User) -> dict[str, Any] | None:
    return (await async_user_store(hass, user.id)).data.get("sidebar")


async def _set_sidebar(hass: HomeAssistant, user: User, sidebar: Any) -> None:
    await (await async_user_store(hass, user.id)).async_set_item("sidebar", sidebar)


def _panel(hass: HomeAssistant) -> frontend.Panel:
    return hass.data[frontend.DATA_PANELS][PANEL]


@pytest.fixture
async def people(hass: HomeAssistant) -> dict[str, User]:
    """An administrator, Alex who is switched on later, and Sam who is not."""
    return {
        "admin": await _user(hass, "Robin", admin=True),
        "alex": await _user(hass, "Alex"),
        "sam": await _user(hass, "Sam"),
    }


async def _switch(client, user: User, sees: bool) -> dict[str, Any]:
    result = await _ask(
        client,
        {
            "type": "dead_parrot/viewers/save",
            "changes": [{"user_id": user.id, "sees": sees}],
        },
    )
    assert result["success"], result
    return result["result"]


# --- the content to read ------------------------------------------------------


def test_the_content_to_read_has_no_actions_and_no_link() -> None:
    content = {
        "title": "Garden sensor",
        "link": "/config/devices/device/a",
        "blocks": {
            "now": [
                {
                    "id": "device:a",
                    "actions": [{"kind": "mute"}],
                    "link": "/config/devices/device/a",
                    "history": "a",
                    "devices": [{"device_id": "a", "actions": [{"kind": "accept"}]}],
                }
            ]
        },
    }
    assert overview.for_reader(content) == {
        "title": "Garden sensor",
        "blocks": {
            "now": [{"id": "device:a", "history": "a", "devices": [{"device_id": "a"}]}]
        },
    }


# --- the lock -----------------------------------------------------------------


async def test_the_lock_for_the_three_kinds_of_user(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_VIEWERS: [people["alex"].id]}
    )
    await _setup(hass, config_entry)
    # What everybody gets: the answer, or the code of the error.
    expected = {
        "admin": {
            "overview": True,
            "house": True,
            "settings": True,
            "history": "not_found",
            "devices": True,
            "viewers": True,
            "save": True,
        },
        "alex": {
            "overview": True,
            "house": True,
            "settings": "unauthorized",
            "history": "not_found",
            "devices": "unauthorized",
            "viewers": "unauthorized",
            "save": "unauthorized",
        },
        "sam": dict.fromkeys(
            ("overview", "house", "settings", "history", "devices", "viewers", "save"),
            "unauthorized",
        ),
    }
    for who, answers in expected.items():
        client = await _client(hass, hass_ws_client, people[who])
        found = {}
        for tab in ("overview", "house", "settings"):
            found[tab] = await _ask(
                client, {"type": SUBSCRIBE, "tab": tab, "language": "en"}
            )
        found["history"] = await _ask(
            client,
            {"type": "dead_parrot/history", "device_id": "x", "language": "en"},
        )
        found["devices"] = await _ask(client, {"type": "dead_parrot/devices"})
        found["viewers"] = await _ask(client, {"type": "dead_parrot/viewers"})
        found["save"] = await _ask(
            client, {"type": "dead_parrot/viewers/save", "changes": []}
        )
        assert {
            key: True if result["success"] else result["error"]["code"]
            for key, result in found.items()
        } == answers, who


@pytest.mark.parametrize("service", ["accept", "confirm"])
async def test_accept_and_confirm_are_for_administrators(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    people: dict[str, User],
    service: str,
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_VIEWERS: [people["alex"].id]}
    )
    await _setup(hass, config_entry)
    data = {"device_id": "no_such_device"}
    for who in ("alex", "sam"):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                context=Context(user_id=people[who].id),
            )
    # An administrator and an automation without a user reach the action.
    for context in (Context(user_id=people["admin"].id), Context()):
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN, service, data, blocking=True, context=context
            )
    await hass.services.async_call(DOMAIN, "confirm", {}, blocking=True)


async def test_the_reader_gets_no_reason_no_action_and_no_link(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    clock = Clock(hass, freezer)
    hub, lamps = _hub(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_VIEWERS: [people["alex"].id]}
    )
    await _setup(hass, config_entry)
    admin = Page(hass, await _client(hass, hass_ws_client, people["admin"]))
    reader = Page(hass, await _client(hass, hass_ws_client, people["alex"]))
    await admin.subscribe()
    await reader.subscribe()
    await admin.contents()
    await reader.contents()
    hub.mock_state(hass, ConfigEntryState.SETUP_RETRY, REASON)
    for lamp in lamps:
        _set_all(hass, lamp, STATE_UNAVAILABLE)
    await clock.at(timedelta(minutes=1))
    # Read between the steps of the clock: a client that is not read misses
    # the heartbeat of the server.
    await admin.contents()
    await reader.contents()
    await clock.at(timedelta(minutes=16))

    shown = (await admin.contents())[-1]
    (entry,) = _entries(shown, overview.SOON)
    assert REASON in entry["text"]
    assert "actions" in entry
    assert entry["link"] == "/config/integrations/integration/hue"

    read = (await reader.contents())[-1]
    (entry,) = _entries(read, overview.SOON)
    assert entry["id"] == "integration:hue"
    assert "keeps trying" in entry["text"]
    text = json.dumps(read)
    assert "192.0.2.7" not in text
    assert '"actions"' not in text
    assert '"link"' not in text
    assert read["needs_you"] == shown["needs_you"] == 1


async def test_a_subscriber_switched_off_gets_nothing_more(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_VIEWERS: [people["alex"].id]}
    )
    coordinator = await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    reader = Page(hass, await _client(hass, hass_ws_client, people["alex"]))
    subscription = await reader.subscribe()
    assert await reader.contents()

    await _switch(admin, people["alex"], False)
    await hass.async_block_till_done()
    # Nothing changed on the page, and still: the page is told, then an error,
    # then nothing.
    told = await reader.client.receive_json()
    assert (told["id"], told["event"]) == (subscription, {"state": "revoked"})
    refused = await reader.client.receive_json()
    assert refused["id"] == subscription
    assert refused["error"]["code"] == "unauthorized"
    async_dispatcher_send(hass, SIGNAL_HEALTH)
    assert await reader.contents() == []
    # A change of who sees it does not reload the entry.
    assert config_entry.runtime_data.coordinator is coordinator


async def test_diagnostics_have_no_user(
    hass: HomeAssistant, config_entry: MockConfigEntry, people: dict[str, User]
) -> None:
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_VIEWERS: [people["alex"].id]}
    )
    await _setup(hass, config_entry)
    found = json.dumps(
        await async_get_config_entry_diagnostics(hass, config_entry), default=str
    )
    assert people["alex"].id not in found
    assert "Alex" not in found


# --- who sees the page, and the entry -----------------------------------------


async def test_nobody_switched_on_changes_nothing(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    # An administrator in the list is no one switched on.
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_VIEWERS: [people["admin"].id]}
    )
    with patch.object(viewers, "async_user_store", wraps=async_user_store) as store:
        await _setup(hass, config_entry)
        client = await _client(hass, hass_ws_client, people["admin"])
        answer = (await _ask(client, {"type": "dead_parrot/viewers"}))["result"]
        assert (await _ask(client, {"type": "dead_parrot/entry", "known": []}))[
            "success"
        ]
    store.assert_not_called()
    assert _panel(hass).require_admin is True
    assert _panel(hass).show_in_sidebar is True
    names = [u["name"] for u in answer["users"]]
    # Administrators first, then by name; none Home Assistant made itself.
    assert names.index("Robin") < names.index("Alex") < names.index("Sam")
    assert all(u["admin"] for u in answer["users"][: names.index("Alex")])
    assert not any(u["pending"] for u in answer["users"])
    assert answer["show_in_sidebar"] is True
    robin = next(u for u in answer["users"] if u["name"] == "Robin")
    assert robin == {
        "id": people["admin"].id,
        "name": "Robin",
        "admin": True,
        "sees": True,
        "pending": False,
    }
    listed = {u["id"] for u in answer["users"]}
    for user in await hass.auth.async_get_users():
        assert (user.id in listed) is (user.is_active and not user.system_generated)


async def test_a_list_present_keeps_order_and_other_pages(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    sam = people["sam"]
    await _set_sidebar(hass, sam, {"panelOrder": ORDER, "hiddenPanels": ["energy"]})
    await _setup(hass, config_entry)
    client = await _client(hass, hass_ws_client, people["admin"])

    answer = await _switch(client, people["alex"], True)
    assert _panel(hass).require_admin is False
    assert await _sidebar(hass, sam) == {
        "panelOrder": ORDER,
        "hiddenPanels": ["energy", PANEL],
    }
    # Alex sees the page: nothing is hidden there.
    assert await _sidebar(hass, people["alex"]) is None
    found = {u["name"]: u for u in answer["users"]}
    assert found["Alex"]["sees"] and not found["Sam"]["sees"]
    assert not found["Sam"]["pending"]

    await _switch(client, people["alex"], False)
    assert _panel(hass).require_admin is True
    assert await _sidebar(hass, sam) == {
        "panelOrder": ORDER,
        "hiddenPanels": ["energy"],
    }
    assert CONF_VIEWERS not in config_entry.options


async def test_a_list_missing_waits_for_the_browser(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    sam = people["sam"]
    await _set_sidebar(hass, sam, {"panelOrder": ORDER})
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    answer = await _switch(admin, people["alex"], True)
    assert next(u for u in answer["users"] if u["name"] == "Sam")["pending"]
    assert await _sidebar(hass, sam) == {"panelOrder": ORDER}

    # Another user's browser says nothing about Sam.
    alex = await _client(hass, hass_ws_client, people["alex"])
    await _ask(alex, {"type": "dead_parrot/entry", "known": ["map"]})
    assert await _sidebar(hass, sam) == {"panelOrder": ORDER}

    browser = await _client(hass, hass_ws_client, sam)
    result = await _ask(browser, {"type": "dead_parrot/entry", "known": ["map"]})
    assert result["success"]
    assert await _sidebar(hass, sam) == {
        "panelOrder": ORDER,
        "hiddenPanels": ["map", PANEL],
    }
    answer = (await _ask(admin, {"type": "dead_parrot/viewers"}))["result"]
    assert not next(u for u in answer["users"] if u["name"] == "Sam")["pending"]

    # The key we created goes again when it is empty, the browser's pages
    # stay.
    await _switch(admin, people["alex"], False)
    assert await _sidebar(hass, sam) == {"panelOrder": ORDER, "hiddenPanels": ["map"]}


async def test_a_created_key_is_removed_again(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    sam = people["sam"]
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    await _switch(admin, people["alex"], True)
    browser = await _client(hass, hass_ws_client, sam)
    await _ask(browser, {"type": "dead_parrot/entry", "known": []})
    assert await _sidebar(hass, sam) == {"hiddenPanels": [PANEL]}
    await _switch(admin, people["alex"], False)
    assert await _sidebar(hass, sam) is None


async def test_hidden_by_the_user_before_is_never_removed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    sam = people["sam"]
    await _set_sidebar(hass, sam, {"hiddenPanels": [PANEL, "map"]})
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    await _switch(admin, people["alex"], True)
    assert await _sidebar(hass, sam) == {"hiddenPanels": [PANEL, "map"]}
    await _switch(admin, people["alex"], False)
    assert await _sidebar(hass, sam) == {"hiddenPanels": [PANEL, "map"]}


async def test_brought_back_by_the_user_is_not_hidden_again(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    sam = people["sam"]
    await _set_sidebar(hass, sam, {"hiddenPanels": []})
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    await _switch(admin, people["alex"], True)
    assert await _sidebar(hass, sam) == {"hiddenPanels": [PANEL]}

    # *Edit sidebar*: Sam brings it back.
    await _set_sidebar(hass, sam, {"hiddenPanels": []})
    await hass.auth.async_update_user(sam, name="Sam")
    await hass.async_block_till_done()
    browser = await _client(hass, hass_ws_client, sam)
    await _ask(browser, {"type": "dead_parrot/entry", "known": []})
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert await _sidebar(hass, sam) == {"hiddenPanels": []}


async def test_an_administrator_always_sees_it(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    before = dict(config_entry.options)
    # One wrong change refuses the whole message.
    for changes, code in (
        (
            [
                {"user_id": people["alex"].id, "sees": True},
                {"user_id": people["admin"].id, "sees": False},
            ],
            "not_allowed",
        ),
        (
            [
                {"user_id": people["alex"].id, "sees": True},
                {"user_id": "no_such_user", "sees": True},
            ],
            "not_found",
        ),
    ):
        result = await _ask(
            admin, {"type": "dead_parrot/viewers/save", "changes": changes}
        )
        assert result["error"]["code"] == code
    assert dict(config_entry.options) == before
    # Switched on, an administrator is not stored: they always see it.
    await _switch(admin, people["admin"], True)
    assert CONF_VIEWERS not in config_entry.options


async def test_the_entry_off_the_sidebar_and_back(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    hass.config_entries.async_update_entry(config_entry, options={CONF_PLAIN: True})
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data.coordinator
    admin = await _client(hass, hass_ws_client, people["admin"])
    result = await _ask(
        admin, {"type": "dead_parrot/viewers/save", CONF_SHOW_IN_SIDEBAR: False}
    )
    assert result["result"]["show_in_sidebar"] is False
    assert config_entry.options[CONF_SHOW_IN_SIDEBAR] is False
    assert _panel(hass).show_in_sidebar is False
    # The options of the gear keep it, and the entry was not reloaded.
    assert config_entry.options[CONF_PLAIN] is True
    assert config_entry.runtime_data.coordinator is coordinator

    await _ask(admin, {"type": "dead_parrot/viewers/save", CONF_SHOW_IN_SIDEBAR: True})
    assert CONF_SHOW_IN_SIDEBAR not in config_entry.options
    assert _panel(hass).show_in_sidebar is True


async def test_the_gear_keeps_who_sees_the_page(
    hass: HomeAssistant, config_entry: MockConfigEntry, people: dict[str, User]
) -> None:
    hass.config_entries.async_update_entry(
        config_entry,
        options={CONF_VIEWERS: [people["alex"].id], CONF_SHOW_IN_SIDEBAR: False},
    )
    await _setup(hass, config_entry)
    flow = await hass.config_entries.options.async_init(config_entry.entry_id)
    schema = flow["data_schema"].schema
    defaults = {
        str(key): key.default()
        for key in schema
        if callable(getattr(key, "default", None))
    }
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], user_input=defaults
    )
    assert result["type"] == "create_entry", result
    await hass.async_block_till_done()
    assert config_entry.options[CONF_VIEWERS] == [people["alex"].id]
    assert config_entry.options[CONF_SHOW_IN_SIDEBAR] is False


async def test_a_removed_user_is_forgotten(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
) -> None:
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    await _switch(admin, people["alex"], True)
    await hass.auth.async_remove_user(people["alex"])
    await hass.async_block_till_done()
    assert config_entry.options.get(CONF_VIEWERS, []) == []
    assert _panel(hass).require_admin is True


async def test_removing_the_integration_gives_the_entry_back(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    hass_storage: dict[str, Any],
    people: dict[str, User],
) -> None:
    sam = people["sam"]
    await _set_sidebar(hass, sam, {"hiddenPanels": ["map"]})
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    await _switch(admin, people["alex"], True)
    await hass.async_block_till_done()
    assert await _sidebar(hass, sam) == {"hiddenPanels": ["map", PANEL]}
    assert sam.id in hass_storage[viewers.STORE_KEY]["data"]

    await hass.config_entries.async_remove(config_entry.entry_id)
    await hass.async_block_till_done()
    assert await _sidebar(hass, sam) == {"hiddenPanels": ["map"]}
    assert viewers.STORE_KEY not in hass_storage


async def test_a_failing_sidebar_is_a_warning_only(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    hass_ws_client,
    people: dict[str, User],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _set_sidebar(hass, people["sam"], {"hiddenPanels": []})
    await _setup(hass, config_entry)
    admin = await _client(hass, hass_ws_client, people["admin"])
    with patch.object(viewers, "async_user_store", side_effect=OSError("disk full")):
        answer = await _switch(admin, people["alex"], True)
    assert "could not be changed" in caplog.text
    # The lock does not depend on it.
    assert next(u for u in answer["users"] if u["name"] == "Alex")["sees"]
    assert _panel(hass).require_admin is False
    sam = await _client(hass, hass_ws_client, people["sam"])
    result = await _ask(sam, {"type": SUBSCRIBE, "tab": "overview", "language": "en"})
    assert result["error"]["code"] == "unauthorized"
