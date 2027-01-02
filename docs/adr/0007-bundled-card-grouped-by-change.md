# ADR-0007: A bundled card, grouped by change

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

ADR-0005 left the card out of v0.1. In use, the list of incidents had to be
built from other people's cards and templates, which is a lot of YAML for one
question: *does a device connect worse than it used to?* A first draft grouped
the devices by room. That puts the healthy ones in front, and nobody opens a
dashboard to look at devices that are fine.

## Decision

The integration ships one dashboard card, `custom:dead-parrot-card`, as a
plain ES module without a build step, and loads it on every dashboard.

- **Closed, the card is one line**: nothing unusual, or what is wrong and for
  how many devices. Its colour follows the worst problem: gone, then weaker,
  then none.
- **Open, devices are grouped by how their connection changed**: gone, weaker,
  better, and problems open for 14 days (`ongoing`). The largest change comes
  first. Empty groups are not shown. The area is a detail of the device, not a
  group.
- **Devices without a change are one line with their number.** They are listed
  only on request, through `get_devices`.
- **A shared incident is one entry** (ADR-0004), not one line per device.
- **"Better" is news, not a problem.** It never colours the card, never counts
  in the closed line and has no action.
- Levels are drawn as signal bars, usual and current side by side: four bars
  from -55 dBm, three from -65, two from -75, one below. The steps are for the
  eye only and decide nothing (ADR-0003). The exact values show after a tap.
- **The card decides nothing.** It shows what the sensor says and calls
  `dead_parrot.accept` and `dead_parrot.get_devices`. A rule that
  lives in the card would differ from what automations see.
  *Amendment 2027-01-02: `accept` is for administrators; the card shows its
  buttons only to them (ADR-0014 section 2, #224).*
- Configuration has two optional keys: `entity` (the incidents sensor) and
  `expanded` (start open). Texts are in English and German, after the language
  of the user.

## Consequences

- The card's type and its two keys are public; changing them is a breaking
  change.
- `frontend` and `http` become dependencies of the integration, the version is
  kept in four places, and CI gets a job for the card's tests.
- The Markdown example stays for people who want no custom card.

Decided by: owner.

## Amendment (2026-12-30): nothing to open when nothing is unusual

The list of devices without a change was dropped after the first use. It says nothing anyone can act on, and that is the test for everything behind the arrow. Their number, and how many still learn, is in the closed line. A list of devices that are always weak was considered and dropped for the same reason. The card therefore no longer calls `get_devices`.

## Amendment 2027-01-01: a page beside the card (ADR-0014)

Dead Parrot also has a page in the sidebar. "The card decides nothing" holds for
the page too. The card stays unchanged; what becomes of it is decided when the
small line for the dashboard is built (ADR-0014 section 11). Decided by: ADR-0014.
