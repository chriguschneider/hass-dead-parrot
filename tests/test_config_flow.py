"""The UI setup creates an entry, and only one."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.dead_parrot.const import DOMAIN


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Dead Parrot"


async def test_second_entry_is_refused(hass: HomeAssistant) -> None:
    first = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    await hass.config_entries.flow.async_configure(first["flow_id"], {})

    second = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert second["type"] is FlowResultType.ABORT
    assert second["reason"] == "single_instance_allowed"


async def test_no_update_interval_option(hass: HomeAssistant) -> None:
    # The check runs every five minutes, and "weaker than usual" has no option
    # (ADR-0003); the options are listed in tests/test_options.py.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["result"].supports_options
    form = await hass.config_entries.options.async_init(result["result"].entry_id)
    assert {str(k) for k in form["data_schema"].schema} == {
        "radios",
        "excluded_devices",
        "gone_after",
        "shared_min_devices",
        # The section of the messages (#52), see tests/test_notify.py.
        "messages",
    }
