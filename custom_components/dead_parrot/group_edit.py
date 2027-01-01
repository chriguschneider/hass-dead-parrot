"""Change a group of one's own: the rules the form of a group and the actions
`set_group` and `remove_group` share (ADR-0010 sections 1 to 3, ADR-0014
section 9). Nothing here reloads the entry: that would start the quiet 10
minutes again."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from . import groups, texts
from .const import DOMAIN
from .coordinator import own_groups

NO_NAME = "no_name"
NAME_EXISTS = "name_exists"


def name_error(entry: ConfigEntry, name: str, group_id: str | None) -> str | None:
    """Why a name, stripped, cannot be taken: empty, or the name of another
    group in other letters, also the name an automatic group has on the page
    in German or English (#201)."""
    if not name:
        return NO_NAME
    taken = {
        texts.group_title(key, english, lang).casefold()
        for key, english in groups.TITLES.items()
        for lang in texts.LANGUAGES
    } | {
        subentry.title.strip().casefold()
        for subentry in entry.subentries.values()
        if subentry.subentry_type == groups.SUBENTRY_TYPE
        and subentry.subentry_id != group_id
    }
    return NAME_EXISTS if name.casefold() in taken else None


def chosen_once(device_ids: Iterable[str], main_of: Callable[[str], str]) -> list[str]:
    """The devices chosen, each once: two registry entries of one device are
    the same device (#59); the first given is kept."""
    found: dict[str, str] = {}
    for device_id in device_ids:
        found.setdefault(main_of(device_id), device_id)
    return list(found.values())


@callback
def take_devices(
    hass: HomeAssistant,
    entry: ConfigEntry,
    main_of: Callable[[str], str],
    device_ids: Iterable[str],
    group_id: str | None,
) -> None:
    """A device chosen for a group leaves the group of one's own it was in."""
    others = {
        subentry_id: chosen
        for subentry_id, chosen in own_groups(entry).items()
        if subentry_id != group_id
    }
    for subentry_id, kept in groups.without(others, list(device_ids), main_of).items():
        subentry = entry.subentries[subentry_id]
        hass.config_entries.async_update_subentry(
            entry, subentry, data={**subentry.data, groups.DEVICES: list(kept)}
        )


@callback
def rename(hass: HomeAssistant, entry: ConfigEntry, group_id: str, name: str) -> None:
    """The device of the group is named after it; a name the user gave the
    device wins anyway."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier((DOMAIN, group_id), entry.entry_id)
    if device is not None and device.name != name:
        dev_reg.async_update_device(device.id, name=name)
