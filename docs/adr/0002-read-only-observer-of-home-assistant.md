# ADR-0002: A read-only observer of what Home Assistant already knows

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Signal data could come from routers, access points or radios. Each needs its
own client, credentials and maintenance. Home Assistant already holds a signal
sensor for many wireless devices and keeps its long-term statistics forever.
Existing tools use fixed limits, or learn from only two weeks they collect
themselves.

## Decision

- The only inputs are the entity, device and area registries, current states
  and long-term statistics. `dependencies` contains `recorder`;
  `requirements` stays empty.
- No network access and no telemetry.
- No action is called on another integration. Nothing is reconnected,
  restarted, enabled or renamed.
- No own history. `.storage/dead_parrot*` holds open and recently closed
  incidents and accepted levels, keyed by entity registry id so a rename keeps
  them.
- The radio of a device comes from its device connection (`bluetooth`, `mac`)
  or its platform (`docs/upstream.md`), never from the entity id.
- Diagnostics contain counts and numbers, no device, area or entity names.

## Consequences

- It works from the first day for every sensor with a week of history.
- A device without a signal sensor can only be reported as gone.
- Fixing a problem (reconnecting a device) is left to automations.

## Amendment 2026-12-30 (#27)

What Home Assistant's Bluetooth scanners hear (`async_scanner_devices_by_address`)
is an additional input for Bluetooth devices. The measured hourly means are
written as external statistics into Home Assistant's own recorder, not into
`.storage`; nothing leaves Home Assistant, and `requirements` stays empty
(`after_dependencies: ["bluetooth"]` only). Decided by: ADR-0006.

## Amendment 2026-12-30: messages (ADR-0008)

One action of another integration may be called: sending a message to the
notify targets chosen in the options. None is chosen by default. Decided by:
ADR-0008.

Built in #52: `notify.py` is the only file that calls such an action, a
`notify.<name>` action or `notify.send_message` for a notify entity, and only
for the targets in the options. What was sent is kept in
`.storage/dead_parrot.messages` so that a restart repeats nothing; it is no
history of states. Decided by: ADR-0008, amendment of the sixth step.

## Amendment 2026-12-31: answers from the phone, statistics of batteries (#93 to #96)

- One event is a new input: `mobile_app_notification_action`, fired when a
  button of a Dead Parrot notification is pressed. Only the random id of an
  open question is accepted, and it can only enter or refuse a battery change.
  Still nothing is called on another integration but the message itself.
- The hourly long-term statistics of battery sensors are read once a day. No
  history of them is kept. Stored are open questions, how many answers in a row
  were Yes, and when the firmware version of a device last changed (14 days).

Decided by: ADR-0011.

## Amendment 2027-01-01: dropouts on the page (ADR-0014)

When someone opens the details of a dropout problem, the states of that one
entity for the last 24 hours are read from the recorder. Nothing of it is stored.
Everything else still comes from the long-term statistics.

The start and the end of a dropout problem that is over are kept in
`.storage/dead_parrot.devices` until 24 hours after the last dropout, so that the
page can still show it. Why an integration is not loaded is read from its config
entry and shown on the page only; it is not stored. Decided by: ADR-0014.

## Amendment 2027-01-01: updates (ADR-0013)

The attributes of `update` entities are an additional input. Still nothing is
installed: `dead_parrot.take_update` only says which update is next, and an
automation of the user installs it. Stored in `.storage/dead_parrot.updates` are
when a version was first seen per model, the running install and failed
attempts; it is no history of states. Decided by: ADR-0013.
