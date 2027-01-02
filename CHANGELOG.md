# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Release tags carry a `v` prefix (e.g. `v0.1.0`); the release workflow turns
an annotated tag into a GitHub release using the matching section below as
release notes.

## [Unreleased]

### Fixed

- **A very large limit or waiting time is refused instead of breaking the checks.** `older_than` takes at most 10 years (87,600 hours); a larger value already stored is dropped at the next start, with a warning in the log. *Requires restart.*
- **A changed rule no longer reports a newly reached level at once.** A level that the change reaches for the first time, or a changed limit that was still waiting, waits its full time from the change; a level that was already due keeps running. *Requires restart.*
- **A daily summary missed late in the evening is still sent after midnight.** With the summary at 22:00 and a restart at 00:30, the summary was lost although it may be up to 4 hours late. *Requires restart.*
- **A message on the phone is no longer lost while the companion app reloads.** Taking back a notification is tried again until the app answers, and a question keeps its Yes and No buttons. *Requires restart.*
- **A summary of integrations alone is no longer titled "0 new problems".** It now says, for example, "1 integration is not running". *Requires restart.*
- **The page says so on every tab when Dead Parrot is not loaded, and no click is lost in the forms.** *House* and *Setup* showed an empty house or forms whose actions all failed; they now show the same note as *Today*, with the link to the integration. A click on Save, Cancel or a device in the form of a group no longer does nothing when new content arrived while a field had the focus, and the summary time is not replaced while you set it. *Frontend only (browser reload).*
- **No false "fine again" when a check is switched off and on.** Two locks offline for 30 hours were set to *Do not check* and back; Dead Parrot reported them as fine again and, 15 minutes later, as a new problem. Switching a check off now ends nothing and says nothing; when it is on again during the same outage, the outage keeps its start and a critical message already sent is not sent again. If the device came back meanwhile, the outage starts anew. *Requires restart.*
- ***This is normal now* works for a device whose signal sensor sits on another entry of the device.** `dead_parrot.accept` with the device failed with "unknown device"; with several signal sensors it now accepts the one that has an open incident. *Requires restart.*
- **A battery question goes away with its device.** The question about a device that was deleted or left out stayed under *Good to know* for 14 days, could not be answered and kept its phone notification. It is closed when the device is no longer checked. *Requires restart.*
- **A press on *battery replaced now* is no longer dropped after you corrected the date of a detected change.** The old date still counted as a change within 3 days, and a change corrected to an existing date was listed twice. *Requires restart.*
- **Devices that fail together are one entry on *Today*.** Five or more of one radio that went weak or offline at the same time were listed one by one. *Requires restart.*
- **An integration that does not come up is listed again.** Home Assistant tries a failed integration again every few minutes; each attempt started Dead Parrot's 15 minutes anew, so an integration with slow attempts was never listed in `integrations`. An integration that fails to *migrate* counts as not loaded too. *Requires restart.*
- **Three or more devices of one integration that all fail are one problem.** When every entry of an integration with one device each is not loaded, such as vacuums whose maker's cloud does not answer, the integration is listed once after 15 minutes instead of each device being reported on its own after 12 hours. A device set to *critical*, such as a lock, is still reported at once. *Requires restart.*

### Added

- **The page shows the expressions, and has a switch for them.** A problem on the page can carry the parrot's expression behind its title (rows, details, the tab *House*, the list *Muted*); the screen reader reads it as ordinary text, and no button or link name changes. In *Setup*, the switch *I have no sense of humour* (`set_page`) turns them off again without reloading the integration; the sheet next to it laughs, then locks the joke away. *Requires restart.*
- **The page follows the shared design in three small things.** The tab *House* lists the highest floor first, by its level in Home Assistant (floors without a level after those with one, *Other rooms* last); the German line of a group says "nach 2 Tagen"; and the row above an area of *Setup* has a round arrow button and the title. *Requires restart.*
- **The page behaves in the browser.** Errors of an action, such as a group without a name, come in the language of the page; the focus and the open place stay when Home Assistant builds the page anew because the number in the sidebar changed; the browser's Back button no longer leads back into an area of *Setup* you just left with the arrow; and a very long room name is hyphenated or broken instead of scrolling the details sideways. *Frontend only (browser reload).*
- **Mute several devices at once.** `dead_parrot.mute` and `dead_parrot.unmute` take a list of devices. If one of them is unknown or lacks the check, nothing is muted and the error names it. *Requires restart.*
- **Take back only the level or only the waiting time.** `dead_parrot.reset_check` has `fields` (`level`, `after`); the rest of the setting stays. *Requires restart.*
- **Answer a battery question from an automation.** `dead_parrot.answer_battery_change` with `device_id` and `changed` answers it as the Yes and No buttons and the phone do. *Requires restart.*
- **Dead Parrot in the sidebar.** Administrators get a page of its own. It says in one sentence how the house is, with the colour and mark of its state, and below it what needs you now and soon, and what is good to know. *View* opens the devices of an entry with a link to each device page; *Mute* mutes what the entry shows and can be undone at once; *This is normal now* asks first; a battery question is answered with *Yes* or *No*. When the connection to Home Assistant is lost, it keeps what it showed and says since when; when it cannot load, it says why and offers *Try again*. When Home Assistant builds the page anew, for example after a while in the background, it goes on where you were. Its entry in the sidebar says how many things need you, "Dead Parrot (2)", and a parrot that hangs, sits or flies shows the state; while that is not known, right after a start or when Dead Parrot is not running, it says "Dead Parrot (?)" with Home Assistant's bird. The entry follows the end of the start-up quiet time at once, not a minute later. The focus stays on the control you used when the page redraws, so *This is normal now* opens on *Keep reporting* and Escape closes it. A group of one model is named "Shelly 1PM Gen3", not "Shelly Shelly 1PM Gen3". The number counts devices, each once, the same in the heading, on the tab and in the sidebar: four sensors of one model with a low battery are one entry but 4; an integration that does not run counts 1; what hangs on a broken device, and what is muted, does not count. The line below the blocks says "2 devices are muted", the same number as the sentence on top. A device without a name is shown by its entity or "MQTT device", never by its id; a group of your own cannot be named like an automatic group in German or English; the messages row counts "recipients", not "phones". Other users do not see the entry. Hide or move it with *Edit sidebar* in Home Assistant. *Requires restart.*
- **The dropouts of network equipment as bars.** *View* on a dropout problem, also one that is over, shows the dropouts per hour of the last 24 hours, the time below, and what the device's uptime sensor proves about a restart. An hour without data is hatched, never shown as zero. *Requires restart.*
- **Change the messages from an automation.** `dead_parrot.set_messages` changes targets, time of the summary, breaking through a silent phone, saying when it is over and the language, only those you give; your other options stay. *Requires restart.*
- **Groups of your own from an automation.** `dead_parrot.set_group` adds a group or changes its name or devices, `dead_parrot.remove_group` deletes one, by the same rules as the form. A device chosen for one group leaves the other. Dead Parrot does not restart for it. *Requires restart.*
- **The whole house on one tab.** The page has a second tab, *House*, and with it the tab bar. Each floor is a box, each room a tile with its devices as squares: red for now, orange for soon, dark grey for good to know, dashed for what cannot be judged, light grey for fine or muted. Tap a tile and the devices that have something to say open right below it, each linked to its device page, with the reason when one cannot be judged. Devices without a room, the devices that are not checked and why, and a legend are at the end. *Requires restart.*
- **Messages and what is muted, on the page.** The third tab, *Setup*, has two boxes: the areas *Messages* and *Muted*, each with a line on what is set, and what concerns the page itself, with a link to all other options. An area opens over the full page at its own address, so the Back button of a phone works. *Messages* chooses the targets (nothing is sent before *Save*) and changes the time of the summary, breaking through a silent phone, saying when it is over and the language, each at once, with *Saved* in its row; a refusal brings the old value back and says why. *Muted* lists every mute with its end and *Report again*. The line on muted problems in *Today* links there. *Requires restart.*
- **Groups, and groups of your own, on the page.** *Setup → Groups* lists every group with *When offline* and *After*. **Add a group of your own** opens a form with a name and a searchable list of devices, each with its room and group; a device in another group of your own says *moves from*. A group of your own has *Name and devices* and *Delete group*, which asks first and says how many devices go back to their automatic groups. An error such as a name in use stands at its field and keeps what you typed. The guides describe the page, and the table of levels names its words (*Report at once* is `critical`, *Once a day* is `daily`). *Requires restart.*

- **Expressions for the parrot, and a switch to turn them off.** The page may say "Ex-parrot", "Just stunned", "Pining for the fjords", "Tired from squawking", "Only resting", "Nailed to the perch" and "Beautiful plumage" next to what is wrong, never instead of it; nothing is funny about a fault such as smoke or water. When every device in *Now* is offline the sentence on top says "2 ex-parrots". `dead_parrot.set_page` with `plain` turns them off ("I have no sense of humour"): the sidebar then shows Home Assistant's check, alert and close circles, with the number, at once. Without `plain` the name in the sidebar follows the state, in the language of Home Assistant: "Ex-parrot (1)" when something needs you now, "Just stunned (6)" when something is for soon, "Dead Parrot" otherwise, and always "Dead Parrot" with the number during an alarm (smoke, gas, water, ...). Messages, entities, diagnostics and the card are plain either way. It is off from the start, also after an update, and saving the options keeps it. *Requires restart.*

### Under the hood

- The coming page in the sidebar can subscribe to what a tab shows (internal command `dead_parrot/subscribe`, administrators only). Nothing visible changes yet. The tab `settings` has the messages, the groups and the mutes.
- The page has the area *Groups* in its tab `settings`: a row per group with when it reports and after how long, and two selects, *When offline* and *After*, that save at once. Frontend only (browser reload).
- The page can list every watched device with its room and group, to choose the devices of a group of one's own (internal command `dead_parrot/devices`, administrators only).
- `npm run check` checks every `.js` file below `frontend/`, the card and the page.

## [v0.1.0-beta.3] — 2027-01-01

![Left, the form Add group with a name, its devices, the level when offline and the waiting time in minutes; right, the page of a group that is critical after 15 minutes offline and has one device.](https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/groups.png)

**Your devices now come in groups, and Dead Parrot notices a new battery.** Decide once for all locks how long they may be offline, or make your own groups. When a battery looks new, your phone asks: tap Yes and the date is saved.

**This is a beta**, for people who like to test: choose *Include pre-releases* in the ⋮ menu of Dead Parrot. The battery question has not been tried on real phones yet, only on a simulated one.

**What you need to do:** restart Home Assistant after updating. If you set devices to *critical* or use the battery type in an automation, read *Changed* below.

### Details

#### Added

- **Groups with a page of their own.** Every device is in one group by its kind, such as locks, network, Zigbee or Wi-Fi. The page of a group sets *When offline* and *Offline after* for all its devices at once; what you set on a single device still wins. *Add group* on the integration page makes [groups of your own](https://github.com/chriguschneider/hass-dead-parrot/blob/master/docs/settings.md#groups) from any devices.
- **Offline after on the device page**: how many minutes this device may be offline before it is a problem.
- **Battery changes are noticed.** Once a day Dead Parrot looks for batteries that are suddenly full again and asks on the device page and, with a message target, on your phone (Yes and No in the companion app, at most three questions a day). After five Yes in a row it enters clear changes by itself; *Battery change: no* takes one back. Rechargeable batteries are left out.
- **Battery types are filled in** for the many models in the library of [Battery Notes](https://github.com/andrew-codechimp/HA-Battery-Notes) by Andrew Jackson (MIT), which is shipped with Dead Parrot; nothing is downloaded. What you entered or the device says itself comes first.
- **Connection lost and app stopped.** A device that is there but has lost its connection, such as the Zigbee2MQTT bridge, and an app that normally runs and has stopped are reported after 15 minutes. Both need 7 days of running well first; for an app, enable its *Running* sensor.
- **Z-Wave signal** is compared with its own usual level, like Wi-Fi, once you enable the *Signal strength* sensor of a device. The link quality of Zigbee2MQTT devices is learned and shown, but never reported yet.
- **Open updates as a number**: the attribute `updates` of `sensor.dead_parrot_health`, in total and per integration. It is information only and sends nothing.

#### Changed

- **Critical is quick.** A device you set to *critical* when offline, without a waiting time of its own, is now reported after at most 15 minutes, not after the time of its kind (12 hours for most). Set *Offline after* if you want it later.
- **Battery type is a list, and the quantity has its own box.** What you entered stays. The text entity is gone: automations that set `text.…_battery_type` now use `select.…_battery_type` and `number.…_battery_quantity`.
- **The default option of *When offline*** now also takes back the waiting time of the device, and names the level of its group.
- **SMLIGHT Zigbee and Thread radios** are critical after 15 minutes offline, not daily after one hour: all their devices go with them.

#### Fixed

- Devices with a connection sensor, such as ESPHome with a status sensor, always looked fine when they were gone. They can now be reported as offline.
- A level set for all devices no longer makes services (System monitor, Backup, an app) report "offline".
- A message about a device without a name gives its manufacturer and model, not a long id.

#### Under the hood

- The [device library](https://github.com/chriguschneider/hass-dead-parrot/blob/master/docs/library.md) can also hold a level and a waiting time when offline per model. It has no such value yet, so nothing changes today.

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

[Unreleased]: https://github.com/chriguschneider/hass-dead-parrot/compare/v0.1.0-beta.3...HEAD
[v0.1.0-beta.3]: https://github.com/chriguschneider/hass-dead-parrot/releases/tag/v0.1.0-beta.3
[v0.1.0-beta.2]: https://github.com/chriguschneider/hass-dead-parrot/releases/tag/v0.1.0-beta.2
[v0.1.0-beta.1]: https://github.com/chriguschneider/hass-dead-parrot/releases/tag/v0.1.0-beta.1
