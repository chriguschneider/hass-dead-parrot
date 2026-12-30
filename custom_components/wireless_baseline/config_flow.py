"""Config flow for Wireless Baseline."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    DeviceSelector,
    DeviceSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_RADIOS,
    CONF_SHARED_MIN_DEVICES,
    DEFAULT_GONE_AFTER_MINUTES,
    DEFAULT_SHARED_MIN_DEVICES,
    DOMAIN,
    GONE_AFTER_RANGE,
    RADIOS,
    SHARED_MIN_DEVICES_RANGE,
)


def _whole_number(low: int, high: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=low,
            max=high,
            step=1,
            mode=NumberSelectorMode.BOX,
        )
    )


class IntegrationConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI setup. Nothing to ask: every signal sensor is found."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return IntegrationOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="Wireless Baseline", data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))


class IntegrationOptionsFlow(OptionsFlow):
    """Radios, devices to leave out, and the two waiting numbers.

    The "weaker than usual" rule has no option on purpose (ADR-0003).
    """

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_RADIOS]:
                errors[CONF_RADIOS] = "no_radio"
            else:
                return self.async_create_entry(
                    data={
                        CONF_RADIOS: user_input[CONF_RADIOS],
                        # An emptied optional field is missing from the input.
                        CONF_EXCLUDED_DEVICES: user_input.get(
                            CONF_EXCLUDED_DEVICES, []
                        ),
                        CONF_GONE_AFTER: int(user_input[CONF_GONE_AFTER]),
                        CONF_SHARED_MIN_DEVICES: int(
                            user_input[CONF_SHARED_MIN_DEVICES]
                        ),
                    }
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_RADIOS, default=list(RADIOS)): SelectSelector(
                    SelectSelectorConfig(
                        options=list(RADIOS),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_RADIOS,
                    )
                ),
                # Optional and without a default, so that it can be emptied:
                # the stored value is only suggested.
                vol.Optional(CONF_EXCLUDED_DEVICES): DeviceSelector(
                    DeviceSelectorConfig(multiple=True)
                ),
                vol.Required(
                    CONF_GONE_AFTER, default=DEFAULT_GONE_AFTER_MINUTES
                ): _whole_number(*GONE_AFTER_RANGE),
                vol.Required(
                    CONF_SHARED_MIN_DEVICES, default=DEFAULT_SHARED_MIN_DEVICES
                ): _whole_number(*SHARED_MIN_DEVICES_RANGE),
            }
        )
        suggested = user_input if user_input is not None else self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
