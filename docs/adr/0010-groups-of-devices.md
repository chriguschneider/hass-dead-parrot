# ADR-0010: Groups of devices, with their settings on their own page

- **Status:** Accepted, built step by step. Amends ADR-0008 section 8 and
  ADR-0009
- **Date:** 2026-12-31

## Context

How long a device may be offline, and how bad that is, comes from a table in
`defaults.py`. Nobody sees it in Home Assistant, and changing it for all locks
or all Zigbee devices means one `dead_parrot.set_check` per device. A level
chosen on a device page does not change the waiting time either: "critical" on
an ordinary device still reports after 12 hours. The owner asked for the
settings per kind of device, below the Dead Parrot device, with room for
groups of one's own.

## Decision

### 1. Every watched device is in exactly one group

- An **automatic group** collects its devices by kind. The first match wins,
  in the order of this table, which is one table in `defaults.py`: a new kind
  is one new row.

| Key | Devices | Level | After |
|---|---|---|---|
| `pets` | `surepetcare` | daily | 1 h |
| `often_off` | the integrations in `NOT_CHECKED` | off | 12 h |
| `network` | UniFi network equipment, `smlight` | critical | 15 min |
| `locks` | an entity of the domain `lock` | critical | 15 min |
| `solar` | `huawei_solar` | daily | 20 h |
| `bluetooth` | `bthome` | daily | 12 h |
| `matter` | `matter` | daily | 12 h |
| `zwave` | `zwave_js` | daily | 12 h |
| `zigbee` | `zha`, `deconz`, and `mqtt` devices of Zigbee2MQTT | daily | 12 h |
| `wifi` | `shelly`, `esphome`, `localtuya`, `tasmota`, `wled`, `tplink` | daily | 12 h |
| `other` | everything else | daily | 12 h |

- The values are those of ADR-0008 with one change: `smlight` was `daily`
  after 1 h. A Zigbee or Thread radio takes all its devices with it, like an
  access point.
- A **group of one's own** has a name and chosen devices. It goes before the
  automatic groups. A device is in at most one; choosing it in a second one
  moves it. Deleting the group puts its devices back into their automatic
  group.
- The kind is never told from an entity id or a name (ADR-0002).

### 2. A group is a config subentry and a device

- Each group is a config subentry of type `group` of the one config entry. The
  automatic ones are created when they have a device; an automatic group that
  was deleted comes back with its defaults at the next setup.
- Each group has a service device below the Dead Parrot device
  (`via_device_id`), with a `select` "When offline", a `number` "Offline
  after" in minutes, both category `config` and for administrators only, and a
  diagnostic `sensor` "Devices" that counts its devices.
- The subentry flow ("Add group" and the gear) edits the name and the devices
  of one's own group, and level and waiting time of every group.
- Dead Parrot never watches its own devices.

### 3. One source of truth, one order

- Level and waiting time of a group are kept in `settings.py` with the new
  scope `group`, not in the subentry. Page, flow and actions change the same
  value. `set_check`, `reset_check` and `get_settings` know the scope as
  `group_id`.
- Each field comes from the first that sets it: sensor, device, group, all
  devices, the default of the group.
- Changing a value must not reload the config entry: a reload starts the quiet
  10 minutes again.

### 4. The waiting time on the device page

- Next to "When offline" every device gets a `number` "Offline after" in
  minutes. It shows what applies and sets the time of this device only.
- The default option of "When offline" names the level of the group. Choosing
  it takes back level and waiting time of the device. This replaces "the
  default option takes back the level only" of ADR-0009.
- **Critical is quick.** Where a level `critical` is set without a waiting
  time in the same scope, at most 15 minutes apply. A waiting time that is set
  there always wins.

### 5. Open for more

A further check on the group page (battery limits, dropouts, faults) is one
more setting of the same scope and one more entity. It needs an amendment
here, no new way of storing or resolving.

## Consequences

- One more entity per device and three per group.
- A device set to `critical` without a waiting time reports after 15 minutes
  instead of its default.
- Whether the settings of a device stay on its own page or move to a linked
  device of Dead Parrot is not decided here; a trial comes first.

Decided by: owner.

## Amendment 2026-12-31: the library comes before the default of a group (#103)

Section 3, "each field comes from the first that sets it", is now: sensor,
device, group, all devices, **library** (ADR-0012), the default of the automatic
group. A value set for a group is a setting of the user and wins over the
library; the values of the table in section 1 lose to it. *Critical is quick*
(section 4) holds for a level from the library too. The library does not change
the group of a device.

Decided by: owner (#103).

## Amendment 2027-01-01: the default of a group of one's own (#119)

A group of one's own without a setting behaves like `other` in the table of
section 1: `daily` after 12 hours, the same for all its devices. Its devices do
not fall back to the defaults of their automatic groups; a TV in it is checked
like a lamp. The order of section 3 is unchanged: this row is the "default of
the group" for a group of one's own, and what is set for the device, the group,
all devices or in the library still comes first. `dead_parrot.set_check` looks
up the level of a device in the same order, so a waiting time alone is accepted
wherever the group gives a level.

Decided by: owner (#119, 2027-01-01).

## Amendment 2027-01-01: groups on the page (ADR-0014)

Level and waiting time of a group can also be changed on the page in the sidebar,
and a group of one's own can be added, changed and deleted there, through
`set_group` and `remove_group`. Form and actions share their code: the rules for
names and for a device that changes its group exist once. Decided by: ADR-0014.

## Amendment 2027-01-01: updates of a group (ADR-0013)

The check `update` is the second one with the scope `group` (section 5), with
the fields `install`, `wait` and `level`. Its device page has a `select`
"Updates" and a `number` "Update waiting time", on groups with a device that can
be automatic, and the page in the sidebar has the same on the tab *Setup*.
Decided by: ADR-0013.
