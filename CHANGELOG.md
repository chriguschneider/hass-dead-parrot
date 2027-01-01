# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Release tags carry a `v` prefix (e.g. `v0.1.0`); the release workflow turns
an annotated tag into a GitHub release using the matching section below as
release notes.

## [Unreleased]

### Added

- **Z-Wave signal.** A Z-Wave node whose *Signal strength* sensor you enabled is compared with its own usual level, like a Wi-Fi device; the controller's background noise is left out. Z-Wave is on by itself and can be switched off under *radios* in the options. Requires restart.
- **Offline after, on the device page.** Next to *When offline* every device shows how many minutes it may be offline before it is a problem, and you can change it there for this device. It is unavailable while the check is off. *Requires restart.*
- **Zigbee link quality, learned.** For a Zigbee2MQTT device whose *Linkquality* sensor you enabled, the usual level and spread are learned and shown in `dead_parrot.get_devices` with the unit `lqi`. It never warns yet: its `signal` check answers `unknown` (`learning_rule`) and leaves the device's Health alone. Requires restart.
- **Groups of devices, each with its own page.** Every device is in one automatic group by its kind (pets, often off, network, locks, solar, Bluetooth, Matter, Z-Wave, Zigbee, Wi-Fi, other). Each group that has a device appears below the Dead Parrot device with *When offline* and *Offline after*, which change the level and waiting time for all its devices at once, and a count of its devices. A setting of a single device still wins; `dead_parrot.set_check` and `reset_check` take `group_id`, and a waiting time alone for a device is accepted wherever its group gives it a level. Changing a group does not restart the quiet ten minutes. *Requires restart.*
- **Groups of your own.** *Add group* on the Dead Parrot integration page makes a group with a name, the devices you choose, a level and a waiting time when offline; it gets its own page like the automatic groups and goes before them. Without a level of its own a group is *daily* after 12 hours for all its devices, like *Other devices*. A device is in one group only: choosing it in another group moves it. The gear of a group changes the same, and for an automatic group its level and waiting time. Deleting a group puts its devices back into their automatic group. Adding, changing or deleting a group does not restart the quiet ten minutes and sends nothing again. *Requires restart.*
- **Connection lost.** A device that is there but has lost its connection is reported, without any setup: for example the Zigbee2MQTT bridge whose *Connection state* is `off`. Every connection sensor of a device that has been on for 7 days is watched as `fault:<key>`: `daily` after 15 minutes, `critical` when other devices hang on it, and their outages count as affected instead of one message each. While the device is offline, only `offline` reports. *Requires restart.*
- **An app has stopped.** An app (add-on) that normally runs and has stopped is reported as `fault:running`, *is not running*, `daily` after 15 minutes. Enable the app's *Running* sensor, which Home Assistant creates disabled; the check is there once the app has run for 7 days, or at once when you set a level for that sensor, so an app that runs on demand stays quiet. *Requires restart.*
- **Battery changes are noticed.** Once a day, at the summary time, Dead Parrot looks at the battery history of every device and asks when it sees a new battery: answer with *Battery change: yes* or *no* on the device page, and the date is entered for you. After five Yes in a row it enters a sure change by itself (marked `source: detected` on *Battery replaced*); *Battery change: no* takes such an entry back for 30 days. Rechargeable batteries are left out. `dead_parrot.get_batteries` shows the open question. *Requires restart.*
- **Answer the battery question on your phone.** With a message target, the question comes at the summary time as a notification of its own: *Garden sensor* / *Battery replaced on 3 November? It went from 12 to 100 %.* The companion app has **Yes** and **No**; other targets get the text and *Answer on the device page.* At most three a day; four or more are one notification without buttons. The first answer counts, and answering anywhere takes the notification off every phone. A change Dead Parrot entered by itself is one line in the next summary. *Requires restart.*
- **Battery type from a library.** A device whose battery type nobody entered now shows the type of its model from the device library, else from the library of Battery Notes (shipped with Dead Parrot, nothing is downloaded), with `source: library`. What you entered, what the device names itself and what you entered for the same model come first and are never changed; *Not entered* brings the library's type back. Low battery messages name it. Models that Battery Notes leaves open on purpose (`MANUAL`) and devices of UniFi stay unknown. *Requires restart.*
- **Offline level and waiting time from the library.** Where the device library knows a model, its level and waiting time of `offline` come before the default of the device's group, each on its own; it may also say `off` for a kind of device that is away most of the day, and *critical* without a waiting time waits at most 15 minutes. Everything you set, on the device, on the page of its group or for all devices, comes first, and the library never moves a device into another group. *When offline* shows where its default comes from (`source: library` or `default`), and choosing the default brings the library's values back. The shipped library has no such value yet, so no device changes today. *Requires restart.*
- **Open updates, as one number.** `sensor.dead_parrot_health` has the attribute `updates`: how many updates are waiting, and how many per integration, highest first. A skipped version and devices you left out do not count. It is information only: no message, and it changes neither the Health of a device nor the state of the house, however many updates there are. *Requires restart.*

### Changed

- **SMLIGHT Zigbee and Thread radios are network equipment.** When one is offline it is critical after 15 minutes, like an access point, instead of daily after one hour: it takes all its devices with it. *Requires restart.*
- **The default option of *When offline* names the level of the device's group**, after a setting for the group or for all devices. *Requires restart.*

- **Critical is quick.** A device set to *critical* when offline, on its page or with `dead_parrot.set_check`, without a waiting time of its own now reports after at most 15 minutes instead of its default (12 hours for most devices). A waiting time you set with it still wins. *Requires restart.*
- **The default option of *When offline* takes back the waiting time too.** Choosing *Default: …* returns the device to the default level and waiting time; before, a waiting time set for the device stayed. *Requires restart.*

- **Battery type is chosen from a list, and the quantity has a box of its own.** In place of one text such as `2× AAA`, the device page has *Battery type* with the usual types (AAA, AA, CR2032, …), *Rechargeable*, every type already used in your house and *Not entered*, and *Battery quantity* from 1 to 100. What you entered stays as it was; a type that is not in the list is kept and offered. Automations that set `text.…_battery_type` now use `select.…_battery_type` and `number.…_battery_quantity`; the old text entity is removed. *Requires restart.*

### Fixed

- **Devices with a connection sensor can be offline.** An ESPHome device with a status sensor, a Home Connect appliance and others keep that sensor available when the device is gone, so they always looked fine. Now its `off` counts like unavailable when the rest of the device is unavailable too, so such devices that were wrongly `ok` can now be reported as offline. A bridge that other devices hang on is left as before. *Requires restart.*
- **A device without a name is named by its make.** A message about a device that has no name now says its manufacturer and model, not its long registry id; the id only when both are unknown. *Requires restart.*
- **No deprecation warning for the group pages.** The pages of the groups are placed below the Dead Parrot device the way newer Home Assistant expects, so the log no longer says `sets DeviceInfo['via_device_id']; set the attribute instead`. *Requires restart.*
- **No offline message for a service.** A level for a group, such as *When offline* of "Other devices", or for all devices no longer switches `offline` on for a service (System monitor, Backup, an app), so its unavailable sensors no longer send "Offline for 21 minutes." Only a level set for the service itself still does. *Requires restart.*

## [v0.1.0-beta.2] — 2026-12-31

![A device page: the battery is at 8 % and the health is daily; under Configuration the date the battery was replaced, a button for replaced now, the battery type 2× AAA, a mute switch and the level when offline.](https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/device-page.png)

**Settings and battery details are now on the page of each device.** Choose there how urgent it is when a device goes offline, or mute it. Dead Parrot also remembers which battery a device needs and when you last changed it, so the low battery message tells you what to fetch from the drawer.

**This is a beta**, for people who like to test. In *Settings → Marketplace* choose *Include pre-releases* in the ⋮ menu of Dead Parrot to get it.

**What you need to do:** restart Home Assistant after updating. If you use Battery Notes, nothing is copied by itself: copy its data first ([how](https://github.com/chriguschneider/hass-dead-parrot/blob/master/docs/settings.md#battery-type-and-changes)), then remove it if you like.

### Details

#### Added

- **When offline and Muted on the device page**, for administrators. *When offline* shows the level that applies and changes it, also on a device that is not checked by default, such as a TV. *Muted* mutes a device until you switch it off. Changes made with the actions show there at once, and the other way round.
- **Battery type, Battery replaced and Battery replaced now** on the page of every device whose battery is checked, for administrators. Until you enter a type it shows what the device says itself (Matter, with the quantity from Home Assistant 2026.12) or the type of another device of the same make and model. The button keeps the earlier changes.
- **Low battery messages** say what is needed and when it was last changed: *Battery 8 %, needs 2× AAA, last changed on 3 November.*
- **`dead_parrot.set_battery` and `dead_parrot.get_batteries`** copy the data from Battery Notes device by device, and list them.
- **Battery Notes can go.** When its sensor is removed or its entry switched off, the device's own battery sensor takes over: no extra message, and a running problem goes on.
- `dead_parrot.mute` without `until` mutes until you unmute; `dead_parrot.get_devices` has a new field `muted`.

#### Fixed

- A message that failed is tried again a minute later, not sometimes in the same moment.
- Home Assistant 2026.12 no longer logs a warning about Dead Parrot at every start.

## [v0.1.0-beta.1] — 2026-12-31

![Left, a list of devices with their health: the garage lock is critical, the heating bridge daily, the garden sensor info, two are OK. Right, the Dead Parrot card with one device gone, two weaker and one better than usual.](https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/overview.png)

**Is that device dead, or is it only resting?** Dead Parrot gives every device in Home Assistant one health state. A smoke alarm reaches your phone at once, a nearly empty battery waits for the summary in the morning, and ten devices behind one dead bridge are one message, not ten.

**This is a beta**, the very first version, for people who like to test. In *Settings → Marketplace* (HACS before Home Assistant 2026.11) add `https://github.com/chriguschneider/hass-dead-parrot` under *Custom repositories*, choose *Include pre-releases* in its ⋮ menu and install it. Tell me what you find in the [issues](https://github.com/chriguschneider/hass-dead-parrot/issues).

**What you need to do:** restart Home Assistant after installing, add the integration *Dead Parrot* and choose your phone in its options. Without a phone nothing is sent.

### Details

#### Health of every device

- **One Health state per device.** Every watched device gets a sensor *Health* on its own device page: `critical` (act now), `daily` (can wait until tomorrow), `info`, `ok`, or unknown while nothing can be measured. The attribute `checks` says why. `sensor.dead_parrot_health` shows the worst of all devices and how many are at each level.
- **Offline.** A device is reported when all entities of its own integration stay `unavailable` for longer than its kind allows: 15 minutes for locks and UniFi network equipment (`critical`), 1 hour for Sure Petcare and SMLIGHT, 20 hours for Huawei Solar, 12 hours for everything else (`daily`). TVs, Cast and similar devices that are switched off on purpose are not checked; phones and disabled devices are left out. A Wi-Fi device that also appears as a UniFi client is one device. The start of an outage survives a restart.
- **Batteries.** A device with a battery sensor (or the one Battery Notes adds) is `info` below 30 % and `daily` below 10 %; it is fine again only 5 points above the limit. A device that dies with a low battery keeps it as the reason. Devices that charge themselves, such as robot mowers and vacuums, are not checked.
- **Fault sensors.** Smoke, gas, carbon monoxide and heat alarms, Shelly overheating and overload, a jammed lock, failing Synology disks and the fault sensors of several appliances set the health of their device, each with its own level and holding time: a lock that is `jammed` for 2 seconds while locking is nothing, for a minute it is `critical`. Other problem and moisture sensors are listed as `unset` and change no state until you give them a level.
- **Disk, memory, backup and more.** A disk (each mount point) above 85 %, memory above 90 %, a hot processor or Zigbee chip, memory, I/O or CPU pressure of System Monitor, an automatic backup older than 36 hours, and worn brushes, filters or low detergent of a Dreame vacuum are reported, `critical` from a second limit.
- **Access points that keep dropping out.** UniFi network equipment that goes offline 5 times within an hour is `critical`, even when each dropout lasts only a minute; it ends after 3 hours without one.
- **Explained by what a device hangs on.** When a bridge or the access point a client was last connected to has a problem, the devices that went offline or weaker with it say so (`cause`) and drop to `info`. An integration that does not load for 15 minutes is listed on `sensor.dead_parrot_health`, which is then at least `daily`; a relay, printer or TV with an integration entry of its own is simply offline.
- **New devices.** A device that turns up after the first start is marked `new` and counted until you confirm it with `dead_parrot.confirm`.

#### Messages

- **Messages to your phone.** Choose one or more targets in the section *Messages* of the options; nothing is sent until you do. A `critical` problem arrives at once, says where and since when, and is replaced by "OK again" with how long it lasted. `daily` problems come once a day in a summary at 08:00, and only when something new is in it; `info` is never sent. Try it with `dead_parrot.test_message`.
- **Through a silent phone.** Smoke, gas, carbon monoxide, overheating and overpowering break through a silent phone with the companion app; change that per check with `urgent`. Texts are German or English, as Home Assistant is set or as you choose under `language`. A target that no longer exists shows up under Repairs.

#### Your own settings

- **Change any check** for one sensor, one device or all with `dead_parrot.set_check`: level (or `off`), waiting time, battery or value limits, number of dropouts, `urgent`. `dead_parrot.reset_check` takes a setting back, `dead_parrot.get_settings` lists them. A change applies at once and keeps a running problem and its start. Administrators only.
- **Mute what is known.** `dead_parrot.mute` mutes a device or one of its checks until a date, for example a garden sensor put away until spring. The device keeps its Health; only `sensor.dead_parrot_health` leaves the muted problem out. `dead_parrot.unmute` ends it earlier. Administrators only.
- **Your own checks on any sensor.** `dead_parrot.set_own_check` watches any sensor: on or off, above or below a number, equal or not equal to a text, a point in time older than some hours, or several sensors that have not reported for some minutes, with up to three steps and a waiting time each. `dead_parrot.remove_own_check` removes it. Administrators only.
- **Options**, without YAML: which radios' signal to compare, devices to leave out of every check, minutes until a device counts as gone (default 5) and devices needed for a shared incident (default 5).

#### Wireless signal

- **Compared with itself.** Every Wi-Fi and Bluetooth device with a signal sensor in dBm is compared with its own usual level from Home Assistant's long-term statistics. A signal clearly weaker than usual is `info`, a weak one at -75 dBm or less is `info` too; many devices that go bad together are `daily`.
- **Bluetooth at the strongest receiver.** Bluetooth devices are measured at the strongest receiver that hears them, because since Home Assistant 2026.12 a BTHome signal sensor no longer shows how well a device is received. Their hourly levels are kept as a statistic in the recorder, so they learn for 7 days first.
- **Incidents.** Devices that are weaker than usual or gone become one incident per cause. `sensor.dead_parrot_incidents` lists them, `event.dead_parrot_incident` fires `opened`, `grown`, `closed` and `accepted` for automations, and `button.dead_parrot_accept_all` or `dead_parrot.accept` say "this is normal now".
- **Better than usual.** Devices that connect clearly better than usual are listed too, on the card and in the attribute `better`; they are no incident.

#### Card and guides

- **A card of its own.** `custom:dead-parrot-card` is one line as long as nothing is unusual. It opens only when there is something to see: what is gone, weaker or better than usual, largest change first, and one tap says "this is normal now". English and German, in the card picker, nothing to add as a resource.
- **Guides** in English (README and the pages under `docs/`) and German (`docs/de/anleitung.md`), plus `examples/dashboard.yaml`, a Markdown card listing open incidents. `dead_parrot.get_devices` returns every watched device with its health and checks. Entity ids are English in every language, so the guides fit a German Home Assistant too.
- **Diagnostics** show counts and numbers per radio, without any name.

[Unreleased]: https://github.com/chriguschneider/hass-dead-parrot/compare/v0.1.0-beta.2...HEAD
[v0.1.0-beta.2]: https://github.com/chriguschneider/hass-dead-parrot/releases/tag/v0.1.0-beta.2
[v0.1.0-beta.1]: https://github.com/chriguschneider/hass-dead-parrot/releases/tag/v0.1.0-beta.1
