# ADR-0014: A page of its own in the sidebar

- **Status:** Accepted. Built step by step. Amends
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

- A page in the sidebar with three tabs: **Today, House, Setup** (`Heute`, `Haus`,
  `Einrichten`). Further tabs must be possible (batteries, updates).
- **Today:** one sentence on top ("1 device needs you now"), below it three
  blocks: *Now* (`critical`), *Look at today* (`daily`), *Good to know*
  (`info`). "View" opens the details in place, for network equipment with the
  dropouts as bars and a hint. "Mute" mutes.
- The same thing is said once: devices of one model or one room are one entry.
- No percentage, and no healthy device in the list.
- Questions about a battery change and weak batteries are here for now.
- **House:** floors and rooms, every square a device, colour only for a problem.
  A tap on a room says what is wrong. Devices without a room have their own list.
- **Setup:** messages, groups (the same values as on their pages, no second
  store), muted devices, add a group of one's own.
- A small line for the dashboard comes later. The card stays as it is until then.
- The name and the project's own logo may be funny. No pictures and no original
  lines of Monty Python. Funny texts only if they can be turned off.

Added by him the same day, after the draft:

- **What stands out in the house is visible on the page as a problem, and can
  later be solved there.**

Decided by him the same day for all his extensions:

- **The frame and the look:** the head, the tabs and their names, what *Today* starts
  with, how *Setup* is built, colours, sizes, building blocks with their states, what is
  certain and what is not, how the page answers and asks, words, and the entry in the
  sidebar with its number and three symbols follow
  [the shared design](https://github.com/chriguschneider/repo-standard/blob/master/docs/home-assistant-design/README.md)
  and [icons.md](https://github.com/chriguschneider/repo-standard/blob/master/docs/icons.md)
  in `repo-standard`. They are the rule and are not repeated here. Its
  mockups show the look; what they say about Dead Parrot is invented. What the tabs
  show stays as in the list above.

Decided by him the same day, with the finished draft:

- "Mute" mutes the problem shown, not the device (section 4).
- `critical` is never merged: every one is an entry of its own (section 4).
- An integration that does not come up is one problem, also with one entry per
  device, if there are at least three and all of them are gone (section 5).
- *Needs you* has the groups *Now* and *Soon* (`Bald`, which replaces *Look at
  today*). Only these entries count in the sidebar (section 4).
- The parrot hangs for *Now*, sits for *Soon* and flies otherwise. "(?)" while the
  state is not known (section 13).
- **A device that is fine is light grey in *House*,** not blue as in the mockup of
  the shared design: only what has a problem stands out (section 7).

**Everything in "Decision" that is not in these lists was chosen by the author.**
The choices that could well have gone another way are listed at the end.

The look is `docs/adr/0014-page-draft.html` (picture: `0014-page-draft.png`),
with invented names. What it shows is the draft the owner agreed to, with sample
rows for section 5. The frame is that of the shared design.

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
  is opened directly. That goes for `ha-menu-button` too: the
  shared design allows a button of our own that fires `hass-toggle-menu`, and one
  button is simpler than two that take turns. Plain HTML elements with Home
  Assistant's CSS variables work in every version and follow the theme.
- Looked at again when a form needs a real device or entity picker.
- **Amendment 2027-01-01 (decided by the owner, #185): expressions.** The words of the
  expressions are not in `texts.js`: Python sends them, in the language of the user, as
  the field `quip` (section 10). The page only shows them, with `textContent`.

### 2. In the sidebar

- `panel_custom.async_register_panel`, path `dead_parrot`, no iframe, name and symbol
  as in section 13. `handle_safe_area` is off (amendment 2027-01-01: it was on, and
  the head went under the notch): `ha-panel-custom` pads the page with the safe
  areas itself, and the page takes them off its height
  (`docs/upstream.md`, "Panels"). `panel_custom` becomes a dependency in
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

*Amendment 2027-01-02: who sees the page is chosen per person. Administrators
always; at first only they. Others who are switched on read only: no action, no
Setup, no reasons of integrations. `accept` and `confirm` are for administrators
now. Hiding the entry uses the frontend's user store, which is no public
interface; the lock on the server does not depend on it.* (#224)

### 3. The page decides nothing

The rule of ADR-0007 holds. What belongs in which block, what is merged, the
sentence on top, the counts and what a button mutes come from tested Python.
JavaScript draws, translates fixed labels and calls actions.

- New pure modules `overview.py` and `house.py`. Sentences about devices come from
  `texts.py`, the same words as on the phone.
- **What can be done comes from Python too.** An entry, and a device in it, has a
  list `actions`. Each has a `kind` (`mute`, `accept`, `yes`, `no`), the `calls`
  it makes (action and data) and, if it can be taken back, the calls for that. The
  page has one table from kind to label, look and, for what cannot be taken back, the
  question (section 10), and draws nothing for a kind it
  does not know. So a problem can offer more later without a new structure. Today
  every call is an action of `dead_parrot`; the page refuses any other.
- **Reading:** one WebSocket command `dead_parrot/subscribe` with `tab` and
  `language`, for administrators only. It sends the whole content of the tab at
  once, then again only when it changed, at most once a second. It is built only
  while somebody looks at that tab. Only what the sidebar shows (section 13) is
  worked out all the time.
- Every content, of whatever tab, also has the number of *Needs you*, for the tab
  *Today*.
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
  *not known* (no colour, a question mark in a dashed ring) right after a start, while nothing can be
  judged, and while Dead Parrot is not running. A `critical` problem comes first,
  also right after a start.
- **"Everything is fine" says what it does not cover:** after its first sentence one
  more, "71 cannot be judged, 5 muted.", each part only when it is not zero. Muted
  counts devices whose problem now is hidden by a mute, each once, and none that is
  already in *Good to know* or cannot be judged (#169).
  **Amendment 2027-01-01 (#201) replaces the exceptions of #169:** muted counts each
  device with a problem hidden by a mute once, also one that is in *Good to know*, and
  such a device is muted and not "cannot be judged". The sentence on top and the line
  below the blocks take their number from the same function.
- **Needs you** has two groups, *Now* (`critical`) and *Soon* (`daily`). Its number is
  the number of entries in both, without muted ones. It is the number in the sidebar
  and on the tab. The sentence above counts devices, so the two can differ; that is why the heading
  shows it.
  **Amendment 2027-01-01 (decided by the owner, #184): the page counts devices
  everywhere.** The number is the sum of what the sentence on top says: each device in
  *Now* or *Soon* once, also inside a merged entry, plus one for each integration that
  does not run (three devices lost with their cloud are one problem, section 5).
  A device is never counted twice; a device that only hangs on a broken one, anything
  muted and anything in *Good to know* (a battery question, a device not back yet)
  does not count. Merged entries keep saying how many devices they have. The line
  below the blocks, "240 problems are muted", says devices too, each once.
  The number is the same in the heading, on the tab and in the sidebar (section 13).
- *Soon* was "Look at today" in the draft. On a tab called *Today* that would say that
  the other blocks are not for today.
- **Good to know** (`info`) is the content below. It counts for nothing. **It has no
  colour:** the shared design has four states, and this is none of them. Its rows have
  a neutral symbol (`mdi:information-outline`).
- A row in *Needs you* has the small mark of its state, cross or exclamation mark. "View"
  is filled only in the first row of *Now*: at most one filled button per box.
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
  `mute`. The row stays, dimmed and marked as muted, with *Undo*
  until the tab is left. An answered battery question stays as long, with *Saved*.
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
- **An hour nobody knows is hatched, never zero:** the recorder has no state of the
  entity for it, or only `unavailable` and `unknown`. Without a recorder, or with the
  entity excluded from it, all of them are, with the words "no data".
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
- A floor is a box, a room a tile in it. With a `critical` or `daily` problem the tile is
  tinted in that colour; when nothing in it can be judged it is hatched.
- Squares: red, orange, dark grey for good to know, dashed for `unknown`, light grey for
  fine and muted. A device that only hangs on a broken one is dark grey, not red.
  **Light grey for fine is what the owner decided** ("colour only for a problem"), also
  after he saw the blue of the mockup in the shared design.
- The details open right below the row of the tapped room. At the end of the page,
  as first drawn, they would be out of sight on a phone.
- Names are sent only for devices that have something to say.
- **Amendment 2027-01-01 (#201):** a device in a room has the field `quip` like an entry
  of *Today*: same table and rules (section 10), that of its main problem; none with
  `plain`, none for a muted problem. A device without a name is named by its
  manufacturer and model, then by one of its entities, then by its integration with
  "Gerät" / "device" ("MQTT-Gerät", "MQTT device"). Its registry id never appears on the
  page or in a message.
- At the end a box "Not checked": the devices without a check by reason (section
  5), and how many things Home Assistant calls a device but are none to watch
  (phones, network clients, services).
- No floors: no headings. No rooms: one tile "No room" and a sentence how to get
  rooms.

### 8. Setup

- The first view has the areas *Messages*, *Groups* and *Muted* at the left, each a row
  that says what is set, and at the right what concerns the page itself: who sees it,
  where to hide it, and a link to the other options. An area opens over the full page,
  with a way back and an address of its own (`/dead_parrot/setup/groups`), so that the
  Back button of a phone works.
- Messages: the targets, the time of the summary, breaking through a silent phone,
  saying when it is over, the language. Same options as in the gear.
- Groups: level and waiting time, through `set_check` and `reset_check` with
  `group_id`. The words are those of the draft ("Report at once", "Once a day",
  "Only show", "Do not check"); the device pages say *Critical*, *Daily*, *Info*,
  *Off*, and the guide names both. The rows "Updates" and "Update waiting
  time" of the draft (ADR-0013) are there now, on the page of a group, through
  `set_check` and `reset_check` with `check: update`.
- Muted: every mute with its end, and "Report again".
- A group of one's own, in *Groups*: name and devices.
- What is switched or chosen works at once and says *Saved* in its row. The phones and a
  group of one's own are forms with *Save*.
- Radios, excluded devices and the other options stay in the gear; a link leads
  there.
- **Amendment 2027-01-01 (#185):** what concerns the page itself has the switch "I have
  no sense of humour" (`plain`, section 10). The tab `settings` carries its value in
  `page`; the switch calls `set_page`. It is built in its own task.
- **Amendment 2027-01-01 (#201):** the row of the messages counts "recipients"
  ("1 Empfänger", "1 recipient"), as a target is not always a phone. A group of one's own
  cannot take the name an automatic group has on the page in German or English, whatever
  the case.
- **Amendment 2027-01-02 (approved for the beta):** Setup has three levels, areas, a
  list, one thing. A list only leads on. Every group has its own page with an address of
  its own, and a group of one's own is made and renamed on a page of its own.
- **Amendment 2027-01-02: radios and devices left out are also changed on the page (the
  gear keeps them). A new installation is pending until the five steps are finished;
  until then no message is sent.**
- **Amendment 2027-01-02: Setup has a second view, step by step, in five steps with a
  summary; a new installation starts with it.**

### 9. New and wider actions, for administrators

- `mute` and `unmute` take one or several `device_id`.
- `reset_check` takes `fields`, to take back only the level or only the waiting
  time.
- `answer_battery_change`: `device_id`, `changed` (yes or no).
- `set_group`, `remove_group`: groups of one's own only, with the code of the form
  that exists.
- `set_messages`: only the fields given.
- **Amendment 2027-01-01 (#185):** `set_page` with `plain` (true or false) changes only
  the option `plain` and leaves every other option, as `set_messages` does. Off is stored
  as a missing key.
  **Amendment 2027-01-01 (#201):** `set_page` does not reload the entry: the content of
  the page and the entry in the sidebar are worked out anew, nothing else. Any other
  option still reloads, once, also when it changes together with `plain`.
- **Amendment 2027-01-02:** `set_watching` and `set_setup`.

### 10. Language, look, states

- Language of the user: German (Swiss spelling) for any `de`, English for all
  others.
- **Look: the shared design.** Its values stand in the style block of the draft, under its
  names. Its `design.css` is not taken over yet: another extension tries it first. Where
  it leaves a choice, or this page needs more:
  - *Today* and *Setup* have two columns on a wide screen, one on a narrow one. Narrow is
    what Home Assistant calls narrow (870 px).
  - Status colours never carry text. A state is always said in words too.
  - Nothing on this page is *expected* in its sense: there is no plan and no forecast. So
    everything is filled, or hatched and dashed for unknown.
  - A tab is a real link (`/dead_parrot/house`) with the role of a tab. Opening is a
    button with `aria-expanded`, and the focus survives an update.
- **States of the page:**
  - Loading: nothing for a second, then grey shapes.
  - Old data: when the connection is lost the content stays, and the status field says
    since when, as *not known*. It is never shown as if it were of now.
  - Error: what does not work, why, and *Try again*, in the place it belongs to. An
    error of one action is in its row and leaves the rest alone.
- **After pressing** the button turns, says what is going on and cannot be pressed twice;
  the answer is in the same place. No messages at the edge of the screen.
- **What can be undone happens at once, with *Undo*. What cannot asks first:** a question,
  a sentence on what happens, and two buttons that say what they do. Here that is "This is
  normal now" (the usual signal is learned anew) and deleting a group. Yes and No to a
  battery change are the answer to a question already.
- The names, symbols and addresses of the tabs stand in one table in the code. Code and
  subscription call the tabs `overview`, `house` and `settings`, whatever they are
  named on the screen.
- **What the user is doing lives outside the element:** open details, dimmed rows, the
  position, text not yet saved and the last content are kept in the module. Home
  Assistant builds the element anew when the entry in the sidebar changes (section 13)
  and after five minutes in the background.
- Every empty state has its sentence: everything fine, just started (the quiet ten
  minutes, with the time they end), nothing can be judged yet, no device, not
  running. The last two are an empty tab as in the shared design. **"Everything is fine"
  appears only when that is known.**
  A critical problem comes before "just started".
- Names are written with `textContent`, never as HTML.
- **Humour: name and logo only, as the shared design says. So no switch either.**
  **Replaced on 2027-01-01 (decided by the owner, #185)** by the following.
  - The page may use seven short expressions that allude to the parrot. They are
    **added** to the plain statement (what is wrong, where, how many, since when), never
    instead of it. One table in `texts.py` (`QUIPS`) maps check to expression:

    | What | German | English |
    |---|---|---|
    | `offline`, critical | Ex-Papagei | Ex-parrot |
    | `dropouts` | Nur betäubt | Only stunned |
    | `signal` | Sehnt sich nach den Fjorden | Pining for the fjords |
    | battery low | Müde vom Krächzen | Tired from squawking |
    | a muted problem | Ruht sich nur aus | Only resting |
    | value or own check with `older_than` or `not_reported` | An die Stange genagelt | Nailed to the perch |
    | everything is fine | Prächtiges Gefieder | Beautiful plumage |

    Nothing else has one, above all not `fault` (smoke, water, gas), and `offline` that
    is not critical has none. These seven are all; no other words, no whole lines of
    a sketch.
  - Every entry of *Today* and every row of the muted problems has the field `quip`: the
    expression in the language of the user, or `null`. Title and subtitle stay. A merged
    entry has it when all its devices have the same one; muted wins over the check.
  - The sentence on top: when all devices in *Now* are `offline` the title is
    "1 Ex-Papagei" / "{n} Ex-Papageien" and the subtitle begins with the plain title as a
    sentence; with any other critical problem the title stays plain. When everything is
    fine the title is "Prächtiges Gefieder" and the subtitle begins with "Alles in
    Ordnung." followed by the plain subtitle. All other rows stay plain.
  - **Plain whatever the setting:** messages to the phone, notifications, entities and
    their attributes, actions, log, diagnostics, the card, the name of the entry in the
    sidebar (ADR-0008 section 7 stays valid for messages).
  - **Setting `plain`,** "I have no sense of humour" of the shared design: an option of
    the entry, off from the start, also for those who update (a missing key is off). On,
    every `quip` is `null` and the sentences on top are the plain ones. The tab
    `settings` has its value (`page.plain`), `set_page` changes it, and the form of the
    gear keeps it when it saves other options.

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

*Amendment 2027-01-01 (#213): the name in the first two rows is no longer plain; it
follows the state, see the amendment of #210 below.*

- Number and the first three rows are the shared design. The number is that of *Needs
  you*. In the last row it takes the place of the
  question mark when there is already something to look at.
- **Not known is never shown as in order** (ADR-0008). The shared design has the question
  mark for it, but no symbol for the sidebar, and each of its three says something. So it
  is the question mark and a neutral bird of Home Assistant.
- **Until our symbols are proven on a test instance the symbol is always
  `mdi:bird`.** The name with its number works without them. One constant switches
  them on.
  *Amendment 2027-01-01 (#213):* the constant `OWN_SYMBOLS` is on; our symbols are
  shown. `mdi:bird` is the symbol only while they are off and for *not known*.
- **The symbols** are a set in `window.customIcons` in a module of its own, added with
  `add_extra_js_url`. Every browser loads it, also for users who are not
  administrators: it has only drawings. If it comes after the sidebar has drawn, the
  place is empty and Home Assistant does not ask again (`docs/upstream.md`). So the
  module then sets our symbol once more itself, and changes nothing else there. Silly
  Walks tried that on 2026.10.4; the apps and 2026.12 are open.
- **A change** is `frontend.async_register_built_in_panel(..., update=True)` with the
  same configuration. It is made only when name or symbol really differ, at most once
  in ten seconds, and the last one is never lost: each one makes every browser fetch
  the list of panels and builds an open page anew.
- A reload of the entry changes nothing. If Dead Parrot is not running for more than
  ten seconds, the state is not known.
- **Amendment 2027-01-01 (#185): with `plain` on** the symbols are `mdi:check-circle`
  (in order), `mdi:alert-circle` (soon), `mdi:close-circle` (now) and `mdi:help-circle`
  (not known) instead of the parrot and the bird; the name and the number are the same.
  A change of the setting shows at once, not after the ten seconds, and not with the
  next change of a device.
- **Amendment 2027-01-01 (decided by the owner, shared design 5815b2e, #210): the
  name follows the state.** The table above says "Dead Parrot (6)" for the first two
  rows; now:

  | State | German | English |
  |---|---|---|
  | `problem` (something in *Now*) | Ex-Papagei (1) | Ex-parrot (1) |
  | `notice` (something in *Soon*, nothing in *Now*) | Nur betäubt (6) | Just stunned (6) |
  | `ok` | Dead Parrot | Dead Parrot |

  Not known, `plain` on and an **alarm** keep "Dead Parrot", with the number or the
  question mark as before. An alarm is an entry in *Now* or *Soon* with a problem of
  the check `fault` that is `critical`, or from a sensor of the device class
  `moisture` at any level; a muted one does not count, and one such entry is enough
  beside other problems. `overview.attention` returns it as `alarm`, without text. The
  words are `EX_PARROT` and `STUNNED` of `QUIPS` (English of the latter: "Just
  stunned", formerly "Only stunned"). The name is the same for all users, so the
  language is that of Home Assistant; a change of it (`EVENT_CORE_CONFIG_UPDATE`) works
  the name out again. When a change is made stays as above.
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
  running. The first issue with a visible page (page 4 of 17) is checked by hand
  before the next one starts. Our own symbols in the sidebar are tried first in
  another extension of the owner.

## Chosen by the author

- No colour for "good to know": a neutral symbol, and dark grey squares (sections 4
  and 7).
- "This is normal now" asks first (section 10).
- No build step, no Lit (section 1).
- From three devices on for model and room (section 4).
- An integration is on the page from the first minute; the missing devices after a
  restart are one entry; the reasons why a device is not checked are in *House*
  (section 5).
- Only a proven hint (section 6).
- Room details below the row (section 7).
- The card is replaced by the small line later (section 11). Needs its own yes.

Named to the owner before his yes, without an objection: the page is for
administrators only (section 2), dropouts are shown for 24 hours (sections 5 and 6),
the card stays for now (section 11), and buttons that change Home Assistant need a
decision of their own (section 12).

Later, not part of this: what section 12 names, other problems after their end,
newly found devices with `confirm`, tabs for batteries and updates, the small line.

Decided by: owner for the lists in "Context", otherwise the author.
