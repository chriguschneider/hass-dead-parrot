# ADR-0004: One cause, one incident

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

When an access point fails, many devices go bad at once. Ten warnings hide the
one thing to know. And a problem nobody can or wants to fix must not stay a
warning forever.

## Decision

- A device problem has a kind: `weaker` or `gone`. (`silent` follows in v0.3.)
- **Shared incident:** 5 or more devices of the same radio whose problems began
  within 24 hours. Devices that follow within 24 hours of the last one join it.
  Below 5, each device is its own incident. When the fifth device arrives, the
  single incidents merge into the shared one, which keeps the earliest start.
- The integration names what the devices have in common (radio, area), and does
  not claim a cause.
- **Steps:** `opened`, `grown` (at most once per hour), `closed`, `accepted`.
  Each is announced once. A closed incident keeps start, end and all devices
  that were part of it.
- **Ongoing:** an incident open for 14 days is still listed but no longer
  counts as a warning.
- Incidents survive a restart.

## Consequences

- The count people see is incidents, not devices.
- In the measured data (ADR-0003) up to seven devices would have been listed as
  ongoing in the quiet weeks. They were weaker than before for real; accepting
  them or fixing them ends it.
- Two unrelated problems on the same day in one radio can end up in one
  incident. The list of devices shows it.

## Amendment 2026-12-30: causes (ADR-0008)

Before the rule of five devices, a cause is looked for in what Home Assistant
knows: the integration is not loaded, or the device it hangs on (a bridge, an
access point) has a problem itself. Decided by: ADR-0008.
