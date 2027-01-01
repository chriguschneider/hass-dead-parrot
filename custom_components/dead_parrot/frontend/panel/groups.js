// The area Groups of the tab `settings` (ADR-0014 section 8): when a group
// reports that a device is offline. What a group says comes from Python
// (`groups`); this draws it, keeps what the user is doing in state.js and calls
// `set_check` and `reset_check`.
import * as kept from './state.js';
import { el, pressButton, reasonOf, savedMark, text } from './ui.js';
import { errorLine, makeCalls } from './overview.js';

export const SET_CHECK = 'dead_parrot.set_check';
export const RESET_CHECK = 'dead_parrot.reset_check';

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
  return el('div', { cls: 'more-in' }, whenOffline, after);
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
  );
}
