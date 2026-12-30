# ADR-0005: Entities, event and actions

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

People need a list for a dashboard and something automations can react to.
One entity per watched device would double the number of signal entities.

## Decision

- `sensor.wireless_baseline_incidents`: number of open incidents that are not
  ongoing. Attributes (not recorded): `incidents` with `id`, `kind`, `radio`,
  `since`, `ongoing`, `devices` (name, area, entity, usual, current), and
  `watched`, `learning`.
- `event.wireless_baseline_incident` with the event types `opened`, `grown`,
  `closed`, `accepted` and the incident as attributes. This is what
  automations, phone messages and a calendar use.
- `button.wireless_baseline_accept_all`: "this is normal now" for everything
  open.
- Action `wireless_baseline.accept` for one incident or one device.
- Action `wireless_baseline.get_devices` returns every watched device with
  radio, usual level, spread, current value and status.
- No card in v0.1. No Repairs entries: these are not errors of Home Assistant.

## Consequences

- Names of event types, attributes and actions are public; changing them is a
  breaking change.
- Typed Calendar and phone messages are blueprints on the event entity and need
  no code here.
