# ADR-0003: Compare each device with its own usual level

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

With a fixed limit, a device that has always been weak warns forever, and a
device that drops from -30 to -70 dBm does not warn at all.

## Decision

For each device, from daily means of its signal:

- **Usual level** = median of the last 60 days, without today. At least 7 days,
  otherwise the device is `learning`.
- **Usual spread** = 1.4826 × median absolute deviation of the same days.
- **Weaker than usual** if all hold:
  1. usual level minus mean of the last 24 hours ≥ max(10 dB, 3 × spread),
  2. the same is true for the current value,
  3. the mean of the last 24 hours is at or below the floor of -65 dBm.
     The floor only suppresses; it never raises a warning.
- **Recovered** when the current value is back within half of that distance for
  one hour.
- **Frozen:** while a device has an open problem, its 60 days end where the
  problem began. A long outage never becomes the usual level by itself.
- **Accepted:** "this is normal now" closes the problem and starts the history
  of the device at that moment (`learning` for 7 days).
- **Gone** = `unavailable` for 5 minutes, not counted in the first 10 minutes
  after Home Assistant started or while the device's integration is not
  loaded.

Numbers that apply to signal in dBm. Zigbee link quality has another scale and
gets its own amendment.

## Measured

Daily means of 138 Wi-Fi sensors, conditions 1 and 3 only, not frozen.
Devices flagged per day:

| Rule | 2026-11-29 to 12-09 (quiet) | 2026-12-10 (access point failing) | 2026-12-29 |
|---|---|---|---|
| fixed limit -75 dBm | 2 to 4 | 3 | 7 |
| 60 days, 10 dB | 1 to 5 | 14 | 10 |
| 60 days, 12 dB | 0 to 2 | 10 | 7 |
| **60 days, max(10 dB, 3 × spread)** | **0 to 2** | **13** | **6** |

A window of 14 days forgets the same outage: with 10 dB it flags 0 or 1 device
from 2026-12-17 on, although the access point still fails.
Frozen, 17 to 20 devices stay open until the last day, seven of them since
November; ADR-0004 deals with those.

For 37 Bluetooth sensors the chosen rule flags one device in the 20 days before
2026-12-05 and 14 on that day.

## Consequences

- Conditions 2 and the recovery hour are not covered by the measurement above
  (it uses daily means). They are checked on a live system before v0.1.0.
- A slow decline over months moves the usual level with it and is not
  reported.

## Amendment 2026-12-30 (#27)

The 14 Bluetooth devices of 2026-12-05 in "Measured" were a change of the
measured value, not of the reception: since Home Assistant 2026.12 the BTHome
sensor shows the first scanner, not the strongest (ADR-0006,
`docs/upstream.md`). They are no evidence for the rule. The rule and its
numbers are unchanged; Bluetooth is now measured at the strongest scanner.
Decided by: ADR-0006.

## Amendment 2026-12-30: better than usual (ADR-0007)

- **Better than usual** if the mean of the last 24 hours **and** the current
  value are both at least the same limit, max(10 dB, 3 × spread), *above* the
  usual level. There is no floor: unlike a warning, it asks for nothing.
- It is a remark for people who moved something, not an incident: no event, no
  change of the sensor's number, nothing to accept, nothing stored. The usual
  level is not frozen and follows by itself.
- It begins on the first day of the unbroken run of finished days, up to
  yesterday, whose mean is above the limit; without such a day, today. After 14
  days it is no news any more and the device counts as normal.

Measured on the daily means of 138 Wi-Fi sensors, 2026-10-16 to 12-29: 3
device-days in 75 days (2 devices, 10 to 11 dB). A floor of -65 dBm for the
usual level would have hidden all three.
Decided by: owner.

## Amendment 2026-12-31: Z-Wave and Zigbee

- **Z-Wave** nodes report dBm and get the rule above unchanged. It has not
  been measured on Z-Wave history; `signal` is `info`, so it never sends a
  message. The background noise of the controller is not a device's signal.
- **Zigbee** link quality (`lqi`, 0 to 255) is collected and shown as usual
  level and spread, but is **never a problem** for now: the check answers
  `unknown`. History exists since 2026-12-30 only; the rule and its numbers
  come with a further amendment, measured on real history.
- Both sensors are disabled by default in Home Assistant. Dead Parrot uses
  them where the user enabled them and enables nothing itself (ADR-0002).

Decided by: owner.
