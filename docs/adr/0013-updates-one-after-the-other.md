# ADR-0013: Updates of devices, one after the other

- **Status:** Accepted, built step by step. Amends ADR-0002, ADR-0008
  (sections 2 and 6), ADR-0009 (section 1) and ADR-0010 (section 5)
- **Date:** 2027-01-01

## Context

Home Assistant shows that a firmware update is open and installs it on a
click. With many devices people write an automation that installs everything
at once, on the day it appears. Measured in one house: a new version of a
Wi-Fi relay was on every device looked at within a day. One version of that
maker had changed the device id of some models by mistake and was replaced two
days later. Such an automation also goes on when a device does not come back,
so a bad version reaches every device.

What is missing is not the install but the decision: which device, when, and
whether the one before is fine. Home Assistant knows no release date, and
`last_changed` of an update entity starts again with every restart. Dead Parrot
already knows the devices, their groups and whether they are there.

The facts about update entities used here were read in the source of Home
Assistant 2026.12.4 (`docs/upstream.md`, "Update entities").

### Decided by the owner (2027-01-01)

- Per group: updates *Automatic* or *Manual*, and a waiting time in days. A
  single device can differ. It holds for every kind of device.
- Strictly one after the other, over all groups. The next one starts only when
  the one before is finished.
- An update that fails several times in a row on a device is a check of Dead
  Parrot and is in the daily summary.
- Never automatic: locks, garage doors, valves for water and heating.
- First a dry run that only shows what would be done.
- Dead Parrot only decides and never installs (ADR-0002). A blueprint that
  comes with it installs.
- A device that does not come back after an update is in the summary of the next
  morning. No message at once.
- Fast devices go before slow ones, still one at a time.

Shown to the owner and confirmed:

- a waiting time of 7 days, and installs between 09:00 and 21:00;
- an update is finished once the device is fine again for 5 minutes;
- three failed attempts are a problem;
- automatic only for Shelly, ESPHome, Matter, Zigbee and Z-Wave;
- thermostats, water heaters and gates are never automatic either.

**The rest is proposed,** not confirmed by the owner, and may be changed with an
amendment when use shows something better. It is listed at the end.

## Decision

### 1. Two settings, in the order that exists

- A new check name `update` in `settings.py` with the fields `install`
  (`automatic` or `manual`), `wait` (whole days, 0 to 60) and `level` (a
  level or `off`, for section 6).
- Scopes: device, group, all devices. Each field comes from the first that sets
  it, as for `offline`: device, group, all, library, default. The library has
  no such field yet; its place in the order is kept.
- **Default: `manual`, 7 days, level `daily`.** Nobody's device is updated
  because Dead Parrot was installed.
- The page of a group gets a `select` "Updates" and a `number` "Update waiting
  time", the page of a device a `select` "Updates" only. A waiting time for one
  device is set with `dead_parrot.set_check`. The controls exist only where
  section 2 allows an automatic install, for administrators only.

### 2. What can be automatic

All of these must hold, also when the group says *Automatic*. Otherwise the
update is only shown, with the reason.

- **A known integration.** One table in `defaults.py`, one row per integration
  with the time an install may take: `shelly` and `esphome` 1 hour; `matter`,
  `zha`, `zwave_js` and the `mqtt` devices of Zigbee2MQTT 12 hours. An
  integration is added when its source was read, so an unknown one is never
  automatic. Network equipment, radios, storage, Home Assistant itself, apps
  and extensions are not in it.
- **Nothing hangs on the device.** A device that others are connected through
  (`via_device_id`) is a bridge or a radio.
- **Not a device that must not fail.** No entity of the device is a `lock`,
  `valve`, `climate` or `water_heater`, or a `cover` of class `garage`, `gate`
  or `door`. Every registry entry counts: of helpers, disabled ones and those
  of child devices. The class is the one the user chose, else the
  integration's.
- **The entity can install** (`UpdateEntityFeature.INSTALL`), and does not say
  `auto_update`.
- **A stable version.** Never one that is called alpha, beta, rc, dev, pre or
  nightly, nor the entity with the translation key `beta_firmware`.
- **A newer version.** Home Assistant's `on` decides; it also says `on` when it
  cannot compare two versions. An offer whose dotted number is lower than the
  installed one is therefore left out. A skipped version is `off`.

**There is no way past this list**, not on the device either: "never" is a rule,
not a default. An update by hand works as before. A relay that drives a valve
or a garage door looks like any other relay. There the owner chooses *Manual*
on the device, or puts such devices into a group of their own that is *Manual*.

### 3. First seen

- Per model and version: integration, manufacturer, model, translation key of
  the entity and version, with the moment Dead Parrot first saw it offered.
  Without a model the key is the entity.
- It is recorded for every device, also while everything is *Manual*.
- The waiting time counts from there. A newer version is a new key and waits
  from the start; a second device of the model does not wait again.
- Kept until a year old and no longer offered.

### 4. One at a time

Due is what may be automatic (section 2), is set to *Automatic* and has waited.
Among the due ones the order is: **the shorter time limit of section 2 first,
then due the longest**, then by name. So Wi-Fi devices go before those on Thread,
Zigbee and Z-Wave. A device with a `daily` or `critical` problem waits until that
is over and does not hold back the others.

- The order only chooses the next one. An install that runs is never
  interrupted, so a slow one still holds back a fast one that becomes due
  meanwhile.
- Slow devices do not stay last for ever in an ordinary house: every new version
  waits first, so a fast device is due about once per waiting time at most, and
  its failed attempts end after three. It could happen only where fast devices
  become due faster than they are installed, for example with a waiting time of 0
  or, at an estimated 70 a day and 7 days, with about 500 of them that all get a
  new version every week.

`dead_parrot.take_update` (administrators, with a response) hands out the next
one: `entity_id`, `device_id`, `name`, `installed_version` and
`latest_version`. It is stored as running **before** the action answers, so a
restart does not lose it. While one is running, or nothing is due, `entity_id`
is null and `reason` says why. In the first ten minutes after a start nothing is
handed out.

An install started by hand on any device that Dead Parrot follows counts as
running too, as long as it says `in_progress`, at most 12 hours.

### 5. Finished, failed, stopped

Judged from the update entity and from whether the device is offline, never
from the answer of the install.

| | When | Then |
|---|---|---|
| **finished** | the device is there, not `in_progress`, and has another version than before or is offered none; for 5 minutes | the next one may start |
| **failed once** | the device is there, not `in_progress`, and still offers it with the old version; for 15 minutes | the next one may start; this device again after 24 hours |
| **stopped** | neither within the time of its row in section 2 | **nothing starts** until this one is finished or failed |

- A stop has the reason `not_back` (the device is gone) or `hangs` (it still
  says `in_progress`). It ends by itself when the device is back.
- The owner ends it too: by setting the device to *Manual*, skipping the version,
  or disabling, leaving out or deleting the device.
- After **three failed attempts in a row** with one version the device is not
  tried again with it. A newer version, an install by hand or setting *Updates*
  anew starts the count again.

### 6. The check `update`

- A problem, by default `daily`, after three failed attempts
  (`reason: failed`, `value` the number), and at once when the queue is stopped
  (`reason: not_back` or `hangs`). So both are in the next daily summary, and
  nothing is sent at once.
- It is listed only while it is a problem. An `ok` would make a device look
  healthy of which nothing else is known (ADR-0008: `unknown` is never `ok`).
- An update that waits, is due or is *Manual* is never a problem.

### 7. What can be seen

- `sensor.dead_parrot_next_update`: `idle`, `waiting`, `due`, `running` or
  `stopped`, with device, versions and moment of the one it is about.
- `dead_parrot.get_updates` returns every open update with `first_seen`, `due`,
  its place in the order, and why it is not automatic.
- **This is the dry run.** With groups on *Automatic* and no automation, both
  show exactly what would happen, and nothing does.
- The number of open updates on `sensor.dead_parrot_health` (#100) stays as it
  is: all of them, information only.

### 8. The blueprint

`blueprints/automation/dead_parrot/install_updates.yaml`: every 5 minutes within
a time window (09:00 to 21:00), if the sensor says `due`, call
`dead_parrot.take_update` and then `update.install` with its answer. It
contains no rule. Home Assistant copies only the blueprints of its own
integrations, so it is imported once by its address.

### 9. What is stored

`.storage/dead_parrot.updates`: first seen per model and version, the running
install, failed attempts per entity. Removed with the integration. Diagnostics
count them, without names.

## Alternatives

- **An event or a state that triggers the install.** Lost when nobody listens
  or during a restart, and Dead Parrot would not know whether anybody took it.
- **The rule in the blueprint**, with helpers for its memory. It works, but is
  not tested here, needs a list of devices and a helper per integration, and two
  copies would not know of each other.
- **Dead Parrot installs itself.** Against ADR-0002 and the owner's decision.
- **An exception on the device for the "never" list.** One more option for the
  few devices where a mistake costs most.

## Consequences

- One at a time is slow. Estimated 10 minutes for a Wi-Fi device, so some 70 a
  day. A device on Thread can take hours, and everything else waits while it
  runs.
- A maker who releases more often than the waiting time is never installed.
  Security fixes wait too; by hand it is always possible at once.
- A device that is back but does not work properly is not noticed.
- A device that updates itself past Home Assistant ignores the waiting time.
- A firmware from Matter's test network looks like any other; Home Assistant
  says so only in the release notes.
- If Home Assistant restarts during an install that only it followed (Z-Wave),
  the attempt can count as failed while the device still installs.
- A few more entities: one per device that can be automatic, two per group with
  such a device, one for the house.
- None of the times and numbers is measured.

## Later, each with an amendment

- Pilot devices: a version goes to a few chosen devices first.
- Leave out a device that is working (a pump runs, a programme is on). There is
  no general sign for it in Home Assistant.
- "Never" or a waiting time per model in the library (ADR-0012).
- More integrations in the table of section 2.

## Proposed, not confirmed by the owner

- Everything starts as *Manual*, and a device has no waiting time on its page
  (section 1).
- The time limits of 1 hour and 12 hours (section 2), and 12 hours for an install
  started by hand (section 4).
- 15 minutes until an attempt counts as failed, and 24 hours until the next one
  (section 5).
- A `cover` of class `door` counts as never automatic; what others hang on does
  too; and there is no exception on the device (section 2).
- A device with a problem waits (section 4).
- The dry run is the same setup without the automation (section 7).
- How it is given out and stored: the action, the sensor, the names
  (sections 4, 7 and 9).

Decided by: owner, except for the list above.
