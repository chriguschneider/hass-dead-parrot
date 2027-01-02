# Settings

Change a check, mute what is known, and make checks of your own. Back to the
[README](../README.md); a German version is in the
[Anleitung](de/anleitung.md). Every action here is for administrators only.

- [On the device page](#on-the-device-page)
- [Groups](#groups)
- [Changing a check](#changing-a-check)
- [Muting what is known](#muting-what-is-known)
- [Own checks](#own-checks)
- [The page in the sidebar](#the-page-in-the-sidebar)
  ([who sees it](#who-sees-the-page))
- [The entry in the sidebar](#the-entry-in-the-sidebar)

The built-in defaults are in [checks.md](checks.md); every action and its
fields are listed in [reference.md](reference.md#actions).

## On the device page

Devices have up to three controls for settings and six for the battery under
*Configuration* on their device page, for administrators only. They show and change the same
settings as the actions below: a change by action shows there at once, and
the other way round.

- **When offline** (`select.<device>_when_offline`): the level of `offline`,
  on every device that is not left out, also on one not checked by default
  (such as a TV) and on one where it is switched off.
  The first option is the default and says what it is, for example
  *Default: daily*: the level of the device's group, after a setting for
  the group or for all devices and after the [device library](library.md)
  where it knows the model. Then `critical`,
  `daily`, `info` and `off`. Choosing a level is `dead_parrot.set_check`
  with `check: offline`, this device and that `level`, and keeps a waiting
  time set for this device; choosing the default takes back level and
  waiting time of this device, so the library's values apply again. The
  attribute `after` shows the waiting time that applies now, in minutes;
  `source` is `library` when the library gives the level or the waiting time
  the default brings back, else `default`.
- **Offline after** (`number.<device>_offline_after`), on the same devices:
  the waiting time of `offline` that applies to this device, in minutes, 1 to
  20160 (14 days). Setting it is `dead_parrot.set_check` with
  `check: offline`, this device and that `after`. Unavailable while the
  check is off; a time set here comes back when it is switched on again.
- **Muted** (`switch.<device>_muted`), on every device with a Health sensor:
  on mutes the whole device until you
  switch it off. A mute with a date (`dead_parrot.mute` with `until`) turns
  it on too, with the attribute `until`, and it goes off by itself when that
  mute ends. Off ends the mute of the device; a mute of a single check is not
  shown here and stays.

A device that could be installed automatically has a fourth control,
*Updates*; see [Updates](#updates).

A device whose only check is switched off has no Health sensor, as nobody
checks it, and nothing to mute: it keeps *When offline* alone. Its default
option, or another level, switches the check on again and brings Health and
*Muted* back. Waiting times for all devices, battery limits and mutes with a
date are changed with the actions.

Switching a check off, in any way, or leaving a device out is not the end of a
problem: nothing is sent, not even "fine again". When it is checked again and has
been offline without a break, the outage keeps its old start; if it came back
in between, or that cannot be known, it starts anew. A critical problem that
had been sent is not sent a second time.

## Groups

Every watched device is in one automatic group by its kind, such as `locks`,
`zigbee` or `other`; the table is in [checks.md](checks.md#offline). Each
group that has a device gets a page of its own below the Dead Parrot device,
under *Devices*, with:

- **When offline** (`select.dead_parrot_<group>_when_offline`): the level of
  `offline` for every device of the group. The first option is the default,
  the level of the table after a setting for all devices, for example
  *Default: critical*. Choosing a level is `dead_parrot.set_check` with
  `check: offline`, `group_id` and that `level`; choosing the default takes
  back level and waiting time of the group. The attribute `after` is the
  waiting time that applies to its devices, in minutes.
- **Offline after** (`number.dead_parrot_<group>_offline_after`): that
  waiting time, 1 to 20160 minutes. Setting it is `dead_parrot.set_check`
  with `check: offline`, `group_id` and `after`.
- **Updates** (`select.dead_parrot_<group>_updates`) and **Update waiting
  time** (`number.dead_parrot_<group>_update_waiting_time`), only while the
  group has a device that could be installed automatically; see
  [Updates](#updates).
- **Devices** (`sensor.dead_parrot_<group>_devices`, diagnostic): how many
  devices are in the group. Dead Parrot's own devices are never counted or
  watched.

`<group>` is the key of the group, or the name of a group of your own in
lower case with `_` for spaces (`Back garden` is `back_garden`). Both
settings are for administrators only. Each of level and waiting time comes
from the first that sets it: the device, its group, all devices, the
[device library](library.md), the default of the group (the table). So a
setting of a device wins over its group, a group over all devices, and every
setting of yours over the library. A level or waiting time set on the page of
a group hides what the library knows about a model in it; a setting on the
device is the way out. The library never moves a device into another group.
Changing a group applies at once and does not reload Dead Parrot, so the
quiet ten minutes after a start do not begin again, and a problem that was
already reported is not sent again.

### Groups of your own

Under *Settings → Devices & services → Dead Parrot*, **Add group** makes a
group of your own:

- **Name**: not empty, and not the name of another group.
- **Devices**: any devices. A device is in one group only: one you choose
  here leaves another group of your own. A group of your own goes before the
  automatic groups.
- **When offline** and **Offline after**: as on the page of the group.
  Without a level of its own a group of your own is *Default: daily*, after
  720 minutes, as `other`. `critical` with the waiting time left as shown
  waits at most 15 minutes.

The gear of a group changes the same: name, devices, level and waiting time
of a group of your own; level and waiting time of an automatic group. Level
and waiting time are kept once, as the page of the group and
`dead_parrot.set_check` keep them; the form shows what applies now.

A device deleted from Home Assistant leaves its group; a device whose main
entry is deleted stays in it with the entry that carries it now, as its
settings do.

Each group is a config subentry of Dead Parrot. Deleting a group deletes its
settings and its page, and its devices are in their automatic group again. An
automatic group you delete comes back with its defaults at the next start.

## Battery type and changes

Every device with the check `battery` has six more controls under
*Configuration*, for administrators:

- **Battery type** (`select.<device>_battery_type`): one of the usual types
  (`AAA`, `AA`, `C`, `D`, `9V`, `CR2032`, `CR2450`, `CR2477`, `CR123A`, `CR2`,
  `CR1632`, `CR2430`, `LR44`, `18650`), `Rechargeable`, every other type
  stored or named by a device or by the library in the house, and
  `not_entered`, which takes back the type and the quantity entered. A type
  that is not in the list is entered with `dead_parrot.set_battery` and is an
  option from then on. Until one is entered it shows what the device names
  itself (Matter, `source: sensor`), else the type entered for another device
  of the same manufacturer and model in the house (`source: same_model`), else
  the type of the [device library](library.md), then of the library of Battery
  Notes (`source: library`), else unknown. A type that was entered is never
  changed by the library.
- **Battery quantity** (`number.<device>_battery_quantity`): how many, a whole
  number from 1 to 100. Choosing a type keeps the quantity shown, and the
  other way round. Until one is entered it comes with the type, with the same
  `source`.
- **Battery replaced** (`date.<device>_battery_replaced`): the day of the last
  change. A date set here corrects the last change, or is the first one. Its
  attribute `source` is `detected` when Dead Parrot entered the change itself.
- **Battery replaced now** (`button.<device>_battery_replaced_now`): a change
  now. The changes before it are kept.
- **Battery change: yes** and **Battery change: no**
  (`button.<device>_battery_change_yes`, `button.<device>_battery_change_no`):
  the answer to a detected change, see below.

`dead_parrot.set_battery` sets `type`, `quantity`, `note` and every change
(`replaced`, moments with a time zone, none in the future; replaces those
stored) of one device. To move the data from Battery Notes, call it once per
device with the values of that device; `dead_parrot.get_batteries` lists every
device with its level, type, quantity, note and changes to check the result.
The data are in `.storage/dead_parrot.batteries`, move with the device like
the settings (#59) and stay for 30 days after the device is deleted, as long
as Home Assistant gives a device that is added again its old id.

### Detected battery changes

Once a day, at the summary time (option `summary_time`, also without a
message target), Dead Parrot reads the hourly statistics of the last 60 days of
every battery sensor and looks for a new battery (ADR-0011). Left out are
binary battery sensors, the type `Rechargeable`, devices that charge
themselves and sensors without statistics. When Home Assistant was not running
at that time, the look is made up once after the startup grace.

- **A change found is a question.** *Battery change: yes* enters it at the
  moment it was found, *Battery change: no* enters nothing. Both are
  unavailable while there is no question; a question closes by itself after
  14 days. `dead_parrot.get_batteries` shows it as `question`,
  `dead_parrot.answer_battery_change` answers it. With a message
  target the question also comes to the phone ([messages.md](messages.md)).
- **It stops asking once learned.** After 5 Yes in a row to `sure` questions,
  over the whole house, a `sure` change is entered without asking; the date
  then has `source: detected`. *Battery change: no* takes such an entry back
  for 30 days, as does leaving it out of `replaced` in
  `dead_parrot.set_battery`; both start the count again at 0. An `unsure`
  change is always asked, and so are three or more devices of one model
  whose battery rose within 24 hours: they are never entered by themselves,
  and their answers do not count.
- **Never twice.** A change entered by hand within 3 days of a found one is
  the same change: it is neither asked nor entered again. The date or
  *Battery replaced now* within 3 days of an open question answer it with Yes,
  at the moment found. After a question or an entry the device is left alone
  for 14 days.
- **New firmware** within a day of the rise keeps a change from being `sure`:
  Dead Parrot keeps the moment a device last reported a new firmware version
  for 14 days.

## Changing a check

Every built-in check can be changed for one fault or value sensor, one device
or all devices, with `dead_parrot.set_check`; `offline` also for one group
(`group_id`). The most specific setting counts, field by field: sensor, then
device, then group, then all, then for `offline` the
[device library](library.md), then the built-in default. A device that only
changes its waiting time keeps the level set for all devices.

| Field | For | Meaning |
|---|---|---|
| `level` | every check | `critical`, `daily`, `info`, or `off`: the check is not there. `signal` takes only `off`. |
| `after` | `offline`, `fault:…` | Minutes until it is a problem (0 to 20160, 14 days). |
| `limits` | `battery`, `value:…` | `battery`: percent per level, replaces the [battery table](checks.md#battery). `value:…`: the limit per level in the unit of the sensor (hours for `value:backup`), each step waiting as long as the built-in step of its level, or as the first built-in step for a level that has none. A level that is missing is not used. Not together with `level`, except `off`. `level` alone gives every battery step that level; a value check keeps one step, the one that holds first, with that level. |
| `count` | `dropouts` | Dropouts within one hour (2 to 100). |
| `urgent` | all but `signal` | A critical problem breaks through a silent phone (see [messages.md](messages.md#a-silent-phone)). |

- `check` is `offline`, `dropouts`, `battery`, `signal`, `fault:<key>` or
  `value:<key>` as the Health sensor lists it, without an appended registry
  id. `entity_id` is for a fault or value sensor only, `device_id` may be any
  device of a group; without both the setting is for all devices.
  `group_id` is the id of the group's config subentry or the key of an
  automatic group, such as `locks`; a group of your own has its id only.
  Own checks
  are changed with `dead_parrot.set_own_check`, see below.
- A fault sensor without a default becomes a normal check once it has a
  level, waiting 5 minutes unless `after` is set. This does not reach a
  service: one whose fault sensors all lack a default does not appear at all. `offline` of a device not
  checked by default needs a level, and then waits as long as its group (12
  hours) unless `after` is set. The same holds where the library switches
  `offline` off for a model; where it gives a level, the check is on.
  A service has no `offline`: a level for its group or all devices does not
  reach it, only one set with its `device_id` switches the check on.
- **Critical is quick.** Where `offline` gets the level `critical` without an
  `after` in the same setting (or a more exact one), at most 15 minutes
  apply: a device that would wait 12 hours waits 15 minutes, one that waits 5
  minutes still waits 5. An `after` set with it, or for the device under
  `critical` for all devices, always wins. A `critical` from the library
  without its own `after` is quick too.
- `signal: off` leaves the signal out of the Health; the usual level is still
  learned and its incidents stay.
- A change applies at once. A changed waiting time counts from the stored
  start of the outage or fault, not from the change. A new level or `urgent`
  keeps a running problem and its start, so changing `daily` to `critical`
  sends one critical message and no "OK again". A new limit or number is
  judged afresh, without the 2 % or 5 points of the old one: a disk at 86 %
  is fine with a limit of 87, and with a limit of 80 its problem goes on
  with its old start; a waiting time that only runs starts again with a new
  limit. A level that is newly reached by a new limit also starts its waiting
  time from the change, even while another level is already running. The same
  holds for `dead_parrot.reset_check` and for an edited own
  check.
- `dead_parrot.reset_check` removes the setting of one scope: what is below it
  applies again. With `fields: [level]` or `[after]` (or `install`, `wait`)
  only that field goes back and the rest of the setting stays.
- `dead_parrot.get_settings` returns every setting with its registry id,
  name and entity id and the built-in default it replaces, and every mute
  with its device id, name, check and end (`until`, null without an end). A
  setting of a group has `group_id`, its key (`group`, null for a group of
  your own) and its `name`.
  For `offline` of a device whose model the library knows, the default is
  the library's level and waiting time over those of its group, with
  `source: library`.
  Under `defaults` it lists the
  built-in defaults for all devices of `offline` (the row "everything else"),
  `dropouts`, `battery` and `signal`, and the waiting time of a fault sensor
  without a default. The fault and value tables and the other rows of the
  offline table are not in that list; they are in [checks.md](checks.md), and
  a setting of such a check shows the default it replaces.
- Settings are kept in `.storage/dead_parrot.settings`, by registry id: a
  rename keeps them, a deleted device or sensor takes them along (a disabled
  one does not). Removing the integration deletes the file.

Examples (invented names):

```yaml
# A device that may be off for two days.
action: dead_parrot.set_check
data:
  check: offline
  device_id: 0123456789abcdef0123456789abcdef  # Holiday lamp
  after: 2880
---
# A fault sensor without a default gets a level.
action: dead_parrot.set_check
data:
  check: fault:problem
  entity_id: binary_sensor.garden_pump_problem
  level: daily
---
# Battery limits for all devices.
action: dead_parrot.set_check
data:
  check: battery
  limits:
    daily: 20
    info: 40
---
# A disk above 80 % is worth knowing today, above 90 % at once.
action: dead_parrot.set_check
data:
  check: value:disk
  entity_id: sensor.system_monitor_disk_usage
  limits:
    daily: 80
    critical: 90
```

## Updates

The check `update` says whether the updates of a device may be installed
automatically, and how long a new version waits first
([ADR-0013](adr/0013-updates-one-after-the-other.md)). Nothing is installed by
Dead Parrot itself. The setting shows in `mode`, `due` and `position` of
`dead_parrot.get_updates` and in `sensor.dead_parrot_next_update` (the dry
run, [reference](reference.md)); `dead_parrot.take_update` hands out the next
due update to an automation that installs it.

| Field | Meaning |
|---|---|
| `install` | `automatic` or `manual`. |
| `wait` | Whole days a version waits before it may be installed, 0 to 60. |
| `level` | `critical`, `daily`, `info` or `off`: the level of a failed update, default `daily` ([checks.md](checks.md#failed-updates)). |

- It can be set for one device, one group (an automatic one, by its key, or
  one of your own, by its id) or all devices. Each field comes from the first
  that sets it: device, group, all; else `manual`, 7 days and `daily`.
  `after`, `limits`, `count` and `urgent` are refused for `update`, and
  `install` and `wait` for every other check. A device without an update
  entity has no check `update`.
- **Everything is `manual` at the start,** also after an update of Dead Parrot
  with settings that were stored before: nobody's device is updated because
  Dead Parrot was installed or updated.
- **Some devices are never automatic,** whatever is set: locks, garage doors
  and gates, valves, thermostats and water heaters, and any device that is
  not of a known integration or that others hang on. In a group on
  `automatic` such a device stays `manual` and `why` of `get_updates` says
  why; the other devices are `automatic`.
- **What would be next.** An update is `due` when it may be automatic, is set
  to `automatic` and has waited `wait` days since Dead Parrot first saw that
  version. Among the due ones the shorter install time goes first (Wi-Fi
  before Thread, Zigbee and Z-Wave), then the one due the longest, then by
  name; `position` 1 is the next one. A device with a `daily` or `critical`
  problem is passed over until that is over and does not hold back the others.
- **On the device page.** A group shows `select.dead_parrot_<group>_updates`
  (*Updates*: `default_manual` or `default_automatic`, `automatic`, `manual`)
  and `number.dead_parrot_<group>_update_waiting_time` (0 to 60 days), a
  device only `select.<device>_updates`, whose attribute `wait` is the waiting
  time that applies. Both are under *Configuration*, for administrators only,
  and show the same as `set_check`, in both directions. The first option
  says what the default is; choosing it takes back `install` of that scope,
  on a group `wait` too. A change on a group changes the default option of its
  devices, and nothing is reloaded. A device has the select only while it
  could be installed automatically (not a lock, valve, thermostat, water
  heater, garage door, gate or door, not a bridge, not of an unknown
  integration); a group has both controls only while it has such a device. A
  valve added to a device takes its select away and removing it brings it back;
  what was set stays stored and has no effect meanwhile. A waiting time for one
  device is set with `set_check`.
- **One at a time.** `dead_parrot.take_update` (administrators, with a
  response) answers the next due update and stores it as running before it
  answers, so a restart does not lose it. Whoever takes it must install it,
  e.g. with `update.install`. Nothing more is handed out while it runs, while
  an install started by hand on any device says `in_progress` (12 hours at
  most), and in the first ten minutes after Home Assistant started:
  `entity_id` is null and `reason` is `running` or `starting`; `nothing_due`
  when nothing is due, which is always the case while everything is
  `manual`.
- **Through, failed or stuck.** An install is through once the device is back
  for 5 minutes with another version or nothing offered. Still offered with
  the old version after 15 minutes, it failed: the queue is `stopped`
  (`reason: failed`) and only that device is handed out again, 24 hours later;
  after three failed attempts with one version not any more. A device that is
  not back, or still says `in_progress`, within the time of its integration
  stops it too (`not_back`, `hangs`); it goes on by itself when the device has
  the update. A restart gives a running install its time again.
- **What ends a stop.** Installing the update by hand, skipping the version,
  a newer version (it waits its `wait` days first), setting the device to
  `manual`, leaving it out, disabling or deleting it or its update entity. The
  last ones also drop an install that was handed out. Setting the device back
  to `automatic` starts the count of failed attempts again.
- **On the page in the sidebar.** The page of a group under *Setup → Groups*
  has the lists **Updates** (*Manual* or *Automatic*, and the default first)
  and, only while *Automatic* applies, **Update waiting time** (0, 1, 3, 7, 14,
  30 and 60 days, and the value that is set if it is another one), next to
  *When offline*. Each works at once, through `set_check` and `reset_check`
  with `check: update`; the default takes back `install` and `wait`. A group
  without a device that could be installed automatically has one line instead,
  *Updates are installed by hand*, with the reason. Under them a line says what
  is never automatic and that nothing is installed without the automation from
  the blueprint. The line of the group in the list says *updates automatic*
  when it is. The page shows what the device page shows, and the other way
  round.

```yaml
# Every Z-Wave device of the garden group waits 3 days, then may be automatic.
action: dead_parrot.set_check
data:
  check: update
  group_id: 0123456789abcdef0123456789abcdef  # Garden
  install: automatic
  wait: 3
```

## Muting what is known

`dead_parrot.mute` mutes a whole device, or one of its checks (`check`, as the
Health sensor lists it), until a date (the start of that day, local time) or a
date and time in the future; without `until` until it is unmuted, with
`muted_until: null`. **A muted problem stays visible:** the Health of
the device does not change and the check gets `muted_until`. Only
`sensor.dead_parrot_health` leaves it out: a muted problem counts under no
level and does not decide its state, and the attribute `muted` counts the
devices with at least one muted problem. A mute ends by itself at that moment,
noticed within a minute; `dead_parrot.unmute` ends it earlier, without
`check` every mute of the device. Both take a list of devices too; a mute of
a list is all or nothing.

```yaml
# The garden sensor is put away for the winter.
action: dead_parrot.mute
data:
  device_id: fedcba9876543210fedcba9876543210  # Garden sensor
  until: "2027-03-21"
```

## Own checks

`dead_parrot.set_own_check` makes a check of your own on any sensor. It has a
`name`, a sensor (`entity_id`), a `condition` and one or more steps, each with
a `value`, a `level` and a waiting time `after` in minutes:

| `condition` | `value` | A problem when |
|---|---|---|
| `on`, `off` | none | the state is `on` / `off` |
| `above`, `below` | a number | the state is a number above / below it |
| `equal`, `not_equal` | one or more texts | the state is one of them / none of them |
| `older_than` | hours | the state is a point in time and lies further back |
| `not_reported` | minutes | none of the chosen sensors (one to ten) has reported for that long |

- One step is given as `value`, `level` and `after`; several as `steps`, a
  list of them. The highest step that holds counts. `on`, `off` and texts
  have one step; every step has a level of its own, and a higher level needs
  a worse value. A wrong combination is refused with a message that says
  what is wrong.
- `above` and `below` end 2 % of the limit on the other side, at least 0.1.
- `unavailable` and `unknown` are unknown, except for `not_reported`, where
  they are no report. While `after` runs the check is `ok` with
  `reason: waiting`; the start survives a restart.
- `not_reported` reads when each sensor last reported, also the same value
  again, once a minute. Some networks leave the last values of dead devices
  in place, and a sensor that reports every few seconds is then the only
  sign. Its last report is stored. A problem stays over a reload (saving an
  option is one) and over a restart, until a sensor really reports again:
  after a start many integrations write the last known state again, so the
  first state of a sensor after a start is no report, the next one is.
  Without a problem the silence goes on counting over a reload; after a
  restart it counts from the start of Home Assistant, so a night with Home
  Assistant switched off raises no alarm.
- The check is named `own:<id>`; the answer of the action has it, and the id
  stays. It belongs to the device of its (first) sensor and shows in that
  device's Health, also when that device had none before. Muting, `off` and
  the messages work as for every other check; `urgent: true` breaks through a
  silent phone.
- A sensor **without a device** has no Health. Its check counts in
  `sensor.dead_parrot_health` like a device of its own and is listed in its
  attribute `own`; `dead_parrot.mute` and `dead_parrot.unmute` take its
  `check` alone.
- With `check` set to its key, `dead_parrot.set_own_check` changes an own
  check; `dead_parrot.remove_own_check` removes it and its mutes.
  `dead_parrot.get_settings` lists them in `own`. They are kept in
  `.storage/dead_parrot.settings`. A deleted sensor leaves its check
  `unknown` with `reason: missing`; it is not removed by itself.

Examples (invented names):

```yaml
# An error text that is not "no_error", after 10 minutes.
action: dead_parrot.set_own_check
data:
  name: Pool pump error
  entity_id: sensor.pool_pump_error
  condition: not_equal
  value: no_error
  level: daily
  after: 10
---
# A sensor without a device: the cellar humidity, in two steps.
action: dead_parrot.set_own_check
data:
  name: Cellar too damp
  entity_id: sensor.cellar_humidity
  condition: above
  steps:
    - value: 70
      level: daily
      after: 30
    - value: 80
      level: critical
      after: 30
---
# A network whose sensors fall silent while their values stay in place.
action: dead_parrot.set_own_check
data:
  name: Zigbee network silent
  entity_id:
    - sensor.hall_motion_illuminance
    - sensor.garden_sensor_temperature
    - sensor.attic_power
  condition: not_reported
  value: 30
  level: critical
```

## The page in the sidebar

Administrators get a page of Dead Parrot in the sidebar, with three tabs. Other
users see it only when they are switched on ([who sees the
page](#who-sees-the-page)), and it calls only actions of `dead_parrot`.

![The tab Today of the page, with what needs you now and soon](images/page.png)

- **Today** says in one sentence how the house is, then what needs you now and
  soon, and what is good to know. An integration that is not running is one
  entry with the devices that hang on it, with the reason Home Assistant gives:
  under *Good to know* from the first minute, and under *Soon* after 15
  minutes. Dropouts of network equipment that are over
  are still listed under *Good to know*, with their bars. Devices
  that are not back since a restart of Home Assistant are one entry with the
  time Home Assistant started; it goes when they are back.
- **House** shows each floor and room with a square per device. At the end it
  says which devices are not checked and why: you switched the check off, the
  device is left out in the options, it is often switched off, or it is no
  device to watch, such as a phone.
- **Setup** has five areas: *Devices*, *Groups*, *Battery types*, *Messages* and
  *Muted*, each with a line on what is set. What you switch or choose there
  works at once and says *Saved* below its box or in its row; what is a form has
  *Save*. *All other options* leads to the page of the integration.
  - *Devices* says how many devices are checked, lists those left out with
    *Check again*, and has a switch for each radio (Zigbee, Wi-Fi, Bluetooth,
    Z-Wave) whose signal is compared (`dead_parrot.set_watching`). *Leave a
    device out* is a form of its own: nothing is sent before *Save*.
  - *Battery types* lists each device with a battery and the type it needs, with
    *Missing* first. Choose a type from the list (`dead_parrot.set_battery`);
    *Not entered* takes back a type you entered by hand.
  - *Messages* has one switch for each target under *Send to*. Without a target
    that is on, no message is sent, and the page says so.

*Setup* has two views of the same settings, chosen at the top: *Overview* and
*Step by step*. What is set in one is set in the other. *Step by step* has five
steps, each with one question: *Devices* (is there anything Dead Parrot should not
check?), *Groups* (what is urgent, what can wait?), *Batteries* (which batteries
are missing? with *Leave out*), *Messages* (who gets them, and when?) and *This
page* (who should see it?), then a summary at `…/setup/start-1` to `…/setup/start-6`.
The rows are those of the areas, so a switch in a step does what it does in its
area, and every step is saved at once: whoever stops comes back to the same step.
The summary says where messages go, has one row per setting with *Change*
(*Catch up* for battery types that are still missing) and a button to *Today*. A new
installation opens with the first start, which offers *Step by step* or *Do it
myself*; a finished one opens with the overview, and going through the steps again
changes nothing by itself.

A new installation is not set up until its five steps are finished: until then
Dead Parrot sends no message, and at the end it looks at once, so a problem that
is open then is reported then (`dead_parrot.set_setup`). Saving the options (the
gear) also ends it, and an installation that existed before is set up. The
radios and the devices left out can also be changed from the page
(`dead_parrot.set_watching`); the gear keeps them too.

The box *This page* has, in this order, the switch *Show in the sidebar*, the
row *Who sees the page* (the names of the people switched on, or *only
administrators*), *All other options* and the switch for humour. Each works at
once and says *Saved*. Move the page with *Edit sidebar* in Home Assistant. The
number in its entry and the symbol are explained
[below](#the-entry-in-the-sidebar).

### Who sees the page

Who sees the page is chosen per person, from the users of Home Assistant.
**Administrators always see it; at first only they do.** Somebody who is switched
on (option `viewers`) may only read: *Today* and *House*, without *Setup*,
without a button that changes something, without links to pages of Home
Assistant, and without the reasons an integration gives for not running (they
can contain an address or an account). Somebody who is switched off sees *This
page is not shared with you.* The switches are on the page, in *Setup → This
page → Who sees the page*: one row per person with a round letter and the name
(*Administrator* under an administrator's name, who has the word *always* and
no switch), saved at once; for somebody whose sidebar has not been reached yet
it says that the entry goes the next time they open Home Assistant. The options
keep them when the gear saves, and a change does not reload Dead Parrot.

- **The lock is on the server.** Everybody else gets nothing of the page, and
  somebody switched off while the page is open gets nothing more at once.
- **The entry.** As long as nobody but administrators is switched on, nothing
  changes. With somebody else switched on, the entry is taken out of the sidebar
  of everybody who may not see the page, once: whoever brings it back with *Edit
  sidebar* keeps it, the order and other hidden pages stay, and an entry hidden
  by the user before is never brought back. When nobody is switched on any more,
  or Dead Parrot is disabled or deleted, what was hidden comes back. This uses
  the list *Edit sidebar* keeps, which is no public interface of Home Assistant;
  the lock does not depend on it. A user who has not opened Home Assistant since
  gets it hidden the next time, and the page where a user starts stays visible.
- Option `show_in_sidebar` off takes the entry out of every sidebar; the address
  `/dead_parrot` still works for who may see it.
- This is about the page only: entities, the event, the Health sensors,
  `dead_parrot.get_devices` and the card follow Home Assistant's own rights. The
  card's **This is normal now** (`dead_parrot.accept`) and
  `dead_parrot.confirm` are for administrators; automations may call both.

### Groups of your own, on the page

*Setup → Groups* has three levels. The list only leads on: one row per group
(name, and below it level, waiting time and number of devices), pressed as a
whole. Groups that are not checked stand at the end under *Not checked*, pale.
At the end, quiet, **Add a group of your own**; until there is one, a sentence
says what it is for.

Every group has a page of its own (`/dead_parrot/setup/group/<id>`). Each
setting is one row that works at once and says *Saved* below the box, or why it
was refused: *When offline* (an automatic group has the option *Default: …*) and
*Waiting time* (not shown when the group is not checked). Below, the box
*Devices* names the devices of the group with their room, at most 20, then *and
N more*. A group that is not there any more leads back to the list.

A group of your own has *Name and devices* first and **Delete group** last. The
form, on a page of its own (`…/setup/newgroup`, `…/setup/editgroup/<id>`), has a
name, a search field and a list of
devices, each with its room and the group it is in now. The search looks in
name and room and ignores case; what you chose stays chosen while you search,
and the number chosen is shown. A device that is in another group of your own
says *moves from* that group. **Save** makes or changes the group and leads
back: a new group to the list, whose row says *Saved*, an existing one to its
page. **Cancel** and the arrow forget what was typed.

![Setup, Groups: a group of your own with the question before it is deleted](images/page-groups.png)

Deleting a group of your own cannot be undone, so **Delete group** asks
first, in place of the button: its devices go back to their automatic groups,
and what is set for it is gone. *Keep* and Escape send nothing. An error, such
as a name another group has, stands below the field it is about, and what you
typed in the other fields stays. The form calls `dead_parrot.set_group`, the
delete button `dead_parrot.remove_group`.

The page says the levels in other words than a device page:

| On the page | On a device page |
|---|---|
| Report at once | `critical` (*Critical*) |
| Once a day | `daily` (*Daily*) |
| Only show | `info` (*Info*) |
| Do not check | `off` (*Off*) |

## The entry in the sidebar

The entry of the page in the sidebar says whether something needs you, without
opening it. The number is that of *Needs you* on the page: every device for now
or soon, each once, that is not muted, and an integration that does not run
counts 1, not its devices. Four sensors of one model with the same low battery
are one entry, but they count 4.

| State | Name | Symbol |
|---|---|---|
| Something needs you now | Ex-parrot (1) | the parrot hangs |
| Something for soon, nothing now | Just stunned (6) | the parrot sits |
| Nothing needs you | Dead Parrot | the parrot flies |
| Not known | Dead Parrot (?), or the number when there is something to look at | Home Assistant's bird |

The name follows the language of Home Assistant, not that of the single user. It
is plain ("Dead Parrot (6)") when the switch *I have no sense of humour* is on,
at an alarm (any critical fault or a moisture sensor, not muted, under *Now* or
*Soon*), and when nothing is known.

*Not known* never looks like *in order*: in the quiet ten minutes after a start,
while nothing can be judged, and when Dead Parrot has not been running for more
than ten seconds. A problem that needs you now shows at once, also right after
a start. Reloading Dead Parrot changes nothing.

The entry changes at most once in ten seconds: each change makes Home Assistant
build an open page anew, which goes on where you were. A name or symbol you gave
the entry in Home Assistant wins: with a name of your own the number is not
shown, with a symbol of your own the state is not. Only who [sees the
page](#who-sees-the-page) has the entry.

### Expressions of the parrot

The page may use short expressions that allude to the parrot. They come **in
addition to** the plain statement (what, where, how many, since when), never
instead of it.

| What | Expression |
|---|---|
| `offline`, critical | Ex-parrot |
| `dropouts` | Just stunned |
| `signal` | Pining for the fjords |
| battery low | Tired from squawking |
| a muted problem | Only resting |
| a value or own check with `older_than` or `not_reported` | Nailed to the perch |
| everything is fine | Beautiful plumage |

Everything else has none, above all no fault (smoke, water, gas). When every
device in *Now* is offline, the sentence on top says "2 ex-parrots". Messages to
the phone, entities, diagnostics, and the card are plain either way.

The switch **I have no sense of humour** (option `plain`, action
`dead_parrot.set_page`) turns the expressions off, and the sidebar shows
`mdi:check-circle` (in order), `mdi:alert-circle` (soon), `mdi:close-circle`
(now) and `mdi:help-circle` (not known) instead of the parrot; the number stays.
It is off from the start, also after an update.
