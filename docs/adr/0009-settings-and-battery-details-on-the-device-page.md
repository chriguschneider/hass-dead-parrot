# ADR-0009: Settings and battery details on the device page

- **Status:** Accepted, built step by step. Amends ADR-0008 sections 6 and 8
- **Date:** 2026-12-31

## Context

The level of a device can be changed with `dead_parrot.set_check` only, and
while everything is fine nobody sees which level applies. Looking at a device
page after the first beta, the owner asked for the settings to be on the
device (#73). ADR-0008 section 6 says "no entity per check", and section 8
says settings are changed from the card. Neither foresaw a setting shown
where the device is.

## Decision

### 1. Two controls per device, not one per check

Every device with a Health sensor gets entities of category `config`, through
`device_entry` like Health, without a device of their own. They are settings
of the device, not results of a check: the checks stay attributes of Health
(ADR-0008 section 6 holds for them).

- **`select` "When offline"** (`select.<device>_when_offline`), on every
  device that has the check `offline` without a setting on the device: every
  device of the registry that is not left out, checked by default or not, and
  with or without Health (#77). Options: the default with its meaning, then
  `critical`, `daily`, `info`, `off`. The default is an option of its own per
  level (`default_critical`, `default_daily`, `default_info`, `default_off`),
  and a device offers only the one that applies to it: the built-in default
  after the setting for all devices. When that changes, the options follow.
  Choosing a level is `set_check` with `check: offline`, the device and that
  `level`; the default option takes back the level only. A waiting time set
  with `set_check` stays in both directions. The attribute `after` is the
  waiting time that applies now in minutes, null while the check is off.
- **`switch` "Muted"** (`switch.<device>_muted`), on every device with a
  Health sensor. On mutes the whole device
  without an end, off ends the mute of the whole device. A mute with a date
  (`dead_parrot.mute` with `until`) still works; the switch is on while it
  runs and has the attribute `until`. A mute of a single check is not shown
  by the switch and is not ended by it.

### 2. Rules

- **One source of truth.** The entities read and write `settings.py`;
  nothing is stored in an entity. A change by action shows on the entity at
  once, and the other way round.
- **Administrators only,** as for the actions. Home Assistant hands the
  entity the context of the call; a user who is not an administrator gets
  `Unauthorized`, as from an admin action. A call without a user (an
  automation) is allowed, as for the actions.
- **Entity ids are English in every language** (#62); the names are
  translated.
- **A state is written only when it changes.** The coordinator tells every
  entity on each run; the entity compares what it would write with what it
  wrote. Measured in `tests/test_burst.py` with 451 devices: the house is
  looked at once during setup with or without these entities, each is written
  once at setup, and a burst in which every device goes offline writes none.
- **They follow the device.** A device that gets a new main entry (#59)
  gets them there, with its settings and mutes; a device that is left out,
  or no longer watched, loses them.
- **The select stays where the check is off (#77).** A device whose only
  check is switched off, or whose default is `off` (such as a TV), is checked
  by nobody: it has no Health (ADR-0008, `unknown` is never `ok`, and there
  is nothing to report) and so nothing to mute and no switch. The select
  stays alone, so that the check can be switched on where it was switched
  off; its default option, or any level, brings Health and the switch back.

### 3. A mute without an end

- It is kept in `.storage/dead_parrot.settings` with `until: null`. Stores
  written before it load unchanged.
- `dead_parrot.mute` without `until` mutes until unmuted.
- Health and the checks show `muted_until: null` while muted without an end;
  the key is missing when not muted, as before. `get_devices` has
  `muted_until: null` for both and `muted` (`true` or `false`) to tell them
  apart; in `get_settings` every listed mute is one, and `until: null` is one
  without an end.

### 4. Battery details (next issue)

Planned for the next issue, named here so they land in this ADR: the
battery of a device on its page (level and the limits that apply), read from
the same `battery` check. Battery limits stay in `set_check` until then.

### What stays in the actions

Waiting times, battery limits and mutes with a date stay in the actions and
come to the card later.

## Consequences

- Two more entities per watched device (ADR-0008 said one): 450 devices have
  900 more, each written only when what it shows changes. A device of the
  registry without a check has the select only (#77).
- Section 8 of ADR-0008 ("changed from the card by administrators only") now
  also means "from the device page".
- Changing the default of `offline` for all devices changes the options of
  every select, which Home Assistant writes to the entity registry.
- Adding an option or an attribute to these entities is public API.

Decided by: owner (#73).
