# AGENTS.md

Conventions for AI-assisted contributions to this repo (Claude Code,
Cursor, Codex, Aider, or any other assistant). Read this first if you are
an AI assistant working on a branch, or a human driving one.

---

## Shared Skeleton

These conventions apply across all of chriguschneider's repos and come from
[`repo-standard`](https://github.com/chriguschneider/repo-standard). Repo-specific sections follow below.

### Commit attribution

Commits made with AI assistance carry a `Co-Authored-By:` trailer that
names the tool and model honestly, e.g.:

```
Co-Authored-By: Claude <noreply@anthropic.com>
Co-Authored-By: Codex <noreply@openai.com>
```

The exact string is not load-bearing; what matters is that git history
reflects what did the typing.

### Language

English only in code, comments, commit messages, and these repo docs.
Non-English is fine in chat, but never gets persisted to a file or a
commit.

### Comment discipline

Inline comments earn their place by explaining the *why* (a hidden
constraint, a subtle invariant, a workaround), not by restating the
code. The PR description is the place for context that does not survive
the diff.

### Model selection

Route the model to the difficulty, not the other way round:

- **Haiku** — trivial mechanical: typos, docs, a config default, a bumped
  constant, value validation.
- **Sonnet** — the default: normal bug fixes, tests, CI, well-scoped
  features.
- **Opus** — architectural surface: lifecycle/teardown, concurrency,
  hardening, ambiguous root-cause hunting, anything ADR-worthy.

### Parallel work

- **Branch naming**: `<tool-or-initials>/<issue>-<slug>`, e.g.
  `claude/4-config-flow`.
- **Issue claiming**: `gh issue edit <N> --add-assignee @me` before
  starting, so parallel contributors (and the autopilot) see it is taken.
- **Worktrees**: parallelize along module boundaries, one worktree each:
  `git worktree add ../hass-dead-parrot-<issue> <branch>`. One file, one lane.

### Draft PRs

CI runs on every push. If you iterate with several pushes, open the PR as
a **draft** until you expect CI to pass, then mark ready. Direct push to
`master` is not the flow; open a PR.

### Changelog entries

Every PR that changes user-visible behavior adds an entry to
`CHANGELOG.md` under `## [Unreleased]` in the right subsection
(Added/Changed/Deprecated/Removed/Fixed/Security, per
[Keep a Changelog](https://keepachangelog.com/en/1.0.0/)).

**Exemption:** a fix for a feature that never appeared in a released
version needs no entry — it has no user-visible before-state.

Write entries for users: would they click *Update* because of this line?
HACS and release pages show the section as is. Internal work (refactors,
CI, tests) goes in a short *Under the hood* list at the end of the section,
or nowhere.

The release commit (`chore(release): vX.Y.Z`) renames `## [Unreleased]`
to `## [vX.Y.Z] — YYYY-MM-DD`; the release workflow extracts that section
verbatim as the GitHub release notes.

### Generated files and data

- A committed build output (bundle, generated table, PDF) has a CI check
  that it matches its sources, and is regenerated in the same commit as
  the source change. On a rebase conflict, regenerate; never hand-merge it.
- Test fixtures are trimmed real files (keep the real header, encoding and
  a handful of rows), never hand-written. `tests/README.md` says where each
  one was cut from.
- Domain data (lookup tables, codes, thresholds) cites its source:
  `docs/upstream.md`, a URL or a fixture. Nothing is invented.

### Architectural decisions

If a change adds an upstream endpoint or dependency, adds a platform or a
public option, adds a quality gate, or deviates from an existing ADR, it
needs an ADR. Triggers and the template are in
[`docs/adr/README.md`](docs/adr/README.md). Land the ADR with the code.

Claude Code users get automatic prompts via the repo-local skills in
`.claude/skills/`:

- **`commit-guardian`** — before any `git commit`, checks the staged diff
  against accepted ADRs and these conventions. Non-blocking.
- **`documentation-guardian`** — proposes an ADR when an architectural
  change happens and flags changes that contradict an existing decision.

### Automation

Opt-in, draft-PR-only (see [`docs/agent-automation.md`](docs/agent-automation.md)):
add the **`agent:go`** label to hand an issue to Claude, or write
**@claude** in a comment (owner/collaborators only). The model comes from
the issue's labels via `.github/scripts/pick-model.sh`. Unattended runs
use a tool allowlist, cannot write to `.github/` or `.claude/` (path guard
hook), and only act on issue text from people with write access.

---

## Repo-Specific: Dead Parrot

### What this is

Device health for Home Assistant: one state per device, made of checks
(ADR-0008). The checks are built one after another; today the code has
eight: `offline` for every device, `signal` for wireless devices (compared with
its own usual level), `dropouts` for UniFi network equipment, `battery`,
`update` for an automatic update that failed or did not come back (ADR-0013),
one `fault:<key>` per fault sensor, one `value:<key>` per sensor of the value
table (disk, memory, backup, ...) and the user's own `own:<id>`. A problem of
what a device hangs on (bridge, access point) explains the device's own.
Critical problems are sent to the chosen notify targets at once, the rest at
most once a day; without a target nothing is sent.

Every wireless device gets its own idea of normal, learned from the signal
history Home Assistant already keeps. A sensor that has always been weak is
quiet; one that is suddenly much weaker than usual, or gone, is reported.
Devices that go bad together are one incident, not many warnings.

It is **not** a device manager: it never reconnects, restarts or configures
anything. It is not a network scanner and talks to no router, access point or
radio. It only reads what other integrations already put into Home Assistant.

Sibling: [`hass-typed-calendar`](https://github.com/chriguschneider/hass-typed-calendar)
can keep a record of incidents (v0.2, through a blueprint). Neither depends on
the other.

**No personal data in this repo.** It is public. Examples, tests, fixtures and
screenshots use invented names ("Garden sensor", `wifi_drop_1`), never a real
household's device or room names.

### Language exception

`docs/de/anleitung.md` is the German user guide and is written in German
with Swiss spelling (ss, no ß). It must name the same entities, actions and
options as `docs/reference.md` (`tests/test_docs.py`). Everything else stays
English.

The README stays short (at most 1,700 words, `tests/test_docs.py`); the
details live in `docs/checks.md`, `docs/settings.md`, `docs/messages.md`,
`docs/signal.md` and `docs/reference.md`, each linked from the README.

### Repo structure (target)

```
custom_components/dead_parrot/
├── __init__.py          # entry setup/unload, platforms, update listener
├── baseline.py          # usual level, spread, "weaker than usual" (pure Python)
├── incidents.py         # open, group, close, accept (pure Python)
├── levels.py            # answer, level, state of a device and the house (pure)
├── defaults.py          # waiting time, level and value table of a check by kind (pure)
├── groups.py            # automatic groups: their page and subentries (pure)
├── group_edit.py        # name, devices, rename of a group of one's own: form and actions
├── checks/              # one file per check: signal, offline, dropouts, battery, update, fault, value (pure)
├── causes.py            # what explains a problem: what a device hangs on (pure)
├── replacement.py       # was the battery changed: the rule of ADR-0011 (pure)
├── questions.py         # ask about a battery change, answers, when to stop (pure)
├── updates.py           # updates one after the other: why not, order, judgement, queue (ADR-0013, pure)
├── library.py           # the device library: check, read, match (ADR-0012, pure)
├── library/
│   ├── devices.json     # one entry per model, each with its source (docs/library.md)
│   ├── battery_notes.json     # unchanged copy of Battery Notes' library (MIT)
│   └── battery_notes.LICENSE  # its licence
├── devices.py           # which devices there are: registry entries grouped
├── watcher.py           # follows the entities behind `offline`, minute timer
├── sources.py           # find signal sensors, tell the radio, read statistics
├── settings.py          # changed checks per sensor, device, all; mutes; own checks (pure)
├── messages.py          # what to send at once and once a day, and when (pure)
├── texts.py             # the words of the messages, German and English (pure)
├── notify.py            # sends to the chosen targets: the only outside action
├── store.py             # incidents, accepted levels, outages, new devices, settings, sent
├── overview.py          # what the page says: blocks, entries, the sentence on top (pure)
├── house.py             # floors, rooms, and why a device is not checked (pure)
├── websocket.py         # the page subscribes to a tab; internal, administrators only
├── panel.py             # the page in the sidebar: registers it, its name and symbol
├── viewers.py           # who sees the page: the lock, the entry in each sidebar
├── coordinator.py       # runs the check, typed ConfigEntry + runtime_data
├── sensor.py / event.py / button.py   # entities (Health on each device)
├── services.py / services.yaml        # actions
├── config_flow.py       # UI setup + options flow
├── diagnostics.py       # counts and numbers only, no names
├── frontend/
│   ├── dead-parrot-card.js  # the card: plain ES module, no build step
│   └── panel/           # the page in the sidebar: one plain ES module per tab
├── const.py             # DOMAIN, VERSION, constants
├── brand/               # icon.png, icon@2x.png
├── strings.json / translations/
└── manifest.json
tests/                   # pytest (+ HA harness) and vitest (*.test.js)
├── fixtures/            # anonymised real signal history (tests/README.md)
└── README.md            # fixture inventory
package.json             # card tests only (vitest), nothing is shipped
docs/adr/                # decisions
```

The tree above is the plan; the scaffold ships only the skeleton. Issues
fill it in.

### Non-negotiables from the ADRs

- **Read only.** No action is called on another integration, nothing is
  reconnected, restarted or changed (ADR-0002). One exception: messages to the
  notify targets chosen in the options (ADR-0008).
- **`unknown` is never `ok`.** What cannot be measured or is still learning
  says so (ADR-0008).
- **No entity per check.** One state per device, the checks are its attributes
  (ADR-0008).
- **No template and no loop over all states** (ADR-0008).
- **Defaults never look at an entity id**, only at device class, integration
  and translation key (ADR-0008).
- **Local only.** No network access, no telemetry, no new runtime dependency
  (ADR-0002).
- **No second history.** Levels come from Home Assistant's long-term
  statistics; only open incidents and accepted levels are stored (ADR-0002).
- **No fixed limit decides alone.** A device is compared with its own usual
  level; the floor only suppresses, it never raises a warning (ADR-0003).
  `weak` at -75 dBm is `info` only, never an incident or an event (ADR-0008).
- **The usual level is frozen while a device has a problem** (ADR-0003).
- **Rules are measured.** A changed number in ADR-0003 or ADR-0004 needs a run
  against `tests/fixtures/` and the result in the PR.
- **One cause, one incident** (ADR-0004).
- **Card and page decide nothing.** Rules live in Python. The card only shows and
  calls `dead_parrot.accept` (ADR-0007), the page only shows and calls actions
  of `dead_parrot` that Python names (ADR-0014).
- **`baseline.py`, `incidents.py`, `levels.py`, `defaults.py`, `causes.py`,
  `replacement.py`, `questions.py`, `library.py`, `settings.py`, `groups.py`,
  `messages.py`, `texts.py`, `overview.py`, `house.py`, `updates.py` and `checks/` import
  nothing from Home Assistant,** so they are tested without a running instance.
- **Every library entry names its source** (ADR-0012). `devices.json` grows
  one sourced entry per pull request; `tests/test_library.py` checks each one
  (`docs/library.md`).
- **Diagnostics never contain device, area or entity names** (ADR-0002).

### Release procedure

Releases are automated via tag push (`.github/workflows/release.yml`, ADR-0001):

1. **Update version and changelog**: write the new version into every
   version-synced file; `tests/test_metadata.py` and
   `tests/card.test.js` fail if one differs:

   | File | Field |
   |---|---|
   | `custom_components/dead_parrot/manifest.json` | `version` |
   | `custom_components/dead_parrot/const.py` | `VERSION` |
   | `custom_components/dead_parrot/frontend/dead-parrot-card.js` | `CARD_VERSION` |
   | `package.json` (and `package-lock.json`) | `version` |

   For the last row use `npm version X.Y.Z --no-git-tag-version`, which
   writes both files.
   Then rename `## [Unreleased]` to `## [vX.Y.Z] — YYYY-MM-DD`, add a
   fresh empty `## [Unreleased]` and the link definition. Commit as
   `chore(release): vX.Y.Z`.
2. **Verify**: `pytest -q tests/test_metadata.py tests/test_changelog.py`
   and `npm test`.
3. **Wait for CI on the merge commit**: the release workflow refuses a
   tag whose commit has no *finished* green CI run, and a run that is
   still in progress does not count. `gh run list --workflow ci.yml
   --commit <sha>` must show `completed` / `success` before you tag.
4. **Tag** with an **annotated** tag whose message is the release title:
   `git tag -a vX.Y.Z -m "what changed"`.
5. **Push**: `git push origin vX.Y.Z`. The workflow verifies the tag
   against the manifest, extracts the notes, packages `dead_parrot.zip`
   and creates the release. HACS reads it.

### Testing

- `pip install -r requirements_test.txt` once.
- **Lint**: `ruff check custom_components tests`.
- **Tests**: `pytest -q`. Metadata/changelog tests are stdlib-only;
  integration tests use `pytest-homeassistant-custom-component`
  (`hass` fixture, `enable_custom_integrations`) with an in-memory
  recorder (`recorder_mock`). Never hit the network in tests. Rules are
  tested against real, anonymised signal history in `tests/fixtures/`; see
  `tests/README.md`.
- **New behavior gets a test**: a config-flow field gets a flow test, a
  stored field that identifies the user gets a diagnostics assertion.
- **Card**: `npm ci` once, then `npm test` (vitest, Node, no browser) and
  `npm run check` (syntax). The card's pure helpers are exported so they
  can be tested without a DOM; a test that needs one starts with
  `// @vitest-environment jsdom`.

### Home Assistant pitfalls

Lessons from real integrations; several shipped with every test green.

- **`vol.Required` with an empty-string default blocks the form.** The UI
  treats `""` as "not filled in" and refuses to submit, while a test that
  calls `async_configure` with a value passes. Use `vol.Optional` for
  fields that may stay empty, or a real default; give a required field no
  default at all.
- **Open cards only see what the coordinator announces.** A dashboard card
  re-renders when the entity it watches writes a new state, and coordinator
  entities only write state when the coordinator calls its listeners. Data
  that changes outside `_async_update_data` (a forecast, a service call, a
  push message) must go through `coordinator.async_set_updated_data(...)`
  or `coordinator.async_update_listeners()`; changing an attribute and
  waiting does nothing for an open card.
- **Availability follows the data, not the last poll.** An entity is
  available when the coordinator has data it can show
  (`coordinator.data is not None`), not only when the last update
  succeeded. One failed poll must not blank every card; data that is too
  old to trust is the entity's call, made explicitly.
- **Never block the event loop.** No synchronous I/O, and no parsing of big
  CSV/JSON payloads on the loop: `await hass.async_add_executor_job(parse,
  payload)`. HA logs "Detected blocking call" and the whole UI stalls.
- **Diagnostics redact secrets and location.** Users attach the diagnostics
  file to public issues. Everything in `diagnostics.py` goes through
  `async_redact_data`; API keys, tokens, passwords, coordinates, postal
  codes, hosts and serial numbers are in `TO_REDACT`, and
  `tests/test_diagnostics.py` proves it. A new stored field that identifies
  the user is added to `TO_REDACT` in the same PR.

### The bundled card

The card lives in `custom_components/dead_parrot/frontend/dead-parrot-card.js`
and ships in the release zip with the integration. It is a plain ES module
with **no build step**: the committed file is what browsers run. The root
`package.json` exists only for the card's tests (vitest); nothing from npm
is shipped.

- **Registration.** `__init__.py` serves `frontend/` as a static path (once
  per HA run: it cannot be unregistered, and registering it twice raises)
  and adds the module URL with `add_extra_js_url` on every setup, removing
  it on every unload. A reload must neither lose nor double the card;
  `tests/test_card.py` checks it. With more than one config entry, count
  entries before removing the URL.
- **Versions.** `manifest.json`, `const.py` `VERSION`, the card's
  `CARD_VERSION` and `package.json` move together (`tests/test_metadata.py`,
  `tests/card.test.js`). The URL carries `?v=VERSION`, so browsers fetch the
  new card after an update.
- **Untrusted text.** The card writes states with `textContent`, never
  `innerHTML`.
- **Changelog: say what the user must do.** Every changelog entry ends with
  *frontend only (browser reload)* when only the card changed, or *requires
  restart* when Python changed (the integration, or how the card is
  registered). An entry that touches both says *requires restart*.

### The page in the sidebar

`frontend/panel/` holds plain ES modules, no build step (ADR-0014). The look follows
the [design the owner's extensions share](https://github.com/chriguschneider/repo-standard/blob/master/docs/home-assistant-design/README.md)
(head, tabs, colours, sizes, building blocks and their states, words, symbol in the
sidebar; for cards too).
`docs/adr/0014-page-draft.html` has it ready with its styles, for who cannot open
the link. What the page shows is decided by the ADR, not by the mockups there. Its
`design.css` is not copied here. Where a rule is missing, ask the owner; do not invent
a look here.

- **A reload keeps the panel.** It is removed only when the entry is disabled or
  deleted; otherwise everyone who has it open is thrown to the dashboard.
- **The address carries a hash of the files**, not `?v=`: modules that import each
  other do not pass a query on.
- **No `ha-*` elements.** They may not be loaded when the page is opened directly.
  The menu button is our own and fires `hass-toggle-menu`.
- **Nothing the user is doing lives in the element only.** Home Assistant builds it
  anew when name or symbol in the sidebar change (ADR-0014 sections 10 and 13).
- **What cannot be undone asks first,** with a sentence on what happens and two buttons
  that say what they do. What is not known is hatched or dashed, never empty or zero.
- **The state in the sidebar is the one of the page,** from the same function, and
  *not known* never looks like *in order*.
- **No rule in JavaScript**, and names only with `textContent`.
- **Only actions of `dead_parrot`.** A button that changes something in Home
  Assistant needs an ADR of its own (ADR-0014 section 12).
