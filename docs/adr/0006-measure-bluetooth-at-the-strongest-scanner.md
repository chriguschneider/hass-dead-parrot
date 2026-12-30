# ADR-0006: Measure Bluetooth at the strongest scanner

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Since Home Assistant 2026.12 the BTHome signal sensor no longer tells how well
a device is received. `bthome` registers battery devices (`sleepy_device`) as
event-driven, and habluetooth 7.2.0 then takes every new payload from whichever
scanner delivers it first, regardless of signal strength, so that no button
press is lost (Bluetooth-Devices/habluetooth#663). The sensor shows the level
of that scanner.

Measured on a live system (Home Assistant 2026.12.4, 2026-12-30, see
`docs/upstream.md`): for 12 of 12 checked devices the strongest scanner still
heard the device at -31 to -59 dBm while the sensor showed -66 to -90 dBm. The
hourly means step down by 20 to 50 dB in the hour 2026.12.0 was installed. The
Bluetooth incident of 2026-12-05 was a false alarm.

## Decision

For devices with radio `bluetooth` (`sources.py`, `coordinator.py`):

- **Current value** = highest RSSI over all scanners that hear the device's
  `bluetooth` connection address now:
  `bluetooth.async_scanner_devices_by_address(hass, address,
  connectable=False)`, `advertisement.rssi`. No scanner hears it: no value,
  never an old one.
- **History** = one external statistic per device in Home Assistant's
  recorder: `async_add_external_statistics`, source `wireless_baseline`, id
  `wireless_baseline:<entity registry id>`, unit dBm, arithmetic mean. Every
  check adds a sample; when an hour is over its mean is written. Only an hour
  seen from its start is written; a reload writes the hour so far on unload,
  and the new entry does not write that hour again. It is read back with the
  same `day` and `hour` queries as the Wi-Fi sensors, in one query each.
- The BTHome sensor's own statistics are not used: they mix two meanings.
  Bluetooth devices start `learning` for 7 days. An open problem from before
  closes after the recovery hour, because `learning` counts as normal for an
  open problem.
- Which devices are watched does not change: those with an enabled signal
  sensor. That sensor stays the device's `entity`, and its state still decides
  `gone`.
- `after_dependencies: ["bluetooth"]`. The Bluetooth integration is imported
  only when it is loaded; without it Bluetooth devices have no value and
  everything else works unchanged.
- Removing the config entry clears every statistic with source
  `wireless_baseline`.

**Why not a sensor per device** (ADR-0005): it would double the number of
signal entities, which ADR-0005 rejected. An external statistic has the same
long-term history without an entity.

**Why not `.storage`** (ADR-0002): that would be a second history. The
recorder already keeps statistics forever and answers the same queries.

## Consequences

- Bluetooth levels mean "how well the best receiver hears the device", the
  same as before 2026.12.
- Every Bluetooth device learns for 7 days after this change.
- A restart of Home Assistant loses the hour it happens in: the hour before
  the stop is not finished, the one after the start not seen from its start.
- A battery-powered BTHome device that falls silent is still not reported as
  gone: its sensor never becomes `unavailable` (#13).
