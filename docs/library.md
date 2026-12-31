# The device library

What is known about one device model: which battery it takes, and how long it
may stay silent before `offline` is a problem. The library lives in
`custom_components/dead_parrot/library/devices.json`, ships with every release
and is read once at setup. Nothing is downloaded (ADR-0012).

The library is not used yet; #102 and #103 take up its fields. The file starts
empty and grows one sourced entry at a time.

## An entry

```json
{
  "match": {"integration": "zha", "manufacturer": "Example", "model": "Door 1"},
  "source": "https://example.com/door-1-manual",
  "battery": {"type": "CR2032", "quantity": 1},
  "offline": {"level": "daily", "after": 2880}
}
```

| Key | Required | What |
|---|---|---|
| `match` | yes | which devices the entry is about, see below |
| `source` | yes | where the facts come from: a URL (`https://...`) or an issue of this repo (`#123`) |
| `battery` | one of `battery`, `offline` | `type` (required, text) and `quantity` (1 to 100, optional) |
| `offline` | one of `battery`, `offline` | `level` (`info`, `daily`, `critical` or `off`) and/or `after` (whole minutes, 0 to 20160); the limits of `dead_parrot.set_check` |

No other key is allowed.

## Matching

`match` holds `manufacturer` and `model` of the device registry, and if needed:

- `integration`: the domain of one of the device's integrations, e.g. `zha`;
- `model_id` and `hw_version`, as the device registry has them;
- `model_match_method`: `startswith`, `endswith` or `contains`, for the model
  only. Without it the model must be the same.

Upper and lower case do not matter. A name, an area or an entity id is never
matched. A device without manufacturer or model gets no answer.

Each field (`battery`, `offline`) is answered on its own, by the most specific
entry that has it. Every one of `integration`, `model_id` and `hw_version`
counts one point, a model without `model_match_method` one more. Two entries
with the same points that say something different give no answer for that
field.

## Adding an entry

1. Find the source: the manual, the manufacturer's page, or an issue in which
   the value was measured. Nothing is invented.
2. Read `manufacturer`, `model` and, if two variants differ, `model_id` or
   `hw_version` from the device page in Home Assistant (*Settings → Devices*).
3. Add the entry to `devices.json` and run `pytest -q tests/test_library.py`.
   The test checks every entry: known keys only, a source, the limits above
   and no two entries with the same match.
4. Open one pull request per model or per source.

In a running Home Assistant a wrong entry, or a file that cannot be read, is a
warning in the log; setup goes on without it.
