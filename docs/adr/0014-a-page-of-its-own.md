# ADR-0014: A page of its own in the sidebar

- **Status:** Proposed. Decided is only the list "Decided by the owner"; the
  rest waits for his yes with this pull request. Built step by step. Amends
  ADR-0002, ADR-0005, ADR-0007, ADR-0008 (section 8), ADR-0009, ADR-0010
  (section 3) and ADR-0011 (section 4)
- **Date:** 2027-01-01

## Context

What Dead Parrot knows is spread out: a Health sensor on each device page, a
house sensor, a page per group, actions for the rest, and a card that only
shows wireless incidents (ADR-0007). Nobody can see in one place what to do
today, what is muted, or how the house is set up.

Facts about Home Assistant used here were read in the source of 2026.10.0 (the
minimum version in `hacs.json`) and 2026.12.4, and registration, reload,
disabling and removal were tried in a test against 2026.10.4
(`docs/upstream.md`, "Panels").

### Decided by the owner (2027-01-01)

From a clickable draft he agreed to:

- A page in the sidebar with three tabs: **Overview, House, Settings**. Further
  tabs must be possible (batteries, updates). The first and the last are called
  *Today* and *Setup* from here on; that waits for his yes (see "Proposed").
- **Overview:** one sentence on top ("1 device needs you now"), below it three
  blocks: *Now* (`critical`), *Look at today* (`daily`), *Good to know*
  (`info`). "View" opens the details in place, for network equipment with the
  dropouts as bars and a hint. "Mute" mutes.
- The same thing is said once: devices of one model or one room are one entry.
- No percentage, and no healthy device in the list.
- Questions about a battery change and weak batteries are here for now.
- **House:** floors and rooms, every square a device, colour only for a problem.
  A tap on a room says what is wrong. Devices without a room have their own list.
- **Settings:** messages, groups (the same values as on their pages, no second
  store), muted devices, add a group of one's own.
- A small line for the dashboard comes later. The card stays as it is until then.
- The name and the project's own logo may be funny. No pictures and no original
  lines of Monty Python. Funny texts only if they can be turned off.

Added by him the same day, after the draft:

- **What stands out in the house is visible on the page as a problem, and can
  later be solved there.**

Decided by him the same day for all his extensions:

- **The frame and the look:** the head, the tabs, what *Today* starts with, colours,
  sizes, words and the entry in the sidebar with its three symbols follow
  [design.md](https://github.com/chriguschneider/repo-standard/blob/master/docs/design.md)
  and [icons.md](https://github.com/chriguschneider/repo-standard/blob/master/docs/icons.md)
  in `repo-standard`. They are the rule and are not repeated here. What the tabs
  show stays as in the list above; the frame around it is new.

**Everything in "Decision" that is not in this list is proposed,** not confirmed
by the owner. The choices that could well have gone another way are listed at the
end.

The look is `docs/adr/0014-page-draft.html` (picture: `0014-page-draft.png`),
with invented names. What it shows is the draft the owner agreed to, with sample
rows for section 5, which are only proposed. The frame is that of design.md.

### What the wish means, from real cases

Four cases from one house, each compared with what 0.1.0-beta.3 does:

| Case | What 0.1.0-beta.3 shows |
|---|---|
| Three vacuums of one brand were gone for 13 minutes after a restart: the integration could not sign in to the cloud of the maker, then came back by itself | Nothing that anyone sees. The list `integrations` of the house sensor starts after 15 minutes, never has an integration with one entry per device (ADR-0008, amendment of the fifth step), and has no reason |
| A switch dropped out 15 times in a night and was fine in the morning | A critical problem, which is gone without a trace 3 hours after the last dropout |
| A lamp needed 12 minutes to come back after a restart | Rightly no message, but nowhere that something is still missing |
| Two devices have only events or a firmware entity | `unknown` for ever, without a word why |

Section 5 is the answer, as far as it only **shows**. Solving is section 12.

## Decision

### 1. Plain JavaScript, no build

- Native ES modules in `frontend/panel/`: `dead-parrot-panel.js` (frame, tabs,
  subscription), one module per tab, `ui.js` (elements, styles), `texts.js`
  (fixed labels). Plain custom element, no Lit, no TypeScript, no bundler.
- As for the card, the committed file is what the browser runs: no build step in
  CI, no generated file to compare, no npm package shipped. HACS and the release
  zip need no change.
- One file per tab, because one file for everything would be too large for one
  agent task and for a review.
- It does not use `ha-card`, `ha-select` and the like. Home Assistant loads them
  only when one of its own pages needs them, so they can be missing when the page
  is opened directly. The one exception is `ha-menu-button`, which design.md asks
  for: until it is defined the page shows a button of its own that does the same,
  or a phone would have no way to the menu. Plain HTML elements with Home
  Assistant's CSS variables work in every version and follow the theme.
- Looked at again when a form needs a real device or entity picker.

### 2. In the sidebar

- `panel_custom.async_register_panel`, path `dead_parrot`, no iframe, name and symbol
  as in section 13. `handle_safe_area` is on: the bar at the bottom keeps clear of
  the edge of the phone itself. `panel_custom` becomes a dependency in
  `manifest.json`. The path of a dashboard always has a hyphen, so this one can
  never collide with one.
- **For administrators** (`require_admin`): the page changes what is watched, and
  these actions are theirs already (ADR-0008 section 8). For everyone else Home
  Assistant leaves the entry out of the list it sends, so they get neither the
  symbol nor the number. If an administrator lifts this with the command
  `frontend/update_panel`, others see the entry with its number, and the page says
  that only administrators can read it.
- **No option of our own to hide it.** Everyone can hide or move the entry in
  Home Assistant's own sidebar editor.
- **A reload keeps the panel.** When a panel disappears, Home Assistant sends
  everyone who has it open to the default dashboard, and saving a message option
  reloads the entry. So it is registered only if it is not there, and removed only
  when the entry is disabled or deleted.
- `config_panel_domain` is not set: it would replace the gear of the integration
  by a link to the page, and the options that are not on the page would be out of
  reach.
- **Cache:** the files are served below a path with a hash of their content
  (`/dead_parrot/panel/<hash>/`). A changed file has a new address. `?v=` as for
  the card is not enough: modules that import each other do not pass it on.

### 3. The page decides nothing

The rule of ADR-0007 holds. What belongs in which block, what is merged, the
sentence on top, the counts and what a button mutes come from tested Python.
JavaScript draws, translates fixed labels and calls actions.

- New pure modules `overview.py` and `house.py`. Sentences about devices come from
  `texts.py`, the same words as on the phone.
- **What can be done comes from Python too.** An entry, and a device in it, has a
  list `actions`. Each has a `kind` (`mute`, `accept`, `yes`, `no`), the `calls`
  it makes (action and data) and, if it can be taken back, the calls for that. The
  page has one table from kind to label and look, and draws nothing for a kind it
  does not know. So a problem can offer more later without a new structure. Today
  every call is an action of `dead_parrot`; the page refuses any other.
- **Reading:** one WebSocket command `dead_parrot/subscribe` with `tab` and
  `language`, for administrators only. It sends the whole content of the tab at
  once, then again only when it changed, at most once a second. It is built only
  while somebody looks at that tab. Only what the sidebar shows (section 13) is
  worked out all the time.
- It outlives a reload of the entry and then follows the new coordinator.
- **Writing:** the existing actions, plus the few missing ones (section 9). The
  page has no write access that an automation does not have.
- The commands are internal: page and integration always come together. Public are
  the actions only.
- Not an attribute of a sensor: those are written to the database or limited to 16
  KB, and every user can read them. Not `get_devices` in a loop: about 250 KB for
  450 devices.
- Size with 450 invented devices, measured before section 5 was added: overview
  about 9 KB, house 8 KB, and 35 KB when every second device has a problem.

### 4. Today

- **The status field** has the sentence and one of four tones: *problem* with
  something `critical`, *notice* with something `daily`, *in order* otherwise, and
  *not known* (no colour, a question mark) right after a start, while nothing can be
  judged, and while Dead Parrot is not running. A `critical` problem comes first,
  also right after a start.
- **Needs you** has two groups, *Now* (`critical`) and *Soon* (`daily`). Its number is
  the number of entries in both, without muted ones. It is the number in the sidebar.
  The sentence above counts devices, so the two can differ; that is why the heading
  shows it.
- *Soon* was "Look at today" in the draft. On a tab called *Today* that would say that
  the other blocks are not for today.
- **Good to know** (`info`) is the content below. It counts for nothing.
- A device is listed once, in the block of its highest problem that is not muted
  and not explained by a cause. The numbers are those of
  `sensor.dead_parrot_health`.
- **Merged, first match wins:**
  1. What hangs on a broken device is inside that device's entry (ADR-0008
     section 5).
  2. A shared incident is one entry (ADR-0004).
  3. Three or more devices of one model with the same check and reason.
  4. Three or more devices of one room with the same check and reason.
  5. In *Good to know*: two or more with the same check and reason.
- **`critical` is never merged** by model or room: two smoke alarms are two
  entries.
- "View" shows every problem as a sentence and a link to the device page; for a
  weaker signal also "This is normal now" (`dead_parrot.accept`).
- **"Mute" mutes what the entry shows, not the device.** Who mutes a weak signal
  still hears about smoke. Without an end; with an end date through the action
  `mute`. The row stays, dimmed, with "Report again" until the tab is left.
- Entries without a level (a battery question, and what section 5 adds) are in
  *Good to know* and count under no level, here as in the sensor.

### 5. What stands out

**An integration that does not come up is one problem.**

- One entry per integration: its name, how many devices hang on it, since when.
  "View" says what Home Assistant does: it keeps trying, it has given up, it needs
  a new sign-in (only when Home Assistant itself asks for one), or it must be
  restarted. Below it the reason as Home Assistant gives it, the devices, and a
  link to the page of the integration.
- From 15 minutes on it is in *Soon*, and the house sensor and the daily
  summary have it, as today. **Before that it is in *Good to know*,** on the page
  only. The vacuums above would have been there from the first minute.
- Its devices are not listed a second time. Only a `critical` problem of one of
  them stays an entry of its own in *Now*.
- The reason can contain an address or an account. It is sent to the page of an
  administrator only, never to a sensor, a message, the log or the diagnostics.
- Which integrations count, also with one entry per device, and from when on, is
  a rule for the sensor and the messages too. It is corrected in an issue of its
  own, with an amendment of ADR-0008, before the page is built.

**Dropouts stay visible after their end.**

- Once the problem `dropouts` has ended, the device is in *Good to know* until 24
  hours after its last dropout: "kept dropping out until 06:40", with the bars of
  section 6. No level, no message, nothing to mute.
- Start and end are kept for these 24 hours beside the open problem in
  `.storage/dead_parrot.devices` (amendment of ADR-0002).

**Just started.**

- In the quiet ten minutes the sentence on top also says how many devices are not
  back yet.
- After them, devices that were there before the restart and are still missing are
  one entry in *Good to know*, "6 devices are not back since the restart". Each
  leaves it when it is back or when its waiting time is over and it is a problem
  of its own. No message: the waiting times stay as they are.

**Why a device is not checked.**

- The tab *House* says it for every device that is `unknown` or has no check: it
  has only events, buttons or updates; Home Assistant never marks it as gone; the
  kind is often switched off; you switched the check off; you left it out; its
  signal is still being learned. The reason comes from what the code knows, never
  from a guess. None is a problem, and none counts as fine.

### 6. Dropouts and the hint

- From the recorder, on "View", for the one entity whose dropouts are counted,
  for the last 24 hours. The single dropouts are not stored (ADR-0002). One
  indexed query for one entity, in the recorder's own thread.
- Counted in Python with `dropouts.is_dropout`, the rule of the check itself.
- 24 hours and not "since midnight": in the morning that would be almost empty.
- Without a recorder, or with the entity excluded from it, there are no bars.
- Only for the check `dropouts`. Other devices once dropouts are measured for
  them (#13).
- **The hint says only what is proven:** if the device has a sensor of class
  `uptime`, "It has not restarted since 4 November, so it was not without power",
  or "It restarted today at 04:12". Without such a sensor there is no hint. "Rather
  the cable" would be a guess.

### 7. House

- Floors and rooms in the order the user gave them in Home Assistant. Rooms
  without a watched device are left out.
- A tile says in words what its colours say ("3 soon, 2 to know").
- Squares: red, orange, blue; outlined for `unknown`; grey for fine and muted. A
  device that only hangs on a broken one is blue, not red.
- The details open right below the row of the tapped room. At the end of the page,
  as first drawn, they would be out of sight on a phone.
- Names are sent only for devices that have something to say.
- At the end a box "Not checked": the devices without a check by reason (section
  5), and how many things Home Assistant calls a device but are none to watch
  (phones, network clients, services).
- No floors: no headings. No rooms: one tile "No room" and a sentence how to get
  rooms.

### 8. Setup

- Messages: the targets, the time of the summary, breaking through a silent phone,
  saying when it is over, the language. Same options as in the gear.
- Groups: level and waiting time, through `set_check` and `reset_check` with
  `group_id`. The words are those of the draft ("Report at once", "Once a day",
  "Only show", "Do not check"); the device pages say *Critical*, *Daily*, *Info*,
  *Off*, and the guide names both. The row "Updates" of the draft comes with
  ADR-0013.
- Muted: every mute with its end, and "Report again".
- A group of one's own: name and devices.
- Radios, excluded devices and the other options stay in the gear; a link leads
  there.

### 9. New and wider actions, for administrators

- `mute` and `unmute` take one or several `device_id`.
- `reset_check` takes `fields`, to take back only the level or only the waiting
  time.
- `answer_battery_change`: `device_id`, `changed` (yes or no).
- `set_group`, `remove_group`: groups of one's own only, with the code of the form
  that exists.
- `set_messages`: only the fields given.

### 10. Language, look, states

- Language of the user: German (Swiss spelling) for any `de`, English for all
  others.
- **Look: design.md.** Where it leaves a choice, or this page needs more:
  - *Today* and *Setup* have two columns on a wide screen, one on a narrow one. Narrow is
    what Home Assistant calls narrow (870 px).
  - The dots, squares and borders use the full status colours of design.md. It has no
    colour for "good to know": that is the `--info-color` of the theme, as in the
    draft, until there is a rule.
  - Status colours never carry text. A state is always said in words too.
  - A tab is a real link (`/dead_parrot/house`) with the role of a tab. Opening is a
    button with `aria-expanded`, and the focus survives an update.
- The names, symbols and addresses of the tabs stand in one table in the code. Code and
  subscription call the tabs `overview`, `house` and `settings`, whatever they are
  named on the screen.
- **What the user is doing lives outside the element:** open details, dimmed rows, the
  position, text not yet saved and the last content are kept in the module. Home
  Assistant builds the element anew when the entry in the sidebar changes (section 13)
  and after five minutes in the background.
- Every empty state has its sentence: everything fine, just started (the quiet ten
  minutes, with the time they end), nothing can be judged yet, no device, not
  running. The last two are an empty tab as in design.md. **"Everything is fine"
  appears only when that is known.**
  A critical problem comes before "just started".
- Names are written with `textContent`, never as HTML.
- **Humour:** name and logo. No funny texts in this version, so no switch either.

### 11. The card

It stays unchanged: it still shows what the page does not, and dashboards use it.
Proposed for the time when the small line for the dashboard exists: that line
**replaces** it under the same type `custom:dead-parrot-card`, because "This is
normal now" is then on the page. Two cards that both claim to show the state would
confuse. This needs its own yes from the owner and its own ADR.

### 12. Later: solving a problem on the page

**Not decided here, and nothing of it is built:** a button that changes something
in Home Assistant, such as reloading an integration. Dead Parrot only reads
(ADR-0002), and this would be a new kind of thing for it to do. It needs its own
yes from the owner and its own ADR, which says at least which actions, for whom,
what happens when one fails, and that nothing is ever done without a click. Until
then the page links to the place in Home Assistant where it can be done.

What is prepared for it: the list `actions` of section 3, and that an integration
is an entry of its own.

Smaller, since they change only Dead Parrot's own settings, but also later:
"Unplugged on purpose" (a mute, without an end or until a date) and "Do not check
this" for a device that cannot be judged. Both exist as actions already
(`mute` with `until`, `set_check` with `level: off`).

### 13. The entry in the sidebar shows the state

| State | Name | Symbol |
|---|---|---|
| something `critical` | Dead Parrot (6) | `problem` |
| something `daily`, nothing `critical` | Dead Parrot (5) | `notice` |
| otherwise | Dead Parrot | `ok` |
| not known: as in section 4 | Dead Parrot (?) | `mdi:bird` |

- The number is that of *Needs you*. In the last row it takes the place of the
  question mark when there is already something to look at.
- **Not known is never shown as in order** (ADR-0008). design.md has no symbol for it,
  and each of its three says something. So it is a neutral bird of Home Assistant
  and a question mark.
- **Until our symbols are proven on a test instance the symbol is always
  `mdi:bird`.** The name with its number works without them. One constant switches
  them on.
- **The symbols** are a set in `window.customIcons` in a module of its own, added with
  `add_extra_js_url`. Every browser loads it, also for users who are not
  administrators: it has only drawings. If it comes after the sidebar has drawn, the
  place stays empty until the page is loaded again, also when the state changes
  (`docs/upstream.md`). That is what the test has to show.
- **A change** is `frontend.async_register_built_in_panel(..., update=True)` with the
  same configuration. It is made only when name or symbol really differ, at most once
  in ten seconds, and the last one is never lost: each one makes every browser fetch
  the list of panels and builds an open page anew.
- A reload of the entry changes nothing. If Dead Parrot is not running for more than
  ten seconds, the state is not known.
- **A name or symbol somebody has set wins.** With a name of their own the number is
  not shown, with a symbol of their own the state is not.

## Consequences

- One place to look, and every rule in it is tested without a browser.
- Clearly more JavaScript to maintain than the card, by hand and without types.
- Without Home Assistant's own elements a form looks a little different from the
  rest of Home Assistant.
- Non-administrators see nothing new; they keep the sensor and the card.
- Muting the last entry changes the sidebar and so builds the open page anew. What
  section 10 keeps outside the element must be right from the first version on.
- A new tab is one line in the table of tabs, one module, and one function in
  Python.
- **Not tried yet:** a real browser inside Home Assistant, and 2026.12.4 while
  running. The first issue with a visible page (page 4 of 15) is checked by hand
  before the next one starts. Our own symbols in the sidebar are tried first in
  another extension of the owner.

## Proposed, not confirmed by the owner

- **Waiting for his answer: the names of the tabs.** design.md says *Today* (`Heute`)
  and *Setup* (`Einrichten`), the draft he agreed to said *Overview* and *Settings*.
  This ADR uses the names of design.md.
- *Needs you* is made of the two blocks *Now* and *Look at today*; *Good to know* is the
  content below it and does not count. The number is entries, not devices, without
  muted ones (section 4).
- *Look at today* is called *Soon* (`Bald`) (section 4).
- Which state has which symbol, and "(?)" with a neutral bird while the state is not
  known (section 13).
- `--info-color` for "good to know" (section 10).
- No build step, no Lit (section 1).
- For administrators only (section 2).
- From three devices on for model and room, and `critical` never merged
  (section 4).
- "Mute" mutes the problem shown, not the device (section 4).
- How the wish of the owner is met (section 5): an integration is on the page from
  the first minute and in *Soon* after 15; dropouts stay for 24 hours; the
  missing devices after a restart are one entry; the reasons why a device is not
  checked are in *House*.
- 24 hours instead of "today", and only a proven hint (section 6).
- Room details below the row (section 7).
- No jokes in the texts (section 10).
- The card is replaced by the small line later (section 11).
- Buttons that change Home Assistant need a decision of their own (section 12).

Later, not part of this: what section 12 names, other problems after their end,
newly found devices with `confirm`, tabs for batteries and updates, the small line.

Decided by: owner for the list in "Context", otherwise proposed.
