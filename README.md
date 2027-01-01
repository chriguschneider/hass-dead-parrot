<p align="center"><img src="https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/icon.svg" alt="Dead Parrot icon: a parrot hanging upside down from its perch" width="120" /></p>

<h1 align="center">Dead Parrot</h1>

<p align="center"><strong>Device health for Home Assistant.</strong></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-yellow.svg" /></a>
  <a href="https://hacs.xyz/"><img alt="HACS Custom" src="https://img.shields.io/badge/HACS-Custom-orange.svg" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/releases"><img alt="Downloads" src="https://img.shields.io/github/downloads/chriguschneider/hass-dead-parrot/total" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/chriguschneider/hass-dead-parrot/ci.yml?branch=master&label=CI" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/chriguschneider/hass-dead-parrot?include_prereleases" /></a>
  <a href="https://github.com/chriguschneider/hass-dead-parrot/commits/master"><img alt="Last commit" src="https://img.shields.io/github/last-commit/chriguschneider/hass-dead-parrot" /></a>
  <a href="https://buymeacoffee.com/chriguschneider"><img alt="Buy Me a Coffee" src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg" /></a>
  <a href="#ai-assisted-development"><img alt="AI Assisted" src="https://img.shields.io/badge/AI-assisted-2196F3.svg" /></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=chriguschneider&repository=hass-dead-parrot&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open in HACS" /></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/chriguschneider/hass-dead-parrot/issues">Issues</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

## What it does

![Left, a list of devices with their health; right, the Dead Parrot card with one device gone, two weaker and one better than usual](https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/overview.png)

Is that device dead, or is it only resting? Dead Parrot answers this for your
home. Every device gets a health state and is reported when it stays offline
for longer than its kind allows, when its battery runs low or when one of its
sensors reports a fault. A full disk, a hot processor or an old backup count
too, and so do checks of your own on any sensor.

Wireless devices are also compared with **themselves**, not with one fixed
limit: the sensor at the end of the garden that has always been weak stays
quiet, one that is suddenly much weaker than usual is reported. Ten devices
that drop together are one incident, not ten warnings.

Everything stays on your system: Dead Parrot only reads what Home Assistant
already has. It never reconnects, restarts or changes anything.

> **Status: beta**, for people who like to test. Please report what you find
> in the [issues](https://github.com/chriguschneider/hass-dead-parrot/issues).

Administrators get a page in the sidebar that says what needs you, shows the
whole house and sets up groups and messages; see [Settings](docs/settings.md#the-page-in-the-sidebar).

![The Dead Parrot page in the sidebar](https://raw.githubusercontent.com/chriguschneider/hass-dead-parrot/master/docs/images/page.png)

A German guide is in [`docs/de/anleitung.md`](docs/de/anleitung.md).

## Installation

Dead Parrot needs Home Assistant **2026.10** or later.

### Marketplace (HACS before Home Assistant 2026.11)

1. In Settings → Marketplace → ⋮ → *Custom repositories* add
   `https://github.com/chriguschneider/hass-dead-parrot`, or use the button
   above.
2. For a beta choose *Include pre-releases* in the ⋮ menu of Dead Parrot. In
   HACS pick the version when you download.
3. Install **Dead Parrot** and restart Home Assistant.
4. Settings → Devices & services → **Add integration** → *Dead Parrot*.

### Manual

1. Copy `custom_components/dead_parrot/` from the
   [latest release](https://github.com/chriguschneider/hass-dead-parrot/releases)
   into your Home Assistant `config/custom_components/` folder.
2. Restart Home Assistant.
3. Settings → Devices & services → **Add integration** → *Dead Parrot*.

There is one entry, and adding it needs no input. Everything else is set up on
the integration page, without YAML.

## First steps

1. **Choose a phone.** Settings → Devices & services → Dead Parrot →
   **Configure**, section **Messages**, **Targets**: pick
   `notify.mobile_app_<your phone>`. Without a target nothing is sent.
2. **Send a test message.** Developer tools → Actions →
   `dead_parrot.test_message`. Add `urgent: true` to see how an urgent one
   arrives on a silent phone.
3. **Add the card.** Edit a dashboard → **Add card** → *Dead Parrot*.
4. **Look around.** Every watched device now has a sensor *Health* on its
   device page; `sensor.dead_parrot_health` sums up the house.

## Health

Each watched device gets one state. It answers *what happens if I ignore it
until tomorrow?*

| State | Meaning |
|---|---|
| `critical` | Act now: network equipment or a lock is offline, network equipment keeps dropping out, a fault sensor reports smoke, gas, carbon monoxide, heat, overheating, overpowering, overcurrent, overvoltage or a failing disk, a lock is jammed, a system value or the backup is past its second limit, or an own or changed check says so. |
| `daily` | Broken, but it can wait until tomorrow: offline for longer than its kind allows, battery below 10 %, a fault, a system value or the backup past its first limit, a worn vacuum part, an own or changed check that says so, or gone or weaker together with many other devices. |
| `info` | Good to know: battery below 30 %, the signal weaker than usual or weak, advice such as "restart required", or the problem is explained by what the device hangs on (a bridge, an access point). |
| `ok` | No check found a problem, and at least one could tell. |
| unknown | Nothing could be measured yet. Unknown is never OK. |

All attributes are in the [reference](docs/reference.md#health).

## The checks

| Check | Looks at | A problem when |
|---|---|---|
| `offline` | every device | all its entities are `unavailable` for longer than its kind allows: 15 minutes for locks and network equipment, 12 hours for most others |
| `dropouts` | UniFi network equipment | it drops out 5 times within an hour |
| `battery` | devices with a battery | below 30 % (`info`) or 10 % (`daily`); it knows many battery types and asks when it sees a new battery, [in place of Battery Notes](docs/settings.md#battery-type-and-changes) |
| `fault:<key>` | smoke, gas, problem and other fault sensors, a lost connection, a stopped app | the sensor reports a fault for long enough |
| `value:<key>` | disk, memory, processor, backup and a few more | a value is past its limit |
| `signal` | Wi-Fi, Bluetooth and Z-Wave devices with a signal sensor; Zigbee is learned but never reported yet | it is clearly weaker than usual, or gone |
| `own:<id>` | any sensor you choose | your own condition holds |

Every limit, waiting time and exception is in [checks.md](docs/checks.md);
how "usual" is learned is in [signal.md](docs/signal.md). Each check can be
changed per sensor, per device or for all, a known problem can be muted, and
you can add checks of your own: [settings.md](docs/settings.md).
On its device page administrators mute a device and choose its level and
waiting time when offline. Each group of devices (locks, Zigbee, Wi-Fi, ...)
has a page that sets level and waiting time for all of them, and *Add group*
makes groups of your own: [settings.md](docs/settings.md#groups).

## Messages

Nothing is sent until you choose a target. Then:

- **At once** for a `critical` problem, replaced by *OK again* when it is
  over. Smoke, gas, carbon monoxide, overheating and overpowering break
  through a silent phone.
- **Once a day** (08:00 by default) a summary of the `daily` and `critical` problems
  that are new since the last one, and a question when a battery looks new:
  **Yes** on the phone saves the date.
- **Never** for `info`, muted problems and devices explained by a cause.

German or English, as Home Assistant is set or as you choose. In full:
[messages.md](docs/messages.md).

## The card

The integration brings its own card, **Dead Parrot**. It is in the card
picker; there is no resource to add.

```yaml
type: custom:dead-parrot-card
```

| Key | Meaning | Default |
|---|---|---|
| `entity` | The incidents sensor. | the one of Dead Parrot, also when renamed (`sensor.dead_parrot_incidents`) |
| `expanded` | Start open. | `false` |

Closed, the card is one line: "Wireless as usual" with how many devices are as
usual and how many still learn, or what is wrong and for how many devices. Red
means a device is gone, orange that one is weaker. The card opens only when
there is something to see; tap it to see the devices, grouped by how their
connection changed:

- **Gone**: no signal any more.
- **Weaker**: clearly weaker than usual.
- **Better**: clearly better than usual. This is news, not a problem.
- **For a long time**: problems open for 14 days (`ongoing`), folded away.

The largest change comes first. The bars show the usual level on the left and
the current one on the right. Several devices that went bad together are one
entry with a hint on the likely cause. Tap a device for its exact levels,
**This is normal now** and **Open device**.

[`examples/dashboard.yaml`](examples/dashboard.yaml) lists open incidents
as plain Markdown.

## Limits

- It compares the signal only of Wi-Fi, Bluetooth and Z-Wave devices that have
  a signal sensor in Home Assistant. Incidents, events and the card come only
  from them. Zigbee2MQTT link quality is only learned and shown; ZHA, deCONZ
  and Thread devices are checked for being offline, not for their signal.
- A device needs 7 days of history before its signal is judged. Bluetooth
  devices and newly enabled signal sensors always learn for 7 days first.
- Offline is judged from `unavailable` entities. Integrations that keep the
  last value of a dead device are not caught that way.
- Devices below another device ("child devices" in Home Assistant) are not
  looked at yet: a fault or battery sensor there gives no warning.
- It observes, and talks to no router or access point.
- Dropouts are counted for UniFi network equipment only. A cause is found one
  step up: a bridge, or the access point of a UniFi client.
- It does not report a slow decline over months: the usual level moves with it.
- A battery-powered BTHome device that falls silent is **not** reported as
  gone: its sensors keep their last value and never become `unavailable`
  ([#13](https://github.com/chriguschneider/hass-dead-parrot/issues/13)).

## AI-assisted development

Built by Chrigu Schneider & Claude, a human and an LLM working together. The
architecture calls and the trade-offs are human; a good share of the
typing, refactors and tests is [Claude Code](https://claude.com/claude-code),
locally and as unattended agents on GitHub (see
[`docs/agent-automation.md`](docs/agent-automation.md)).

AI-assisted commits carry a `Co-Authored-By:` trailer, so the history stays
honest. The badge is there because being upfront about how software gets
made beats pretending otherwise.

If this is useful to you, [a coffee](https://buymeacoffee.com/chriguschneider) is a nice way to say thanks. (Claude doesn't drink coffee. More for me.)

## Contributing

Issues and PRs are welcome. Conventions for humans and AI assistants are in
[`AGENTS.md`](AGENTS.md), decisions in [`docs/adr/`](docs/adr/). The repo
layout and automation come from [repo-standard](https://github.com/chriguschneider/repo-standard).

## Licence

[MIT](LICENSE)

Battery types come partly from the library of
[Battery Notes](https://github.com/andrew-codechimp/HA-Battery-Notes) by
Andrew Jackson, MIT, shipped unchanged with
[its licence](custom_components/dead_parrot/library/battery_notes.LICENSE).
