// The tab `settings` (ADR-0014 section 8): its areas, Messages, Groups and
// Muted, and through setup-devices.js Devices and Battery types. What each says
// comes from Python (`areas`, `messages`, `groups`, `muted`, `devices`,
// `batteries`); this only draws it, keeps what the user is doing in state.js and
// calls the actions `set_messages`, `set_page`, `unmute` and, through groups.js
// and setup-devices.js, `set_check`, `reset_check`, `set_group`, `remove_group`,
// `set_watching` and `set_battery`.
import * as kept from './state.js';
import { labels } from './texts.js';
import { FROM, SYMBOLS, el, goBackTo, jokeSheet, mark, navigate, pressButton, quipped, reasonOf, savedMark, switchButton, symbol, text, wayBack } from './ui.js';
import { errorLine, makeCalls } from './overview.js';
import { ID_PARTS as GROUP_ID_PARTS, NEW_PART, focusAfter, groupsArea, groupsPage, groupsView, leaveView, viewName } from './groups.js';
import { LEAVE_OUT_PART, batteriesArea, closeLeaveOut, devicesArea, leaveOutPage } from './setup-devices.js';
import { SEERS_PART, seersPage, thisPageBox } from './setup-seers.js';
import { OVERVIEW_PART, STEP_PARTS, firstStart, isPending, overviewWays, pendingNotice, pendingStep, stepOfPart, stepsView } from './setup-steps.js';

// The areas, in the order of the first view: key, symbol and the label of its name.
export const AREAS = Object.freeze([
  Object.freeze({ key: 'devices', icon: 'devices', name: 'areaDevices' }),
  Object.freeze({ key: 'groups', icon: 'groups', name: 'areaGroups' }),
  Object.freeze({ key: 'batteries', icon: 'batteries', name: 'areaBatteries' }),
  Object.freeze({ key: 'messages', icon: 'messages', name: 'areaMessages' }),
  Object.freeze({ key: 'muted', icon: 'muted', name: 'areaMuted' }),
]);

/** The second parts of the address of the tab: one per area, the form of a new group and the one that leaves a device out. */
export const PARTS = Object.freeze([...AREAS.map((area) => area.key), NEW_PART, LEAVE_OUT_PART, SEERS_PART, OVERVIEW_PART, ...STEP_PARTS]);

/** The second parts that carry an id: one group, and the form of a group. */
export const ID_PARTS = GROUP_ID_PARTS;

export const SET_MESSAGES = 'dead_parrot.set_messages';
export const UNMUTE = 'dead_parrot.unmute';

const LANGUAGES = Object.freeze(['auto', 'de', 'en']);
const LANGUAGE_NAMES = Object.freeze({ auto: null, de: 'Deutsch', en: 'English' });

// The fields of `set_messages` by the key of their row.
const FIELDS = Object.freeze({
  targets: 'targets',
  time: 'summary_time',
  urgent: 'urgent_breaks_through',
  over: 'say_when_over',
  language: 'language',
});

const list = (value) => (Array.isArray(value) ? value : []);
const object = (value) => (value && typeof value === 'object' ? value : {});

const fieldKey = (field) => `field:${field}`;

// --- what is shown: the server's value, or what was saved and not yet confirmed ---

function shown(ctx, field) {
  const sent = kept.sentOf(field);
  return sent === undefined ? object(ctx.content.messages)[FIELDS[field]] : sent;
}

const shownTime = (ctx) => {
  const draft = kept.draft(fieldKey('time'));
  return draft ?? String(shown(ctx, 'time') ?? '').slice(0, 5);
};

/** The targets that are on: what was just saved, else what the server says. */
function ticked(ctx) {
  const sent = kept.sentOf('targets');
  if (sent !== undefined) return sent;
  return list(object(ctx.content.messages).targets)
    .filter((target) => target?.chosen)
    .map((target) => String(target.target));
}

// --- saving -----------------------------------------------------------------

/**
 * Call `set_messages` with the one field and show the result in its row: the
 * control is busy meanwhile, Saved stands in the row after, and a refusal
 * leaves the old value with the error in the row.
 */
async function saveField(ctx, field, value, { done = () => {}, failed = () => {} } = {}) {
  const key = fieldKey(field);
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.setSavedRow(null);
  kept.changed();
  try {
    await makeCalls(ctx.hass(), [{ action: SET_MESSAGES, data: { [FIELDS[field]]: value } }]);
    kept.setSent(field, value);
    kept.setSavedRow(key);
    done();
  } catch (error) {
    kept.setError(key, reasonOf(error));
    failed();
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
}

// --- the rows -----------------------------------------------------------------

/** A row with a label and a line below it; the mark Saved or the error is in the same cell. */
function cell(ctx, field, idName, label, more) {
  const key = fieldKey(field);
  return el(
    'div',
    { cls: 't' },
    text('span', label, { attrs: { id: idName } }),
    text('small', more),
    kept.savedRow() === key ? savedMark(ctx.words.saved) : null,
  );
}

function switchRow(ctx, field, label, more) {
  const key = fieldKey(field);
  const idName = `l-${field}`;
  const on = shown(ctx, field) === true;
  const busy = kept.isBusy(key);
  const node = el('button', {
    cls: 'switch',
    attrs: {
      type: 'button',
      role: 'switch',
      'aria-checked': String(on),
      'aria-labelledby': idName,
      'aria-disabled': busy ? 'true' : null,
      'data-keep': key,
    },
  });
  node.addEventListener('click', () => {
    if (node.getAttribute('aria-disabled') === 'true') return;
    saveField(ctx, field, !on);
  });
  return el('div', { cls: 'row', attrs: { 'data-field': field } }, cell(ctx, field, idName, label, more), node, errorLine(kept.errorOf(key)));
}

function timeRow(ctx) {
  const key = fieldKey('time');
  const busy = kept.isBusy(key);
  const input = el('input', {
    cls: 'time',
    attrs: { type: 'time', id: 'in-time', 'data-keep': key, 'data-hold': 'true','aria-disabled': busy ? 'true' : null, readonly: busy ? 'true' : null },
  });
  input.value = shownTime(ctx);
  // Text not yet saved stays in the module: a new element gets it back.
  input.addEventListener('input', () => kept.setDraft(key, input.value));
  input.addEventListener('change', () => {
    const value = input.value;
    if (!value) {
      kept.setDraft(key, null);
      kept.changed();
      return;
    }
    const forget = () => kept.setDraft(key, null);
    saveField(ctx, 'time', value, { done: forget, failed: forget });
  });
  const label = el(
    'div',
    { cls: 't' },
    text('label', ctx.words.summaryTime, { attrs: { for: 'in-time' } }),
    text('small', ctx.words.summaryTimeMore),
    kept.savedRow() === key ? savedMark(ctx.words.saved) : null,
  );
  return el('div', { cls: 'row', attrs: { 'data-field': 'time' } }, label, input, errorLine(kept.errorOf(key)));
}

function languageRow(ctx) {
  const key = fieldKey('language');
  const busy = kept.isBusy(key);
  const current = LANGUAGES.includes(shown(ctx, 'language')) ? shown(ctx, 'language') : 'auto';
  const pick = (value) => {
    if (busy || value === current) return;
    kept.keepFocus(`lang:${value}`);
    saveField(ctx, 'language', value);
  };
  const buttons = LANGUAGES.map((value) => {
    const node = el(
      'button',
      {
        attrs: {
          type: 'button',
          role: 'radio',
          'aria-checked': String(value === current),
          'aria-disabled': busy ? 'true' : null,
          tabindex: value === current ? '0' : '-1',
          'data-keep': `lang:${value}`,
        },
      },
      LANGUAGE_NAMES[value] ?? ctx.words.languageAuto,
    );
    node.addEventListener('click', () => pick(value));
    return node;
  });
  const group = el('div', { cls: 'choice', attrs: { role: 'radiogroup', 'aria-labelledby': 'l-language' } }, ...buttons);
  group.addEventListener('keydown', (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const at = LANGUAGES.indexOf(current);
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    pick(LANGUAGES[(at + step + LANGUAGES.length) % LANGUAGES.length]);
  });
  return el(
    'div',
    { cls: 'row', attrs: { 'data-field': 'language' } },
    cell(ctx, 'language', 'l-language', ctx.words.language, ctx.words.languageMore),
    group,
    errorLine(kept.errorOf(key)),
  );
}

// --- the areas ----------------------------------------------------------------

/** Send to: one switch per target; each sends the full list of the targets that are on. */
function targetRows(ctx) {
  const { words } = ctx;
  const key = fieldKey('targets');
  const offered = list(object(ctx.content.messages).targets).filter((target) => target && typeof target.target === 'string');
  const on = new Set(ticked(ctx));
  const rows = offered.map((target, index) => {
    const id = `l-target-${index}`;
    const node = switchButton({
      on: on.has(target.target),
      busy: kept.isBusy(key),
      key: `target:${target.target}`,
      labelId: id,
      onFlip: (wanted) => {
        const next = offered.map((one) => one.target).filter((one) => (one === target.target ? wanted : on.has(one)));
        saveField(ctx, 'targets', next);
      },
    });
    return el('div', { cls: 'row', attrs: { 'data-target': target.target } }, el('div', { cls: 't' }, text('span', target.name ?? target.target, { attrs: { id } })), node);
  });
  return [
    offered.length ? rows : text('p', words.noTargets),
    offered.length && on.size === 0 ? text('small', words.noPhone, { attrs: { style: 'display:block;padding:8px 0' } }) : null,
  ];
}

/** The line below the targets: Saved, or why it was refused. */
function targetsBelow(ctx) {
  const key = fieldKey('targets');
  return el('div', { attrs: { style: 'padding-top:8px' } }, kept.savedRow() === key ? savedMark(ctx.words.saved) : null, errorLine(kept.errorOf(key)));
}

function targetsBox(ctx) {
  return el(
    'div',
    {},
    el('section', { cls: 'box', attrs: { 'data-box': 'targets' } }, text('h2', ctx.words.sendTo), targetRows(ctx)),
    targetsBelow(ctx),
  );
}

/** When and how: the time, the two switches and the language. */
function howRows(ctx) {
  const { words } = ctx;
  return [timeRow(ctx), switchRow(ctx, 'urgent', words.urgent, words.urgentMore), switchRow(ctx, 'over', words.over, words.overMore), languageRow(ctx)];
}

function messagesArea(ctx) {
  const { words } = ctx;
  return el('div', { cls: 'cols' }, targetsBox(ctx), el('section', { cls: 'box', attrs: { 'data-box': 'how' } }, text('h2', words.whenHow), howRows(ctx)));
}

// --- muted --------------------------------------------------------------------

const muteKey = (found) => `unmute:${found.device_id ?? ''}|${found.check ?? ''}`;

/** The end of a mute as the user's Home Assistant writes dates; no end says so. */
export function untilText(until, hass, words) {
  const at = typeof until === 'string' ? new Date(until) : null;
  if (at === null || Number.isNaN(at.getTime())) return words.noEnd;
  const locale = hass?.locale ?? {};
  const options = { dateStyle: 'medium', timeStyle: 'short' };
  if (locale.time_format === '12') options.hour12 = true;
  else if (locale.time_format === '24') options.hourCycle = 'h23';
  if (locale.time_zone === 'server' && hass?.config?.time_zone) options.timeZone = hass.config.time_zone;
  let said;
  try {
    said = new Intl.DateTimeFormat(locale.time_format === 'system' ? undefined : locale.language, options).format(at);
  } catch {
    said = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(at);
  }
  return words.until(said);
}

/** The mutes of the content, and the ones just taken back that stay where they were. */
function withTakenBack(found) {
  const mutes = list(found).filter((item) => item && typeof item === 'object');
  const keys = new Set(mutes.map(muteKey));
  const extra = [];
  for (const [key, done] of kept.dimmedEntries()) {
    if (key.startsWith('unmute:') && done.item && !keys.has(key)) extra.push(done);
  }
  for (const done of extra.sort((a, b) => a.index - b.index)) {
    mutes.splice(Math.min(done.index, mutes.length), 0, done.item);
  }
  return mutes;
}

function muteRow(found, index, ctx) {
  const { words } = ctx;
  const key = muteKey(found);
  const done = kept.dimmedOf(key);
  const busy = kept.isBusy(key);
  const whose = [found.name, found.room].filter((part) => typeof part === 'string' && part).join(' · ');
  const about = typeof found.about === 'string' ? found.about : '';
  const until = untilText(found.until, ctx.hass(), words);
  const data = {};
  if (typeof found.device_id === 'string' && found.device_id) data.device_id = found.device_id;
  if (typeof found.check === 'string' && found.check) data.check = found.check;
  const button = done
    ? savedMark(words.saved)
    : pressButton({
        label: words.reportAgain,
        key,
        busy,
        busyLabel: words.saving,
        onPress: async () => {
          if (kept.isBusy(key)) return;
          kept.setBusy(key, true);
          kept.setError(key, null);
          kept.changed();
          try {
            await makeCalls(ctx.hass(), [{ action: UNMUTE, data }]);
            kept.setDimmed(key, { item: found, index, saved: true });
            kept.keepFocus('area-name');
          } catch (error) {
            kept.setError(key, reasonOf(error));
          } finally {
            kept.setBusy(key, false);
            kept.changed();
          }
        },
      });
  return el(
    'div',
    { cls: done ? 'row done' : 'row', attrs: { 'data-mute': key } },
    el('div', { cls: 't' }, el('span', {}, ...quipped(whose || about, found.quip)), text('small', whose ? `${about} · ${until}` : until)),
    done ? button : el('span', { cls: 'acts' }, button),
    errorLine(kept.errorOf(key)),
  );
}

function mutedArea(ctx) {
  const mutes = withTakenBack(ctx.content.muted);
  return el(
    'section',
    { cls: 'box', attrs: { 'data-box': 'muted' } },
    mutes.length ? mutes.map((found, index) => muteRow(found, index, ctx)) : text('p', ctx.words.nothingMuted),
  );
}

// --- the switch "no humour" (ADR-0014 section 10) ---------------------------

export const SET_PAGE = 'dead_parrot.set_page';
const PLAIN = 'plain';
const reducedMotion = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

/** The switch as shown: what is on its way, else what was saved, else what the server says. */
function plainShown(ctx) {
  const pending = kept.jokePending();
  if (pending !== null) return pending;
  const sent = kept.sentOf(PLAIN);
  return (sent === undefined ? object(ctx.content.page).plain : sent) === true;
}

async function savePlain(ctx, wanted) {
  const key = fieldKey(PLAIN);
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.setSavedRow(null);
  kept.setJokePending(wanted);
  // The laugh starts with the press: the action is sent at once, not after it.
  if (wanted && !reducedMotion()) kept.startLaugh();
  else kept.stopLaugh();
  kept.changed();
  try {
    await makeCalls(ctx.hass(), [{ action: SET_PAGE, data: { plain: wanted } }]);
    kept.setSent(PLAIN, wanted);
    kept.setSavedRow(key);
  } catch (error) {
    kept.stopLaugh();
    kept.setError(key, reasonOf(error));
  } finally {
    kept.setJokePending(null);
    kept.setBusy(key, false);
    kept.changed();
  }
}

function humourRow(ctx) {
  const { words } = ctx;
  const key = fieldKey(PLAIN);
  const on = plainShown(ctx);
  const busy = kept.isBusy(key);
  const sheetState = on ? (kept.jokeLaughing() ? 'laughing' : 'locked') : 'open';
  const saved = kept.savedRow() === key;
  const node = el('button', {
    cls: 'switch',
    attrs: {
      type: 'button',
      role: 'switch',
      'aria-checked': String(on),
      'aria-labelledby': `l-${PLAIN}`,
      'aria-disabled': busy ? 'true' : null,
      'data-keep': key,
    },
  });
  node.addEventListener('click', () => {
    if (node.getAttribute('aria-disabled') === 'true') return;
    savePlain(ctx, !on);
  });
  // The answer stands below the row ("The line below"); the text below the name stays.
  const answer = saved ? text('small', on ? words.noHumourOn : words.noHumourOff, { cls: 'line', attrs: { role: 'status' } }) : null;
  return el(
    'div',
    { cls: 'row', attrs: { 'data-field': PLAIN } },
    jokeSheet(sheetState),
    el('div', { cls: 't' }, text('span', words.noHumour, { attrs: { id: `l-${PLAIN}` } }), text('small', words.noHumourMore)),
    node,
    errorLine(kept.errorOf(key)),
    answer,
  );
}

// --- the first view -------------------------------------------------------------

function firstView(ctx) {
  const { words, content } = ctx;
  const areas = object(content.areas);
  const rows = AREAS.map((area) => {
    const node = el(
      'button',
      { cls: 'row', attrs: { type: 'button', 'data-area': area.key, 'data-keep': `area:${area.key}` } },
      el('span', { cls: 'round', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS[area.icon], 20)),
      el('span', { cls: 't' }, words[area.name], text('small', typeof areas[area.key] === 'string' ? areas[area.key] : '')),
      el('span', { cls: 'sym', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS.go, 20)),
    );
    node.addEventListener('click', () => navigate(`${ctx.path}/${area.key}`, { state: { [FROM]: ctx.path } }));
    return node;
  });
  return el(
    'div',
    { cls: 'gap' },
    overviewWays(ctx),
    pendingNotice(ctx),
    el(
      'div',
      { cls: 'cols' },
      el('section', { cls: 'box', attrs: { 'data-box': 'areas' } }, text('h2', words.areas), rows),
      thisPageBox(ctx, { seersPath: `${ctx.path}/${SEERS_PART}`, extra: [humourRow(ctx)] }),
    ),
  );
}

// --- what step by step draws again ------------------------------------------------

/** What the summary says about the messages: as shown, what was just saved or what the server says. */
function messageFacts(ctx) {
  const offered = list(object(ctx.content.messages).targets).filter((target) => target && typeof target.target === 'string');
  const on = new Set(ticked(ctx));
  const language = shown(ctx, 'language');
  return {
    targets: offered.filter((target) => on.has(target.target)).map((target) => target.name ?? target.target),
    time: shownTime(ctx),
    language: LANGUAGE_NAMES[language] ?? null,
    urgent: shown(ctx, 'urgent') === true,
    over: shown(ctx, 'over') === true,
  };
}

const STEP_ROWS = Object.freeze({ targetRows, targetsBelow, howRows, humourRow, messageFacts });

/** An area over the full page: the way back and its name, then its content. */
function areaView(area, ctx) {
  const { words } = ctx;
  const back = () => {
    kept.keepFocus(`area:${area.key}`);
    goBackTo(ctx.path);
  };
  return el(
    'div',
    { cls: 'gap' },
    wayBack({ label: words.back, title: words[area.name], onBack: back }),
    area.key === 'messages' ? pendingNotice(ctx) : null,
    { devices: devicesArea, groups: groupsArea, batteries: batteriesArea, messages: messagesArea, muted: mutedArea }[area.key](ctx),
  );
}

/** The content of the tab, drawn into a new element. `part` is the area of the address, or null. */
export function renderSettings(content, lang, { settings = null, part = null, hass = () => null, today = null } = {}) {
  const words = labels(lang);
  const ctx = { lang, words, hass, content: object(content), path: settings ?? '', today };
  // Step by step: at its own address, or, while a new installation is not finished, at the address of the tab.
  const pending = part === null && isPending(ctx);
  const wizard = stepOfPart(part) ?? (pending && pendingStep(ctx) > 1 ? pendingStep(ctx) : null);
  const first = pending && wizard === null;
  const sub = groupsView(part);
  const leaveOut = part === LEAVE_OUT_PART;
  const seers = part === SEERS_PART;
  const area = AREAS.find((found) => found.key === (sub ? 'groups' : leaveOut ? 'devices' : part)) ?? null;
  const open = area?.key ?? null;
  const before = kept.areaDrawn();
  // The page of who sees the page stands directly below the first view: no area.
  const view = seers ? SEERS_PART : wizard !== null ? `start-${wizard}` : first ? 'first' : area === null ? null : area.key === 'groups' ? viewName(sub) : leaveOut ? LEAVE_OUT_PART : area.key;
  const viewBefore = kept.viewDrawn();
  if (before !== open) {
    // What was done in an area lasts until it is left; the focus goes to the
    // name of the area on the way in and to its row on the way back.
    kept.leave();
    kept.setAreaDrawn(open);
    if (open !== null) kept.keepFocus('area-name');
    else if (typeof before === 'string') kept.keepFocus(`area:${before}`);
  }
  if (viewBefore !== view) {
    kept.setViewDrawn(view);
    // A form that is left forgets what was typed in it.
    leaveView(viewBefore);
    if (viewBefore === LEAVE_OUT_PART) closeLeaveOut();
    if (wizard !== null) kept.keepFocus('area-name');
    else if (open === null && seers) kept.keepFocus('area-name');
    else if (open === null && viewBefore === SEERS_PART) kept.keepFocus('seers:open');
    if (before === open && open === 'groups') {
      const focus = focusAfter(viewBefore, view);
      if (focus !== undefined) kept.keepFocus(focus);
    } else if (before === open && open === 'devices') {
      // The form is the page above the area: the focus goes to its name, and back to its button.
      kept.keepFocus(leaveOut ? 'area-name' : 'leaveout:add');
    }
  }
  if (wizard !== null) return stepsView(ctx, wizard, STEP_ROWS);
  if (first) return firstStart(ctx);
  if (sub && sub.kind !== 'list') return groupsPage(ctx, sub);
  if (leaveOut) return leaveOutPage(ctx);
  if (seers) return seersPage(ctx);
  return area ? areaView(area, ctx) : firstView(ctx);
}
