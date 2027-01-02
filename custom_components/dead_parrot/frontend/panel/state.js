// What must outlive the element (ADR-0014 section 10). Home Assistant builds
// the page anew when its entry in the sidebar changes and after five minutes
// in the background, so what the user is doing is kept here, in the module.
// Everything but text not yet saved is forgotten when no element came back
// within FORGET_AFTER.

export const FORGET_AFTER = 10_000;

// Text not yet saved, by the key of its field. Never forgotten by the timer.
const drafts = new Map();

const kept = {
  // The last content of each tab, by its key.
  contents: new Map(),
  needs: null,
  // Keys of what is open; what was done, by the key of its button, until the
  // tab is left: the row it dims and what takes it back.
  open: new Set(),
  // The key of the room (tab `house`) whose details are open: one at a time.
  room: null,
  dimmed: new Map(),
  // Buttons whose calls are on their way, the error of each that failed, and
  // the one that asks its question.
  busy: new Set(),
  errors: new Map(),
  asking: null,
  // The bars of an entry whose details are open, by its id: what was asked,
  // for which sentence, and the answer or the error.
  bars: new Map(),
  // The area of the tab `settings` drawn last (null: the first view; undefined:
  // none yet), the one row that says Saved, and what was sent and saved and
  // that no content has confirmed yet, by field.
  area: undefined,
  view: undefined,
  savedRow: null,
  sent: new Map(),
  // The devices a group of one's own can be chosen from (`dead_parrot/devices`):
  // null, or { status: 'loading' | 'done' | 'error', list, error }.
  devices: null,
  // Who sees the page (`dead_parrot/viewers`): null, or the same shape as devices with `data`.
  viewers: null,
  // How far the page was scrolled, and the `data-keep` of the control with the focus.
  scroll: 0,
  focus: null,
  // When the connection was lost, in ms; null while it is there.
  lostAt: null,
};

let elements = 0;
let timer = null;

/** An element is there: nothing is forgotten. */
export function attach() {
  elements += 1;
  clearTimeout(timer);
  timer = null;
}

/** An element is gone: without a new one within FORGET_AFTER, forget. */
export function detach() {
  elements = Math.max(0, elements - 1);
  if (elements > 0) return;
  clearTimeout(timer);
  timer = setTimeout(forget, FORGET_AFTER);
}

/** Forget everything but text not yet saved. */
export function forget() {
  clearTimeout(timer);
  timer = null;
  kept.contents.clear();
  kept.needs = null;
  kept.open.clear();
  kept.room = null;
  kept.dimmed.clear();
  kept.busy.clear();
  kept.errors.clear();
  kept.asking = null;
  kept.bars.clear();
  kept.area = undefined;
  kept.view = undefined;
  kept.savedRow = null;
  kept.sent.clear();
  kept.devices = null;
  kept.viewers = null;
  kept.scroll = 0;
  kept.focus = null;
  kept.lostAt = null;
  stopLaugh();
  joke.pending = null;
}

export const contentOf = (tab) => kept.contents.get(tab) ?? null;
/** Somebody who may no longer see the page keeps nothing of what was read. */
export function forgetContents() {
  kept.contents.clear();
  kept.needs = null;
  kept.bars.clear();
}

export function keepContent(tab, content) {
  kept.contents.set(tab, content);
  // What the server says now is what is shown, not what was sent.
  if (tab === 'settings') kept.sent.clear();
  // The number on the first tab comes from whichever content came last.
  if (Number.isFinite(content?.needs_you)) kept.needs = content.needs_you;
}

/** `needs_you` of the last content of any tab; null while none came. */
export const needsYou = () => kept.needs;

export const isOpen = (key) => kept.open.has(key);
export function setOpen(key, open) {
  if (open) kept.open.add(key);
  else kept.open.delete(key);
}

export const openRoom = () => kept.room;
export const setOpenRoom = (key) => {
  kept.room = typeof key === 'string' && key ? key : null;
};

export const isDimmed = (key) => kept.dimmed.has(key);
export const dimmedOf = (key) => kept.dimmed.get(key) ?? null;
export const allDimmed = () => [...kept.dimmed.values()];
export const dimmedEntries = () => [...kept.dimmed.entries()];
export function setDimmed(key, dimmed) {
  if (dimmed) kept.dimmed.set(key, dimmed);
  else kept.dimmed.delete(key);
}

export const isBusy = (key) => kept.busy.has(key);
export function setBusy(key, busy) {
  if (busy) kept.busy.add(key);
  else kept.busy.delete(key);
}

export const errorOf = (key) => kept.errors.get(key) ?? null;
export function setError(key, error) {
  if (error === null || error === undefined) kept.errors.delete(key);
  else kept.errors.set(key, String(error));
}

export const barsOf = (key) => kept.bars.get(key) ?? null;
export function setBars(key, bars) {
  if (bars) kept.bars.set(key, bars);
  else kept.bars.delete(key);
}

// The switch "no humour": the value sent and not yet confirmed (null: none) and
// whether the sheet laughs. A laugh lasts LAUGH_MS and ends itself; `forget` also
// ends it.
export const LAUGH_MS = 800;
const joke = { pending: null, laughing: false, timer: null };
export const jokePending = () => joke.pending;
export const setJokePending = (value) => {
  joke.pending = typeof value === 'boolean' ? value : null;
};
export const jokeLaughing = () => joke.laughing;
export function stopLaugh() {
  clearTimeout(joke.timer);
  joke.timer = null;
  joke.laughing = false;
}
export function startLaugh() {
  stopLaugh();
  joke.laughing = true;
  joke.timer = setTimeout(() => {
    joke.timer = null;
    joke.laughing = false;
    changed();
  }, LAUGH_MS);
}

export const asking = () => kept.asking;
export const setAsking = (key) => {
  kept.asking = typeof key === 'string' && key ? key : null;
};

/** The tab is left: what was done there, its errors and its question are over. */
export function leave() {
  kept.dimmed.clear();
  kept.errors.clear();
  kept.asking = null;
  kept.area = undefined;
  kept.savedRow = null;
}

/** The area of the tab `settings` that was drawn last; undefined before the first. */
export const areaDrawn = () => kept.area;
export const setAreaDrawn = (area) => {
  kept.area = area;
};

/** The page of an area that was drawn last (`group/<id>`, ...), or null; undefined before the first. */
export const viewDrawn = () => kept.view;
export const setViewDrawn = (view) => {
  kept.view = view;
};

/** The key of the one row that says Saved, or null. */
export const savedRow = () => kept.savedRow;
export const setSavedRow = (key) => {
  kept.savedRow = typeof key === 'string' && key ? key : null;
};

/** What was sent and saved and no content has confirmed yet, by field. */
export const sentOf = (field) => (kept.sent.has(field) ? kept.sent.get(field) : undefined);
export const setSent = (field, value) => kept.sent.set(field, value);

/** The devices of the form of a group, as they are being loaded or were; null before. */
export const devicesState = () => kept.devices;
export const setDevicesState = (state) => {
  kept.devices = state ?? null;
};

/** Who sees the page, as it is being loaded or was; null before. */
export const viewersState = () => kept.viewers;
export const setViewersState = (state) => {
  kept.viewers = state ?? null;
};

// Every element draws anew when something here changes that it cannot see:
// an answer can come after Home Assistant built the page anew.
const listeners = new Set();

export function listen(callback) {
  listeners.add(callback);
  return () => listeners.delete(callback);
}

export function changed() {
  for (const callback of [...listeners]) callback();
}

export const scroll = () => kept.scroll;
export const keepScroll = (top) => {
  kept.scroll = Number.isFinite(top) && top > 0 ? top : 0;
};

export const focus = () => kept.focus;
export const keepFocus = (key) => {
  kept.focus = typeof key === 'string' && key ? key : null;
};

export const lostAt = () => kept.lostAt;
export const keepLostAt = (time) => {
  kept.lostAt = time ?? null;
};

export const draft = (key) => drafts.get(key) ?? null;
export function setDraft(key, value) {
  if (value === null || value === undefined) drafts.delete(key);
  else drafts.set(key, String(value));
}

/** Forget text not yet saved too; only tests use it. */
export function clearDrafts() {
  drafts.clear();
}
