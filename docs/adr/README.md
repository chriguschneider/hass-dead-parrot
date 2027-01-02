# Architecture Decision Records

Short, dated records of decisions that shape this repo. They exist so a
later change (human or AI) does not silently undo a deliberate call.

## When to write one

Write an ADR when a change:

- adds a **new upstream endpoint, dataset, host or runtime dependency**,
- changes a **budget** (request cadence, traffic, bundle size, ...),
- adds a **platform**, a **public config/option key** or a public API,
- adds or moves a **quality gate** (a CI job, a lint rule, a coverage
  floor),
- introduces a **new architectural pattern** or breaks a module boundary,
- **deviates from an existing accepted ADR**.

Skip it for bug fixes that keep the contract, refactors inside a module,
added test coverage, and prose/style tweaks.

## How

1. Copy [`template.md`](template.md) to `NNNN-short-slug.md` (next free
   number).
2. Fill in Context, Decision, Consequences. Keep it to a screen.
3. Land it in the same PR as the code it describes, and add it to the
   index below.

## Changing an accepted ADR

Do not rewrite it. Append a section and keep the original text:

```
## Amendment YYYY-MM-DD (#issue)

What changed and why. Decided by: <owner | ADR-NNNN>.
```

A decision that reverses the ADR gets a new ADR, and the old one's status
becomes `Superseded by ADR-NNNN`.

## Index

- [0001 — Quality gates, release process and agent automation from repo-standard](0001-quality-gates-and-agent-automation.md)
- [0002 — A read-only observer of what Home Assistant already knows](0002-read-only-observer-of-home-assistant.md)
- [0003 — Compare each device with its own usual level](0003-compare-each-device-with-its-own-usual-level.md)
- [0004 — One cause, one incident](0004-one-cause-one-incident.md)
- [0005 — Entities, event and actions](0005-entities-event-and-actions.md)
- [0006 — Measure Bluetooth at the strongest scanner](0006-measure-bluetooth-at-the-strongest-scanner.md)
- [0007 — A bundled card, grouped by change](0007-bundled-card-grouped-by-change.md)
- [0008 — One state per device, made of checks](0008-one-state-per-device-made-of-checks.md)
- [0009 — Settings and battery details on the device page](0009-settings-and-battery-details-on-the-device-page.md)
- [0010 — Groups of devices, with their settings on their own page](0010-groups-of-devices.md)
- [0011 — Detect a battery change, ask first, stop asking once learned](0011-detect-a-battery-change.md)
- [0012 — A library of devices with their default settings](0012-device-library.md)
- [0013 — Updates of devices, one after the other](0013-updates-one-after-the-other.md)
- [0014 — A page of its own in the sidebar](0014-a-page-of-its-own.md)
