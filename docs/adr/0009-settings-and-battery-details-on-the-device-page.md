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

### 4. Battery type and changes (#74)

Dead Parrot takes over what many people use Battery Notes for: which battery
a device needs, and when it was changed. Battery limits stay in `set_check`.

- **Three controls** on every device with the check `battery`, category
  `config`, administrators only, no entity per check: `text` "Battery type"
  (`text.<device>_battery_type`), `date` "Battery replaced"
  (`date.<device>_battery_replaced`) and `button` "Battery replaced now"
  (`button.<device>_battery_replaced_now`).
- **Type and quantity** are one text, `2× AAA`. `AAA`, `2x AAA`, `2 x AAA`
  and `2×AAA` are read as quantity and type, other text as the type. A
  quantity of 1 is never shown with `1×`.
- **Where an unentered type comes from**, in this order: what was entered;
  the device's own type sensor (Matter `battery_replacement_description`,
  `source: sensor`); the type entered for another device of the same
  manufacturer and model (`source: same_model`, the one entered most often).
  With the device's type sensor its quantity sensor is read too (Matter
  `battery_quantity`, from Home Assistant 2026.12, `docs/upstream.md`); a
  quantity in the type text wins over it. Defaults still never look at an
  entity id.
- **Every change is kept**, oldest first; the date entity corrects the last,
  the button adds one. Nothing is thrown away.
- **Stored** in `.storage/dead_parrot.batteries`, by main device registry id,
  like the settings. It moves with the device (#59) and is kept 30 days after
  the device leaves the registry, as Home Assistant keeps the entry of a
  removed device (and gives it back with the same id) for as long. This is not
  a second history of levels (ADR-0002): it holds what the user entered.
- **Actions:** `dead_parrot.set_battery` (type, quantity, note, changes; only
  the fields given) to move the data from Battery Notes device by device, and
  `dead_parrot.get_batteries` to list them.
- **Battery Notes stays optional.** `battery` reads its `battery_plus` sensor
  first, then the device's own. When that sensor is gone (removed, or its
  config entry disabled) the next source answers. While it is there but
  `unavailable`, it stays the source and the battery is unknown. Either way no
  message is sent, no all-clear, and a running problem goes on.
- **Messages** of a low battery name the type and the last change when
  known: *Battery 8 %, needs 2× AAA, last changed on 3 November.*
- **Diagnostics** count devices with data and deleted ones, no names.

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
- Three more entities per device with a battery, and one more store file.

Decided by: owner (#73, #74).

## Amendment 2026-12-31: battery type from a list, quantity apart

- The `text` "Battery type" becomes a `select` "Battery type"
  (`select.<device>_battery_type`) and a `number` "Battery quantity"
  (`number.<device>_battery_quantity`, 1 to 100). A free text invites `AA`,
  `2xAA` and `Mignon` for one battery.
- **Options:** the usual types, `Rechargeable`, and every type that is stored
  or named by a sensor in this house, so that no type is ever lost. A type
  that is not in the list is entered with `dead_parrot.set_battery`.
- The option `not_entered` takes back what was entered; the entities then show
  what the device's own sensor or the same model says, with `source` as
  before, or unknown.
- The stored data do not change: type and quantity were kept apart already.
- The text entity is removed from the entity registry at the next start.

Decided by: owner.

## Amendment 2026-12-31: detected changes, types from the library (#95, #102)

- Two more buttons per device with a battery, `battery_change_yes` and
  `battery_change_no`, available only while there is something to answer or to
  take back. The date gets the attribute `source`, `detected` for a change that
  Dead Parrot entered itself.
- "Administrators only" has one exception: the answer from a phone that an
  administrator chose as a target (ADR-0011 section 4).
- A type nobody entered can come from the library, after the device's own
  sensor and the same model in this house: `source: library`.

Decided by: ADR-0011, ADR-0012.

## Amendment 2027-01-01: what was left for the card (ADR-0014)

What this ADR leaves to the card for later comes to the page in the sidebar.
Decided by: ADR-0014.

## Amendment 2027-01-01: updates (ADR-0013)

A device whose updates can be installed automatically gets a `select` "Updates"
(`select.<device>_updates`), with the rules of section 2. Decided by: ADR-0013.
