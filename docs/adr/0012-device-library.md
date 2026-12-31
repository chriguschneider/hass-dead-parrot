# ADR-0012: A library of devices with their default settings

- **Status:** Accepted, built step by step. Amends ADR-0008 section 2, ADR-0009
  and ADR-0010
- **Date:** 2026-12-31

## Context

A default is chosen by integration, device class and translation key. That is
too coarse for what belongs to one model: its battery, or that it reports only
once a day. The owner asked for a library that carries different settings of a
device, not only the battery type, and can grow.

Battery Notes has a library of battery types (MIT, 2,432 entries). Compared in
one house, of 103 devices with a known type 45 were right, 24 are `MANUAL`
(left open on purpose), 34 are missing and none was wrong.

## Decision

### 1. One file, one entry per model

- `custom_components/dead_parrot/library/devices.json`. An entry has `match`,
  `source` and one or more fields:

```json
{
  "match": {"integration": "zha", "manufacturer": "Example", "model": "Door 1"},
  "source": "https://example.com/door-1-manual",
  "battery": {"type": "CR2032", "quantity": 1},
  "offline": {"level": "daily", "after": 2880}
}
```

- **Match:** `manufacturer` and `model`, and if needed `integration`,
  `model_id`, `hw_version` and `model_match_method` (`startswith`, `endswith`,
  `contains`), without regard to upper and lower case. Never a name or an
  entity id. This adds the model to what a default may look at (ADR-0008).
- The most specific match wins, for each field on its own. Two equally specific
  ones that differ give no answer.
- **Every entry names its source.** Nothing is invented.
- `library.py` holds the schema. The test suite checks every entry with it, so
  a wrong entry fails CI. In a running system it is skipped with a warning.

### 2. No network

Both files are part of the release and read once at setup. Nothing is
downloaded and nothing is sent (ADR-0002).

### 3. One's own setting, then the library, then the built-in default

Each field comes from the first that has it:

| | `offline`, level and waiting time | Battery type |
|---|---|---|
| one's own | device, then its group (ADR-0010), then all devices | entered; the device's own sensor; entered for the same model |
| library | `devices.json` | `devices.json`, then Battery Notes |
| built in | default of the automatic group | unknown |

- What the user sets on the page of a group is a setting of their own and wins
  over the library. What a group has **by default** loses to it.
- The library does not move a device into another group.

### 4. Battery Notes is a copy

- `library/battery_notes.json` is `library/library.json` of
  `andrew-codechimp/HA-Battery-Notes`, unchanged, with its licence as
  `library/battery_notes.LICENSE`. The commit is in `docs/upstream.md`.
- `MANUAL` is no answer; no quantity means 1; its `ignored_domains` apply.
- It is renewed by hand with a release. Mistakes are fixed upstream;
  `devices.json` wins until then.

### 5. Open for more

Built first: format, loading, battery type, `offline`. Later, each with an issue
and an amendment here:

| Field | Needs first |
|---|---|
| group | the groups of ADR-0010; one's own group still goes first |
| fault sensor and its level | the key of the sensor, as in the fault table |
| wear parts with a limit | the same for the value table |
| usual pause between reports | the check `silent` (#13) |

A button that turns one's own changes into a text to send in is only an idea
(#104). It is not decided here.

## Consequences

- A new model is one entry and no code.
- A release can change a default. A setting of one's own never changes.
- About 400 KB more in the release, before it is packed.
- A level set for a group hides what the library knows about one model in it;
  the way out is a setting on the device.

Decided by: owner (#101 to #103).
