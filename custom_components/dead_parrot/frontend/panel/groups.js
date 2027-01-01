// The area Groups of the tab `settings` (ADR-0014 section 8): when a group
// reports that a device is offline. What a group says comes from Python
// (`groups`); this draws it, keeps what the user is doing in state.js and calls
// `set_check`, `reset_check`, `set_group` and `remove_group`.
import * as kept from './state.js';
import { ask, el, pressButton, reasonOf, savedMark, text } from './ui.js';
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

/** The group's words: level, waiting time and the number of devices. */
function lineOf(group, words) {
  const level = levelOf(appliedLevel(group));
  const devices = words.devicesCount(Number.isInteger(group.devices) ? group.devices : 0);
  const after = minutesOf(appliedAfter(group));
  if (level === null) return devices;
  if (level.value === OFF || after === null) return words.groupLine(words[level.word], null, devices);
  return words.groupLine(words[level.word], words.duration(after), devices);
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
  } catch (error) {
    kept.setError(key, reasonOf(error));
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
}

function select(ctx, group, field, id, label, options, current, onPick) {
  const busy = kept.isBusy(rowKey(group.group_id));
  const node = el(
    'select',
    {
      attrs: { id, 'aria-disabled': busy ? 'true' : null, 'data-keep': `${field}:field` },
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
  return el('label', { cls: 'field' }, text('span', label), node);
}

function fields(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const applied = appliedLevel(group);
  const sent = kept.sentOf(levelField(id));
  const chosen = sent ?? (group.level_set ? group.level : DEFAULT);
  const defaultLevel = levelOf(object(group.default).level);
  const levels = [
    [DEFAULT, defaultLevel ? words.levelDefault(words[defaultLevel.word]) : words.levelDefault('')],
    ...LEVELS.map((level) => [level.value, words[level.word]]),
  ];
  const whenOffline = select(ctx, group, levelField(id), `f-level-${id}`, words.whenOffline, levels, chosen, (value) => {
    const call =
      value === DEFAULT
        ? { action: RESET_CHECK, data: { check: CHECK, group_id: id, fields: ['level'] } }
        : { action: SET_CHECK, data: { check: CHECK, group_id: id, level: value } };
    save(ctx, group, levelField(id), call, value);
  });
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
  return el('div', { cls: 'more-in' }, whenOffline, after, group.own ? ownActions(ctx, group) : null);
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
function loadDevices(ctx) {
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
  kept.setOpen(formKey(id), false);
  for (const part of ['name', 'search', 'devices']) setDraftOf(id, part, null);
  for (const part of ['', ':name', ':devices']) kept.setError(`${formKey(id)}${part}`, null);
  kept.setDevicesState(null);
  kept.keepFocus(focus);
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
    closeForm(id, typeof found === 'string' && found ? `${rowKey(found)}:change` : ADD);
    if (typeof found === 'string' && found) kept.setSavedRow(rowKey(found));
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
    kept.changed();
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

/** Deleting cannot be undone: it asks in place of the buttons. */
async function remove(ctx, group) {
  const key = `${rowKey(group.group_id)}:delete`;
  if (kept.isBusy(key)) return;
  kept.setBusy(key, true);
  kept.setError(key, null);
  kept.changed();
  try {
    await makeCalls(ctx.hass(), [{ action: REMOVE_GROUP, data: { group_id: group.group_id } }]);
    kept.setAsking(null);
    kept.setOpen(rowKey(group.group_id), false);
    kept.keepFocus(ADD);
  } catch (error) {
    kept.setError(key, reasonOf(error));
  } finally {
    kept.setBusy(key, false);
    kept.changed();
  }
}

/** Name and devices, and delete, under a group of one's own. */
function ownActions(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const key = rowKey(id);
  if (kept.isOpen(formKey(id))) return groupForm(ctx, group);
  if (kept.asking() === key) {
    const busy = kept.isBusy(`${key}:delete`);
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
        busy,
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
  return el(
    'div',
    { cls: 'acts', attrs: { style: 'margin:0' } },
    pressButton({
      label: words.nameAndDevices,
      cls: 'btn plain',
      key: `${key}:edit`,
      onPress: () => {
        kept.setOpen(formKey(id), true);
        kept.keepFocus(`${formKey(id)}:name`);
        kept.changed();
      },
    }),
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

function groupRow(ctx, group) {
  const { words } = ctx;
  const id = group.group_id;
  const key = rowKey(id);
  const open = kept.isOpen(key);
  const button = pressButton({
    label: words.change,
    key: `${key}:change`,
    attrs: { 'aria-expanded': String(open) },
    onPress: () => {
      kept.setOpen(key, !open);
      kept.keepFocus(`${key}:change`);
      kept.changed();
    },
  });
  return el(
    'div',
    { cls: 'row', attrs: { 'data-group': id } },
    el(
      'div',
      { cls: 't' },
      text('span', typeof group.name === 'string' ? group.name : ''),
      text('small', lineOf(group, words)),
      kept.savedRow() === key ? savedMark(words.saved) : null,
    ),
    button,
    errorLine(kept.errorOf(key)),
    open ? fields(ctx, group) : null,
  );
}

export function groupsArea(ctx) {
  const { words } = ctx;
  const found = list(ctx.content.groups).filter((group) => group && typeof group.group_id === 'string' && group.group_id);
  return el(
    'section',
    { cls: 'box', attrs: { 'data-box': 'groups' } },
    text('small', words.groupsNote, { attrs: { style: 'padding-bottom:8px;display:block' } }),
    found.length ? found.map((group) => groupRow(ctx, group)) : text('p', words.noGroups),
    kept.isOpen(formKey(null))
      ? groupForm(ctx, null)
      : el(
          'div',
          { cls: 'acts', attrs: { style: 'margin-top:8px' } },
          pressButton({
            label: words.addGroup,
            cls: 'btn main',
            key: ADD,
            onPress: () => {
              kept.setOpen(formKey(null), true);
              kept.keepFocus(`${formKey(null)}:name`);
              kept.changed();
            },
          }),
        ),
  );
}
