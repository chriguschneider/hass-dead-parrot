# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Release tags carry a `v` prefix (e.g. `v0.1.0`); the release workflow turns
an annotated tag into a GitHub release using the matching section below as
release notes.

## [Unreleased]

### Added

- **Offline for every device.** Every device in Home Assistant now gets its
  Health sensor, not only wireless ones, and is reported when all entities of
  its own integration stay `unavailable` for longer than its kind allows:
  15 minutes for locks and UniFi network equipment (`critical`), 1 hour for
  Sure Petcare and SMLIGHT, 20 hours for Huawei Solar, 12 hours for everything
  else (`daily`). TVs, Cast and similar devices that are switched off on
  purpose are not checked. While the waiting time runs the check says
  `waiting`, and the start of an outage survives a restart. A Wi-Fi device
  that also appears as a UniFi client is one device. Phones, services and
  disabled devices are left out, and so is every device in "Devices to leave
  out", whichever of its entries you picked. Incidents, events and the card are unchanged. Requires restart.
- **New devices.** A device that turns up later is marked `new` on its Health
  sensor and counted in `sensor.dead_parrot_health` until you confirm it
  with the new action `dead_parrot.confirm`; everything present when you
  update counts as known. Requires restart.
- **Access points that keep dropping out.** UniFi network equipment that goes
  offline 5 times within an hour is `critical`, even when each dropout lasts
  only a minute; it ends after 3 hours without one, and a restart does not lose
  it. Requires restart.
- **Explained by what a device hangs on.** When a bridge or the access point a
  client was last connected to has a problem, the devices that went offline or
  weaker with it say so (`cause`) and drop to `info`; the house sensor counts
  them as `affected` instead of under a level. An integration that does not
  load for 15 minutes is listed in `integrations` on
  `sensor.dead_parrot_health`, which is then at least `daily`. A single
  wireless device that is gone now waits for the waiting time of its kind like
  every other device; many that vanish together are still `daily` at once.
- **Batteries.** A device with a battery sensor (or the one Battery Notes adds)
  is `info` below 30 % and `daily` below 10 %; it is fine again only 5 points
  above the limit. A device that dies with a low battery keeps it as the
  reason, also over a restart. Devices that charge themselves, such as robot
  mowers and vacuums, are not checked. Requires restart.
- **Fault sensors.** Smoke, gas, carbon monoxide and heat alarms, Shelly
  overheating and overload, a jammed lock, failing Synology disks and the
  fault sensors of several appliances now set the health of their device, each
  with its own level and holding time (table in the README); a lock that is
  `jammed` for 2 seconds while locking is nothing, for a minute it is
  `critical`. Other problem and moisture sensors are listed as `unset` and
  counted on `sensor.dead_parrot_health` without changing any state. Requires
  restart.
  Requires restart.
- **Change a check for one sensor, one device or all.** The new action
  `dead_parrot.set_check` sets the level (or `off`), the waiting time, the
  battery limits, the number of dropouts or `urgent` of a check, field by
  field: a device that may be off for two days, a fault sensor without a
  default that gets a level, other battery limits for every device.
  `dead_parrot.reset_check` takes a setting back, `dead_parrot.get_settings`
  lists them with the built-in defaults. A change applies at once; a problem
  that still is one keeps its start and sends no "OK again", and an adjusted
  check says `adjusted: true`. Administrators only. Requires restart.
- **Mute what is known.** `dead_parrot.mute` mutes a device or one of its
  checks until a date, for example a garden sensor put away until spring; it
  ends by itself, or earlier with `dead_parrot.unmute`. The device keeps its
  Health and shows `muted_until`; only `sensor.dead_parrot_health` leaves the
  muted problem out and counts such devices in `muted`. Administrators only.
  Requires restart.
- **One device per integration entry.** A relay, printer or television that
  has an integration entry of its own and no power while Home Assistant starts
  is now simply offline, with its usual waiting time and level, instead of an
  integration that does not load. Requires restart.
- **Messages to your phone.** Choose one or more targets in the new section
  *Messages* of the options (nothing is sent until you do): a `critical`
  problem arrives at once, says where and since when, and is replaced by "OK
  again" with how long it lasted when it is over; everything else comes at
  most once a day in a summary at 08:00, and only when something new is in it.
  Smoke, gas, carbon monoxide, overheating and overpowering break through a
  silent phone with the companion app; change that per check with `urgent`.
  German or English, as Home Assistant is set or as you choose under
  `language`. Nothing is sent in the first ten minutes after Home Assistant
  started, also when you change an option in that time. Try it with the new
  action `dead_parrot.test_message`. A target that no longer exists shows up
  under Repairs. Requires restart.
- **Checks of the system itself.** A disk (each mount point) above 85 %,
  memory above 90 %, a hot processor or Zigbee chip, memory, I/O or CPU
  pressure of System Monitor, an automatic backup older than 36 hours, and
  worn brushes, filters or low detergent of a Dreame vacuum are reported,
  `critical` from a second limit. System Monitor and Backup appear as devices
  of their own. Change the limits with `dead_parrot.set_check` and `limits`.
  Requires restart.
- **Your own checks on any sensor.** The new action
  `dead_parrot.set_own_check` watches any sensor: on or off, above or below a
  number, equal or not equal to a text, a point in time older than some hours,
  or several sensors that have not reported for some minutes (a reported
  silence stays over a restart until a sensor reports again), with up to
  three steps and a waiting time each. The check shows in the Health of the
  sensor's device; one on a sensor without a device counts in the house and is
  listed in `own` on `sensor.dead_parrot_health`. Messages name it by its
  name. `dead_parrot.remove_own_check` removes it. Requires restart.

- **Health on every device.** Each watched device gets a sensor *Health* on
  its own device page: `ok`, `info`, `daily`, `critical`, or unknown while
  nothing can be measured yet. The attribute `checks` says why (signal weaker
  than usual, signal weak at -75 dBm or less, device gone). A state is written
  only when something changes; a new signal value alone at most once an hour,
  so the recorder stays small. `sensor.dead_parrot_health` shows the worst of all devices and how many
  devices are at each level. Incidents, events, actions and the card work as
  before. Requires restart.
- **A card of its own.** `custom:dead-parrot-card` is one line as long as
  nothing is unusual, with how many devices are as usual and how many still
  learn. It opens only when there is something to see: what is gone, weaker or
  better than usual, with the largest change first. One
  tap shows the exact levels and says "this is normal now". English and
  German, in the card picker, nothing to add as a resource. Requires restart.
- Devices that connect clearly **better** than usual for a day are listed too,
  on the card, in the attribute `better` and by `get_devices`. They are no
  incident and send no event. Requires restart.
- A guide in English (README) and German (`docs/de/anleitung.md`): what
  "usual" means, how to enable disabled signal sensors, entities, actions,
  options and what to do with an incident, plus `examples/dashboard.yaml`, a
  Markdown card listing open incidents.
- Finds every Wi-Fi and Bluetooth device with a signal sensor in dBm and
  compares it with its own usual level from Home Assistant's long-term
  statistics, every five minutes. New, renamed, enabled or disabled sensors
  are picked up without a restart.
- Bluetooth devices are measured at the strongest Bluetooth receiver that
  hears them, because since Home Assistant 2026.12 a BTHome signal sensor no
  longer shows how well a device is received. Their hourly levels are kept as
  a statistic in Home Assistant's recorder, so Bluetooth devices learn for 7
  days first. Removing the integration deletes these statistics. Everything else works without the
  Bluetooth integration.
- A device whose signal sensor stays `unavailable` for five minutes is
  reported as gone. Nothing is reported in the first ten minutes after Home
  Assistant starts, while the device's integration is not loaded or is being
  reloaded, or for a sensor that has not had a value since setup.
- Devices that are weaker than usual or gone become incidents; incidents and
  "this is normal now" survive a restart or reload, and nothing is announced
  twice. Removing the integration deletes its stored file.
- `sensor.dead_parrot_incidents` counts the open incidents and lists
  them with their devices (name, area, entity, usual and current level);
  incidents open for 14 days stay listed but no longer count. The list is not
  written to the recorder.
- Options (no YAML): which radios' signal to compare (Wi-Fi, Bluetooth; a
  device on a radio switched off keeps its Health, offline, battery and
  messages, and a radio added later is on), devices to
  leave out, minutes until a device counts as gone (default 5, 1 to 1440) and
  devices needed for a shared incident (default 5, 2 to 50). Changes apply at
  once and keep open incidents.
- `event.dead_parrot_incident` fires `opened`, `grown`, `closed` and
  `accepted` with the incident, for automations and phone messages. This
  includes what the first check after a start, restart or reload finds; after
  a restart it is sent once Home Assistant has started, so automations see it.
- `button.dead_parrot_accept_all` and the action
  `dead_parrot.accept` (one incident or one device) say "this is normal
  now"; the device learns its usual level again from then on.
- The action `dead_parrot.get_devices` returns every watched device with
  its health, checks, `new` and mute, and for a device with a signal sensor
  its radio, usual level, spread, current value and status.
- The entity ids are English in every language (`sensor.dead_parrot_incidents`,
  `sensor.<device>_health`, ...), so the guides and the card fit a German Home
  Assistant too; the names shown stay translated. The card finds the incidents
  sensor also when it was renamed.
- Diagnostics show how many devices per radio are normal, weaker or still
  learning, with their numbers but without any name.

### Removed

- The "Update interval" option: the check always runs every five minutes.

## [v0.0.1] — 2026-12-30

### Added

- Repository scaffold from `repo-standard`: conventions (`AGENTS.md`), ADR
  process, CI, release workflow and opt-in agent automation.

[Unreleased]: https://github.com/chriguschneider/hass-dead-parrot/compare/v0.0.1...HEAD
[v0.0.1]: https://github.com/chriguschneider/hass-dead-parrot/releases/tag/v0.0.1
