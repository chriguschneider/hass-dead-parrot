// The second view of the tab `settings`: step by step (ADR-0014 section 8,
// amendment 2027-01-02). Five steps and a summary, at the addresses
// `start-1` to `start-6`. It draws the rows of the areas again (they are built by
// setup-devices.js, groups.js, setup-seers.js and, passed in as `rows`, by
// settings.js), so a switch in a step sends the same call as in its area. What a
// step holds and where a new installation stands comes from Python
// (`content.setup`); the only calls are `set_setup` and those of the rows.
import * as kept from './state.js';
import { SYMBOLS, el, logo, mark, navigate, pressButton, reasonOf, symbol, text } from './ui.js';
import { errorLine, makeCalls, statusField } from './overview.js';
import { levelRow, levelShown } from './groups.js';
import { checkedCounts, leftOutList, radioRows, radiosOf, typeRow } from './setup-devices.js';
import { pageLine, seersBox, thisPageBox } from './setup-seers.js';

export const SET_SETUP = 'dead_parrot.set_setup';
export const STEP_COUNT = 5;
export const OVERVIEW_PART = 'overview';
export const STEP_PARTS = Object.freeze(Array.from({ length: STEP_COUNT + 1 }, (_, n) => `start-${n + 1}`));

const GO = 'setup:go';
const SETUP_SENT = 'setup';

const list = (value) => (Array.isArray(value) ? value : []);
const object = (value) => (value && typeof value === 'object' ? value : {});

/** The step of an address part (`start-3`), 1 to 6 (6 is the summary), or null. */
export function stepOfPart(part) {
  const found = /^start-([1-6])$/.exec(typeof part === 'string' ? part : '');
  return found ? Number(found[1]) : null;
}

/** Whether the installation is new and not finished: what Python says, until a content says otherwise. */
export const isPending = (ctx) => object(ctx.content.setup).pending === true && kept.sentOf(SETUP_SENT) !== 'done';

/** The step a pending installation is at, 1 to 5. */
export function pendingStep(ctx) {
  const step = object(ctx.content.setup).step;
  return Number.isInteger(step) && step >= 1 && step <= STEP_COUNT ? step : 1;
}

const stepPath = (ctx, step) => `${ctx.path}/start-${step}`;

/**
 * Call `set_setup` for the move (only while the installation is pending; after
 * that going through the steps changes nothing) and then open the address. A
 * refusal stays at the step and says so in its box.
 */
async function moveTo(ctx, to, { done = false, target = null, stay = false } = {}) {
  if (kept.isBusy(GO)) return;
  if (isPending(ctx)) {
    kept.setBusy(GO, true);
    kept.setError(GO, null);
    kept.changed();
    try {
      await makeCalls(ctx.hass(), [{ action: SET_SETUP, data: done ? { done: true } : { step: to } }]);
      if (done) kept.setSent(SETUP_SENT, 'done');
    } catch (error) {
      kept.setError(GO, reasonOf(error));
      return;
    } finally {
      kept.setBusy(GO, false);
      kept.changed();
    }
  }
  if (!stay) navigate(target ?? stepPath(ctx, to));
}

/**
 * For the views outside the steps: while a new installation is not finished,
 * they say that no message is sent, with the button that finishes it. Nothing
 * once it is finished.
 */
export function pendingNotice(ctx) {
  if (!isPending(ctx)) return null;
  const { words } = ctx;
  const finish = pressButton({
    label: words.finishSetup,
    cls: 'btn main',
    key: 'pending:finish',
    busy: kept.isBusy(GO),
    busyLabel: words.saving,
    onPress: () => moveTo(ctx, 0, { done: true, stay: true }),
  });
  return el(
    'section',
    { cls: 'status notice', attrs: { 'data-box': 'pending', 'data-tone': 'notice' } },
    mark('notice'),
    el('div', {}, text('strong', words.notYetTitle), text('p', words.notYetNote)),
    finish,
    errorLine(kept.errorOf(GO)),
  );
}

// --- the line above: the view, and how far ---------------------------------------

function ways(ctx, on, now = null) {
  const { words } = ctx;
  const entries = [
    { key: 'overview', label: words.overview, go: () => navigate(`${ctx.path}/${OVERVIEW_PART}`) },
    { key: 'steps', label: words.stepByStep, go: () => navigate(stepPath(ctx, isPending(ctx) ? pendingStep(ctx) : 1)) },
  ];
  const buttons = entries.map((entry, index) => {
    const node = el('button', {
      attrs: {
        type: 'button',
        role: 'radio',
        'aria-checked': String(index === on),
        tabindex: index === on ? '0' : '-1',
        'data-keep': `way:${entry.key}`,
      },
    }, entry.label);
    node.addEventListener('click', () => {
      if (index !== on) entry.go();
    });
    return node;
  });
  const group = el('div', { cls: 'choice', attrs: { role: 'radiogroup', 'aria-label': words.viewLabel } }, ...buttons);
  group.addEventListener('keydown', (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    if (!['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    entries[1 - on].go();
  });
  return el('div', { cls: 'ways' }, group, now === null ? null : text('small', words.stepOf(now, STEP_COUNT), { attrs: { role: 'status' } }));
}

/** How many devices with a battery have no type, by what the server says. */
export const missingTypes = (ctx) =>
  list(ctx.content.batteries).filter((item) => item && typeof item.device_id === 'string' && (typeof item.type !== 'string' || item.type === ''));

function stepsBar(ctx, now) {
  const { words } = ctx;
  // A step left out stands dashed: the types are still missing after the step went by.
  const out = now > 3 && missingTypes(ctx).length > 0 ? [3] : [];
  const items = words.stepNames.map((name, index) => {
    const n = index + 1;
    const left = out.includes(n) && n !== now;
    const done = n < now && !left;
    const inner = [el('i', {}, done ? symbol(SYMBOLS.ok, 16) : String(n)), text('b', name)];
    const node = n < now ? el('button', { attrs: { type: 'button', 'data-keep': `step:${n}` } }, ...inner) : el('span', {}, ...inner);
    if (n < now) node.addEventListener('click', () => navigate(stepPath(ctx, n)));
    return el('li', { cls: done ? 'done' : left ? 'left-out' : '', attrs: { 'aria-current': n === now ? 'step' : null } }, node);
  });
  return el('ol', { cls: 'steps', attrs: { 'aria-label': words.stepsLabel } }, ...items);
}

// --- the first start ---------------------------------------------------------------

/** The empty page of a new installation: both ways in. */
export function firstStart(ctx) {
  const { words } = ctx;
  const found = Number.isInteger(object(ctx.content.devices).checked) ? ctx.content.devices.checked : 0;
  const later = pressButton({
    label: words.doItMyself,
    key: 'first:myself',
    busy: kept.isBusy(GO),
    busyLabel: words.saving,
    onPress: () => moveTo(ctx, 0, { done: true, target: ctx.path }),
  });
  const start = pressButton({ label: words.stepByStep, cls: 'btn main', key: 'first:steps', onPress: () => navigate(stepPath(ctx, 1)) });
  return el(
    'div',
    { cls: 'gap' },
    el(
      'section',
      { cls: 'box empty', attrs: { 'data-box': 'first' } },
      logo(72),
      text('p', words.firstFound(found, STEP_COUNT)),
      text('small', words.firstLater),
      el('div', { cls: 'acts', attrs: { style: 'margin:8px 0 0' } }, start, later),
      errorLine(kept.errorOf(GO)),
    ),
  );
}

// --- the steps ---------------------------------------------------------------------

function stepButtons(ctx, step, { main = null, optional = false } = {}) {
  const { words } = ctx;
  const last = step === STEP_COUNT;
  const forward = () => (last ? moveTo(ctx, STEP_COUNT + 1, { done: true, target: stepPath(ctx, STEP_COUNT + 1) }) : moveTo(ctx, step + 1));
  const buttons = [
    pressButton({
      label: main ?? (last ? words.finish : words.next),
      cls: 'btn main',
      key: 'step:next',
      busy: kept.isBusy(GO),
      busyLabel: words.saving,
      onPress: forward,
    }),
  ];
  if (step > 1) buttons.push(pressButton({ label: words.back, key: 'step:back', onPress: () => navigate(stepPath(ctx, step - 1)) }));
  if (optional) buttons.push(pressButton({ label: words.skip, cls: 'btn plain', key: 'step:skip', onPress: forward }));
  return el('div', { cls: 'acts', attrs: { style: 'margin:16px 0 0' } }, ...buttons);
}

const title = (value) => text('h2', value, { attrs: { tabindex: '-1', 'data-keep': 'area-name' } });

function stepBox(ctx, step, ...children) {
  return el('section', { cls: 'box', attrs: { 'data-box': 'step', 'data-step': step } }, title(ctx.words.stepQuestions[step - 1]), ...children);
}

const sub = (value) => text('h3', value, { cls: 'sub' });

function stepBody(ctx, step, rows, buttons) {
  const { words } = ctx;
  const failed = errorLine(kept.errorOf(GO));
  if (step === 1) {
    const { checked, all } = checkedCounts(ctx);
    return [
      text('small', words.everySaved),
      stepBox(
        ctx,
        1,
        text('p', words.stepDevicesNote(all, all - checked)),
        leftOutList(ctx, stepPath(ctx, 1)),
        sub(words.radiosBox),
        radioRows(ctx),
        failed,
        buttons({ main: words.useDevices(checked) }),
      ),
    ];
  }
  if (step === 2) {
    const found = list(ctx.content.groups).filter((group) => group && typeof group.group_id === 'string' && group.group_id);
    return [
      stepBox(
        ctx,
        2,
        text('small', words.stepGroupsNote),
        found.length ? found.map((group) => levelRow(ctx, group)) : text('p', words.noGroups),
        text('small', words.stepGroupsLater),
        failed,
        buttons(),
      ),
    ];
  }
  if (step === 3) {
    const missing = missingTypes(ctx);
    const found = list(ctx.content.batteries).filter((item) => item && typeof item.device_id === 'string');
    return [
      stepBox(
        ctx,
        3,
        text('p', words.batteriesWhere),
        missing.length ? missing.map((item) => typeRow(ctx, item)) : text('p', found.length ? words.everyTypeEntered : words.noBatteries),
        failed,
        buttons({ optional: true }),
      ),
    ];
  }
  if (step === 4) {
    return [
      stepBox(
        ctx,
        4,
        sub(words.sendTo),
        rows.targetRows(ctx),
        rows.targetsBelow(ctx),
        sub(words.whenHow),
        rows.howRows(ctx),
        failed,
        buttons(),
      ),
    ];
  }
  return [
    seersBox(ctx, title(words.stepQuestions[4])),
    thisPageBox(ctx, { extra: [rows.humourRow(ctx)] }),
    el('div', {}, failed, buttons()),
  ];
}

// --- the summary -------------------------------------------------------------------

function summary(ctx, rows) {
  const { words, content } = ctx;
  const facts = rows.messageFacts(ctx);
  const names = facts.targets;
  const found = list(content.groups).filter((group) => group && typeof group.group_id === 'string');
  const radios = radiosOf(ctx).filter((item) => item.on === true);
  const missing = missingTypes(ctx).length;
  const areas = object(content.areas);
  const item = (symbolPath, name, line, step, out = false) => {
    const go = pressButton({ label: out ? words.catchUp : words.change, key: `change:${step}:${name}`, onPress: () => navigate(stepPath(ctx, step)) });
    return el(
      'div',
      { cls: 'row', attrs: { 'data-setting': name } },
      el('span', { cls: 'round', attrs: { 'aria-hidden': 'true' } }, symbol(symbolPath, 20)),
      el('div', { cls: 't' }, text('span', name), text('small', line)),
      el('span', { cls: 'acts' }, go),
    );
  };
  const onOff = (on) => (on ? words.on : words.off);
  const today = ctx.today
    ? pressButton({ label: words.goTo(ctx.today.name), cls: 'btn main', key: 'summary:today', onPress: () => navigate(ctx.today.path) })
    : null;
  return [
    statusField({ tone: 'ok', title: words.setUpTitle, subtitle: names.length ? words.goesTo(names.join(', ')) : words.noPhone }),
    el(
      'section',
      { cls: 'box', attrs: { 'data-box': 'set' } },
      text('h2', words.whatIsSet),
      item(SYMBOLS.devices, words.areaDevices, typeof areas.devices === 'string' ? areas.devices : '', 1),
      item(SYMBOLS.devices, words.compareSignal, radios.map((one) => words.radioNames[one.radio] ?? one.radio).join(', ') || words.none, 1),
      item(SYMBOLS.groups, words.levelCritical, found.filter((group) => levelShown(group) === 'critical').map((group) => group.name).join(', ') || words.noGroup, 2),
      item(SYMBOLS.batteries, words.areaBatteries, missing > 0 ? words.typesMissing(missing) : words.typesNone, 3, missing > 0),
      item(SYMBOLS.messages, words.sendTo, names.join(', ') || words.nobody, 4),
      item(SYMBOLS.messages, words.summaryTime, `${facts.time} · ${words.language}: ${facts.language ?? words.languageAuto}`, 4),
      item(SYMBOLS.messages, words.urgent, onOff(facts.urgent), 4),
      item(SYMBOLS.messages, words.over, onOff(facts.over), 4),
      item(SYMBOLS.muted, words.thisPage, pageLine(ctx), 5),
      el('div', { cls: 'acts', attrs: { style: 'margin:16px 0 0' } }, today),
    ),
  ];
}

/**
 * The content of a step (1 to 5) or the summary (6): the view and the bar, then
 * the box. `rows` are the builders of settings.js that this module does not import.
 */
export function stepsView(ctx, step, rows) {
  if (step > STEP_COUNT) return el('div', { cls: 'gap' }, ways(ctx, 1), stepsBar(ctx, STEP_COUNT + 1), ...summary(ctx, rows));
  const buttons = (options) => stepButtons(ctx, step, options);
  return el('div', { cls: 'gap' }, ways(ctx, 1, step), stepsBar(ctx, step), ...stepBody(ctx, step, rows, buttons));
}

/** The line above the first view: the same choice, *Overview* on. */
export const overviewWays = (ctx) => ways(ctx, 0);
