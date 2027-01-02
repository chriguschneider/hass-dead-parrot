# Reference

Every entity, attribute, action and option. Back to the
[README](../README.md); a German version is in the
[Anleitung](de/anleitung.md).

- [Health](#health)
- [Entities](#entities)
- [Actions](#actions)
- [Options](#options)

## Health

Every watched device gets one sensor **Health** on its own device page (for
example *Garden sensor Health*); Dead Parrot adds no device of its own
for it. Its state answers *what happens if I ignore it until tomorrow?*

| State | Meaning |
|---|---|
| `critical` | Act now: network equipment or a lock is offline, network equipment keeps dropping out, a fault sensor reports smoke, gas, carbon monoxide, heat, overheating, overpowering, overcurrent, overvoltage, a jammed lock or a failing disk, a disk, memory, processor temperature, pressure or Zigbee chip value is past its second limit or the last backup is older than 72 hours, or an own check or a changed check says `critical`. |
| `daily` | Broken, but it can wait until tomorrow: the device is offline for longer than its kind allows, its battery is below 10 % (or a battery binary sensor is `on`), a fault sensor reports a fault, a disk, memory, processor temperature, pressure or Zigbee chip value is past its first limit, the last backup is older than 36 hours, a vacuum brush, filter or sensor is worn out or its detergent is low, an own check or a changed check says `daily`, or it is gone or its signal is weaker than usual together with many other devices. |
| `info` | Good to know: the battery is below 30 %, the signal is weaker than usual, or it is weak (-75 dBm or less over the last 24 hours, even if that is usual), a Shelly needs a restart, a Synology has advice on its settings, a Brother printer reports a fault, the problem is explained by what the device hangs on, or an own check or a changed check says `info`. |
| `ok` | No check found a problem, and at least one could tell. |
| unknown | Nothing could be measured yet: still learning, no value, nothing that tells, or the integration never reports the device as gone (`bthome`). Unknown is never OK. |

The page in the sidebar names the levels of a check differently: *Report at
once* is `critical` (*Critical* on a device page), *Once a day* is `daily`
(*Daily*), *Only show* is `info` and *Do not check* is `off`.

The state is the highest level of the device's checks. The attribute `checks`
lists them (`signal`, `offline`, `dropouts`, `battery`, `update`, `fault:…`,
`value:…`, `own:…`; `update` only while it is a problem,
[checks.md](checks.md#failed-updates)), each with `answer` (`problem`, `ok`, `unknown`, or `unset` for a
fault sensor without a default), `level`, `reason` (`weaker`, `weak`, `learning_rule`, `gone`,
`waiting`, `dropouts`, `integration`, `low`, `fault`, `connection_lost`,
`offline`, `missing`, `failed`, `not_back`, `hangs`, or the
condition of a value or own check: `above`, `below`, `on`, `off`, `equal`,
`not_equal`, `older_than`, `not_reported`), `value` (dBm, `lqi` for Zigbee, dropouts in the last
hour, battery in percent, the number of a value check, or the age in hours of
a point in time) and `since`, `cause` when the problem is explained by what
the device hangs on, and `entity` for a fault, value or own check;
`adjusted: true` when a setting applies, `urgent: true` when it is urgent, and
`muted_until` while it is muted (null while muted without an end). It is not written to the recorder. A new
`value` alone updates the sensor at most once an hour; any other change at
once. The attribute `new` is `true` for a new device until it is confirmed,
`muted_until` is there while the whole device is muted, null without an end. A device that is no
longer watched loses the sensor; one you disabled stays disabled.

"Weak" is a fixed limit on purpose: it says that coverage is thin there, not
that something changed. It is never an incident and sends no event.

## Entities

| Entity | What it is |
|---|---|
| `sensor.dead_parrot_health` | The highest health of all watched devices, at least `daily` while an integration is not loaded. The attributes `critical`, `daily`, `info`, `ok`, `unknown` and `affected` (only problems explained by what the device hangs on) count the devices; each device counts once. `muted` counts the devices with a muted problem; one whose problems are all muted or explained counts under no level, not even `ok` or `unknown`. `integrations` lists the integrations not loaded for 15 minutes (`domain`, `since`), each once with its earliest `since`: an entry with several devices, or three or more entries with one device each that are all not loaded; a new attempt to set up does not start the 15 minutes again ([checks.md](checks.md#what-a-device-hangs-on)). `new` counts the devices not confirmed yet, `unset` the fault sensors without a default. `own` lists the own checks on sensors without a device, each counted like a device (`check`, `name`, `entity_id`, `area` of the entity or none, and the attributes of the check); it is not written to the recorder. `updates` says how many updates are open: `count`, and `by_integration` with `integration` and `count`, highest first; it counts enabled `update` entities that are `on` (a skipped version is `off`), not those of a device left out. It is information only: it changes neither the state nor any Health, sends nothing and is not written to the recorder ([checks.md](checks.md#open-updates)). |
| `sensor.dead_parrot_next_update` | What would be updated next, the dry run of [ADR-0013](adr/0013-updates-one-after-the-other.md); Dead Parrot installs nothing. `idle` (nothing is automatic), `waiting` (something is automatic but has not waited yet, has no first-seen moment or is passed over because of a `daily` or `critical` problem of its device), `due`, `running` (an install handed out by `dead_parrot.take_update` is not through yet, or one started by hand on any device says `in_progress`, for 12 hours at most) or `stopped` (a failed or stuck install holds back every other one). The attributes `device_id`, `name`, `entity_id`, `installed_version`, `latest_version` and `due` (the moment it has waited for) are those of the install that runs or stopped, else of the next update, else of the one that waits soonest; `since` is when it was handed out, started by hand or stopped, `reason` why it stopped: `failed` (still offered with the old version after 15 minutes), `not_back` (the device is not back within the time of its integration) or `hangs` (it still says `in_progress` then). The failed device is `due` again 24 hours after it failed. They are null when `idle`; all but `reason` are not written to the recorder. It turns to `due` by the clock and writes only when what it shows changes. |
| `sensor.dead_parrot_incidents` | Number of open incidents that are not ongoing. The attribute `incidents` lists every open incident, the ongoing ones too (`id`, `kind`, `radio`, `since`, `ongoing`, `shared`, `devices` with `device_id`, `name`, `area`, `entity`, `usual`, `current`, `kind`, `since`, `recovered`). `better` lists devices that connect clearly better than usual for less than 14 days (`device_id`, `name`, `area`, `entity`, `usual`, `current`, `since`), largest improvement first; it never counts and sends no event. `normal` and `learning` count the wireless devices as usual and still learning; `watched` counts them all: `normal` + `learning` + those in `better` + those with an open problem. A Zigbee device counts in `learning` (and so in `watched`) for as long as its rule is being learned ([signal.md](signal.md#which-devices)). The lists are not written to the recorder. |
| `event.dead_parrot_incident` | One event per step of an incident: `opened`, `grown`, `closed`, `accepted`. The incident comes with it as attributes. Use it in automations. |
| `button.dead_parrot_accept_all` | "This is normal now" for every open incident. Administrators only. |
| `select.<device>_when_offline` | On the device page of every device that is not left out, with or without a Health sensor, under *Configuration*: the level of `offline`. The default for this device (`default_critical`, `default_daily`, `default_info` or `default_off`: the level of its group, after a setting for the group or for all devices and after the [device library](library.md)), then `critical`, `daily`, `info`, `off`. The attribute `after` is the waiting time that applies now, in minutes, null while it is off; `source` is `library` when the library gives the level or the waiting time the default option brings back, else `default`. A level keeps the waiting time set for this device; the default option takes back level and waiting time. Administrators only; see [settings.md](settings.md#on-the-device-page). |
| `number.<device>_offline_after` | On the same devices, under *Configuration*: the waiting time of `offline` that applies to this device, in minutes, 1 to 20160. Setting it sets `after` of this device. Unavailable while the check is off. Administrators only. |
| `select.<device>_updates` | On the device page of a device that could be installed automatically, under *Configuration*: a device that no device hangs on, of a known integration, without a lock, valve, thermostat, water heater or garage door, gate or door among its entities. Options: the default (`default_manual` or `default_automatic`, only the one that applies: its group, after a setting for all devices), `automatic`, `manual`. Everything starts as `default_manual`. The attribute `wait` is the waiting time that applies, in days. Choosing is `dead_parrot.set_check` with `check: update`, this device and `install`; the default option takes back `install` of this device. It goes while the device has such an entity as a valve and comes back without it; a setting stays stored and has no effect meanwhile. A waiting time for one device is set with `set_check` and `wait`. Administrators only; see [settings.md](settings.md#updates). |
| `switch.<device>_muted` | On the device page of every device with a Health sensor, under *Configuration*: on while the whole device is muted, with the attribute `until` (null without an end). On mutes it until switched off; off ends the mute of the device, not those of its checks. Administrators only. |
| `select.<device>_battery_type` | On the device page of every device with the check `battery`, under *Configuration*: the battery type it needs, unknown when nothing names one. Options: the usual types (`AAA`, `AA`, `C`, `D`, `9V`, `CR2032`, `CR2450`, `CR2477`, `CR123A`, `CR2`, `CR1632`, `CR2430`, `LR44`, `18650`), `Rechargeable`, every other type stored, named by a device or by the library for a device in the house, and `not_entered`, which takes back the type and quantity entered. A type that was not entered comes from the device itself (`source: sensor`), from another device of the same manufacturer and model in the house (`source: same_model`), or from the device library, then the library of Battery Notes (`source: library`). Choosing a type keeps the quantity shown. Administrators only; see [settings.md](settings.md#battery-type-and-changes). |
| `number.<device>_battery_quantity` | On the same devices: how many batteries, 1 to 100, unknown when nothing says. A quantity that was not entered comes with the type and has the same `source`. Setting it keeps the type. Administrators only. |
| `date.<device>_battery_replaced` | On the same devices: the day of the last battery change, unknown without one. A date set here corrects the last change, or is the first one; the changes before it stay. A day within 3 days of an open question answers it with Yes. The attribute `source` is `detected` when Dead Parrot entered the change itself, null when it was entered by hand or answered with Yes. Administrators only. |
| `button.<device>_battery_replaced_now` | On the same devices: a battery change now. Every change is kept. Within 3 days of an open question it answers Yes; within 3 days of a detected change it is that one. Administrators only. |
| `button.<device>_battery_change_yes` | On the same devices: Yes to the question whether the battery was changed; the change is entered at the moment Dead Parrot found. Unavailable without an open question. Administrators only; see [settings.md](settings.md#detected-battery-changes). |
| `button.<device>_battery_change_no` | On the same devices: No to the open question, nothing is entered. Without a question it takes back a change that Dead Parrot entered itself, for 30 days. Unavailable otherwise. Administrators only. |
| `select.dead_parrot_<group>_when_offline` | On the page of every group, below the Dead Parrot device, under *Configuration*: the level of `offline` for its devices. The default of the group (`default_…`: the table after a setting for all devices), then `critical`, `daily`, `info`, `off`. The attribute `after` is the waiting time that applies to its devices, in minutes. The default option takes back level and waiting time of the group. Administrators only; see [settings.md](settings.md#groups). |
| `number.dead_parrot_<group>_offline_after` | On the same page: the waiting time of `offline` for its devices, in minutes, 1 to 20160. Setting it sets `after` of the group. Administrators only. |
| `select.dead_parrot_<group>_updates` | On the page of a group that has a device that could be installed automatically ([ADR-0013](adr/0013-updates-one-after-the-other.md)), under *Configuration*: `automatic` or `manual` for its devices. The first option is the default (`default_manual` or `default_automatic`, only the one that applies: what a setting for all devices makes of it). Everything starts as `default_manual`. Choosing one is `dead_parrot.set_check` with `check: update`, `group_id` and `install`; the default option takes back `install` and `wait` of the group. It comes with the first such device and goes with the last. Administrators only; see [settings.md](settings.md#updates). |
| `number.dead_parrot_<group>_update_waiting_time` | On the same page, with the same select: the waiting time of updates for its devices, in whole days, 0 to 60. Setting it is `set_check` with `check: update`, `group_id` and `wait`. Administrators only. |
| `sensor.dead_parrot_<group>_devices` | On the same page, diagnostic: how many devices are in the group. |

An incident that has been open for 14 days stays on the list (`ongoing`) but
no longer counts.

The entity ids are the English ones above in every language of Home
Assistant, and the ids of a device's Health sensor and controls end in
`_health`, `_when_offline`, `_offline_after`, `_updates`, `_muted`, `_battery_type`, `_battery_quantity`,
`_battery_replaced`, `_battery_replaced_now`, `_battery_change_yes` and `_battery_change_no` after the device's name; the names shown are
translated. `<group>` is the key of a group: `pets`, `often_off`, `network`,
`locks`, `solar`, `bluetooth`, `matter`, `zwave`, `zigbee`, `wifi` or `other`
([checks.md](checks.md#offline)), or the name of a group of one's own, in
lower case with `_` for spaces ([settings.md](settings.md#groups-of-your-own)).

## Actions

| Action | What it does |
|---|---|
| `dead_parrot.accept` | Administrators: "This is normal now" for one incident (`incident_id`) or one device (`device_id`). An automation has no user and may call it. |
| `dead_parrot.confirm` | Administrators: "I know this device": one new device (`device_id`), or every new device without one. An automation has no user and may call it. |
| `dead_parrot.get_devices` | Returns every watched device with `device_id`, `name`, `area`, `health` (the state of its Health sensor, `null` for unknown), `new`, `muted` (`true` while the whole device is muted), `muted_until` (null when not muted or muted without an end) and `checks` as on the Health sensor. A device with a signal sensor also has `signal`: `radio`, `entity`, `usual`, `spread`, `current`, `unit` (`dBm`, or `lqi` for Zigbee) and `status` (`normal`, `better`, `weaker`, `gone`, `learning`, as the incidents sensor counts it). |
| `dead_parrot.set_check` | Administrators: change a check (`check`) for one fault or value sensor (`entity_id`), one device (`device_id`), one group (`group_id`, the id of its config subentry or its key; `offline` and `update` only) or all, with `level`, `after`, `limits`, `count`, `urgent`, and for `update` `install` and `wait`. Replaces only the fields given. |
| `dead_parrot.reset_check` | Administrators: remove the setting of a check for one fault or value sensor, one device, one group (`group_id`) or all. With `fields` (`level`, `after`, `install`, `wait`; one or more) only these go back to the default and the rest of the setting stays. |
| `dead_parrot.mute` | Administrators: mute a device (`device_id`, one or a list) or one of its checks (`check`, the same on every device of the list) `until` a date or a moment, without `until` until unmuted; an own check without a device by its `check` alone. All or nothing: a device that is unknown or lacks the check refuses the whole list, and the message names it. |
| `dead_parrot.unmute` | Administrators: end a mute earlier, of one device or a list; without `check` every mute of the device. |
| `dead_parrot.get_settings` | Administrators: returns every setting, each with the built-in default it replaces (for `offline` of a device the library's values over its group's, then with `source: library`; a setting of a group with `group_id`, its key `group`, null for a group of one's own, and `name`), every mute (`until` null without an end), the own checks (`own`, when there is one) and under `defaults` the built-in defaults for all devices of `offline` (the row "everything else"), `dropouts`, `battery`, `signal` and the waiting time of a fault sensor without a default. The fault and value tables are not in `defaults`; they are in [checks.md](checks.md). |
| `dead_parrot.test_message` | Administrators: sends one test message, clearly marked, to every message target; with `urgent: true` as an urgent one while `urgent_breaks_through` is on. The answer lists the targets that `failed`. |
| `dead_parrot.set_own_check` | Administrators: make an own check (`name`, `entity_id`, `condition`, `value`, `level`, `after` or `steps`, `urgent`), or change one with `check`. The answer has its `check`. |
| `dead_parrot.remove_own_check` | Administrators: remove an own check (`check`) and its mutes. |
| `dead_parrot.set_battery` | Administrators: set the battery of a device (`device_id`) with any of `type` (`2x AAA` sets the quantity too), `quantity`, `note` and `replaced` (one or several moments with a time zone, none in the future; replaces every change stored; leaving out a change that Dead Parrot entered itself takes it back). Only the fields given are replaced; null or an empty text takes one back. See [settings.md](settings.md#battery-type-and-changes). |
| `dead_parrot.get_batteries` | Administrators: returns every device with a battery, its check on or off, with `device_id`, `name`, `area`, `level` (the battery in percent, null for a binary sensor, none, or while the check is off), `type`, `quantity`, `source` (null when entered, else `sensor`, `same_model` or `library`), `note`, `replaced` (every change, oldest first) and `question` (the open question about a detected change with `moment`, `sure` and `asked`, else null). Once for all devices: `yes_in_a_row` (Yes to `sure` questions in a row) and `yes_needed` (5: from then on a `sure` change is entered without asking). |
| `dead_parrot.get_updates` | Administrators: returns every open update (an `update` entity that says `on`; a skipped version and a device left out are not listed) as `updates`, each with `entity_id`, `device_id` (null without a watched device), `name`, `area`, `installed_version`, `latest_version`, `first_seen`, `mode` (`manual` unless the settings say `automatic` and nothing in `why` forbids it), `why` (why it cannot be automatic: `integration`, `hangs_on_it`, `kind`, `cannot_install`, `updates_itself`, `beta` or `not_newer`; null when it could be), `due` (may be handed out now) and `position` (its place in the order of [ADR-0013](adr/0013-updates-one-after-the-other.md) section 4, 1 is next; null when not due, also when passed over because of a `daily` or `critical` problem). Works only with a response. |
| `dead_parrot.take_update` | Administrators, only with a response: hands out the next due update, one at a time, and stores it as running before it answers: `entity_id` (the `update` entity), `device_id`, `name`, `installed_version`, `latest_version`, and `reason` null. **Whoever takes it must install it**, e.g. with `update.install`; Dead Parrot calls no action of `update`. Without one `entity_id` is null and `reason` says why: `nothing_due`, `running` (an install runs, also one started by hand), `stopped` (a failure holds back every other one) or `starting` (the first ten minutes after Home Assistant started). See [settings.md](settings.md#updates). |
| `dead_parrot.answer_battery_change` | Administrators: answer the open question about a battery change of a device (`device_id`) with `changed` (`true` enters the change at the moment found, `false` enters nothing), as *Battery change: yes* and *no* and the phone do. Refused without an open question; unlike *Battery change: no* it never takes back a change entered without asking. |
| `dead_parrot.set_messages` | Administrators: change the options of the section *Messages* with any of `targets` (a list; empty is no messages), `summary_time`, `urgent_breaks_through`, `say_when_over` and `language` (`auto`, `de`, `en`). Only the fields given change; every other option stays. A change reloads the integration as saving the options does, the same values do not. Refused without a field, and for a target that is neither a notify action or entity nor chosen already. |
| `dead_parrot.set_page` | Administrators: change the option `plain` of the page (`true` or `false`); every other option stays. The integration is not reloaded: the page and the sidebar show the change at once. |
| `dead_parrot.set_watching` | Administrators: change what is watched with any of `leave_out` (a list of device ids, each a device Dead Parrot watches), `check_again` (a list of device ids; every entry of the options that belongs to the device is removed) and `radios` (the full list of radios that stay on: `wifi`, `bluetooth`, `zwave`, `zigbee`). It writes `excluded_devices` and `radios_off`; every other option stays. A change reloads the integration as saving the options does, the same values do not. Refused, and nothing written, without a field, for a `leave_out` device that is not watched, and for an empty `radios`. |
| `dead_parrot.set_setup` | Administrators: only for a new installation that is not set up yet, give `step` (1 to 5) to store the step it is at, or `done: true` to end the setup; exactly one. Until it ends no message is sent; at its end Dead Parrot looks at once, so a problem that is open then is reported then. Saving the options (the gear) ends it too. An installation that existed before is set up: both do nothing. The integration is not reloaded. |
| `dead_parrot.set_group` | Administrators: add a group of one's own with `name` and `devices` (a list), or change one with `group_id`: then only the fields given change. The answer has its `group_id`. A device chosen here leaves the group of one's own it was in; two registry entries of one device count once. By the rules of the form: refused for an empty name, the name of another group, an unknown device, an unknown group and an automatic group. Level and waiting time: `set_check` with `group_id`. Nothing reloads the integration. |
| `dead_parrot.remove_group` | Administrators: delete a group of one's own (`group_id`) as Home Assistant does: its devices go back to their automatic group, its settings are deleted. Refused for an unknown or automatic group. |

A wrong combination (an unknown check, `after` for `battery`, a moment in the
past, a sensor of another check) is refused with a message that says what is
wrong. How the settings work, with examples: [settings.md](settings.md).

## Options

Settings → Devices & services → Dead Parrot → **Configure**. Saving
reloads the integration; open incidents stay.

| Option | Meaning | Default |
|---|---|---|
| `radios` | Radios whose signal is compared: Wi-Fi, Bluetooth, Z-Wave, Zigbee (learned and shown only, see [signal.md](signal.md)). At least one. A device on a radio that is switched off keeps its Health, `offline`, `battery` and messages; only its signal is not compared. What is stored is `radios_off`, the radios switched off, so a radio added in a later version is on. | all |
| `excluded_devices` | Devices to leave out, from every check. Any registry entry of a device leaves out the whole device. | none |
| `gone_after` | Minutes a signal sensor stays unavailable until the device counts as gone in an incident (1 to 1440). Its health waits for the waiting time of its kind, unless the incident is shared. | 5 |
| `shared_min_devices` | Devices of one radio that go bad within 24 hours become one incident from this number on (2 to 50). | 5 |
| `targets` | Section *Messages*: where messages go, any number of `notify` actions (such as `notify.mobile_app_<phone>`) and notify entities. | none: no messages |
| `summary_time` | Section *Messages*: time of the daily summary. | 08:00 |
| `urgent_breaks_through` | Section *Messages*: checks marked `urgent` break through a silent phone. | on |
| `say_when_over` | Section *Messages*: replace a critical message by one that says it is over and how long it lasted. Off: it is only removed. | on |
| `language` | Section *Messages*: language of the messages, `auto` (that of Home Assistant), `de` or `en`. | `auto` |
| `plain` | The page: no expressions that allude to the parrot, and plain symbols in the sidebar. Not in the form of the options, but kept when it saves: change it with `dead_parrot.set_page`. Messages, entities and the card are plain either way. | off |
| `viewers` | The page: the users who are no administrators and may read the page, switched on one by one under *Setup*. Administrators always see it. See [settings.md](settings.md#who-sees-the-page). Not in the form of the options, but kept when it saves; a change does not reload the integration. | none: administrators only |
| `show_in_sidebar` | The page: `false` takes its entry out of the sidebar of everybody; its address still works. Stored only when off. Not in the form of the options, but kept when it saves; a change does not reload the integration. | on |
| `setup_step` | Not an option: a new installation stores the step (1 to 5) of its setup in the data of the entry, not in the options, until the setup is finished. Without it the installation is set up and sends messages. Change it with `dead_parrot.set_setup`; saving the options removes it. Not in the form. | none |
