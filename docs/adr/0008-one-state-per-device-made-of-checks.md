# ADR-0008: One state per device, made of checks

- **Status:** Accepted, built step by step. Replaces ADR-0005, amends ADR-0002
  and ADR-0004
- **Date:** 2026-12-30

## Context

The integration compares the signal of wireless devices with their own usual
level. The question people really have is wider: *is anything broken, and do I
have to act now?* Signal, a dead device, an empty battery and a fault sensor
all answer parts of it, today in different places with different colours.

The current model cannot carry that. A device has exactly one status (`normal`,
`weaker`, `gone`, `learning`) and one radio, and ADR-0005 excludes an entity
per device.

Measured in one house (10 days, about 410 devices): one access point lost its
controller 1,718 times for about a minute each. An "offline for 15 minutes"
rule would probably never have seen it. The six other access points had no
dropout at all. Without a waiting time, all devices together would have
produced 4,767 outages.

The integration was called Wireless Baseline and is renamed to **Dead Parrot**
(`dead_parrot`) before its first release, so no public name has to be kept. The
names in the earlier ADRs were changed along with it, nothing else in them.

## Decision

### 1. A device has checks, a check has an answer and a level

- **Answer:** `problem`, `ok` or `unknown`. A value that cannot be measured or
  is still being learned is `unknown`, never `ok`.
- **Level**, from one question, *what happens if I ignore it until tomorrow?*

| Level | Answer to the question | Phone |
|---|---|---|
| `critical` | damage, locked out, or a vital part of the house stands still | at once |
| `daily` | nothing today, but it is broken or soon will be | at most one summary a day |
| `info` | nothing, good to know | never |
| `off` | deliberately not watched | never |

- A check is a list of steps `(condition, how long, level)`. Two limits of one
  value, such as battery below 30 % and below 10 %, are one check with two
  steps, and the highest step that applies counts.
- **State of a device:** the highest level of its checks with a problem; `ok`
  if there is none and at least one check answered; otherwise `unknown`.
- **State of the house:** the highest level of its devices, and the number of
  devices per level. A device counts once.

### 2. Three kinds of checks, one model

They differ only in where definition and steps come from. The rest of the code
does not know the kind.

| Kind | Definition | Steps |
|---|---|---|
| automatic | built in: `offline`, `signal`, `dropouts`, `battery`, `fault`, later `silent` | default for the type of sensor |
| adjusted | the same built-in check | changed by the user, for all devices or for one |
| own | a sensor chosen by the user, with on/off, above/below, equal/not equal, or *has not reported* | chosen by the user |

- An automatic check exists only where the device has the value for it.
- **Order:** setting on the sensor, then on the device, then the default.
- Defaults depend on device class, integration and translation key, never on an
  entity id. A fault sensor without a default is `unset`: listed as open work,
  no level, no message.
- `signal` has no limit to set. The usual level stays learned (ADR-0003).
- An own check on a sensor without a device belongs to an area.

### 3. Which devices

- Registry entries that share a connection, such as a Wi-Fi device and its
  network client, are **one** device.
- Hidden by default: services, phones, network clients without another
  integration. A service appears when a built-in default covers it (system
  monitor, backup) or the user adds a check.
- A device seen for the first time gets the defaults at once and stays `new`
  until confirmed. Everything present at setup counts as confirmed.

### 4. When something is offline

- Offline means that the device's own integration reports all its entities as
  `unavailable`, or its state sensor says so (network equipment reports
  `disconnected` and stays available).
- Integrations that keep the last value of a dead device answer `unknown`
  until `silent` exists (`docs/upstream.md`).
- The start of an outage is stored, so a restart does not reset it. Nothing is
  judged until ten minutes after Home Assistant has started, and entities that
  drop out together with their config entry are not dropouts of the devices.

### 5. One cause, one incident (amends ADR-0004)

Causes are looked for in this order: the integration is not loaded; the device
it hangs on has a problem (`via_device`, or the access point last named in the
client's `ap_mac` attribute, remembered because an offline client loses it); five or more devices of one radio within 24
hours, as before. Devices explained by a cause are listed in its incident, are
not counted on their own and cause no message.

### 6. What Home Assistant sees (replaces ADR-0005)

- `sensor` **Health** on each existing device, through `device_entry`, without a
  device of its own: `ok`, `info`, `daily`, `critical`, or unknown. Attributes,
  not recorded: the checks with answer, level, value, since and reason, `new`,
  `muted_until`. **No entity per check.**
- `sensor` for the house with the counts per level, new devices and open
  incidents.
- `event` with `opened`, `grown`, `closed`, `accepted`, as before, plus the
  level.
- Actions `accept`, `mute` (until a date), `confirm` and `get_devices`.
- Muted problems stay visible and do not count.

### 7. Messages (amends ADR-0002)

ADR-0002 forbids calling actions of other integrations. One exception: sending
to the notify targets chosen in the options. None is chosen by default, and
without one the integration is silent. Texts are plain facts; jokes exist only
in the card and can be turned off there. The event stays for people who prefer
their own automation.

A critical message arrives at once. Whether it also breaks through a silent
phone is a setting per check, on by default only for overheating, overload, gas
and smoke. It needs the priority data of the phone's own notify action, which
the generic notify entity does not carry.

### 8. Where settings live

Defaults, waiting times and message targets in the options of the integration.
Exceptions, own checks, mutes and confirmed devices in `.storage/dead_parrot`,
keyed by registry id, changed from the card by administrators only.

### 9. Load

Only the entities behind a check are followed, by state change events. There is
no template and no loop over all states. A sensor writes only when its answer
changes.

## What stays and what is rebuilt

| Part | |
|---|---|
| `baseline.py` (learning, ADR-0003) | stays; becomes the `signal` check |
| `sources.py` (statistics, Bluetooth, ADR-0006) | stays; input of `signal` |
| `incidents.py` | rules stay; one status per device becomes one per device and check; cause search is new |
| `store.py` | stays; settings and start of outages are added |
| `event.py`, `button.py`, `services.py`, `diagnostics.py` | stay in shape, new fields |
| `coordinator.py` | rebuilt: runs the checks instead of comparing signals |
| `sensor.py`, `entity.py`, `config_flow.py` | rebuilt |
| new | `checks/` (one file per check), `defaults.py`, `levels.py`, `notify.py` |
| card | stays until the new one is decided in its own ADR; ADR-0007 is valid until then |

`checks/`, `defaults.py`, `levels.py` and `incidents.py` import nothing from
Home Assistant, so the rules are tested without a running instance.

## Consequences

- One more entity per watched device, not five.
- Every new kind of check is one file and one line of defaults.
- A deleted device that is added again is a new device; its settings are gone.
- A dead Home Assistant cannot report itself. That needs a watcher outside.
- Adding a level, a check name, an attribute or an action is public API.
- Until a step is built, the behaviour of ADR-0005 stays as it is.

Decided by: owner.

## Open

- The limit of `dropouts` for devices other than UniFi network equipment is
  measured before it is set (see the amendment of the third step).

## Amendment 2026-12-30: first step (#42)

- The device sensor is called **Health**, not State: network devices already
  have a sensor called State.
- `signal` has a second problem besides `weaker`: `weak`, the mean of the last
  24 hours at -75 dBm or lower, level `info`. It is a fixed limit on purpose and
  says that coverage is thin, not that something changed, so it never becomes
  an incident or an event and does not touch ADR-0003, whose rule still alone
  decides what is weaker than usual. -75 dBm is the fixed limit measured in
  ADR-0003.
- `weaker` is `info`, and `daily` while it is part of a shared incident;
  `gone` is `daily`. An open problem in an incident is a problem until the
  incident lets the device go.
Decided by: owner.

## Amendment 2026-12-30: second step (#44)

- `offline` exists for every device, with a waiting time and a level by kind
  of device (`defaults.py`, table in the README). Incidents, events and the
  card are still fed only by the wireless devices and `gone_after`.
- While the waiting time runs, `offline` answers `ok` with `reason: waiting`
  and `since`. A wireless device keeps the stricter result of its signal
  sensor (gone after `gone_after`) next to it; the worse of the two counts.
  *Corrected by the third step (#46): only a `gone` problem of a shared
  incident.*
- The start of an outage and the new devices are kept in
  `.storage/dead_parrot.devices`, keyed by the main device registry id. That
  file is removed with the integration.
- The Health sensor of a disabled device is left to Home Assistant, which
  disables it with the device and enables it again; it is not removed.
Decided by: owner (#44).

## Amendment 2026-12-30: third step (#46)

- **One rule for `offline`.** `gone_after` belongs to the incidents only. For
  the health of a device a single `gone` problem says nothing; the waiting time
  and level of `defaults.py` decide alone. A `gone` problem in a **shared**
  incident stays `daily`, as for `signal`. Devices whose `offline` is not
  checked by default stay unchecked in both cases.
- **`dropouts`** (the limit moved here from "Open"). Measured on one system in
  10 days: one access point was `disconnected` 1,718 times for 63 seconds on
  average, about 7 times an hour; the six other access points had no dropout
  and were `unavailable` only while Home Assistant or the controller restarted
  (docs/upstream.md, "Dropouts"). For UniFi network equipment only: a dropout
  is one change of its `device_state` entity from an online state to an
  offline one (the lists of section 4), counted from state change events;
  `unavailable` and `unknown` are no dropout and do not end one. Five within
  one hour are a `critical` problem, with the dropouts of the last hour as
  value and the first as since; it ends after 3 hours without one. The moments
  of the last 3 hours are kept in `.storage/dead_parrot.devices`.
- **What a device hangs on:** the access point named by `ap_mac` of its
  UniFi client's `device_tracker` (the last one, kept in
  `.storage/dead_parrot.devices`), and the `via_device_id` of any of its
  registry entries. A problem of `offline` or `dropouts` of that device
  explains the device's `offline` (`gone`) or `signal` (`weaker`) problem that
  began at most 30 minutes before it or during it: the result gets
  `cause: <device registry id>` and level `info`, and the house counts the
  device as `affected`, not under a level. A cause that is over explains for
  15 more minutes.
- **An integration not loaded** (`setup_retry`, `setup_error`,
  `failed_unload`) for 15 minutes makes `offline` of its devices `unknown` with
  `reason: integration`. No device is named after it; the house lists it in
  `integrations` and is at least `daily`.
- The incidents do not take the cause over yet.

Decided by: owner (#46).

## Amendment 2026-12-30: fourth step (#48)

- **A fourth answer, `unset`,** besides `problem`, `ok` and `unknown`: a fault
  sensor without a default. It has no level, never changes the state of a
  device and is counted in the attribute `unset` of the house sensor, as open
  work (section 2).
- **`battery`**, one result per device, from the first source that exists on
  any of its registry entries: the `battery_plus` sensor of Battery Notes, a
  sensor with device class `battery` of the device's own integration, a
  binary sensor with device class `battery` (`on` is `daily`, `reason: low`,
  no value). With several sensors of one source the lowest counts. Below
  10 % is `daily`, below 30 % `info`; a problem ends 5 points above its
  limit, so that a value going up and down around it does not come and go. A
  low battery stays a problem while its device is offline, because the last
  value is why it went away; that last result is kept in
  `.storage/dead_parrot.devices`. Devices that charge themselves or are the
  house's storage (`huawei_solar`, `mobile_app`, `familylink`,
  `husqvarna_automower`, `dreame_vacuum`, `aiper`) have no battery to change.
- **`fault`**, one result per fault sensor, named
  `fault:<translation key or device class>` with the entity id as `entity`;
  two sensors with the same key get their entity registry id appended. Fault
  sensors are binary sensors with device class `problem`, `safety`, `smoke`,
  `gas`, `carbon_monoxide`, `heat` or `moisture`, and what the table in
  `defaults.py` names (a lock in state `jammed`, error and alarm sensors of
  some integrations). The table, its levels and holding times are in the
  README. Why holding times, measured over 10 days: a lock reported `jammed`
  for less than 2 seconds four times while locking and once for almost 8
  hours; vacuums report `washboard_level` for seconds on every return to the
  dock; a tumble dryer had a problem for 43 seconds. Overheating,
  overpowering, smoke, gas and carbon monoxide carry `urgent` in the table,
  for the messages of section 7. While a holding time runs the answer is
  `ok` with `reason: waiting`; its start is kept like that of an outage. Only
  sensors of the device's own integration count: a helper's sensor is not
  watched in this step.
- **Services** appear when a fault row with a level matches one of their
  sensors (section 3), with their fault sensors only.
- Incidents and messages do not change.

Decided by: owner (#48).

## Amendment 2026-12-31: fifth step (#50)

- **Correction to #46: a config entry with exactly one device is that
  device.** Many integrations have one entry per device; one without power
  while Home Assistant starts leaves its entry in `setup_retry`. Measured in
  one house: 138 relays, 17 microcontrollers, two printers and a television
  are set up this way. Such an entry (devices of one group count once) is never
  listed in `integrations`; while it is not loaded its device counts as
  offline and `offline` judges it with its waiting time and level. A stored
  start of the outage is kept; without one it starts when the entry was first
  seen not loaded, after the startup grace. A device whose `offline` is not
  checked stays unchecked. An entry with several devices is listed as in #46,
  only when at least one of them has a checked `offline`.
- **One place for all changes (replaces the first sentence of section 8).**
  Defaults and waiting times are not options of the integration: a setting
  belongs to a check name and one scope, one sensor (`fault` only, by entity
  registry id), one device (main device registry id) or all devices, and is
  changed with the admin actions `set_check` and `reset_check`. Message targets
  stay for the options of the messages step.
- **The order of section 2 is resolved per field:** sensor, device, all, then
  the built-in default, each field on its own, so a device that only changes
  the waiting time keeps the level set for all. Fields: `level` (or `off`: the
  check is not there), `after` (`offline`, `fault`; 0 to 14 days), `limits`
  (`battery`, replaces the table, not with a `level` other than `off`; a
  `level` alone gives every step that level), `count` (`dropouts`, 2 to 100)
  and `urgent` (stored and shown, for the messages). `signal` takes only
  `off`: its usual level stays learned (ADR-0003) and its incidents stay; only
  the health leaves it out. A fault sensor that is `unset` becomes a normal
  check with a level, waiting 5 minutes unless set; `offline` of a device not
  checked by default needs a level and then waits 12 hours unless set. A
  change applies at once; a changed waiting time counts from the stored start.
- **A muted device keeps its Health** (refines section 6). `mute` a device or
  one of its checks until a moment; the problem stays visible with
  `muted_until`, and only the house leaves it out: a muted problem counts in
  no level and does not decide its state, and the house counts in `muted` the
  devices with at least one muted problem. A mute ends by itself, noticed
  within a minute, or with `unmute`.
- Settings and mutes are kept in `.storage/dead_parrot.settings`, keyed by
  registry ids; deleted devices and sensors leave it at the next registry
  change, disabled ones do not. Unreadable parts are dropped one by one. The
  file is removed with the integration. Diagnostics count settings and mutes
  without names, ids or fault keys.
- Incidents and messages do not change.

Decided by: owner (#50).

## Amendment 2026-12-31: sixth step, messages (#52, amends section 7)

- **Messages come from the checks, not from the incidents.** A problem is one
  check of one device as its Health shows it, with `cause`, `affected` and
  mutes. The incidents, their event and the card stay as they are and still
  cover the wireless devices only. One source for state and message.
- **At once:** a `critical` problem that is not muted and not explained by a
  cause, once per (device, check); problems that come up within 30 seconds are
  one message, more than 5 devices are named as the first 5 by name and the
  number of the others; a cause names how many devices it affects. When every
  problem of a message is over, the same notification (`tag`) is replaced by
  one that says how long it lasted; a muted, switched off or explained problem,
  or one whose device is gone, is only cleared.
- **Once a day,** at a time of the options (08:00), only if a `daily` or
  `critical` problem is there that no summary has named yet; the new ones
  first, then the number of known ones still open, more than 8 lines cut with a
  number, 5 or more devices with the same check, reason and integration one
  line with two examples, integrations that are not loaded a line of their own.
  A problem that ended and comes back is new. `info`, muted and affected
  devices are never in it. A summary missed while Home Assistant was not
  running is sent after the start until 4 hours after its time (12:00),
  otherwise the next day.
- Nothing is sent during the startup grace of ten minutes. What was sent is
  kept in `.storage/dead_parrot.messages` (open problems per notification,
  what summaries named, the last day of a summary), so a restart repeats
  nothing and does not lose "is over"; it is removed with the integration.
  Without a target nothing is decided or kept, so the critical problems open
  when a target is first chosen are sent once.
- **Breaking through a silent phone** is the field `urgent` of `set_check`
  (#50), default as in the fault table, and a switch in the options. Only the
  companion app's own notify actions (`notify.mobile_app_*`) get `data`: tag,
  group, a link to the device page, and for critical messages `ttl: 0`,
  `priority: high` and a channel of their own, `alarm_stream` and an iOS
  critical sound when urgent (docs/upstream.md, "Messages to the companion
  app"). Other notify actions and notify entities get title and text only.
- A failing target does not stop the others: critical messages are tried
  again every minute for 30 minutes, a summary for one hour, then one warning
  in the log. A chosen target that does not exist is a repair issue, removed
  when it is back or no longer chosen.
- `notify.py` is the only file that calls an action of another integration;
  `messages.py` and `texts.py` import nothing from Home Assistant. Texts are
  German (Swiss spelling) or English, by the language of Home Assistant.
- New public option section *Messages* (`targets`, `summary_time`,
  `urgent_breaks_through`, `say_when_over`); stored options without it stay
  valid. New admin action `test_message`. Diagnostics count targets and
  messages without names.

Decided by: owner (#52).

## Amendment 2026-12-31: seventh step, own checks and the system (#54)

- **One evaluation for every value** (`checks/value.py`): a condition `on`,
  `off`, `above`, `below`, `equal`, `not_equal`, `older_than` (hours) or
  `not_reported` (minutes) and one or more steps, each a value, a level and
  `after` in minutes; the highest step that holds counts, and `on`, `off` and
  texts have one step. `above` and `below` end 2 % of the limit on the other
  side, at least 0.1. `unavailable` and `unknown` are `unknown`, except for
  `not_reported`, where they are no report. A running `after` is `ok` with
  `reason: waiting`; the start of each step that holds is kept in
  `.storage/dead_parrot.devices` (`values`), so it survives a restart. A
  problem has the condition as its reason.
- **`not_reported`** takes one to ten sensors and reads `last_reported` of
  their states once a minute, with the timer that exists already: no state
  change or report event is followed for it (section 9). Some networks leave
  the last values of dead devices in place, and a sensor that reports every
  few seconds is then the only sign. After a restart the silence counts from
  the start of Home Assistant.
- **Own checks** (section 2, third kind): a name, one sensor (`not_reported`:
  several), a condition, steps and `urgent`, made with the admin actions
  `set_own_check` (answers with the key) and `remove_own_check`; the key is
  `own:<id>`, made once. Kept in `.storage/dead_parrot.settings` by entity
  registry id, so a rename keeps them; a deleted sensor makes the check
  `unknown` with `reason: missing`, and it is not removed by itself. An own
  check belongs to the device of its first sensor and shows in its Health,
  also when that device had none (a service, no other check).
- **A sensor without a device** (refines "belongs to an area" of section 2):
  such a check has no Health entity and counts in the house like a device of
  its own, under its key: levels, `muted`, state, messages. The house sensor
  lists them in the attribute `own` (not recorded): name, entity id, area of
  the entity or none, the check attributes. `mute` and `unmute` take its
  `check` alone.
- **Built-in value checks** `value:<key>`, a table in `defaults.py` by
  integration and translation key (README), set by the owner in #54: System
  Monitor disk, memory, processor temperature and pressure, the SMLIGHT chip
  temperature, the last automatic backup, the wear sensors and detergent of
  Dreame vacuums. Two sensors with the same key on one device get their
  registry id appended, as for `fault`; each disk mount point is a check.
  `set_check` takes `limits` in the unit of the sensor for the numeric ones,
  each step keeping the waiting time of its level, `level` and `urgent`, and
  the scope of one sensor, as for `fault`. A service appears when a row
  matches one of its sensors (section 3); its `offline` is not checked.
- Messages name a value check with its value and unit, an own check by its
  name with its value when it is a number, a check without a device by its
  sensor. Not knowing is no all-clear (#52) for them as well.
- Diagnostics count own checks by condition only.

Decided by: owner (#54).

## Amendment 2026-12-31: language of the messages, grace over a reload (#56)

- **Language of the messages** (refines section 7, "by the language of Home
  Assistant"): a new option `language` in the section *Messages*, `auto`
  (default, the language of Home Assistant), `de` or `en`. It applies to
  every message and to `test_message`. Stored options without it are `auto`,
  and `auto` is not stored.
- **The startup grace belongs to the run of Home Assistant,** not to the
  entry: its end is kept in `hass.data`, so a reload of the entry within the
  ten minutes (changing an option is enough) continues it instead of ending
  it. A first setup long after the start still judges at once.
- **An edited own check** (`set_own_check` with `check`) starts its waiting
  times again when its sensors, its condition or the value of a step change;
  a new name, level, waiting time or `urgent` keeps them, each with its step.

Decided by: owner (#56).

## Amendment 2026-12-31: identity and check names stay (#59)

- **The main entry of a device is chosen once** (amends the second step,
  #44): the rule (not a network client, most entities of its own, oldest)
  chooses when a device is first seen. The chosen entry is kept while it
  exists and is eligible, also over a restart; the registry ids of its group
  are kept in `.storage/dead_parrot.devices`. When it is gone or no longer
  eligible the rule chooses again, and the records, settings, mutes and what
  was sent of the old main entry move to the new one: the same device, not
  `new`.
- **Fault and value check names stay** (amends the fourth step, #48, and the
  seventh, #54): the first sensor with a key has the plain name
  (`fault:smoke`), later ones get their entity registry id appended, and a
  name once given does not change. Of several found at once, the oldest
  entity gets the plain name. The names are kept by entity registry id in
  `.storage/dead_parrot.devices` while the sensor exists.
- **"Devices to leave out" means the whole device:** any registry entry of a
  device leaves out every entry of its group, for the checks, the signal and
  the incidents.

Decided by: owner (#59).

## Amendment 2026-12-31: no false all-clear (#60)

- **`not_reported` keeps its last report** in `.storage/dead_parrot.devices`
  (`reports`, by the key of the check; amends the seventh step, #54). An
  open problem goes on over a reload and a restart until a sensor really
  reports again. The first known state of a sensor in a run of Home
  Assistant is no report, because many integrations write a restored state
  at the start; a later one is (`last_reported` moves on). Without an open
  problem the silence goes on over a reload and counts from the start of
  Home Assistant after a restart; a new check counts from when it is made.
  What belongs to the run is kept in `hass.data`, as the startup grace
  (#56).
- **A changed setting keeps a running problem** (refines the fifth step,
  #50, and the amendment of #56 for own checks): a new level, waiting time or
  `urgent` keeps the problem and its start. A new limit or number is judged
  afresh, without the hold of the old one (2 % for values, 5 points for
  `battery`); if the value is beyond the new limit too, a running problem
  goes on with its old start, while a step that only waits starts again.
  This holds for `set_check`, `reset_check` and `set_own_check` alike, for
  `value`, `battery`, `dropouts` and own checks; `offline` and `fault` have no
  limit and keep their start anyway.
- `set_own_check` takes `value` as given: a number or a text, as inside
  `steps`, so `equal` takes `"5"`.

Decided by: owner (#60).

## Amendment 2026-12-31: load of a burst and of the recorder (#61)

Refines section 9.

- **One look at the house per burst.** A change the watcher finds between two
  runs is collected; the house is looked at again once, on the next turn of the
  event loop, with every device that changed in the meantime. A change during
  that look leads to one more. The five-minute run takes what is pending with
  it; an action that promises an immediate effect (`set_check`, `reset_check`,
  `mute`, `unmute`, `set_own_check`, `remove_own_check`, `confirm`) applies it
  before it returns; unload cancels it. The minute of the notifier no longer
  decides on its own, as the minute of the watcher already leads to one
  decision. Critical messages keep their 30 second bundle.
- **A sensor writes only when its answer changes**, as section 9 says: a
  change of a check's `value` alone is written at most once an hour per Health
  sensor. Any other change (answer, level, reason, since, cause, muted, new, a
  check that appears or goes) is written at once, with the current values.

Decided by: owner (#61).

## Amendment 2026-12-31: names that stay (#62)

Before the first beta; nothing to migrate.

- **Entity ids do not depend on the language.** The four entities of the
  integration suggest `sensor.dead_parrot_incidents`,
  `sensor.dead_parrot_health`, `event.dead_parrot_incident` and
  `button.dead_parrot_accept_all`, and a Health sensor suggests an id that
  ends in `_health` after the device's name; the shown names stay translated.
  The card without `entity` finds the incidents sensor by platform and
  translation key in the entity registry the frontend has; `entity` wins.
- **What is stored is the radios that are off** (amends the options of
  ADR-0005): `radios_off`, default empty, so a radio added later is on. The
  form still shows the radios that are on; a stored `radios` list is not
  read. A radio switched off only leaves out the signal comparison and the
  incidents; Health, `offline`, `battery` and messages stay.
- **`get_devices` returns every watched device** (refines section 6): one
  entry per device with a Health sensor: `device_id`, `name`, `area`,
  `health`, `new`, `muted_until` and `checks` as on the Health sensor. A
  device with a signal sensor also has `signal` with `radio`, `entity`,
  `usual`, `spread`, `current` and `status`, the last as the incidents
  sensor counts the device: `weaker` or `gone` while it has an open problem,
  otherwise `better`, `learning` or `normal`. Of several signal sensors of one
  device, the one with an open problem, otherwise the first by entity id.

Decided by: owner (#62).

## Amendment 2026-12-31: settings on the device page (#73)

Sections 6 and 8 are amended by ADR-0009: every device that is not left out
gets a `select` for the level of `offline`, and every device with a Health
sensor a `switch` for a mute without an end, of category `config`. They are settings of the device, not
one entity per check; the checks stay attributes of Health. Settings are
changed with actions or on the device page, by administrators only. A mute may
have no end.

Decided by: owner (#73, ADR-0009).

## Amendment 2026-12-31: battery type and changes (#74)

Section 6 is amended by ADR-0009 section 4: every device with the check
`battery` also gets a `text` for its battery type, a `date` and a `button`
for its changes, of category `config`. They are data the user entered, not
results of a check, which stay attributes of Health. `battery` still reads
Battery Notes first and the device's own sensor next; when the first goes, the
second answers without a message.

## Amendment 2026-12-31: three more checks (#97 to #100)

Connection lost, app stopped and open updates, without any setup. The first two
are rows of the fault table (fourth step, #48) with the problem state `off`, so
names, `set_check`, mutes and messages are those of a fault. **The levels, the
15 minutes, the 7 days and the list of what is not watched are assumptions;**
the facts about the sensors are in `docs/upstream.md`.

### 1. A connection sensor and `offline`

- For `offline`, a binary sensor of class `connectivity` that is `off` counts
  like `unavailable`, if the device has another entity that counts and no
  watched device hangs on it. Some integrations keep this sensor available
  while everything else is gone, and such a device was never offline.
- While a device is offline (waiting or a problem), its connection check is
  `unknown` with `reason: offline`. One loss is one problem. This holds also
  when `offline` is off for the device: switching one check off must not bring
  the same outage back as a lost connection (#132).

### 2. Connection lost

- Every binary sensor of class `connectivity` of the device's own integration:
  `daily` after 15 minutes, and `critical` after 15 minutes when another watched
  device hangs on it (`via_device`), as for a radio in ADR-0010.
- **Only what is normally `on`.** The check is there once the sensor has been
  `on` for 7 days, the shortest history ADR-0003 learns from. An `off` shorter
  than the waiting time, `unavailable` and `unknown` do not break the 7 days. A
  level set for that one sensor starts the check at once.
- Not watched: `aiper` (a pool robot is out of reach under water) and the
  translation keys `cloud`, `internet` and `vpn`, which speak of a service or a
  choice, not of the device. Phones and sensors of helpers are not watched
  anyway.
- This problem is a cause for what hangs on the device (section 5).

### 3. An app has stopped

- The binary sensor of class `running` of `hassio`, where the user enabled it:
  `daily` after 15 minutes, with the same 7 days. An app that runs on demand is
  hardly ever `on` for 7 days, and Home Assistant has no entity that says how an
  app starts.

### 4. Open updates

- One number for the house, the attribute `updates` of
  `sensor.dead_parrot_health` with the count per integration. It is
  information only: no check on a device, no message, and it changes neither the
  Health of a device nor the state of the house. With hundreds of update
  entities anything per device would hide what matters.

### 5. An own check goes first

A sensor used by an own check gets no connection or app check. One sensor, one
result.

Decided by: owner (#97 to #100): the three checks, that updates are `info` only,
and that nothing reports twice.

## Amendment 2027-01-01: settings on the page (ADR-0014)

Section 8 says settings are changed from the card. They are changed on the device
pages (ADR-0009), the group pages (ADR-0010) and the page in the sidebar, by
administrators only. All of them write to the same store. Decided by: ADR-0014.

## Amendment: an integration with one entry per device (#142)

The fifth step says an entry with exactly one device is never listed in
`integrations`. That stays true for one of them. When an integration has three or
more such entries and all of them are not loaded for 15 minutes, the integration is
the cause: it is listed once, and `offline` of its devices is `unknown` with
`reason: integration`, except where its level is `critical`. An attempt to set up
an entry again (`setup_in_progress`) does not end the time it is not loaded.

## Amendment 2027-01-01: the check `update` (ADR-0013)

- A new check `update`, default `daily`: an automatic update failed three times
  in a row, or a device did not come back from one or hangs in it. It is listed
  only while it is a problem. The number of open updates stays information only.
- A new sensor for the house, `sensor.dead_parrot_next_update`.

Decided by: ADR-0013.
