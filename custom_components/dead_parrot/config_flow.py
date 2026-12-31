"""Config flow for Dead Parrot."""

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
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)

from .const import (
    CONF_EXCLUDED_DEVICES,
    CONF_GONE_AFTER,
    CONF_LANGUAGE,
    CONF_RADIOS,
    CONF_RADIOS_OFF,
    CONF_SAY_WHEN_OVER,
    CONF_SHARED_MIN_DEVICES,
    CONF_SUMMARY_TIME,
    CONF_TARGETS,
    CONF_URGENT_BREAKS_THROUGH,
    DEFAULT_GONE_AFTER_MINUTES,
    DEFAULT_SHARED_MIN_DEVICES,
    DEFAULT_SUMMARY_TIME,
    DOMAIN,
    GONE_AFTER_RANGE,
    LANGUAGE_AUTO,
    LANGUAGES,
    RADIOS,
    SECTION_MESSAGES,
    SHARED_MIN_DEVICES_RANGE,
)

NOTIFY = "notify"
SEND_MESSAGE = "send_message"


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
            return self.async_create_entry(title="Dead Parrot", data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))


class IntegrationOptionsFlow(OptionsFlow):
    """Radios, devices to leave out, minutes until gone, devices for a shared
    incident, and the section *Messages*.

    The "weaker than usual" rule has no option on purpose (ADR-0003).
    """

    def _targets(self) -> list[str]:
        """The notify actions and entities there are, plus those chosen."""
        hass = self.hass
        actions = {
            f"{NOTIFY}.{name}"
            for name in hass.services.async_services_for_domain(NOTIFY)
            # These need an entity or are no phone: not a target of their own.
            if name not in (SEND_MESSAGE, "persistent_notification")
        }
        entities = set(hass.states.async_entity_ids(NOTIFY))
        chosen = set(self.config_entry.options.get(CONF_TARGETS, ()))
        return sorted(actions | entities | chosen)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_RADIOS]:
                errors[CONF_RADIOS] = "no_radio"
            else:
                given = user_input[SECTION_MESSAGES]
                return self.async_create_entry(
                    data={
                        # What is off: a radio added later is on (#62).
                        CONF_RADIOS_OFF: [
                            r for r in RADIOS if r not in user_input[CONF_RADIOS]
                        ],
                        # An emptied optional field is missing from the input.
                        CONF_EXCLUDED_DEVICES: user_input.get(
                            CONF_EXCLUDED_DEVICES, []
                        ),
                        CONF_GONE_AFTER: int(user_input[CONF_GONE_AFTER]),
                        CONF_SHARED_MIN_DEVICES: int(
                            user_input[CONF_SHARED_MIN_DEVICES]
                        ),
                        # Kept flat; a missing key means its default.
                        CONF_TARGETS: list(given.get(CONF_TARGETS, [])),
                        CONF_SUMMARY_TIME: given[CONF_SUMMARY_TIME],
                        CONF_URGENT_BREAKS_THROUGH: given[CONF_URGENT_BREAKS_THROUGH],
                        CONF_SAY_WHEN_OVER: given[CONF_SAY_WHEN_OVER],
                    }
                    # `auto` is stored as a missing key.
                    | (
                        {}
                        if (language := given.get(CONF_LANGUAGE, LANGUAGE_AUTO))
                        == LANGUAGE_AUTO
                        else {CONF_LANGUAGE: language}
                    )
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
                vol.Required(SECTION_MESSAGES, default={}): section(
                    vol.Schema(
                        {
                            # Optional and without a default: empty is no
                            # messages at all (ADR-0008 section 7).
                            vol.Optional(CONF_TARGETS): SelectSelector(
                                SelectSelectorConfig(
                                    options=self._targets(),
                                    multiple=True,
                                    custom_value=True,
                                    mode=SelectSelectorMode.DROPDOWN,
                                )
                            ),
                            vol.Required(
                                CONF_SUMMARY_TIME, default=DEFAULT_SUMMARY_TIME
                            ): TimeSelector(),
                            vol.Required(
                                CONF_URGENT_BREAKS_THROUGH, default=True
                            ): BooleanSelector(),
                            vol.Required(CONF_SAY_WHEN_OVER, default=True): (
                                BooleanSelector()
                            ),
                            vol.Required(
                                CONF_LANGUAGE, default=LANGUAGE_AUTO
                            ): SelectSelector(
                                SelectSelectorConfig(
                                    options=list(LANGUAGES),
                                    mode=SelectSelectorMode.DROPDOWN,
                                    translation_key=CONF_LANGUAGE,
                                )
                            ),
                        }
                    ),
                    {"collapsed": False},
                ),
            }
        )
        if user_input is not None:
            suggested = user_input
        else:
            options = self.config_entry.options
            off = options.get(CONF_RADIOS_OFF, ())
            suggested = dict(options) | {
                CONF_RADIOS: [r for r in RADIOS if r not in off],
                SECTION_MESSAGES: {
                    key: options[key]
                    for key in (
                        CONF_TARGETS,
                        CONF_SUMMARY_TIME,
                        CONF_URGENT_BREAKS_THROUGH,
                        CONF_SAY_WHEN_OVER,
                        CONF_LANGUAGE,
                    )
                    if key in options
                }
            }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
