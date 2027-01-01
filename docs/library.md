# The device library

What is known about one device model: which battery it takes, and how long it
may stay silent before `offline` is a problem. The library lives in
`custom_components/dead_parrot/library/devices.json`, ships with every release
and is read once at setup. Nothing is downloaded (ADR-0012).

The battery type is taken from it (#102), and level and waiting time of
`offline` (#103). The file starts empty and grows one sourced entry at a time.

## The library of Battery Notes

Next to it, `library/battery_notes.json` is an unchanged copy of
`library/library.json` of
[Battery Notes](https://github.com/andrew-codechimp/HA-Battery-Notes) (MIT,
licence in `library/battery_notes.LICENSE`; the commit is in
[upstream.md](upstream.md#library-of-battery-notes)). It is renewed by hand
with a release; a mistake in it is fixed upstream, and an entry in
`devices.json` wins until then.

- Its devices are matched like the entries above; an empty `model_id` or
  `hw_version` is none.
- `MANUAL` (in any case) means "left open on purpose": no type. It still wins
  over a less specific entry.
- No `battery_quantity` means one battery.
- A type that differs from one of the usual ones only in upper and lower case
  is that one (`9v` is `9V`); every other type stays as written and is an
  option of *Battery type*.
- Its `ignored_domains` (`music_assistant`, `unifi`) apply: a device of one of
  them gets no type from it. `devices.json` still answers.

## Where the battery type comes from

The first that has one: the type entered for the device, the device's own
sensor, the type entered for the same model in the house, `devices.json`,
Battery Notes. The last two show `source: library`. A type that was entered
is never changed; `not_entered` brings the library's back.

Both files are read once in the executor, and only what matches a model of
the house stays in memory. A device of a model that was not there yet reads
them again.

## Where `offline` comes from

Level and waiting time each come from the first that has one: a setting of
the device, of its group, for all devices, then `devices.json`, then the
table of the automatic group ([checks.md](checks.md#offline)). Battery Notes
has no such field.

- Everything you set wins over the library, also a value on the page of a
  group. A group's value from the table loses to it.
- `level: off` switches the check off for the model, for a kind of device
  that is away most of the day; a level switches it on where the group has it
  off.
- *Critical is quick*: `critical` without `after` waits at most 15 minutes.
- The default option of *When offline* names the level that applies, with
  `source: library` when the library gives the level or the waiting time,
  else `source: default`. Choosing it brings the library's values back.
  `dead_parrot.get_settings` shows them as the default a setting replaces.
- The library never moves a device into another group.
- A release that changes a value applies it after the restart. A problem
  that is already open stays the same problem, with its start: no second
  message.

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

- `integration`: the domain of the integration whose registry entry names the
  model, e.g. `zha`;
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
