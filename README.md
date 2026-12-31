<p align="center"><img src="https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/icon.svg" alt="Dead Parrot icon: a parrot hanging upside down from its perch" width="120" /></p>

<h1 align="center">Dead Parrot</h1>

<p align="center"><strong>Device health for Home Assistant.</strong></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-yellow.svg" /></a>
  <a href="https://hacs.xyz/"><img alt="HACS Custom" src="https://img.shields.io/badge/HACS-Custom-orange.svg" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/releases"><img alt="Downloads" src="https://img.shields.io/github/downloads/chriguschneider/hass-dead-parrot/total" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/chriguschneider/hass-dead-parrot/ci.yml?branch=master&label=CI" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/chriguschneider/hass-dead-parrot" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/commits/master"><img alt="Last commit" src="https://img.shields.io/github/last-commit/chriguschneider/hass-dead-parrot" /></a>
  <a href="https://buymeacoffee.com/chriguschneider"><img alt="Buy Me a Coffee" src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg" /></a>
  <a href="#ai-assisted-development"><img alt="AI Assisted" src="https://img.shields.io/badge/AI-assisted-2196F3.svg" /></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=chriguschneider&repository=hass-dead-parrot&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open in HACS" /></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/chriguschneider/hass-dead-parrot/issues">Issues</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

## What it does

Is that device dead, or is it only resting? Dead Parrot answers this for your
home. Every device gets a health state and is reported when it stays offline
for longer than its kind allows, when its battery runs low or when one of its
sensors reports a fault. A full disk, a hot processor or an old backup count
too, and so do checks of your own on any sensor. Wireless devices are also
compared with their own usual signal, described below
([ADR-0008](docs/adr/0008-one-state-per-device-made-of-checks.md)).

Most signal warnings use one fixed limit. In a real house that is wrong twice:
the sensor at the end of the garden has always been weak and warns forever,
while a device right next to its access point can lose most of its signal and
still look fine.

Dead Parrot compares every wireless device with **itself**:

- **Weaker than usual.** It learns the normal level and the normal ups and
  downs of each device and reports only a clear change.
- **Gone.** A device that stays unavailable for longer than a few minutes.
- **One problem, one warning.** If ten devices drop together, you get one
  incident with ten devices, which points to an access point or a receiver.
- **"This is normal now."** After moving something, accept the new level.

Everything stays on your system. It uses the history Home Assistant already
has, so there is usually no waiting before it works.

> **Status:** in development, not usable yet. The first release will be
> v0.1.0; progress is in the
> [issues](https://github.com/chriguschneider/hass-dead-parrot/issues).

## Installation

### HACS (recommended)

1. Click **Open in HACS** above, or in HACS → ⋮ → *Custom repositories* add
   `https://github.com/chriguschneider/hass-dead-parrot` as type *Integration*.
2. Download **Dead Parrot** and restart Home Assistant.
3. Settings → Devices & services → **Add integration** → *Dead Parrot*.

### Manual

Copy `custom_components/dead_parrot/` into your Home Assistant
`config/custom_components/` folder and restart.

## Configuration

Everything is set up on the integration page, without YAML. There is one
entry; adding it needs no input.

A German guide is in [`docs/de/anleitung.md`](docs/de/anleitung.md).

## What "usual" means

The usual level of a device is the median of its daily signal means over the
last 60 days, without today. A device is "weaker than usual" when its last 24
hours **and** its current value are at least 10 dB below that (or 3 times its
own usual ups and downs, if that is more), and the signal is at -65 dBm or
weaker. The rule has no setting: every device is compared with itself
([ADR-0003](docs/adr/0003-compare-each-device-with-its-own-usual-level.md)).

A device needs 7 days of history before it is judged; until then it is
`learning`. While a device has a problem its usual level is frozen, so a long
outage never becomes the new normal.

## Which devices are watched

**Offline** is checked for every device in Home Assistant, with these
exceptions:

- disabled devices and services (such as the sun or a backup); a service
  appears when a row of the fault table below with a level covers one of its
  sensors, and then only with its fault sensors,
- phones (`mobile_app`) and Bermuda, as they move or measure distance,
- devices without an enabled entity of their own integration (a device that
  only has entities of helpers such as Battery Notes),
- network clients that no other integration knows (a UniFi client device),
- the devices in the option `excluded_devices`.

A device can appear several times in Home Assistant: a Wi-Fi plug, for
example, has a device of its own integration and one of UniFi for the same
MAC address. Dead Parrot treats them as **one** device; its Health sensor is
on the device that is not the network client. UniFi network equipment
(routers, switches, access points) is watched.

A device is **offline** when all enabled entities of its own integration are
`unavailable`. Buttons, events, scenes and updates say nothing about that; a
device that has only those is unknown. UniFi network equipment is offline when
its state sensor says `disconnected`, `heartbeat_missed`, `isolated` or
`adoption_failed`; if that sensor is `unavailable`, the controller is missing
and the answer is unknown.

How long a device may be offline, and how urgent it is then, depends on its
kind. The first matching row counts:

| Device | Offline is a problem | Level |
|---|---|---|
| `cast`, `androidtv_remote`, `samsungtv`, `samsungtv_smart`, `music_assistant`, `prusalink`, `wake_on_lan` | not checked, switched off on purpose most of the day | - |
| `surepetcare` | after 1 hour | `daily` |
| UniFi network equipment (router, switch, access point) | after 15 minutes | `critical` |
| a device with a `lock` entity | after 15 minutes | `critical` |
| `huawei_solar` | after 20 hours; the modules sleep at night | `daily` |
| `smlight` | after 1 hour | `daily` |
| everything else | after 12 hours | `daily` |

Why 12 hours: with one hour, 6 of 10 days had something new, mostly lamps
without power for a while; with 12 hours two real outages were left in 10
days. A device with no check at all has no Health sensor.

While the waiting time runs, the check answers `ok` with `reason: waiting`
and `since`, so a dashboard can show it. The start of an outage survives a
restart. Nothing starts or ends in the first ten minutes after Home Assistant
has started, or while the device's integration is not loaded. Devices added,
removed, renamed, enabled or disabled are followed without a restart.

A wireless device whose signal sensor is unavailable for `gone_after` minutes
counts as gone for the incidents. For its health that says nothing on its
own: the waiting time above decides. Only when it is part of a shared
incident (many devices of one radio vanish together) is it `daily` at once.

### Dropouts

UniFi network equipment that keeps dropping out for a moment never stays
offline for 15 minutes, yet it is broken. The check `dropouts` counts every
change of its state sensor from online to offline (`disconnected`,
`heartbeat_missed`, `isolated`, `adoption_failed`); `unavailable` and
`unknown` in between are no dropout. Five dropouts within one hour are a
`critical` problem, with the dropouts of the last hour as `value` and the first
of them as `since`. It ends after 3 hours without a dropout. Measured on one
system: one access point dropped out about 7 times an hour for a minute each,
the six others never. Other devices are not checked for dropouts yet.

### Battery

A device with a battery gets the check `battery`, from the first of these
sources it has:

1. the battery sensor that Battery Notes adds to the device,
2. a sensor with device class `battery` of the device's own integration,
3. a binary sensor with device class `battery` (`on` is `daily`, without a
   value).

With several sensors of one source the lowest counts; `value` is in percent.

| Battery | Level |
|---|---|
| below 10 % | `daily` |
| below 30 % | `info` |

A problem ends only 5 points above its limit (at 15 % and 35 %), so that a
value going up and down around a limit does not come and go. An
`unavailable` battery is unknown, except while the whole device is offline:
then a low battery stays a problem with its last value, because that is why
it went away, also over a restart. `huawei_solar` (house storage),
`mobile_app`, `familylink`, `husqvarna_automower`, `dreame_vacuum` and `aiper`
have no battery to change and are not checked.

### Faults

Every fault sensor of a device gets a check of its own, named
`fault:<translation key or device class>` (for example `fault:smoke`), with
the sensor's entity id as `entity`. When a device has two sensors with the
same name, the first one keeps the plain name and the later ones get their
registry id appended; a name once given does not change. Fault sensors are binary sensors with device class
`problem`, `safety`, `smoke`, `gas`, `carbon_monoxide`, `heat` or `moisture`,
and what the table names. Only the sensors of the device's own integration
count, not those of helpers. The first matching row counts:

| Integration | Sensor | Level | Holds for |
|---|---|---|---|
| any | class `smoke`, `gas`, `carbon_monoxide`, `heat` | `critical` | at once |
| `unifiprotect` | `smoke_alarm_detected`, `co_alarm_detected` | `critical` | at once |
| `shelly` | `overheating`, `overpowering`, `overcurrent`, `overvoltage`, each also with `_with_channel_name` | `critical` | at once |
| `shelly` | `restart_required` | `info` | 1 hour |
| any | a lock in state `jammed` | `critical` | 1 minute |
| `synology_dsm` | `disk_exceed_bad_sector_thr`, `disk_below_remain_life_thr` | `critical` | 5 minutes |
| `synology_dsm` | `status` (advice on settings, not a defect) | `info` | 1 hour |
| `brother` | all | `info` | 1 hour |
| `miele` | `notification_active` | not watched, it also says that a programme has finished | |
| `miele`, `vzug`, `bright_side`, `bora_dryer`, `rpi_power`, `aquaforte_dm_vario_local`, `unifiprotect` | class `problem` | `daily` | 5 minutes |
| `dreame_vacuum`, `husqvarna_automower` | sensor `error`, anything but `no_error` (and `wait_updating` for the mower) | `daily` | 5 minutes |
| `huawei_solar` | sensors `alarm`, `alarms`, anything but `None` | `daily` | 5 minutes |
| any | class `moisture` | no default: a leak, or just rain | |
| any other | class `problem`, `safety` | no default | |

The sensor must be in its problem state (`on`, `jammed`, an error) for the
whole time in the last column; until then the check answers `ok` with
`reason: waiting` and `since`, and the start survives a restart. Why: a lock
reported `jammed` for less than 2 seconds four times while locking and once
for almost 8 hours; vacuums report an error for seconds on every return to
the dock; a tumble dryer had a problem for 43 seconds. An `unavailable` fault
sensor is unknown.

A fault sensor without a default answers `unset`: it is listed, has no level
and never changes the state of the device. `sensor.dead_parrot_health`
counts such sensors in `unset`.

### The system and other values

Some sensors of Home Assistant itself and of a few integrations get a check
`value:<key>` by their translation key. The highest step that holds counts;
the value must hold for the whole waiting time.

| Integration | Sensor | Check | `daily` | `critical` | Waits |
|---|---|---|---|---|---|
| `systemmonitor` | `disk_use_percent` | `value:disk` | above 85 % | above 90 % | 5 minutes |
| `systemmonitor` | `memory_use_percent` | `value:memory` | above 90 % | above 95 % | 5 minutes |
| `systemmonitor` | `processor_temperature` | `value:temperature` | above 75 °C | above 82 °C | 5 minutes |
| `systemmonitor` | `memory_pressure_some_avg60` | `value:memory_pressure` | above 10 % | above 20 % | 5 minutes |
| `systemmonitor` | `io_pressure_some_avg60` | `value:io_pressure` | above 30 % | above 50 % | 10 minutes |
| `systemmonitor` | `cpu_pressure_some_avg60` | `value:cpu_pressure` | above 30 % | above 50 % | 10 minutes |
| `smlight` | `zigbee_temperature` | `value:chip_temperature` | above 75 °C | above 85 °C | 5 minutes |
| `backup` | `last_successful_automatic_backup` | `value:backup` | older than 36 hours | older than 72 hours | none |
| `dreame_vacuum` | `main_brush_left`, `side_brush_left`, `filter_left`, `sensor_dirty_left`, `wheel_dirty_left` | `value:<key>` | below 1 | | 1 hour |
| `dreame_vacuum` | `detergent_status` | `value:detergent` | `low_detergent` | | 1 hour |

- A disk is a mount point: every `disk_use_percent` sensor is a check of its
  own; a second sensor with the same key on one device gets its registry id
  appended, as for fault sensors.
- `above` and `below` end only 2 % of the limit on the other side (at least
  0.1): a disk above 85 % is fine again at 83.3 % or less.
- System monitor and backup register their device as a service. Such a device
  appears when a row of the table matches one of its sensors, without
  `offline`.
- `dead_parrot.set_check` takes `limits` in the unit of the sensor for all but
  `value:detergent`, and `level` (`off` too); see below.

### What a device hangs on

A device hangs on its bridge (the device it is connected through in Home
Assistant) and, for a Wi-Fi device that UniFi also sees as a client, on the
access point the client was last connected to. When the device's `offline` or
`weaker` problem began at most 30 minutes before the problem (`offline` or
`dropouts`) of what it hangs on, or during it, the problem is explained: it gets
`cause` with the device id of the bridge or access point, and its level drops to
`info`. Such a device counts as `affected` in `sensor.dead_parrot_health`, not
under a level; its other checks count as usual. When the cause is over, its
devices have 15 minutes to come back.

When a device's integration is not loaded (it failed to set up or waits for a
retry) for 15 minutes, its devices have `offline` unknown with
`reason: integration`, and `sensor.dead_parrot_health` lists the integration in
`integrations` and is at least `daily`. This holds for an integration entry
with several devices, of which at least one has `offline` checked. Many
integrations have one entry per device (a relay, a printer, a television):
such an entry that is not loaded is simply its device being offline, judged
with its waiting time and level as above. A relay without power while Home
Assistant starts is offline from the start stored before the restart, or else
from the moment its entry was first seen not loaded after the first ten
minutes; a device whose `offline` is not checked stays unchecked.

### New devices

Everything present when Dead Parrot first runs counts as known. A device seen
later gets its defaults at once and has `new: true` on its Health sensor until
you confirm it with `dead_parrot.confirm`.

### Changing a check

Every check can be changed for one fault sensor, one device or all devices,
with `dead_parrot.set_check` (administrators only). The most specific setting
counts, field by field: sensor, then device, then all, then the built-in
default. A device that only changes its waiting time keeps the level set for
all devices.

| Field | For | Meaning |
|---|---|---|
| `level` | every check | `critical`, `daily`, `info`, or `off`: the check is not there. `signal` takes only `off`. |
| `after` | `offline`, `fault:…` | Minutes until it is a problem (0 to 20160, 14 days). |
| `limits` | `battery`, `value:…` | `battery`: percent per level, replaces the table above. `value:…`: the limit per level in the unit of the sensor (hours for `value:backup`), each step waiting as long as the built-in step of its level. A level that is missing is not used. Not together with `level`, except `off`; `level` alone gives every step that level. |
| `count` | `dropouts` | Dropouts within one hour (2 to 100). |
| `urgent` | all but `signal` | A critical problem breaks through a silent phone (see [Messages](#messages)). |

- `check` is `offline`, `dropouts`, `battery`, `signal`, `fault:<key>` or
  `value:<key>` as the Health sensor lists it, without an appended registry
  id. `entity_id` is for a fault or value sensor only, `device_id` may be any
  device of a group; without both the setting is for all devices.
- A fault sensor without a default becomes a normal check once it has a
  level, waiting 5 minutes unless `after` is set. `offline` of a device not
  checked by default needs a level, and then waits 12 hours unless `after` is
  set.
- `signal: off` leaves the signal out of the Health; the usual level is still
  learned and its incidents stay.
- A change applies at once. A changed waiting time counts from the stored
  start of the outage or fault, not from the change. A new level or `urgent`
  keeps a running problem and its start, so changing `daily` to `critical`
  sends one critical message and no "OK again". A new limit or number is
  judged afresh, without the 2 % or 5 points of the old one: a disk at 86 %
  is fine with a limit of 87, and with a limit of 80 its problem goes on
  with its old start; a waiting time that only runs starts again with a new
  limit. The same holds for `dead_parrot.reset_check` and for an edited own
  check.
- `dead_parrot.reset_check` removes the setting of one scope: what is below it
  applies again. `dead_parrot.get_settings` returns every setting and mute
  with registry ids, names and entity ids, each with the built-in default it
  replaces, and the built-in defaults for all devices.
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

### Muting what is known

`dead_parrot.mute` mutes a whole device, or one of its checks (`check`, as the
Health sensor lists it), until a date (the start of that day, local time) or a
date and time in the future. **A muted problem stays visible:** the Health of
the device does not change and the check gets `muted_until`. Only
`sensor.dead_parrot_health` leaves it out: a muted problem counts under no
level and does not decide its state, and the attribute `muted` counts the
devices with at least one muted problem. A mute ends by itself at that moment,
noticed within a minute; `dead_parrot.unmute` ends it earlier, without
`check` every mute of the device. Both are for administrators.

```yaml
# The garden sensor is put away for the winter.
action: dead_parrot.mute
data:
  device_id: fedcba9876543210fedcba9876543210  # Garden sensor
  until: "2027-03-21"
```

### Own checks

`dead_parrot.set_own_check` makes a check of your own on any sensor
(administrators only). It has a `name`, a sensor (`entity_id`), a
`condition` and one or more steps, each with a `value`, a `level` and a
waiting time `after` in minutes:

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

### Signal

The signal is compared for every device that has a signal sensor in dBm, on
Wi-Fi (the device has a MAC connection) or Bluetooth. The option `radios`
applies to this comparison and to incidents only. Incidents, events and the
card still come from these wireless devices alone.

Many integrations ship their signal sensor **disabled**. To watch such a
device, open its page in Home Assistant, choose the disabled signal entity,
open its settings and turn **Enabled** on. Dead Parrot picks it up
without a restart. Home Assistant keeps statistics only from the moment the
sensor is enabled, so a newly enabled sensor learns for 7 days first.

### Bluetooth

For a Bluetooth device the level is measured here, not read from its signal
sensor: it is the strongest signal any of your Bluetooth receivers (adapters
and proxies) hears from the device right now. Since Home Assistant 2026.12 a
battery-powered BTHome sensor shows the level of whichever receiver passed on
the last message first, which can be 20 to 50 dB weaker than the best one
([ADR-0006](docs/adr/0006-measure-bluetooth-at-the-strongest-scanner.md)).

- The device still has to have an enabled signal sensor to be watched, and
  that sensor is the `entity` shown for it. `usual` and `current` are the
  measured levels.
- Dead Parrot keeps the hourly means of this measurement as a statistic
  of its own in Home Assistant's recorder (no extra entities). Removing the
  integration deletes it.
- The signal sensor's old history is not used, so every Bluetooth device is
  `learning` for 7 days after the update. An incident that was open for a
  Bluetooth device closes by itself after an hour.
- Without the Bluetooth integration, Bluetooth devices have no level; Wi-Fi
  works as before.

## Health

Every watched device gets one sensor **Health** on its own device page (for
example *Garden sensor Health*); Dead Parrot adds no device of its own
for it. Its state answers *what happens if I ignore it until tomorrow?*

| State | Meaning |
|---|---|
| `critical` | Act now: network equipment or a lock is offline, network equipment keeps dropping out, or a fault sensor reports smoke, gas, heat, overheating, a jammed lock or a failing disk. |
| `daily` | Broken, but it can wait until tomorrow: the device is offline for longer than its kind allows, its battery is below 10 %, a fault sensor reports a fault, or it is gone or its signal is weaker than usual together with many other devices. |
| `info` | Good to know: the battery is below 30 %, the signal is weaker than usual, or it is weak (-75 dBm or less over the last 24 hours, even if that is usual), or the problem is explained by what the device hangs on. |
| `ok` | No check found a problem, and at least one could tell. |
| unknown | Nothing could be measured yet: still learning, no value, nothing that tells, or the integration never reports the device as gone (`bthome`). Unknown is never OK. |

The state is the highest level of the device's checks. The attribute `checks`
lists them (`signal`, `offline`, `dropouts`, `battery`, `fault:…`, `value:…`,
`own:…`), each with `answer` (`problem`, `ok`, `unknown`, or `unset` for a
fault sensor without a default), `level`, `reason` (`weaker`, `weak`, `gone`,
`waiting`, `dropouts`, `integration`, `low`, `fault`, `missing`, or the
condition of a value or own check: `above`, `below`, `on`, `off`, `equal`,
`not_equal`, `older_than`, `not_reported`), `value` (dBm, dropouts in the last
hour, battery in percent, the number of a value check, or the age in hours of
a point in time) and `since`, `cause` when the problem is explained by what
the device hangs on, and `entity` for a fault, value or own check; `adjusted: true` when a
setting applies, `urgent: true` when it is urgent, and `muted_until` while it
is muted. It is not written to the recorder. A new `value` alone updates the
sensor at most once an hour; any other change at once. The attribute `new` is
`true` for a new device until it is confirmed, `muted_until` is there while the
whole device is muted. A device that is no longer
watched loses the sensor; one you disabled stays disabled.

"Weak" is a fixed limit on purpose: it says that coverage is thin there, not
that something changed. It is never an incident and sends no event.

## Entities

| Entity | What it is |
|---|---|
| `sensor.dead_parrot_health` | The highest health of all watched devices, at least `daily` while an integration is not loaded. The attributes `critical`, `daily`, `info`, `ok`, `unknown` and `affected` (only problems explained by what the device hangs on) count the devices; each device counts once. `muted` counts the devices with a muted problem; one whose problems are all muted counts under no level. `integrations` lists the integrations not loaded for 15 minutes (`domain`, `since`). `new` counts the devices not confirmed yet, `unset` the fault sensors without a default. `own` lists the own checks on sensors without a device, each counted like a device (`check`, `name`, `entity_id`, `area` of the entity or none, and the attributes of the check); it is not written to the recorder. |
| `sensor.dead_parrot_incidents` | Number of open incidents that are not ongoing. The attribute `incidents` lists them (`id`, `kind`, `radio`, `since`, `ongoing`, `shared`, `devices` with `device_id`, `name`, `area`, `entity`, `usual`, `current`, `kind`, `since`, `recovered`). `better` lists devices that connect clearly better than usual for less than 14 days (`device_id`, `name`, `area`, `entity`, `usual`, `current`, `since`), largest improvement first; it never counts and sends no event. `watched` counts devices: `normal` + `learning` + those in `better` + those with an open problem. The lists are not written to the recorder. |
| `event.dead_parrot_incident` | One event per step of an incident: `opened`, `grown`, `closed`, `accepted`. The incident comes with it as attributes. Use it in automations. |
| `button.dead_parrot_accept_all` | "This is normal now" for every open incident. |

An incident that has been open for 14 days stays on the list (`ongoing`) but
no longer counts.

The entity ids are the English ones above in every language of Home
Assistant, and a Health sensor's id ends in `_health`; the names shown are
translated.

## Actions

| Action | What it does |
|---|---|
| `dead_parrot.accept` | "This is normal now" for one incident (`incident_id`) or one device (`device_id`). |
| `dead_parrot.confirm` | "I know this device": one new device (`device_id`), or every new device without one. |
| `dead_parrot.get_devices` | Returns every watched device with `device_id`, `name`, `area`, `health` (the state of its Health sensor, `null` for unknown), `new`, `muted_until` and `checks` as on the Health sensor. A device with a signal sensor also has `signal`: `radio`, `entity`, `usual`, `spread`, `current` and `status` (`normal`, `better`, `weaker`, `gone`, `learning`, as the incidents sensor counts it). |
| `dead_parrot.set_check` | Administrators: change a check (`check`) for one fault or value sensor (`entity_id`), one device (`device_id`) or all, with `level`, `after`, `limits`, `count`, `urgent`. Replaces only the fields given. |
| `dead_parrot.reset_check` | Administrators: remove the setting of a check for one fault or value sensor, one device or all. |
| `dead_parrot.mute` | Administrators: mute a device (`device_id`) or one of its checks (`check`) `until` a date or a moment; an own check without a device by its `check` alone. |
| `dead_parrot.unmute` | Administrators: end a mute earlier; without `check` every mute of the device. |
| `dead_parrot.get_settings` | Administrators: returns every setting and mute, the own checks (`own`, when there is one) and the built-in defaults. |
| `dead_parrot.test_message` | Administrators: sends one test message, clearly marked, to every message target; with `urgent: true` as an urgent one. The answer lists the targets that `failed`. |
| `dead_parrot.set_own_check` | Administrators: make an own check (`name`, `entity_id`, `condition`, `value`, `level`, `after` or `steps`, `urgent`), or change one with `check`. The answer has its `check`. |
| `dead_parrot.remove_own_check` | Administrators: remove an own check (`check`) and its mutes. |

A wrong combination (an unknown check, `after` for `battery`, a moment in the
past, a sensor of another check) is refused with a message that says what is
wrong.

## Options

Settings → Devices & services → Dead Parrot → **Configure**. Saving
reloads the integration; open incidents stay.

| Option | Meaning | Default |
|---|---|---|
| `radios` | Radios whose signal is compared: Wi-Fi, Bluetooth. At least one. A device on a radio that is switched off keeps its Health, `offline`, `battery` and messages; only its signal is not compared. What is stored is `radios_off`, the radios switched off, so a radio added in a later version is on. | both |
| `excluded_devices` | Devices to leave out, from every check. Any registry entry of a device leaves out the whole device. | none |
| `gone_after` | Minutes a signal sensor stays unavailable until the device counts as gone in an incident (1 to 1440). Its health waits for the waiting time of its kind, unless the incident is shared. | 5 |
| `shared_min_devices` | Devices of one radio that go bad within 24 hours become one incident from this number on (2 to 50). | 5 |
| `targets` | Section *Messages*: where messages go, any number of `notify` actions (such as `notify.mobile_app_<phone>`) and notify entities. | none: no messages |
| `summary_time` | Section *Messages*: time of the daily summary. | 08:00 |
| `urgent_breaks_through` | Section *Messages*: checks marked `urgent` break through a silent phone. | on |
| `say_when_over` | Section *Messages*: replace a critical message by one that says it is over and how long it lasted. Off: it is only removed. | on |
| `language` | Section *Messages*: language of the messages, `auto` (that of Home Assistant), `de` or `en`. | `auto` |

## Messages

Dead Parrot can send messages to your phone. It is off until you choose a
target: Settings → Devices & services → Dead Parrot → **Configure**, section
**Messages**, **Targets**. The companion app's action
`notify.mobile_app_<phone>` gets everything below; any other `notify` action
or notify entity gets title and text only. Then try it with
`dead_parrot.test_message`.

What arrives when:

- **At once**, for a `critical` problem that is not muted and not explained by
  what the device hangs on: the device, its area, what is wrong and since when,
  such as *Front Door Lock* / *Offline for 15 minutes.* Problems that come up
  within 30 seconds are one message; with more than 5 devices it names the
  first 5 by name and the number of the others. An access point says how many
  devices hang on it: *Keeps dropping out: 7 times in the last hour. 12 devices
  are affected.* Each problem comes once.
- **When it is over**, the same notification is replaced by *OK again: Front
  Door Lock* / *Was offline for 2 hours.* (option `say_when_over`). A problem
  you mute, switch off, or whose device you delete is only removed from the
  phone.
- **Once a day** at `summary_time`, only if a `daily` or `critical` problem is
  there that no summary has named yet: the new ones first, then how many known
  ones are still open, and the integrations that are not loaded. Five or more
  devices with the same problem in one integration are one line. The same
  broken lamp is in one summary, not in every one. If Home Assistant was not
  running at that time, the summary comes after the start, until 4 hours
  after `summary_time`; otherwise the next day.
- **Never** for `info`, muted problems and devices explained by a cause, and
  nothing in the first ten minutes after Home Assistant started. A restart
  sends nothing twice. When you choose a target for the first time, the open
  critical problems are sent once.

**A silent phone.** A critical message arrives at once but a silent phone
stays silent, unless the check is `urgent`: by default smoke, gas, carbon
monoxide, overheating and overpowering. Change it per sensor, device or for
all with `dead_parrot.set_check` and `urgent`, or switch it off for all with
`urgent_breaks_through`. On Android, critical messages use their own
notification channel *dead_parrot_critical*, the summary
*dead_parrot_summary*, and urgent ones *alarm_stream*: change sound and
importance of each on the phone. On iOS an urgent message is a critical alert.

A target that fails does not stop the others: a critical message is tried
again every minute for 30 minutes, a summary for an hour, then the log says
so. A target that no longer exists shows up under Settings → Repairs.

Texts are in German when Home Assistant is set to German, otherwise in
English; choose `de` or `en` under `language` to have them in that language
whatever Home Assistant is set to, the test message included. If you prefer to build your own messages, the event
`event.dead_parrot_incident` and the Health sensors stay as they are.

## What to do with an incident

1. Look at the devices in it. Several devices at once usually point to one
   cause, such as an access point or a Bluetooth receiver.
2. **Fix it**: move the device, restart the access point. The incident closes
   by itself once the signal is back near usual for an hour (`closed`).
3. **Accept it** if the new level is how it is now, for example after moving
   a sensor: press **Accept all** or call `dead_parrot.accept`. The
   device then learns its level again for 7 days (`accepted`).

## Dashboard

The integration brings its own card, **Dead Parrot**. It is in the card
picker; there is no resource to add.

```yaml
type: custom:dead-parrot-card
```

| Key | Meaning | Default |
|---|---|---|
| `entity` | The incidents sensor. | the one of Dead Parrot, also when renamed (`sensor.dead_parrot_incidents`) |
| `expanded` | Start open. | `false` |

Closed, the card is one line: "Wireless as usual" with how many devices are as
usual and how many still learn, or what is wrong and for how many devices. Red
means a device is gone, orange that one is weaker. The card opens only when
there is something to see; tap it to see the devices, grouped by how their
connection changed:

- **Gone**: no signal any more.
- **Weaker**: clearly weaker than usual.
- **Better**: clearly better than usual. This is news, not a problem.
- **For a long time**: problems open for 14 days (`ongoing`), folded away.

The largest change comes first. The bars show the usual level on the left and
the current one on the right. Several devices that went bad together are one
entry with a hint on the likely cause. Tap a device for its exact levels,
**This is normal now** and **Open device**.

[`examples/dashboard.yaml`](examples/dashboard.yaml) is a Markdown card (no
custom cards) that lists open incidents with their devices, usual and
current level.

## Limits

- It compares the signal only of devices that have a signal sensor in Home
  Assistant, see above. Incidents, events and the card come only from them.
- Offline is judged from `unavailable` entities. Integrations that keep the
  last value of a dead device are not caught that way.
- It observes. It does not reconnect or restart devices, and it talks to no
  router or access point.
- Dropouts are counted for UniFi network equipment only. A cause is found one
  step up: a bridge, or the access point of a UniFi client.
- The signal of Wi-Fi and Bluetooth devices only. Zigbee, Z-Wave and Thread
  devices are checked for being offline, not for their signal.
- A device needs 7 days of history before its signal is judged.
- It does not report a slow decline over months: the usual level moves with it.
- A battery-powered BTHome device that falls silent is **not** reported as
  gone: its sensors keep their last value and never become `unavailable`
  ([#13](https://github.com/chriguschneider/hass-dead-parrot/issues/13)).

## AI-assisted development

Built by Chrigu Schneider & Claude, a human and an LLM working together. The
architecture calls and the trade-offs are human; a good share of the
typing, refactors and tests is [Claude Code](https://claude.com/claude-code),
locally and as unattended agents on GitHub (see
[`docs/agent-automation.md`](docs/agent-automation.md)).

AI-assisted commits carry a `Co-Authored-By:` trailer, so the history stays
honest. The badge is there because being upfront about how software gets
made beats pretending otherwise.

If this is useful to you, [a coffee](https://buymeacoffee.com/chriguschneider) is a nice way to say thanks. (Claude doesn't drink coffee. More for me.)

## Contributing

Issues and PRs are welcome. Conventions for humans and AI assistants are in
[`AGENTS.md`](AGENTS.md), decisions in [`docs/adr/`](docs/adr/). The repo
layout and automation come from [repo-standard](https://github.com/chriguschneider/repo-standard).

## Licence

[MIT](LICENSE)
