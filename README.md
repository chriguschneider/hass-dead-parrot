<h1 align="center">Wireless Baseline</h1>

<p align="center"><strong>Learns what is normal for each wireless device in Home Assistant and reports only real changes.</strong></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-yellow.svg" /></a>
  <a href="https://hacs.xyz/"><img alt="HACS Custom" src="https://img.shields.io/badge/HACS-Custom-orange.svg" /></a>
  <a href="https://github.com/chriguschneider/hass-wireless-baseline/releases"><img alt="Downloads" src="https://img.shields.io/github/downloads/chriguschneider/hass-wireless-baseline/total" /></a>
  <a href="https://github.com/chriguschneider/hass-wireless-baseline/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/chriguschneider/hass-wireless-baseline/ci.yml?branch=master&label=CI" /></a>
  <a href="https://github.com/chriguschneider/hass-wireless-baseline/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/chriguschneider/hass-wireless-baseline" /></a>
  <a href="https://github.com/chriguschneider/hass-wireless-baseline/commits/master"><img alt="Last commit" src="https://img.shields.io/github/last-commit/chriguschneider/hass-wireless-baseline" /></a>
  <a href="https://buymeacoffee.com/chriguschneider"><img alt="Buy Me a Coffee" src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg" /></a>
  <a href="#ai-assisted-development"><img alt="AI Assisted" src="https://img.shields.io/badge/AI-assisted-2196F3.svg" /></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=chriguschneider&repository=hass-wireless-baseline&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open in HACS" /></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/chriguschneider/hass-wireless-baseline/issues">Issues</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

## What it does

Most signal warnings use one fixed limit. In a real house that is wrong twice:
the sensor at the end of the garden has always been weak and warns forever,
while a device right next to its access point can lose most of its signal and
still look fine.

Wireless Baseline compares every device with **itself**:

- **Weaker than usual.** It learns the normal level and the normal ups and
  downs of each device and reports only a clear change.
- **Gone.** A device that stays unavailable for longer than a few minutes.
- **One problem, one warning.** If ten devices drop together, you get one
  incident with ten devices, which points to an access point or a receiver.
- **"This is normal now."** After moving something, accept the new level.

Everything stays on your system. It uses the history Home Assistant already
has, so there is usually no waiting before it works.

> **Status:** in development, not usable yet. The first release will be
> v0.1.0 for Wi-Fi and Bluetooth; progress is in the
> [issues](https://github.com/chriguschneider/hass-wireless-baseline/issues).
> Zigbee, Z-Wave and Thread follow later.

## Installation

### HACS (recommended)

1. Click **Open in HACS** above, or in HACS → ⋮ → *Custom repositories* add
   `https://github.com/chriguschneider/hass-wireless-baseline` as type *Integration*.
2. Download **Wireless Baseline** and restart Home Assistant.
3. Settings → Devices & services → **Add integration** → *Wireless Baseline*.

### Manual

Copy `custom_components/wireless_baseline/` into your Home Assistant
`config/custom_components/` folder and restart.

## Configuration

Everything is set up on the integration page, without YAML. Options, entities
and examples are described here with v0.1.0.

## Limits

- It only sees devices that have a signal sensor in Home Assistant. Some
  integrations ship it disabled; enable it on the device page.
- It observes. It does not reconnect or restart devices.
- A device needs 7 days of history before its signal is judged.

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
