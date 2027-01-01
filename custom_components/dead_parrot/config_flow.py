"""Config flow for Dead Parrot."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import uuid4

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import device_registry as dr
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
    TextSelector,
    TimeSelector,
)

from . import groups
from .checks import OFFLINE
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
from .coordinator import IntegrationCoordinator, own_groups
from .settings import GROUP, MAX_AFTER, Key, Setting

NOTIFY = "notify"
SEND_MESSAGE = "send_message"
# The fields of a group, named as the entities on its page.
CONF_WHEN_OFFLINE = "when_offline"
CONF_OFFLINE_AFTER = "offline_after"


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

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """The flow of "Add group" and the gear of every group (ADR-0010
        section 2)."""
        return {groups.SUBENTRY_TYPE: GroupSubentryFlow}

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


class GroupSubentryFlow(ConfigSubentryFlow):
    """Add a group of one's own, or change any group (ADR-0010).

    Name and devices are kept in the subentry, level and waiting time in the
    settings only (section 3), as the page of the group changes them. Nothing
    here reloads the entry: that would start the quiet 10 minutes again.
    """

    def _coordinator(self) -> IntegrationCoordinator | None:
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return None
        return entry.runtime_data.coordinator

    def _name_error(self, name: str, group_id: str | None) -> str | None:
        """Why a name cannot be taken: empty, or the name of another group."""
        if not name:
            return "no_name"
        taken = {
            subentry.title.strip().casefold()
            for subentry in self._get_entry().subentries.values()
            if subentry.subentry_type == groups.SUBENTRY_TYPE
            and subentry.subentry_id != group_id
        }
        return "name_exists" if name.casefold() in taken else None

    def _schema(
        self, coordinator: IntegrationCoordinator, own: bool, group_id: str | None
    ) -> tuple[vol.Schema, dict[str, Any]]:
        """The form of a group, and what it shows: the same as its page."""
        found = coordinator.devices.settings
        row = groups.OWN
        if group_id is not None:
            row = groups.row(self._get_entry().subentries[group_id].data) or row
        default = f"{groups.DEFAULT_PREFIX}{groups.offline_of(row, found, None).level}"
        current = _current(coordinator, group_id)
        shown: dict[str, Any] = {
            CONF_WHEN_OFFLINE: (
                default if current is None or current.level is None else current.level
            ),
            CONF_OFFLINE_AFTER: _minutes(groups.offline_of(row, found, group_id).after),
        }
        fields: dict[Any, Any] = {}
        if own:
            fields[vol.Required(CONF_NAME)] = TextSelector()
            # Optional: a group may be emptied.
            fields[vol.Optional(groups.DEVICES)] = DeviceSelector(
                DeviceSelectorConfig(multiple=True)
            )
        fields[vol.Required(CONF_WHEN_OFFLINE)] = SelectSelector(
            SelectSelectorConfig(
                options=[default, *groups.CHOICES],
                mode=SelectSelectorMode.DROPDOWN,
                translation_key=CONF_WHEN_OFFLINE,
            )
        )
        fields[vol.Required(CONF_OFFLINE_AFTER)] = _whole_number(1, _minutes(MAX_AFTER))
        return vol.Schema(fields), shown

    def _take_devices(
        self,
        coordinator: IntegrationCoordinator,
        device_ids: list[str],
        group_id: str | None,
    ) -> None:
        """A device chosen here leaves the group of one's own it was in."""
        entry = self._get_entry()
        others = {
            subentry_id: chosen
            for subentry_id, chosen in own_groups(entry).items()
            if subentry_id != group_id
        }
        changed = groups.without(others, device_ids, coordinator.devices.main_of)
        for subentry_id, kept in changed.items():
            subentry = entry.subentries[subentry_id]
            self.hass.config_entries.async_update_subentry(
                entry,
                subentry,
                data={**subentry.data, groups.DEVICES: list(kept)},
            )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a group of one's own: name, devices, level and waiting time."""
        if (coordinator := self._coordinator()) is None:
            return self.async_abort(reason="not_loaded")
        schema, shown = self._schema(coordinator, True, None)
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            if error := self._name_error(name, None):
                errors[CONF_NAME] = error
            else:
                device_ids = list(user_input.get(groups.DEVICES, []))
                given, _ = _changes(None, shown, user_input)
                unique_id = uuid4().hex
                if given.given():
                    coordinator.new_groups[unique_id] = given
                self._take_devices(coordinator, device_ids, None)
                return self.async_create_entry(
                    title=name,
                    data={groups.DEVICES: device_ids},
                    unique_id=unique_id,
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                schema, shown if user_input is None else user_input
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a group: name and devices of one's own, level and waiting
        time of every one."""
        if (coordinator := self._coordinator()) is None:
            return self.async_abort(reason="not_loaded")
        subentry = self._get_reconfigure_subentry()
        group_id = subentry.subentry_id
        own = groups.row(subentry.data) is groups.OWN
        schema, shown = self._schema(coordinator, own, group_id)
        if own:
            shown |= {
                CONF_NAME: subentry.title,
                groups.DEVICES: list(groups.chosen(subentry.data)),
            }
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input.get(CONF_NAME, subentry.title)).strip()
            if own and (error := self._name_error(name, group_id)):
                errors[CONF_NAME] = error
            else:
                given, taken_back = _changes(
                    _current(coordinator, group_id), shown, user_input
                )
                watcher = coordinator.devices
                key = Key(OFFLINE, GROUP, group_id)
                if given.given():
                    watcher.settings = watcher.settings.with_fields(key, given)
                if taken_back:
                    watcher.settings.reset_fields(key, *taken_back)
                if given.given() or taken_back:
                    coordinator.async_settings_changed()
                if not own:
                    return self.async_abort(
                        reason="reconfigure_successful",
                        translation_domain=HOMEASSISTANT_DOMAIN,
                    )
                device_ids = list(user_input.get(groups.DEVICES, []))
                self._take_devices(coordinator, device_ids, group_id)
                self._rename(group_id, name)
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=name,
                    data={**subentry.data, groups.DEVICES: device_ids},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                schema, shown if user_input is None else user_input
            ),
            errors=errors,
            description_placeholders={"name": subentry.title},
        )

    def _rename(self, group_id: str, name: str) -> None:
        """The device of the group is named after it; a name the user gave
        the device wins anyway."""
        dev_reg = dr.async_get(self.hass)
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, group_id), self._entry_id
        )
        if device is not None and device.name != name:
            dev_reg.async_update_device(device.id, name=name)


def _current(
    coordinator: IntegrationCoordinator, group_id: str | None
) -> Setting | None:
    if group_id is None:
        return None
    return coordinator.devices.settings.checks.get(Key(OFFLINE, GROUP, group_id))


def _changes(
    current: Setting | None, shown: dict[str, Any], user_input: dict[str, Any]
) -> tuple[Setting, tuple[str, ...]]:
    """What the form changes in the setting of the group."""
    level = user_input[CONF_WHEN_OFFLINE]
    return groups.edit(
        current,
        timedelta(minutes=shown[CONF_OFFLINE_AFTER]),
        None if level.startswith(groups.DEFAULT_PREFIX) else level,
        timedelta(minutes=int(user_input[CONF_OFFLINE_AFTER])),
    )


def _minutes(after: timedelta) -> int:
    return int(after.total_seconds() // 60)
