# Signal

How Dead Parrot compares every wireless device with itself. Back to the
[README](../README.md); a German version is in the
[Anleitung](de/anleitung.md).

- [Why not one fixed limit](#why-not-one-fixed-limit)
- [What "usual" means](#what-usual-means)
- [Which devices](#which-devices)
- [Bluetooth](#bluetooth)
- [Weak](#weak)
- [What to do with an incident](#what-to-do-with-an-incident)

## Why not one fixed limit

Most signal warnings use one fixed limit. In a real house that is wrong twice:
the sensor at the end of the garden has always been weak and warns forever,
while a device right next to its access point can lose most of its signal and
still look fine. Dead Parrot compares every wireless device with **itself**:

- **Weaker than usual.** It learns the normal level and the normal ups and
  downs of each device and reports only a clear change.
- **Gone.** A device whose signal sensor stays unavailable for `gone_after`
  minutes (5 by default) is gone in an incident. Its Health waits as long as
  its kind of device allows ([checks.md](checks.md#offline)), unless many
  devices of one radio vanish together.
- **One problem, one warning.** If ten devices drop together, you get one
  incident with ten devices, which points to an access point or a receiver.
- **"This is normal now."** After moving something, accept the new level.

## What "usual" means

The usual level of a device is the median of its daily signal means over the
last 60 days, without today. A device is "weaker than usual" when its last 24
hours **and** its current value are at least 10 dB below that (or 3 times its
own usual ups and downs, if that is more), and the signal is at -65 dBm or
weaker. The rule has no setting: every device is compared with itself
([ADR-0003](adr/0003-compare-each-device-with-its-own-usual-level.md)).

A device needs 7 days of history before it is judged; until then it is
`learning`. Wi-Fi devices use the history Home Assistant already keeps, so
most of them are judged at once. Bluetooth devices and newly enabled signal
sensors have no such history and learn for 7 days first. While a device has a
problem its usual level is frozen, so a long outage never becomes the new
normal.

## Which devices

The signal is compared for every device that has a signal sensor in dBm, on
Wi-Fi (the device has a MAC connection), Bluetooth or Z-Wave. The option
`radios` applies to this comparison and to incidents only. Incidents, events
and the card come from these wireless devices alone.

A **Z-Wave** node counts with its RSSI sensor (Z-Wave JS calls it *Signal
strength*), with the same rule and from its own history, as for Wi-Fi. The
background noise sensors of the controller are not a device's signal and are
left out. Z-Wave JS ships the node sensor disabled.

A **Zigbee** device of Zigbee2MQTT has its link quality learned (`lqi`, 0 to
255): usual level and spread are shown with the unit `lqi` in
`dead_parrot.get_devices`. There is no rule for it yet, so its `signal`
check always answers `unknown` with the reason `learning_rule`, whatever the
value: no incident, no event, no message, no "better than usual", and the
device's Health is not changed by it. For as long as its rule is being
learned, the device counts in `watched` and `learning` of
`sensor.dead_parrot_incidents`, and so under "learning" on the card. The rule comes once it is measured on
real history (ADR-0003, amendment 2026-12-31). Zigbee2MQTT ships the sensor
disabled. ZHA and deCONZ are not read yet.

Many integrations ship their signal sensor **disabled**. To watch such a
device, open its page in Home Assistant, choose the disabled signal entity,
open its settings and turn **Enabled** on. Dead Parrot picks it up
without a restart. Home Assistant keeps statistics only from the moment the
sensor is enabled, so a newly enabled sensor learns for 7 days first.

## Bluetooth

For a Bluetooth device the level is measured here, not read from its signal
sensor: it is the strongest signal any of your Bluetooth receivers (adapters
and proxies) hears from the device right now. Since Home Assistant 2026.12 a
battery-powered BTHome sensor shows the level of whichever receiver passed on
the last message first, which can be 20 to 50 dB weaker than the best one
([ADR-0006](adr/0006-measure-bluetooth-at-the-strongest-scanner.md)).

- The device still has to have an enabled signal sensor to be watched, and
  that sensor is the `entity` shown for it. `usual` and `current` are the
  measured levels.
- Dead Parrot keeps the hourly means of this measurement as a statistic
  of its own in Home Assistant's recorder (no extra entities). Removing the
  integration deletes it.
- The signal sensor's own history is not used, so every Bluetooth device is
  `learning` for its first 7 days.
- Without the Bluetooth integration, Bluetooth devices have no level; Wi-Fi
  works without it.

## Weak

A device is also `weak` when its signal was -75 dBm or less over the last 24
hours, even if that is usual for it. "Weak" is a fixed limit on purpose: it
says that coverage is thin there, not that something changed. It is `info`
only, never an incident, and sends no event.

## What to do with an incident

1. Look at the devices in it. Several devices at once usually point to one
   cause, such as an access point or a Bluetooth receiver.
2. **Fix it**: move the device, restart the access point. The incident closes
   by itself once the signal is back near usual for an hour (`closed`).
3. **Accept it** if the new level is how it is now, for example after moving
   a sensor: press **Accept all** or call `dead_parrot.accept`. The
   device then learns its level again for 7 days (`accepted`).
