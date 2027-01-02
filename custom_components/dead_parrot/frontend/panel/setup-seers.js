// Who sees the page (ADR-0014 section 2, amendment 2027-01-02): the box *This
// page* of the first view of the settings tab and the page behind its row (the part `seers`).
// The data and the saving are two commands of Python (`dead_parrot/viewers`
// and `dead_parrot/viewers/save`, viewers.py); this only draws them. Both
// parts are exported so that another module can show them (step 6 of the series).
import * as kept from './state.js';
import { FROM, SYMBOLS, el, goBackTo, linkTo, navigate, reasonOf, savedMark, switchButton, symbol, text, wayBack } from './ui.js';
import { errorLine } from './overview.js';

export const SEERS_PART = 'seers';
export const VIEWERS = 'dead_parrot/viewers';
export const VIEWERS_SAVE = 'dead_parrot/viewers/save';

const INTEGRATION = '/config/integrations/integration/dead_parrot';
const SIDEBAR_KEY = 'seers:sidebar';
const OPEN_KEY = 'seers:open';
const seerKey = (id) => `seer:${id}`;

const list = (value) => (Array.isArray(value) ? value : []);

// Round letters: a colour per person from the colours of the page, the same one each time.
const PERSON_COLOURS = Object.freeze(['var(--accent)', 'var(--ok)', 'var(--danger)', 'var(--secondary-text-color)']);

function colourOf(name, id) {
  let sum = 0;
  for (const char of `${name}|${id}`) sum = (sum * 31 + char.codePointAt(0)) % 100003;
  return PERSON_COLOURS[sum % PERSON_COLOURS.length];
}

/** The users of an answer, with only what is drawn. */
function usersOf(data) {
  return list(data?.users)
    .filter((found) => found && typeof found.id === 'string' && found.id)
    .map((found) => ({
      id: found.id,
      name: typeof found.name === 'string' ? found.name : '',
      admin: found.admin === true,
      sees: found.sees === true,
      pending: found.pending === true,
    }));
}

/** Load who sees the page once per opening of the first view or the page; the answer is drawn when it is there. */
export function loadViewers(ctx) {
  if (kept.viewersState() !== null) return;
  const started = { status: 'loading', data: null, error: null };
  kept.setViewersState(started);
  const finish = (next) => {
    // Left meanwhile: the question is forgotten.
    if (kept.viewersState() !== started) return;
    kept.setViewersState(next);
    kept.changed();
  };
  Promise.resolve()
    .then(() => ctx.hass().connection.sendMessagePromise({ type: VIEWERS }))
    .then(
      (answer) => finish({ status: 'done', data: answer ?? {}, error: null }),
      (error) => finish({ status: 'error', data: null, error: reasonOf(error) }),
    );
}

/** Forget what was loaded: the next draw asks again. Never called while drawing, or two elements would ask each other. */
const forgetViewers = () => kept.setViewersState(null);

/**
 * Send one change and show the result in its row: busy meanwhile, Saved after,
 * a refusal leaves the old value with the reason in the same row.
 */
async function save(ctx, key, message) {
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.setSavedRow(null);
  kept.keepFocus(key);
  kept.changed();
  try {
    const answer = await ctx.hass().connection.sendMessagePromise({ type: VIEWERS_SAVE, ...message });
    kept.setViewersState({ status: 'done', data: answer ?? {}, error: null });
    kept.setSavedRow(key);
  } catch (error) {
    kept.setError(key, reasonOf(error));
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
}

/** A row: the lead, a label with a line below it, the mark Saved or the error in the same cell, and the control. */
function settingRow(ctx, { key, idName, lead = null, label, note = '', control = null, attrs = {} }) {
  return el(
    'div',
    { cls: 'row', attrs },
    lead,
    el(
      'div',
      { cls: 't' },
      text('span', label, { attrs: { id: idName } }),
      note ? text('small', note) : null,
      kept.savedRow() === key ? savedMark(ctx.words.saved) : null,
    ),
    control,
    errorLine(kept.errorOf(key)),
  );
}

/** The names of the users who are switched on, or the words *only administrators*. */
function namesOf(ctx, state) {
  if (state?.status !== 'done') return '';
  const names = usersOf(state.data)
    .filter((user) => user.sees && !user.admin)
    .map((user) => user.name || ctx.words.administrator);
  return names.length ? names.join(', ') : ctx.words.onlyAdministrators;
}

/**
 * The box *This page*: the switch for the sidebar, who sees the page (leads to
 * `seersPath`), all other options, and `extra` rows after them (the humour).
 */
export function thisPageBox(ctx, { seersPath = null, extra = [] }) {
  const { words } = ctx;
  loadViewers(ctx);
  const state = kept.viewersState();
  const loaded = state?.status === 'done';
  const sidebar = switchButton({
    on: loaded && state.data.show_in_sidebar !== false,
    busy: kept.isBusy(SIDEBAR_KEY) || !loaded,
    key: SIDEBAR_KEY,
    labelId: 'l-sidebar',
    onFlip: (wanted) => save(ctx, SIDEBAR_KEY, { show_in_sidebar: wanted }),
  });
  const who = el(
    'button',
    { cls: 'row', attrs: { type: 'button', 'data-row': 'seers', 'data-keep': OPEN_KEY } },
    el(
      'span',
      { cls: 't' },
      words.whoSees,
      text('small', namesOf(ctx, state), { attrs: { 'data-names': 'true' } }),
    ),
    el('span', { cls: 'sym', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS.go, 20)),
  );
  who.addEventListener('click', () => {
    // The page asks anew: it is only drawn, never loaded, by a draw of the first view.
    forgetViewers();
    navigate(seersPath, { state: { [FROM]: ctx.path } });
  });
  // The page cannot be loaded: the rows that need it say so.
  const failed = state?.status === 'error' ? errorLine(`${words.viewersCannotLoad} ${state.error}`) : null;
  return el(
    'section',
    { cls: 'box', attrs: { 'data-box': 'page' } },
    text('h2', words.thisPage),
    settingRow(ctx, { key: SIDEBAR_KEY, idName: 'l-sidebar', label: words.showInSidebar, control: sidebar, attrs: { 'data-field': 'sidebar' } }),
    seersPath === null ? null : who,
    failed,
    linkTo(
      INTEGRATION,
      { cls: 'row', attrs: { 'data-keep': 'other-options' } },
      el('span', { cls: 't' }, words.otherOptions, text('small', words.otherOptionsMore)),
      el('span', { cls: 'sym', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS.go, 20)),
    ),
    ...extra,
  );
}

function personRow(ctx, user) {
  const { words } = ctx;
  const key = seerKey(user.id);
  const idName = `l-${key}`;
  const lead = text('span', (user.name || '?').trim().slice(0, 1).toUpperCase() || '?', {
    cls: 'person',
    attrs: { 'aria-hidden': 'true', style: `--person:${colourOf(user.name, user.id)}` },
  });
  const note = user.admin ? words.administrator : '';
  const control = user.admin
    ? text('span', words.always, { cls: 'always' })
    : switchButton({
        on: user.sees,
        busy: kept.isBusy(key),
        key,
        labelId: idName,
        onFlip: (wanted) => save(ctx, key, { changes: [{ user_id: user.id, sees: wanted }] }),
      });
  const row = settingRow(ctx, { key, idName, lead, label: user.name || words.administrator, note, control, attrs: { 'data-user': user.id } });
  if (user.pending && !user.sees) row.append(text('small', words.seersPending, { cls: 'line' }));
  return row;
}

/** What the page is set to, in a line: the sidebar and who sees it; empty until it is loaded. */
export function pageLine(ctx) {
  loadViewers(ctx);
  const state = kept.viewersState();
  if (state?.status !== 'done') return '';
  const { words } = ctx;
  return `${state.data.show_in_sidebar === false ? words.notInSidebar : words.inSidebar}, ${namesOf(ctx, state)}`;
}

/** The box with one row per user and the sentences; `title` is its heading (the question of a step), if any. */
export function seersBox(ctx, title = null) {
  const { words } = ctx;
  loadViewers(ctx);
  const state = kept.viewersState();
  if (state?.status === 'done') {
    return el(
      'section',
      { cls: 'box', attrs: { 'data-box': 'seers' } },
      title,
      ...usersOf(state.data).map((user) => personRow(ctx, user)),
      text('p', words.seersOff, { cls: 'note', attrs: { style: 'margin-top:12px;font-size:13px' } }),
      text('p', words.seersOn, { cls: 'note', attrs: { style: 'margin-top:8px;font-size:13px' } }),
    );
  }
  if (state?.status === 'error') return el('section', { cls: 'box' }, title, errorLine(`${words.viewersCannotLoad} ${state.error}`));
  return el(
    'section',
    { cls: 'box', attrs: { 'aria-busy': 'true' } },
    title,
    text('small', words.loadingViewers),
    el('div', { cls: 'loading', attrs: { style: 'height:44px;margin-top:8px' } }),
  );
}

/** The page *Who sees the page*: the way back, one row per user, three sentences. */
export function seersPage(ctx) {
  const { words } = ctx;
  const back = () => {
    kept.keepFocus(OPEN_KEY);
    goBackTo(ctx.path);
  };
  return el('div', { cls: 'gap' }, wayBack({ label: words.back, title: words.whoSees, onBack: back }), seersBox(ctx));
}
