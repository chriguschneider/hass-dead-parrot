// The first tab, `overview` (ADR-0014 sections 3 to 5). What it says and what
// each button calls come from Python (overview.py); this only draws it, keeps
// what the user did in state.js and makes the calls of a button.
import * as kept from './state.js';
import { labels } from './texts.js';
import { SYMBOLS, ask, barsBlock, barsError, barsLoading, el, emptyTab, linkTo, mark, pressButton, quipped, reasonOf, savedMark, symbol, text, toneOf } from './ui.js';

// The states that are an empty tab instead of the status field, with the
// label of their one button.
const EMPTY_STATES = Object.freeze([
  ['empty', 'openDevices'],
  ['not_loaded', 'openIntegration'],
]);

// What a button of `actions` looks like, by its `kind` (ADR-0014 section 3).
// A kind that is not here is not drawn. `ask` is the question of what cannot
// be undone; `answer` is an answer to a question already.
export const ACTIONS = Object.freeze({
  mute: Object.freeze({ label: Object.freeze({ de: 'Stumm', en: 'Mute' }) }),
  accept: Object.freeze({
    label: Object.freeze({ de: 'Das ist jetzt normal', en: 'This is normal now' }),
    ask: Object.freeze({
      de: Object.freeze({
        question: 'Ist dieser Empfang ab jetzt normal?',
        sentence:
          'Dead Parrot vergisst den bisherigen Empfang und lernt den üblichen neu. Das dauert 7 Tage und lässt sich nicht rückgängig machen.',
        keep: 'Weiter melden',
        go: 'Neu lernen',
      }),
      en: Object.freeze({
        question: 'Is this signal normal from now on?',
        sentence:
          'Dead Parrot forgets the signal it knew and learns the usual one again. That takes 7 days and cannot be undone.',
        keep: 'Keep reporting',
        go: 'Learn again',
      }),
    }),
  }),
  yes: Object.freeze({ label: Object.freeze({ de: 'Ja', en: 'Yes' }), icon: 'ok', answer: true }),
  no: Object.freeze({ label: Object.freeze({ de: 'Nein', en: 'No' }), answer: true }),
});

export const OWN_DOMAIN = 'dead_parrot';
const TAB = 'overview';

// Only an address inside Home Assistant is a link.
export const internal = (path) => (typeof path === 'string' && /^\/(?![/\\])/.test(path) ? path : null);

const list = (value) => (Array.isArray(value) ? value : []);

/** A call of our own domain: `dead_parrot.<action>`. Any other is refused. */
export function allowed(call) {
  return typeof call?.action === 'string' && /^dead_parrot\.[a-z0-9_]+$/.test(call.action);
}

const callsOf = (value) => list(value).filter((call) => call && typeof call === 'object');

/** Whether a button of `actions` is drawn: known kind, only our calls, and it can be undone or asks. */
export function drawable(action) {
  const spec = Object.hasOwn(ACTIONS, action?.kind ?? '') ? ACTIONS[action.kind] : null;
  if (!spec) return false;
  const calls = callsOf(action.calls);
  const undo = callsOf(action.undo);
  if (calls.length === 0 || ![...calls, ...undo].every(allowed)) return false;
  return undo.length > 0 || Boolean(spec.ask) || Boolean(spec.answer);
}

/**
 * The error of an action in the language of the user. Home Assistant does not
 * translate it when a response is asked for, so it is looked up here by the key
 * and placeholders it names. Without a translation: the error as it came.
 */
export async function localizedError(hass, error) {
  const domain = error?.translation_domain;
  const key = error?.translation_key;
  if (typeof domain !== 'string' || typeof key !== 'string') return error;
  try {
    const localize = (await hass.loadBackendTranslation?.('exceptions', domain)) ?? hass.localize;
    const placeholders = error.translation_placeholders;
    const pairs = placeholders && typeof placeholders === 'object' ? Object.entries(placeholders).flat() : [];
    const said = localize?.(`component.${domain}.exceptions.${key}.message`, ...pairs);
    // The key stays: the form puts the error next to the field it is about.
    if (typeof said === 'string' && said !== '') return Object.assign(new Error(said), { translation_key: key });
  } catch {
    // No translation: the message as it comes.
  }
  return error;
}

/** Make the calls one after the other; a call to another domain is refused, and none is made. */
export async function makeCalls(hass, calls, { response = false } = {}) {
  const found = callsOf(calls);
  if (!found.every(allowed)) throw new Error(`Refused: only actions of ${OWN_DOMAIN}`);
  let last;
  for (const call of found) {
    const dot = call.action.indexOf('.');
    const [domain, service] = [call.action.slice(0, dot), call.action.slice(dot + 1)];
    try {
      // An action that answers (`set_group`) is asked for its response; errors stay in the place.
      last = response
        ? await hass.callService(domain, service, call.data ?? {}, undefined, false, true)
        : await hass.callService(domain, service, call.data ?? {});
    } catch (error) {
      throw await localizedError(hass, error);
    }
  }
  return last;
}

/**
 * The status field: the surface and the mark of its tone, title and subtitle.
 * With old data it says since when, as not known.
 */
export function statusField(content, stale = null) {
  const said = stale ?? content;
  const tone = toneOf(said?.tone);
  return el(
    'section',
    { cls: `status all ${tone}`, attrs: { 'data-tone': tone } },
    mark(tone),
    el('div', {}, text('h1', said?.title), text('p', said?.subtitle)),
  );
}

// --- what was done ----------------------------------------------------------

/** Press a button: busy, the calls, then `done`, or the error in its place. */
async function press(ctx, key, calls, { done = () => {}, always = () => {}, failed = () => {} } = {}) {
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.changed();
  try {
    await makeCalls(ctx.hass(), calls);
    done();
  } catch (error) {
    kept.setError(key, reasonOf(error));
    failed();
  } finally {
    kept.setBusy(key, false);
    always();
    kept.changed();
  }
}

/** What dims a row: a mute not taken back, or an answer. */
function rowDone(entryId) {
  return kept.allDimmed().find((done) => done.entryId === entryId && done.entry && done.back === null) ?? null;
}

/**
 * The entries of a block with the rows that were muted or answered and are
 * no longer in the content, where they were: they do not vanish under the finger.
 */
function withKept(block, entries, content) {
  const found = list(entries).filter((entry) => entry && typeof entry.id === 'string');
  const ids = new Set(found.map((entry) => entry.id));
  const extra = new Map();
  for (const done of kept.allDimmed()) {
    if (done.block !== block || !done.entry || ids.has(done.entryId) || extra.has(done.entryId)) continue;
    // Taken back: drawn as it was until the next content says how it is.
    if (done.back !== null && done.back !== content) continue;
    extra.set(done.entryId, done);
  }
  for (const done of [...extra.values()].sort((a, b) => a.index - b.index)) {
    found.splice(Math.min(done.index, found.length), 0, done.entry);
  }
  return found;
}

export function errorLine(error) {
  if (error === null) return null;
  return el(
    'p',
    { cls: 'error', attrs: { role: 'alert', style: 'flex-basis:100%' } },
    mark('problem', true),
    text('span', error),
  );
}

/** The control of one action: its button, its question, or Saved. */
function control(action, key, place, ctx) {
  const spec = ACTIONS[action.kind];
  const { lang, words } = ctx;
  const done = kept.dimmedOf(key);
  const busy = kept.isBusy(key);
  if (done?.saved) return savedMark(words.saved);
  if (spec.ask && kept.asking() === key && !callsOf(action.undo).length) {
    const said = lang === 'de' ? spec.ask.de : spec.ask.en;
    const back = () => {
      kept.setAsking(null);
      kept.keepFocus(key);
      kept.changed();
    };
    return ask({
      ...said,
      key,
      busy,
      busyLabel: words.saving,
      onKeep: back,
      onGo: () =>
        press(ctx, key, action.calls, {
          done: () => {
            kept.setDimmed(key, { ...place, entry: null, saved: true, back: null });
            kept.keepFocus(`view:${place.entryId}`);
          },
          failed: () => kept.keepFocus(key),
          always: () => kept.setAsking(null),
        }),
    });
  }
  const undo = callsOf(action.undo);
  const undoing = Boolean(done) && done.back === null && undo.length > 0;
  return pressButton({
    label: undoing ? words.undo : spec.label[lang === 'de' ? 'de' : 'en'],
    key,
    busy,
    busyLabel: words.saving,
    icon: !undoing && spec.icon ? SYMBOLS[spec.icon] : null,
    onPress: () => {
      if (undoing) {
        press(ctx, key, undo, { done: () => kept.setDimmed(key, { ...done, back: kept.contentOf(TAB) }) });
      } else if (undo.length > 0) {
        press(ctx, key, action.calls, { done: () => kept.setDimmed(key, { ...place, undo, saved: false, back: null }) });
      } else if (spec.ask) {
        kept.setAsking(key);
        kept.keepFocus(`${key}|keep`);
        kept.changed();
      } else {
        press(ctx, key, action.calls, { done: () => kept.setDimmed(key, { ...place, saved: true, back: null }) });
      }
    },
  });
}

// Somebody who only reads gets no button that changes something, whatever the content says.
const actionsOf = (thing, ctx) => (ctx.reader ? [] : list(thing?.actions).filter(drawable));

// --- rows -------------------------------------------------------------------

function device(found, entry, place, ctx) {
  const id = typeof found?.device_id === 'string' && found.device_id ? found.device_id : null;
  const said = [
    found?.name ?? '',
    found?.room ? text('small', found.room) : null,
    ...list(found?.sentences).map((sentence) => text('small', sentence)),
  ];
  // Somebody who only reads gets no link to a page below /config.
  const head = id && !ctx.reader
    ? linkTo(`/config/devices/device/${encodeURIComponent(id)}`, { cls: 'dev', attrs: { 'data-keep': `dev:${entry.id}|${id}` } }, ...said)
    : el('div', { cls: 'dev' }, ...said);
  const keys = [];
  const controls = actionsOf(found, ctx).map((action) => {
    const key = `${entry.id}|${id ?? found?.name ?? ''}|${action.kind}`;
    keys.push(key);
    return control(action, key, { ...place, entry: null }, ctx);
  });
  const error = keys.map((key) => kept.errorOf(key)).find((found) => found !== null) ?? null;
  // Outside the link, so that the name of the link stays the same.
  const quip = typeof found?.quip === 'string' && found.quip ? text('span', found.quip, { cls: 'quip' }) : null;
  return el('li', {}, head, quip, controls.length ? el('div', { cls: 'acts' }, ...controls) : null, errorLine(error));
}

// --- the bars of a dropout problem (ADR-0014 section 6) ---------------------

export const HISTORY = 'dead_parrot/history';
// Nothing for this long while the bars load, then the grey shape.
export const BARS_SHAPE_AFTER = 1000;

/** Ask for the bars of an open entry; what comes after it was closed, or after a newer question, is dropped. */
function loadBars(entry, ctx, previous = null) {
  const connection = ctx.hass()?.connection;
  if (typeof connection?.sendMessagePromise !== 'function') return;
  const token = {};
  const current = () => kept.barsOf(entry.id)?.token === token;
  const bars = { token, sentence: entry.subtitle, state: 'loading', slow: false, data: previous?.data ?? null, error: null };
  kept.setBars(entry.id, bars);
  setTimeout(() => {
    if (!current() || bars.state !== 'loading') return;
    bars.slow = true;
    kept.changed();
  }, BARS_SHAPE_AFTER);
  const settle = (next) => {
    if (!current()) return;
    kept.setBars(entry.id, { ...bars, ...next });
    kept.changed();
  };
  Promise.resolve()
    .then(() => connection.sendMessagePromise({ type: HISTORY, device_id: entry.history, language: ctx.lang }))
    .then(
      (data) => settle({ state: 'done', data, error: null }),
      (error) => settle({ state: 'error', error: reasonOf(error) }),
    );
}

/** The bars of an open entry with `history`: asked once, and again only when its sentence changes. */
function barsOf(entry, ctx) {
  if (typeof entry.history !== 'string' || !entry.history) return null;
  const found = kept.barsOf(entry.id);
  if (!found || found.sentence !== entry.subtitle) loadBars(entry, ctx, found);
  const bars = kept.barsOf(entry.id);
  if (!bars) return null;
  if (bars.state === 'error') {
    return barsError(ctx.lang, bars.error, () => {
      loadBars(entry, ctx);
      kept.changed();
    }, `bars:${entry.id}`);
  }
  if (bars.data) return barsBlock(bars.data, ctx.lang, ctx.hass());
  return barsLoading(bars.slow);
}

function details(entry, place, ctx) {
  const devices = list(entry.devices);
  const links = new Set(devices.map((found) => `/config/devices/device/${encodeURIComponent(found?.device_id ?? '')}`));
  const path = ctx.reader ? null : internal(entry.link);
  return el(
    'div',
    { cls: 'more-in', attrs: { id: `more:${entry.id}` } },
    barsOf(entry, ctx),
    entry.text ? text('p', entry.text, { attrs: { style: 'padding:8px 0' } }) : null,
    devices.length ? el('ul', {}, ...devices.map((found) => device(found, entry, place, ctx))) : null,
    // A device entry links to its device above already.
    path && !links.has(path) ? linkTo(path, { cls: 'btn', attrs: { 'data-keep': `link:${entry.id}` } }, ctx.words.openThisIntegration) : null,
  );
}

const LOOK = Object.freeze({ now: 'problem', soon: 'notice' });

function row(entry, block, index, ctx) {
  const { words } = ctx;
  const place = { entryId: entry.id, block, index, entry };
  const done = rowDone(entry.id);
  const actions = actionsOf(entry, ctx);
  // A battery question is a question already: it has its answers and no View.
  const answers = actions.some((action) => ACTIONS[action.kind].answer);
  const open = !answers && kept.isOpen(entry.id);
  const keys = [];
  const acts = [];
  if (done?.saved) {
    acts.push(savedMark(words.saved));
  } else {
    if (!answers) {
      const view = el(
        'button',
        {
          cls: block === 'now' && index === 0 ? 'btn main' : 'btn',
          attrs: { type: 'button', 'aria-expanded': String(open), 'aria-controls': open ? `more:${entry.id}` : null, 'data-keep': `view:${entry.id}` },
        },
        words.view,
      );
      view.addEventListener('click', () => {
        kept.setOpen(entry.id, !kept.isOpen(entry.id));
        // Closed details ask for nothing, and an answer still on its way is dropped.
        if (!kept.isOpen(entry.id)) kept.setBars(entry.id, null);
        kept.changed();
      });
      acts.push(view);
    }
    for (const action of actions) {
      const key = `${entry.id}|${action.kind}`;
      keys.push(key);
      acts.push(control(action, key, place, ctx));
    }
  }
  const error = keys.map((key) => kept.errorOf(key)).find((found) => found !== null) ?? null;
  const muted = done !== null && !done.saved;
  return el(
    'div',
    { cls: done ? 'row done' : 'row', attrs: { 'data-entry': entry.id } },
    LOOK[block]
      ? mark(LOOK[block], true)
      : el('span', { cls: 'sym', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS.know, 20)),
    el(
      'div',
      { cls: 't' },
      el('span', {}, ...quipped(entry.title, entry.quip)),
      el('small', {}, muted ? text('span', words.mutedPrefix) : null, entry.subtitle ?? ''),
      answers && entry.text ? text('small', entry.text) : null,
    ),
    el('span', { cls: 'acts' }, ...acts),
    errorLine(error),
    open ? details(entry, place, ctx) : null,
  );
}

const rows = (entries, block, ctx) => entries.map((entry, index) => row(entry, block, index, ctx));

/** The content of the tab, drawn into a new element; `stale` as in ui.js staleNotice. */
export function renderOverview(content, lang, { stale = null, hass = () => null, settings = null, reader = false } = {}) {
  const empty = EMPTY_STATES.find(([state]) => state === content?.state);
  if (empty) {
    return emptyTab(content.title, content.subtitle, labels(lang)[empty[1]], reader ? null : internal(content.link));
  }
  const words = labels(lang);
  const ctx = { lang, words, hass, reader };
  const blocks = content?.blocks && typeof content.blocks === 'object' ? content.blocks : {};
  const now = withKept('now', blocks.now, content);
  const soon = withKept('soon', blocks.soon, content);
  const know = withKept('know', blocks.know, content);
  const needs =
    now.length || soon.length
      ? el(
          'section',
          { cls: 'box', attrs: { 'data-box': 'needs' } },
          el('h2', {}, text('span', words.needsYou), text('span', String(content?.needs_you ?? 0))),
          now.length ? [text('h3', words.now), rows(now, 'now', ctx)] : null,
          soon.length ? [text('h3', words.soon), rows(soon, 'soon', ctx)] : null,
        )
      : null;
  const good = know.length
    ? el('section', { cls: 'box', attrs: { 'data-box': 'know' } }, text('h2', words.know), rows(know, 'know', ctx))
    : null;
  const count = Number.isInteger(content?.muted) && content.muted > 0 ? words.mutedCount(content.muted) : null;
  // Nobody who only reads has the settings tab: the line about muted devices is no link.
  const path = reader ? null : internal(settings);
  // The area `muted` of the settings tab (its address is the tab's, and this).
  const mutedPath = path ? `${path}/muted` : null;
  const muted =
    count === null
      ? null
      : el(
          'p',
          { cls: 'all', attrs: { style: 'text-align:center' } },
          el('small', {}, mutedPath ? linkTo(mutedPath, { cls: 'more', attrs: { 'data-keep': 'muted' } }, count) : count),
        );
  return el('div', { cls: 'cols' }, statusField(content, stale), needs, good, muted);
}
