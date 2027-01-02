// The areas Devices and Battery types of the tab `settings` (ADR-0014 sections
// 8 and 9) and the form that leaves a device out. What they say comes from
// Python (`devices`, `batteries`, `battery_types`); this draws it, keeps what
// the user is doing in state.js and calls `set_watching` and `set_battery`.
// The functions that draw a box or a row are exported: step by step shows the
// same rows.
import * as kept from './state.js';
import { FROM, SYMBOLS, el, goBackTo, goOn, mark, pressButton, reasonOf, savedMark, switchButton, symbol, text, wayBack } from './ui.js';
import { errorLine, makeCalls } from './overview.js';
import { loadDevices } from './groups.js';

export const SET_WATCHING = 'dead_parrot.set_watching';
export const SET_BATTERY = 'dead_parrot.set_battery';
export const DEVICES_PART = 'devices';
export const BATTERIES_PART = 'batteries';
export const LEAVE_OUT_PART = 'leaveout';

// From this many devices the form has a search field.
const SEARCH_FROM = 10;
const LEFT_OUT = 'left_out';
// The order and the symbols of the radios in the shared design; others follow.
const RADIOS = Object.freeze({ zigbee: 'link-variant', wifi: 'web', bluetooth: 'radar', zwave: 'home' });
const PICKS = 'leaveout:picks';
const SEARCH = 'leaveout:search';
const FORM = 'form:leaveout';
const ADD = 'leaveout:add';

const list = (value) => (Array.isArray(value) ? value : []);
const object = (value) => (value && typeof value === 'object' ? value : {});
const named = (found) => found && typeof found.device_id === 'string' && found.device_id;
const textOf = (value) => (typeof value === 'string' ? value : '');

export const devicesPath = (ctx) => `${ctx.path}/${DEVICES_PART}`;
export const leaveOutPath = (ctx) => `${ctx.path}/${LEAVE_OUT_PART}`;

/**
 * Call one action for a control and show the result below its box: the control
 * is busy meanwhile, the error stands in the box, and `saved` (a box, or null
 * for none) says Saved after. True when it went through.
 */
async function run(ctx, { busyKey, box, call, saved = box, done = () => {} }) {
  if (kept.isBusy(busyKey)) return false;
  kept.setBusy(busyKey, true);
  kept.setError(box, null);
  kept.setSavedRow(null);
  kept.changed();
  try {
    await makeCalls(ctx.hass(), [call]);
    done();
    kept.setSavedRow(saved);
    return true;
  } catch (error) {
    kept.setError(box, reasonOf(error));
    return false;
  } finally {
    kept.setBusy(busyKey, false);
    kept.changed();
  }
}

/** The line below a box: Saved, or why it was refused. */
export const belowBox = (ctx, box) =>
  el('div', { attrs: { style: 'padding-top:8px' } }, kept.savedRow() === box ? savedMark(ctx.words.saved) : null, errorLine(kept.errorOf(box)));

const small = (value) => text('small', value, { attrs: { style: 'display:block;padding:8px 0' } });

// --- Devices: what is checked and what is left out -----------------------------

/** The devices left out as shown: those of the content, those just left out, and those just taken back. */
function leftOutRows(ctx) {
  const found = object(ctx.content.devices);
  const fromContent = list(found.left_out).filter(named);
  const ids = new Set(fromContent.map((item) => item.device_id));
  const rows = [...fromContent, ...list(kept.sentOf(LEFT_OUT)).filter((item) => named(item) && !ids.has(item.device_id))];
  // A device taken back stays where it was, dimmed, until the area is left.
  const extra = [];
  for (const [key, done] of kept.dimmedEntries()) {
    if (key.startsWith('back:') && done.item && !rows.some((item) => item.device_id === done.item.device_id)) extra.push(done);
  }
  for (const done of extra.sort((a, b) => a.index - b.index)) rows.splice(Math.min(done.index, rows.length), 0, done.item);
  return rows;
}

const backKey = (id) => `back:${id}`;

function leftOutRow(ctx, found, index) {
  const { words } = ctx;
  const id = found.device_id;
  const key = backKey(id);
  const done = kept.dimmedOf(key);
  const room = textOf(found.room);
  const button = done
    ? savedMark(words.saved)
    : pressButton({
        label: words.checkAgain,
        key,
        busy: kept.isBusy(key),
        busyLabel: words.saving,
        onPress: async () => {
          const went = await run(ctx, {
            busyKey: key,
            box: 'out',
            saved: null,
            call: { action: SET_WATCHING, data: { check_again: [id] } },
            done: () => kept.setDimmed(key, { item: found, index, saved: true }),
          });
          if (went) kept.keepFocus('area-name');
        },
      });
  return el(
    'div',
    { cls: done ? 'row pale done' : 'row pale', attrs: { 'data-device': id } },
    mark('unknown', true),
    el('div', { cls: 't' }, text('span', textOf(found.name)), room ? text('small', room) : null),
    done ? button : el('span', { cls: 'acts' }, button),
  );
}

/** How many devices are checked and how many there are, as shown. */
export function checkedCounts(ctx) {
  const found = object(ctx.content.devices);
  const rows = leftOutRows(ctx);
  const all = (Number.isInteger(found.checked) ? found.checked : 0) + list(found.left_out).filter(named).length;
  return { rows, all, checked: all - rows.filter((item) => !kept.isDimmed(backKey(item.device_id))).length };
}

/** The devices left out with *Check again*, and the button that leaves one out; `from` is the page that Back leads to. */
export function leftOutList(ctx, from = devicesPath(ctx)) {
  const { words } = ctx;
  const { rows } = checkedCounts(ctx);
  const add = pressButton({
    label: words.leaveOut,
    cls: 'btn plain',
    key: ADD,
    icon: SYMBOLS.plus,
    onPress: () => goOn(leaveOutPath(ctx), from),
  });
  return [
    text('h3', words.notChecked),
    rows.length ? rows.map((item, index) => leftOutRow(ctx, item, index)) : text('p', words.nothingLeftOut),
    el('div', { cls: 'acts', attrs: { style: 'margin-top:8px' } }, add),
  ];
}

/** The box Checked: how many, and the devices left out with *Check again*. */
export function checkedBox(ctx) {
  const { words } = ctx;
  const { all, checked } = checkedCounts(ctx);
  return el(
    'div',
    {},
    el(
      'section',
      { cls: 'box', attrs: { 'data-box': 'checked' } },
      text('h2', words.checkedBox),
      text('p', words.checkedOf(checked, all)),
      leftOutList(ctx),
      small(words.notWatchedAnyway),
    ),
    belowBox(ctx, 'out'),
  );
}

/** The radios of the content, in the order they are shown. */
export function radiosOf(ctx) {
  const order = Object.keys(RADIOS);
  const place = (item) => (order.includes(item.radio) ? order.indexOf(item.radio) : order.length);
  return list(object(ctx.content.devices).radios)
    .filter((item) => item && typeof item.radio === 'string')
    .sort((a, b) => place(a) - place(b));
}

/** The rows of the radios: one switch each; every switch sends the full list of those that stay on. */
export function radioRows(ctx) {
  const { words } = ctx;
  const radios = radiosOf(ctx);
  const key = (radio) => `radio:${radio}`;
  const on = (item) => (kept.sentOf(key(item.radio)) ?? item.on) === true;
  return radios.map((item) => {
    const id = `l-radio-${item.radio}`;
    const busy = kept.isBusy(key(item.radio));
    const name = words.radioNames[item.radio] ?? item.radio;
    const node = switchButton({
      on: on(item),
      busy,
      key: key(item.radio),
      labelId: id,
      onFlip: (wanted) =>
        run(ctx, {
          busyKey: key(item.radio),
          box: 'radios',
          // In the order the server gives them, whatever the order shown.
          call: {
            action: SET_WATCHING,
            data: {
              radios: list(object(ctx.content.devices).radios)
                .filter((one) => typeof one?.radio === 'string' && (one.radio === item.radio ? wanted : on(one)))
                .map((one) => one.radio),
            },
          },
          done: () => kept.setSent(key(item.radio), wanted),
        }),
    });
    const icon = RADIOS[item.radio] && el('span', { cls: 'round', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS[RADIOS[item.radio]], 20));
    return el(
      'div',
      { cls: 'row setting', attrs: { 'data-radio': item.radio } },
      icon || null,
      el('div', { cls: 't' }, text('span', name, { attrs: { id } })),
      el('span', { cls: 'control' }, node),
    );
  });
}

/** The box of the radios. */
export function radiosBox(ctx) {
  const { words } = ctx;
  return el(
    'div',
    {},
    el('section', { cls: 'box', attrs: { 'data-box': 'radios' } }, text('h2', words.radiosBox), radioRows(ctx), small(words.radiosNote)),
    belowBox(ctx, 'radios'),
  );
}

export const devicesArea = (ctx) => el('div', { cls: 'cols' }, checkedBox(ctx), radiosBox(ctx));

// --- Leave a device out: a form, nothing is sent before Save -------------------

const picked = () => {
  const draft = kept.draft(PICKS);
  if (draft === null) return new Set();
  try {
    const found = JSON.parse(draft);
    return new Set(Array.isArray(found) ? found.map(String) : []);
  } catch {
    return new Set();
  }
};

/** What was typed or ticked in the form is forgotten, and the devices with it. */
export function closeLeaveOut(focus) {
  kept.setDraft(PICKS, null);
  kept.setDraft(SEARCH, null);
  kept.setError(FORM, null);
  kept.setDevicesState(null);
  if (focus !== undefined) kept.keepFocus(focus);
}

/** Where the form leads back to: the step it was opened from, else the area. */
function backPath(ctx) {
  const from = history.state?.[FROM];
  return typeof from === 'string' && from.startsWith(`${ctx.path}/start-`) ? from : devicesPath(ctx);
}

async function submit(ctx, state) {
  const chosen = picked();
  const items = state.list.filter((found) => chosen.has(found.device_id));
  if (items.length === 0) return;
  const went = await run(ctx, {
    busyKey: FORM,
    box: FORM,
    saved: 'out',
    call: { action: SET_WATCHING, data: { leave_out: items.map((found) => found.device_id) } },
    done: () => kept.setSent(LEFT_OUT, items.map(({ device_id, name, room }) => ({ device_id, name, room }))),
  });
  if (!went) {
    kept.keepFocus(`${FORM}:save`);
    return;
  }
  closeLeaveOut(ADD);
  goBackTo(backPath(ctx));
}

function leaveOutForm(ctx) {
  const { words } = ctx;
  loadDevices(ctx);
  const state = kept.devicesState();
  const busy = kept.isBusy(FORM);
  const cancel = () => {
    closeLeaveOut(ADD);
    goBackTo(backPath(ctx));
  };
  let body;
  const save = pressButton({
    label: words.save,
    cls: 'btn main',
    key: `${FORM}:save`,
    busy,
    busyLabel: words.saving,
    attrs: { 'aria-disabled': busy || picked().size === 0 ? 'true' : null },
    onPress: () => submit(ctx, state),
  });
  if (state?.status === 'done' && state.list.filter(named).length > 0) {
    const chosen = picked();
    const count = text('small', words.chosenCount(chosen.size), { attrs: { role: 'status' } });
    const rows = state.list.filter(named).map((found) => {
      const input = el('input', { attrs: { type: 'checkbox', value: found.device_id, 'data-keep': `${FORM}:device:${found.device_id}`, 'data-hold': 'true' } });
      input.checked = chosen.has(found.device_id);
      input.addEventListener('change', () => {
        if (input.checked) chosen.add(found.device_id);
        else chosen.delete(found.device_id);
        kept.setDraft(PICKS, chosen.size ? JSON.stringify([...chosen]) : null);
        count.textContent = words.chosenCount(chosen.size);
        if (chosen.size === 0) save.setAttribute('aria-disabled', 'true');
        else save.removeAttribute('aria-disabled');
      });
      const room = textOf(found.room);
      return {
        node: el('label', { cls: 'check', attrs: { 'data-device': found.device_id } }, input, el('span', {}, text('span', textOf(found.name)), room ? text('small', room) : null)),
        haystack: `${textOf(found.name)}\n${room}`.toLowerCase(),
      };
    });
    const none = text('p', words.noMatch, { attrs: { hidden: 'true', style: 'padding:8px 0' } });
    const pick = el('div', { cls: 'pick', attrs: { role: 'group', 'aria-label': words.groupDevices, id: 'f-leaveout-devices' } }, ...rows.map((row) => row.node), none);
    const filter = (query) => {
      const wanted = query.trim().toLowerCase();
      let shown = 0;
      for (const row of rows) {
        const hit = wanted === '' || row.haystack.includes(wanted);
        row.node.hidden = !hit;
        if (hit) shown += 1;
      }
      none.hidden = shown > 0;
    };
    let search = null;
    if (rows.length > SEARCH_FROM) {
      search = el('input', {
        attrs: { type: 'search', id: 'f-leaveout-search', autocomplete: 'off', 'data-keep': SEARCH, 'data-hold': 'true', 'aria-controls': 'f-leaveout-devices' },
      });
      search.value = kept.draft(SEARCH) ?? '';
      filter(search.value);
      search.addEventListener('input', () => {
        kept.setDraft(SEARCH, search.value);
        filter(search.value);
      });
    }
    body = [search ? el('label', { cls: 'field' }, text('span', words.searchDevices), search) : null, count, pick];
  } else if (state?.status === 'error') {
    body = [errorLine(`${words.devicesCannotLoad} ${state.error}`)];
  } else if (state?.status === 'done') {
    body = [text('p', words.noDevicesToChoose)];
  } else {
    body = [el('div', { attrs: { 'aria-busy': 'true' } }, text('small', words.loadingDevices), el('div', { cls: 'loading', attrs: { style: 'height:44px;margin-top:8px' } }))];
  }
  const form = el(
    'div',
    { cls: 'more-in', attrs: { role: 'group', 'aria-label': words.leaveOut, 'data-form': 'leaveout' } },
    small(words.leaveOutNote),
    ...body,
    el('div', { cls: 'acts', attrs: { style: 'margin-top:8px' } }, pressButton({ label: words.cancel, key: `${FORM}:cancel`, onPress: cancel }), save),
    errorLine(kept.errorOf(FORM)),
  );
  form.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || kept.isBusy(FORM)) return;
    event.preventDefault();
    event.stopPropagation();
    cancel();
  });
  return { form, cancel };
}

/** The page of the form: the way back, then the form. */
export function leaveOutPage(ctx) {
  const { words } = ctx;
  const { form, cancel } = leaveOutForm(ctx);
  return el('div', { cls: 'gap' }, wayBack({ label: words.back, title: words.leaveOut, onBack: cancel }), el('section', { cls: 'box' }, form));
}

// --- Battery types -----------------------------------------------------------------

const typeKey = (id) => `type:${id}`;

/** The type as shown: what was just chosen, else what the server says. */
function typeShown(item) {
  const sent = kept.sentOf(typeKey(item.device_id));
  return sent === undefined ? (typeof item.type === 'string' ? item.type : '') : sent;
}

/** One device with a battery: its name, room and pieces, and the list of types. */
export function typeRow(ctx, item) {
  const { words } = ctx;
  const id = item.device_id;
  const key = typeKey(id);
  const busy = kept.isBusy(key);
  const current = typeShown(item);
  const offered = list(ctx.content.battery_types).filter((type) => typeof type === 'string' && type);
  const options = [];
  // Not entered: where the type was entered by hand, or is missing.
  if (item.source === null || item.source === undefined || current === '') options.push(['', words.notEntered]);
  options.push(...offered.map((type) => [type, type]));
  if (current !== '' && !offered.includes(current)) options.push([current, current]);
  const node = el(
    'select',
    { attrs: { id: `f-type-${id}`, 'aria-label': textOf(item.name) || words.batteryType, 'aria-disabled': busy ? 'true' : null, 'data-keep': key } },
    ...options.map(([value, label]) => {
      const option = el('option', { attrs: { value } }, label);
      option.selected = value === current;
      return option;
    }),
  );
  node.value = current;
  node.addEventListener('change', () => {
    // A native select cannot be stopped from changing: the old value comes back.
    if (kept.isBusy(key)) {
      node.value = current;
      return;
    }
    const wanted = node.value;
    kept.keepFocus(key);
    run(ctx, {
      busyKey: key,
      box: key,
      call: { action: SET_BATTERY, data: { device_id: id, type: wanted } },
      done: () => kept.setSent(key, wanted),
    });
  });
  const where = [textOf(item.room), Number.isInteger(item.quantity) && item.quantity > 1 ? words.pieces(item.quantity) : ''].filter(Boolean).join(' · ');
  return el(
    'div',
    { cls: 'row setting', attrs: { 'data-device': id } },
    el('div', { cls: 't' }, text('span', textOf(item.name)), where ? text('small', where) : null, kept.savedRow() === key ? savedMark(words.saved) : null),
    el('span', { cls: 'control' }, el('span', { cls: 'select' }, node, el('span', { cls: 'symbol', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS['chevron-down'], 20)))),
    errorLine(kept.errorOf(key)),
  );
}

/** The sentence on where a type comes from, then the boxes Missing and Entered. */
export function batteriesArea(ctx) {
  const { words } = ctx;
  const found = list(ctx.content.batteries).filter(named);
  const missing = found.filter((item) => typeShown(item) === '');
  const entered = found.filter((item) => typeShown(item) !== '');
  return el(
    'div',
    { cls: 'cols' },
    el('div', { cls: 'all' }, text('small', words.batteriesWhere)),
    el(
      'section',
      { cls: 'box', attrs: { 'data-box': 'missing' } },
      text('h2', words.batteriesMissing),
      missing.length ? missing.map((item) => typeRow(ctx, item)) : text('p', found.length ? words.everyTypeEntered : words.noBatteries),
    ),
    entered.length
      ? el('section', { cls: 'box', attrs: { 'data-box': 'entered' } }, text('h2', words.batteriesEntered), entered.map((item) => typeRow(ctx, item)))
      : null,
  );
}
