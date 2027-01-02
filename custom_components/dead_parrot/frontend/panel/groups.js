// The area Groups of the tab `settings` (ADR-0014 section 8): when a group
// reports that a device is offline. What a group says comes from Python
// (`groups`); this draws it, keeps what the user is doing in state.js and calls
// `set_check`, `reset_check`, `set_group` and `remove_group`.
import * as kept from './state.js';
import { SYMBOLS, ask, el, goBackTo, goOn, pressButton, reasonOf, savedMark, symbol, text, wayBack } from './ui.js';
import { errorLine, makeCalls } from './overview.js';

export const SET_CHECK = 'dead_parrot.set_check';
export const RESET_CHECK = 'dead_parrot.reset_check';
export const SET_GROUP = 'dead_parrot.set_group';
export const REMOVE_GROUP = 'dead_parrot.remove_group';
export const DEVICES = 'dead_parrot/devices';

// The reasons `set_group` gives (its `translation_key`) and the field each is about.
const NAME_ERRORS = Object.freeze(['no_group_name', 'group_name_exists']);
const DEVICES_ERRORS = Object.freeze(['unknown_device']);

const CHECK = 'offline';
const DEFAULT = 'default';
// The levels as `set_check` names them, with the label of each.
const LEVELS = Object.freeze([
  Object.freeze({ value: 'critical', word: 'levelCritical' }),
  Object.freeze({ value: 'daily', word: 'levelDaily' }),
  Object.freeze({ value: 'info', word: 'levelInfo' }),
  Object.freeze({ value: 'off', word: 'levelOff' }),
]);
const OFF = 'off';
// The waiting times offered, in minutes: 5, 15, 30 minutes, 1, 4, 12, 20 hours, 1, 2, 7 days.
export const AFTERS = Object.freeze([5, 15, 30, 60, 240, 720, 1200, 1440, 2880, 10080]);

const list = (value) => (Array.isArray(value) ? value : []);
const object = (value) => (value && typeof value === 'object' ? value : {});
const minutesOf = (value) => (Number.isInteger(value) && value > 0 ? value : null);

const rowKey = (id) => `group:${id}`;
const levelField = (id) => `${rowKey(id)}:level`;
const afterField = (id) => `${rowKey(id)}:after`;

const levelOf = (value) => LEVELS.find((level) => level.value === value) ?? null;

/** The level that applies now: what was just saved, or what the server says. */
function appliedLevel(group) {
  const sent = kept.sentOf(levelField(group.group_id));
  if (sent === undefined) return group.level;
  return sent === DEFAULT ? object(group.default).level : sent;
}

const appliedAfter = (group) => kept.sentOf(afterField(group.group_id)) ?? group.after;

// *Updates* of a group (ADR-0013 section 1): what Python says in `updates`.
const UPDATE_CHECK = 'update';
const AUTOMATIC = 'automatic';
const MANUAL = 'manual';
const INSTALLS = Object.freeze([
  Object.freeze({ value: MANUAL, word: 'installManual' }),
  Object.freeze({ value: AUTOMATIC, word: 'installAutomatic' }),
]);
const installField = (id) => `${rowKey(id)}:install`;
const waitField = (id) => `${rowKey(id)}:uwait`;

/** What the group says of its updates: null when none of its devices could be automatic. */
const updatesOf = (group) => {
  const found = object(group.updates);
  return found.can === true ? found : null;
};

/** The install mode that applies now: what was just saved, or what the server says. */
function appliedInstall(group) {
  const found = updatesOf(group);
  if (found === null) return MANUAL;
  const sent = kept.sentOf(installField(group.group_id));
  if (sent === undefined) return found.install;
  return sent === DEFAULT ? object(found.default).install : sent;
}

const appliedWait = (group, found) => kept.sentOf(waitField(group.group_id)) ?? found.wait;

/** The group's words: level, waiting time, the number of devices, and updates when automatic. */
function lineOf(group, words) {
  const level = levelOf(appliedLevel(group));
  const devices = words.devicesCount(Number.isInteger(group.devices) ? group.devices : 0);
  const after = minutesOf(appliedAfter(group));
  const automatic = appliedInstall(group) === AUTOMATIC ? ` · ${words.updatesLine}` : '';
  if (level === null) return `${devices}${automatic}`;
  if (level.value === OFF || after === null) return `${words.groupLine(words[level.word], null, devices)}${automatic}`;
  return `${words.groupLine(words[level.word], words.duration(after), devices)}${automatic}`;
}

/** The offered waiting times, and the present one if it is another. */
export function afterChoices(current) {
  const found = minutesOf(current);
  return found === null || AFTERS.includes(found) ? [...AFTERS] : [...AFTERS, found].sort((a, b) => a - b);
}

/**
 * Call the one action of a changed field and show the result in the row: its
 * selects are busy meanwhile, Saved stands in the row after, and a refusal
 * leaves the old value with the error in the row.
 */
async function save(ctx, group, field, call, value) {
  const key = rowKey(group.group_id);
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.setSavedRow(null);
  kept.keepFocus(`${field}:field`);
  kept.changed();
  try {
    await makeCalls(ctx.hass(), [call]);
    kept.setSent(field, value);
    kept.setSavedRow(key);
    return true;
  } catch (error) {
    kept.setError(key, reasonOf(error));
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
  return false;
}

function select(ctx, group, field, id, label, options, current, onPick) {
  const busy = kept.isBusy(rowKey(group.group_id));
  const node = el(
    'select',
    {
      attrs: { id, 'aria-label': label, 'aria-disabled': busy ? 'true' : null, 'data-keep': `${field}:field` },
    },
    ...options.map(([value, name]) => {
      const option = el('option', { attrs: { value: String(value) } }, name);
      option.selected = String(value) === String(current);
      return option;
    }),
  );
  node.value = String(current);
  node.addEventListener('change', () => {
    // A native select cannot be stopped from changing: the old value comes back.
    if (kept.isBusy(rowKey(group.group_id))) {
      node.value = String(current);
      return;
    }
    onPick(node.value);
  });
  return el('span', { cls: 'select' }, node, el('span', { cls: 'symbol', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS['chevron-down'], 20)));
}

/** One setting: what it is at the left, the control at the right. */
const settingRow = (name, note, control) =>
  el('div', { cls: 'row setting' }, el('div', { cls: 't' }, text('span', name), note ? text('small', note) : null), el('span', { cls: 'control' }, control));

/** The list When offline of a group: it works at once. */
function whenOfflineSelect(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const sent = kept.sentOf(levelField(id));
  // A group of one's own has no default to stand at: it has its level.
  const chosen = sent ?? (group.own || group.level_set ? group.level : DEFAULT);
  const defaultLevel = levelOf(object(group.default).level);
  const levels = [
    ...(group.own ? [] : [[DEFAULT, defaultLevel ? words.levelDefault(words[defaultLevel.word]) : words.levelDefault('')]]),
    ...LEVELS.map((level) => [level.value, words[level.word]]),
  ];
  return select(ctx, group, levelField(id), `f-level-${id}`, words.whenOffline, levels, chosen, (value) => {
    const call =
      value === DEFAULT
        ? { action: RESET_CHECK, data: { check: CHECK, group_id: id, fields: ['level'] } }
        : { action: SET_CHECK, data: { check: CHECK, group_id: id, level: value } };
    save(ctx, group, levelField(id), call, value);
  });
}

/** The level that applies to a group now, as the list shows it. */
export const levelShown = appliedLevel;

/** A row of a group with its list When offline, for step by step: the same list, the same call as in the area. */
export function levelRow(ctx, group) {
  const { words } = ctx;
  const key = rowKey(group.group_id);
  const devices = words.devicesCount(Number.isInteger(group.devices) ? group.devices : 0);
  return el(
    'div',
    { cls: 'row setting', attrs: { 'data-group': group.group_id } },
    el('div', { cls: 't' }, text('span', typeof group.name === 'string' ? group.name : ''), text('small', devices), kept.savedRow() === key ? savedMark(words.saved) : null),
    el('span', { cls: 'control' }, whenOfflineSelect(ctx, group)),
    errorLine(kept.errorOf(key)),
  );
}

/**
 * The rows Updates and Update waiting time of a group, or the one line that says
 * they are by hand. Like When offline: each works at once, the default takes
 * back both.
 */
function updateRows(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const found = updatesOf(group);
  // Python says nothing of updates: nothing is drawn.
  if (found === null && !group.updates) return [];
  const never = text('small', words.updatesNever, { attrs: { style: 'padding:8px 0;display:block' } });
  if (found === null) {
    const why = object(group.updates).why;
    const reason = typeof why === 'string' ? words.updatesWhy[why] : undefined;
    return [el('div', { cls: 'row' }, el('div', { cls: 't' }, text('span', words.updatesByHand), reason ? text('small', reason) : null)), never];
  }
  const defaults = object(found.default);
  const sent = kept.sentOf(installField(id));
  const chosen = sent ?? (found.install_set ? found.install : DEFAULT);
  const defaultWord = INSTALLS.find((mode) => mode.value === defaults.install);
  const modes = [
    [DEFAULT, words.installDefault(defaultWord ? words[defaultWord.word] : '')],
    ...INSTALLS.map((mode) => [mode.value, words[mode.word]]),
  ];
  const install = select(ctx, group, installField(id), `f-install-${id}`, words.updates, modes, chosen, async (value) => {
    const call =
      value === DEFAULT
        ? { action: RESET_CHECK, data: { check: UPDATE_CHECK, group_id: id, fields: ['install', 'wait'] } }
        : { action: SET_CHECK, data: { check: UPDATE_CHECK, group_id: id, install: value } };
    const done = await save(ctx, group, installField(id), call, value);
    if (done && value === DEFAULT && Number.isInteger(defaults.wait)) {
      kept.setSent(waitField(id), defaults.wait);
      kept.changed();
    }
  });
  const current = appliedWait(group, found);
  const waits = [...new Set([...list(found.waits), current])].filter(Number.isInteger).sort((a, b) => a - b);
  const wait =
    appliedInstall(group) === AUTOMATIC
      ? select(
          ctx,
          group,
          waitField(id),
          `f-uwait-${id}`,
          words.updateWait,
          waits.map((days) => [days, words.updateDays(days)]),
          current,
          (value) => save(ctx, group, waitField(id), { action: SET_CHECK, data: { check: UPDATE_CHECK, group_id: id, wait: Number(value) } }, Number(value)),
        )
      : null;
  return [settingRow(words.updates, null, install), wait === null ? null : settingRow(words.updateWait, words.updateWaitMore, wait), never];
}

/** The rows When offline and Waiting time of a group: each works at once. */
function settingRows(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const applied = appliedLevel(group);
  const whenOffline = whenOfflineSelect(ctx, group);
  const current = minutesOf(appliedAfter(group));
  const after =
    applied === OFF || current === null
      ? null
      : select(
          ctx,
          group,
          afterField(id),
          `f-after-${id}`,
          words.after,
          afterChoices(current).map((minutes) => [minutes, words.duration(minutes)]),
          current,
          (value) => save(ctx, group, afterField(id), { action: SET_CHECK, data: { check: CHECK, group_id: id, after: Number(value) } }, Number(value)),
        );
  return [
    settingRow(words.whenOffline, null, whenOffline),
    after === null ? null : settingRow(words.after, words.afterMore, after),
  ];
}

// --- a group of one's own: name and devices, and deleting ---------------------

const formKey = (id) => `form:${id ?? 'new'}`;
const draftOf = (id, part) => kept.draft(`${formKey(id)}:${part}`);
const setDraftOf = (id, part, value) => kept.setDraft(`${formKey(id)}:${part}`, value);
const ADD = 'group:add';

/** A group's line in the list of devices: the name of the group of a device, if it has one. */
const groupNames = (ctx) =>
  new Map(
    list(ctx.content.groups)
      .filter((found) => found && typeof found.group_id === 'string')
      .map((found) => [found.group_id, found]),
  );

/** Load the devices to choose from once per opening of a form; the answer is drawn when it is there. */
export function loadDevices(ctx) {
  if (kept.devicesState() !== null) return;
  const started = { status: 'loading', list: [], error: null };
  kept.setDevicesState(started);
  const finish = (next) => {
    // A form closed meanwhile has forgotten the question.
    if (kept.devicesState() !== started) return;
    kept.setDevicesState(next);
    kept.changed();
  };
  Promise.resolve()
    .then(() => ctx.hass().connection.sendMessagePromise({ type: DEVICES }))
    .then(
      (answer) =>
        finish({
          status: 'done',
          error: null,
          list: list(answer?.devices).filter((found) => found && typeof found.device_id === 'string' && found.device_id),
        }),
      (error) => finish({ status: 'error', list: [], error: reasonOf(error) }),
    );
}

const closeForm = (id, focus) => {
  for (const part of ['name', 'search', 'devices']) setDraftOf(id, part, null);
  for (const part of ['', ':name', ':devices']) kept.setError(`${formKey(id)}${part}`, null);
  kept.setDevicesState(null);
  if (focus !== undefined) kept.keepFocus(focus);
};

/** The devices chosen: the list not yet saved, else those now in the group. */
function chosenIds(id, devices) {
  const draft = draftOf(id, 'devices');
  if (draft !== null) {
    try {
      const found = JSON.parse(draft);
      if (Array.isArray(found)) return new Set(found.map(String));
    } catch {
      // Not ours: what is in the group is shown.
    }
  }
  return new Set(id === null ? [] : devices.filter((found) => found.group_id === id).map((found) => found.device_id));
}

/** Add a group of one's own, or change its name and devices, with what the form holds. */
async function submit(ctx, group) {
  const id = group?.group_id ?? null;
  const key = formKey(id);
  if (kept.isBusy(key)) return;
  const state = kept.devicesState();
  const data = { name: (draftOf(id, 'name') ?? group?.name ?? '').trim() };
  if (id !== null) data.group_id = id;
  // Without the list nothing is known of what was chosen: the devices stay as they are.
  if (state?.status === 'done') {
    const chosen = chosenIds(id, state.list);
    data.devices = state.list.map((found) => found.device_id).filter((device) => chosen.has(device));
  }
  kept.setBusy(key, true);
  for (const part of ['', ':name', ':devices']) kept.setError(`${key}${part}`, null);
  kept.setSavedRow(null);
  kept.changed();
  try {
    const answer = await makeCalls(ctx.hass(), [{ action: SET_GROUP, data }], { response: true });
    const found = id ?? answer?.response?.group_id;
    const made = typeof found === 'string' && found ? found : null;
    closeForm(id, made === null ? ADD : `${rowKey(made)}:open`);
    if (made !== null) kept.setSavedRow(rowKey(made));
    goBackTo(id === null ? listPath(ctx) : pagePath(ctx, id));
  } catch (error) {
    const reason = error?.translation_key;
    const part = NAME_ERRORS.includes(reason) ? ':name' : DEVICES_ERRORS.includes(reason) ? ':devices' : '';
    kept.setError(`${key}${part}`, reasonOf(error));
    kept.keepFocus(part === ':name' ? `${key}:name` : `${key}:save`);
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
}

/** The line under the name of a device in the list: its room and its group, or where it moves from. */
function detailOf(found, checked, id, names, words) {
  const present = typeof found.group_id === 'string' ? names.get(found.group_id) : undefined;
  const moves = checked && present?.own && present.group_id !== id;
  const group = moves ? words.movesFrom(present.name) : (present?.name ?? null);
  return [found.room, group].filter((part) => typeof part === 'string' && part).join(' · ');
}

/** The list of checkboxes. It is built once: searching hides rows, it never builds them again. */
function deviceList(ctx, id, devices, chosen, onChange) {
  const { words } = ctx;
  const names = groupNames(ctx);
  const rows = devices.map((found) => {
    const input = el('input', {
      attrs: { type: 'checkbox', value: found.device_id, 'data-keep': `${formKey(id)}:device:${found.device_id}`, 'data-hold': 'true' },
    });
    input.checked = chosen.has(found.device_id);
    const small = text('small', detailOf(found, input.checked, id, names, words));
    input.addEventListener('change', () => {
      small.textContent = detailOf(found, input.checked, id, names, words);
      onChange(found.device_id, input.checked);
    });
    const name = typeof found.name === 'string' ? found.name : '';
    const room = typeof found.room === 'string' ? found.room : '';
    return {
      node: el('label', { cls: 'check', attrs: { 'data-device': found.device_id } }, input, el('span', {}, text('span', name), small)),
      haystack: `${name}\n${room}`.toLowerCase(),
    };
  });
  const none = text('p', words.noMatch, { attrs: { hidden: 'true', style: 'padding:8px 0' } });
  const box = el('div', { cls: 'pick', attrs: { role: 'group', 'aria-label': words.groupDevices } }, ...rows.map((row) => row.node), none);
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
  return { box, filter };
}

/** The form of a group of one's own: a new one (`group` null) or the name and devices of one. */
function groupForm(ctx, group) {
  const { words } = ctx;
  const id = group?.group_id ?? null;
  const key = formKey(id);
  const busy = kept.isBusy(key);
  loadDevices(ctx);
  const state = kept.devicesState();
  const cancel = () => {
    closeForm(id, id === null ? ADD : `${rowKey(id)}:edit`);
    goBackTo(id === null ? listPath(ctx) : pagePath(ctx, id));
  };

  const nameError = kept.errorOf(`${key}:name`);
  const name = el('input', {
    attrs: {
      type: 'text',
      id: `f-gname-${id ?? 'new'}`,
      autocomplete: 'off',
      'data-keep': `${key}:name`,
      'data-hold': 'true',
      'aria-invalid': nameError === null ? null : 'true',
      'aria-describedby': nameError === null ? null : `e-gname-${id ?? 'new'}`,
      readonly: busy ? 'true' : null,
    },
  });
  name.value = draftOf(id, 'name') ?? group?.name ?? '';
  name.addEventListener('input', () => setDraftOf(id, 'name', name.value));
  name.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      submit(ctx, group);
    }
  });
  const nameLine = errorLine(nameError);
  nameLine?.setAttribute('id', `e-gname-${id ?? 'new'}`);

  let picker = null;
  let count = null;
  let search = null;
  let body;
  const devicesError = kept.errorOf(`${key}:devices`);
  if (state?.status === 'done' && state.list.length > 0) {
    const chosen = chosenIds(id, state.list);
    count = text('small', words.chosenCount(chosen.size), { attrs: { role: 'status' } });
    picker = deviceList(ctx, id, state.list, chosen, (device, on) => {
      if (on) chosen.add(device);
      else chosen.delete(device);
      setDraftOf(id, 'devices', JSON.stringify([...chosen]));
      count.textContent = words.chosenCount(chosen.size);
    });
    search = el('input', {
      attrs: {
        type: 'search',
        id: `f-gsearch-${id ?? 'new'}`,
        autocomplete: 'off',
        'data-keep': `${key}:search`,
        'data-hold': 'true',
        'aria-controls': `f-gdevices-${id ?? 'new'}`,
      },
    });
    picker.box.setAttribute('id', `f-gdevices-${id ?? 'new'}`);
    search.value = draftOf(id, 'search') ?? '';
    picker.filter(search.value);
    search.addEventListener('input', () => {
      setDraftOf(id, 'search', search.value);
      picker.filter(search.value);
    });
    body = [
      el('label', { cls: 'field' }, text('span', words.searchDevices), search),
      count,
      picker.box,
    ];
  } else if (state?.status === 'error') {
    body = [errorLine(`${words.devicesCannotLoad} ${state.error}`)];
  } else if (state?.status === 'done') {
    body = [text('p', words.noDevicesToChoose)];
  } else {
    body = [el('div', { attrs: { 'aria-busy': 'true' } }, text('small', words.loadingDevices), el('div', { cls: 'loading', attrs: { style: 'height:44px;margin-top:8px' } }))];
  }

  const save = pressButton({
    label: words.save,
    cls: 'btn main',
    key: `${key}:save`,
    busy,
    busyLabel: words.saving,
    onPress: () => submit(ctx, group),
  });
  const box = el(
    'div',
    { cls: 'more-in', attrs: { role: 'group', 'aria-label': id === null ? words.addGroup : words.nameAndDevices, 'data-form': id ?? 'new' } },
    el('label', { cls: 'field' }, text('span', words.groupName), name),
    nameLine,
    ...body,
    devicesError === null ? null : errorLine(devicesError),
    el('div', { cls: 'acts', attrs: { style: 'margin-top:8px' } }, pressButton({ label: words.cancel, key: `${key}:cancel`, onPress: cancel }), save),
    errorLine(kept.errorOf(key)),
  );
  box.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || kept.isBusy(key)) return;
    event.preventDefault();
    event.stopPropagation();
    cancel();
  });
  return box;
}

/** Deleting cannot be undone: it asks in place of the button, and the list follows. */
async function remove(ctx, group) {
  const key = `${rowKey(group.group_id)}:delete`;
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.changed();
  try {
    await makeCalls(ctx.hass(), [{ action: REMOVE_GROUP, data: { group_id: group.group_id } }]);
    kept.setAsking(null);
    kept.keepFocus(ADD);
    goBackTo(listPath(ctx));
  } catch (error) {
    kept.setError(key, reasonOf(error));
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
}

/** Delete group, last on the page of a group of one's own. */
function deleteSection(ctx, group) {
  const { words } = ctx;
  const key = rowKey(group.group_id);
  if (kept.asking() !== key) {
    return el(
      'div',
      { cls: 'acts', attrs: { style: 'margin:0' } },
      pressButton({
        label: words.deleteGroup,
        cls: 'btn plain',
        key: `${key}:delete`,
        onPress: () => {
          kept.setAsking(key);
          kept.keepFocus(`${key}:delete|keep`);
          kept.changed();
        },
      }),
    );
  }
  const name = typeof group.name === 'string' ? group.name : '';
  return el(
    'div',
    { attrs: { style: 'display:grid;gap:8px' } },
    ask({
      question: words.deleteQuestion(name),
      sentence: words.deleteSentence(Number.isInteger(group.devices) ? group.devices : 0),
      keep: words.keep,
      go: words.deleteGroup,
      goCls: 'btn danger',
      key: `${key}:delete`,
      busy: kept.isBusy(`${key}:delete`),
      busyLabel: words.deleting,
      onKeep: () => {
        kept.setAsking(null);
        kept.setError(`${key}:delete`, null);
        kept.keepFocus(`${key}:delete`);
        kept.changed();
      },
      onGo: () => remove(ctx, group),
    }),
    errorLine(kept.errorOf(`${key}:delete`)),
  );
}

// --- the three levels: the list, a group, and its form ------------------------

/** The second parts of the address that carry the id of a group, and the one of a new group. */
export const ID_PARTS = Object.freeze(['group', 'editgroup']);
export const NEW_PART = 'newgroup';
const LIST_PART = 'groups';

const listPath = (ctx) => `${ctx.path}/${LIST_PART}`;
const pagePath = (ctx, id) => `${ctx.path}/group/${encodeURIComponent(id)}`;
const editPath = (ctx, id) => `${ctx.path}/editgroup/${encodeURIComponent(id)}`;
const newPath = (ctx) => `${ctx.path}/${NEW_PART}`;

/**
 * What a second part of the address says about groups: null when it is not
 * about them, else `{ kind: 'list' | 'group' | 'edit' | 'new', id }`. The id
 * is only compared with the ids of the content.
 */
export function groupsView(part) {
  if (part === LIST_PART) return { kind: 'list', id: null };
  if (part === NEW_PART) return { kind: 'new', id: null };
  const [name, raw, ...rest] = typeof part === 'string' ? part.split('/') : [];
  if (rest.length > 0 || !raw || !ID_PARTS.includes(name)) return null;
  let id;
  try {
    id = decodeURIComponent(raw);
  } catch {
    return null;
  }
  return { kind: name === 'group' ? 'group' : 'edit', id };
}

/** The name of a view as the page keeps it, for telling when it changed. */
export const viewName = (view) => (view === null || view.kind === 'list' ? LIST_PART : `${view.kind}/${view.id ?? ''}`);

/** A form that is left (by Back too) forgets what was typed. */
export function leaveView(before) {
  const [kind, id] = typeof before === 'string' ? before.split('/') : [];
  if (kind === 'edit') closeForm(id);
  else if (kind === 'new') closeForm(null);
}

/** The control to give the focus to when the page of `before` is left for `now`, or undefined. */
export function focusAfter(before, now) {
  const [from, id] = typeof before === 'string' ? before.split('/') : [];
  if (now === LIST_PART && (from === 'group' || from === 'edit')) return `${rowKey(id)}:open`;
  if (from === 'edit' && now === `group/${id}`) return `${rowKey(id)}:edit`;
  if (now !== LIST_PART) return 'area-name';
  return undefined;
}

/** A row that leads on: its name, a line below it and the arrow. */
function goRow(key, name, note, to, from, extra = null, cls = 'row') {
  const node = el(
    'button',
    { cls, attrs: { type: 'button', 'data-keep': key } },
    el('span', { cls: 't' }, text('span', name), text('small', note), extra),
    el('span', { cls: 'sym', attrs: { 'aria-hidden': 'true' } }, symbol(SYMBOLS.go, 20)),
  );
  node.addEventListener('click', () => goOn(to, from));
  return node;
}

/** The list: a note, a row per group that leads on, and Add a group of your own. */
export function groupsArea(ctx) {
  const { words } = ctx;
  const found = list(ctx.content.groups).filter((group) => group && typeof group.group_id === 'string' && group.group_id);
  const row = (group, pale) => {
    const id = group.group_id;
    const node = goRow(
      `${rowKey(id)}:open`,
      typeof group.name === 'string' ? group.name : '',
      lineOf(group, words),
      pagePath(ctx, id),
      listPath(ctx),
      kept.savedRow() === rowKey(id) ? savedMark(words.saved) : null,
      pale ? 'row pale' : 'row',
    );
    node.setAttribute('data-group', id);
    return node;
  };
  const off = found.filter((group) => appliedLevel(group) === OFF);
  const on = found.filter((group) => appliedLevel(group) !== OFF);
  const add = pressButton({
    label: words.addGroup,
    cls: 'btn plain',
    key: ADD,
    icon: SYMBOLS.plus,
    onPress: () => goOn(newPath(ctx), listPath(ctx)),
  });
  return el(
    'section',
    { cls: 'box', attrs: { 'data-box': 'groups' } },
    text('small', words.groupsNote, { attrs: { style: 'padding-bottom:8px;display:block' } }),
    found.length ? on.map((group) => row(group, false)) : text('p', words.noGroups),
    off.length ? [text('h3', words.notChecked), off.map((group) => row(group, true))] : null,
    found.some((group) => group.own) ? null : text('small', words.ownGroupsFor, { attrs: { style: 'padding:8px 0;display:block' } }),
    el('div', { cls: 'acts', attrs: { style: 'margin-top:8px' } }, add),
  );
}

// The devices shown on the page of a group: the rest is a number.
const MOST = 20;

/** The devices of the group, with name and room. */
function devicesBox(ctx, group) {
  const { words } = ctx;
  loadDevices(ctx);
  const state = kept.devicesState();
  let body;
  if (state?.status === 'error') {
    body = errorLine(`${words.devicesCannotLoad} ${state.error}`);
  } else if (state?.status === 'done') {
    const mine = state.list.filter((found) => found.group_id === group.group_id);
    const rows = mine.slice(0, MOST).map((found) =>
      el(
        'div',
        { cls: 'row', attrs: { 'data-device': found.device_id } },
        el('div', { cls: 't' }, text('span', typeof found.name === 'string' ? found.name : ''), typeof found.room === 'string' && found.room ? text('small', found.room) : null),
      ),
    );
    if (mine.length > MOST) rows.push(el('div', { cls: 'row' }, text('small', words.moreDevices(mine.length - MOST))));
    body = rows.length ? rows : text('p', words.noDeviceYet);
  } else {
    body = el('div', { attrs: { 'aria-busy': 'true' } }, text('small', words.loadingDevices), el('div', { cls: 'loading', attrs: { style: 'height:44px;margin-top:8px' } }));
  }
  return el('section', { cls: 'box', attrs: { 'data-box': 'devices' } }, text('h2', words.groupDevices), body);
}

/** One group on a page of its own. */
function groupPage(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const key = rowKey(id);
  const name = typeof group.name === 'string' ? group.name : '';
  const count = words.devicesCount(Number.isInteger(group.devices) ? group.devices : 0);
  return el(
    'div',
    { cls: 'gap' },
    wayBack({ label: words.back, title: name, onBack: () => goBackTo(listPath(ctx)) }),
    el(
      'div',
      {},
      el(
        'section',
        { cls: 'box', attrs: { 'data-box': 'group' } },
        group.own ? goRow(`${key}:edit`, words.nameAndDevices, `${name}, ${count}`, editPath(ctx, id), pagePath(ctx, id)) : null,
        settingRows(ctx, group),
        updateRows(ctx, group),
      ),
      el(
        'div',
        { attrs: { style: 'padding-top:8px' } },
        kept.savedRow() === key ? savedMark(words.saved) : null,
        errorLine(kept.errorOf(key)),
      ),
    ),
    devicesBox(ctx, group),
    group.own ? deleteSection(ctx, group) : null,
  );
}

/** The form on a page of its own: a new group, or name and devices of one. */
function formPage(ctx, group) {
  const { words } = ctx;
  const id = group?.group_id ?? null;
  const back = () => {
    closeForm(id, id === null ? ADD : `${rowKey(id)}:edit`);
    goBackTo(id === null ? listPath(ctx) : pagePath(ctx, id));
  };
  return el(
    'div',
    { cls: 'gap' },
    wayBack({ label: words.back, title: id === null ? words.newGroup : words.nameAndDevices, onBack: back }),
    el('section', { cls: 'box' }, groupForm(ctx, group)),
  );
}

/**
 * A page behind the list: one group, its form, or the form of a new group. A
 * group that is not there (deleted meanwhile) leads to the list.
 */
export function groupsPage(ctx, view) {
  if (view.kind === 'new') return formPage(ctx, null);
  const found = list(ctx.content.groups).find((group) => group && group.group_id === view.id);
  if (!found) {
    // Only while still on the page of a group: the address may have changed meanwhile.
    queueMicrotask(() => {
      if (/\/(group|editgroup)\//.test(window.location.pathname)) goBackTo(listPath(ctx));
    });
    return el('div', { cls: 'gap' }, groupsArea(ctx));
  }
  return view.kind === 'edit' ? formPage(ctx, found) : groupPage(ctx, found);
}

