// The tab `house` (ADR-0014 section 7). What it says (counts, words, tone,
// sentences) comes from Python (house.py); this only draws it and keeps which
// room is open in state.js.
import * as kept from './state.js';
import { labels } from './texts.js';
import { el, emptyTab, link, linkTo, mark, text } from './ui.js';

const DEVICES = '/config/devices/dashboard';
const AREAS = '/config/areas/dashboard';

// The squares of a tile, in this order: the state of Python and the class of its square.
export const SQUARES = Object.freeze([
  ['critical', 'problem'],
  ['daily', 'notice'],
  ['info', 'know'],
  ['affected', 'know'],
  ['unknown', 'unknown'],
  ['ok', ''],
  ['muted', ''],
]);

// The tones of a tile; anything else is a tile without a tint.
const TONES = Object.freeze(['problem', 'notice', 'unknown']);

const list = (value) => (Array.isArray(value) ? value : []);
const count = (value) => (Number.isInteger(value) && value > 0 ? value : 0);

/** The squares of a room: one per device, by state in the order of SQUARES; the rest of `total` is plain. */
export function squaresOf(room) {
  const counts = room?.counts && typeof room.counts === 'object' ? room.counts : {};
  const classes = [];
  for (const [state, cls] of SQUARES) classes.push(...Array(count(counts[state])).fill(cls));
  return classes;
}

const keyOf = (room) => `room:${room.area_id ?? 'none'}`;

function tile(room, wide, ctx) {
  const key = keyOf(room);
  const open = kept.openRoom() === key;
  const tone = TONES.includes(room.tone) ? room.tone : '';
  const node = el(
    'button',
    {
      cls: tone ? `room ${tone}` : 'room',
      attrs: {
        type: 'button',
        'aria-expanded': String(open),
        'aria-controls': open ? `here:${key}` : null,
        'data-keep': key,
        'data-tone': tone || null,
        style: wide ? 'grid-column:1/-1' : null,
      },
    },
    el('span', { cls: 'n' }, text('span', room.name), text('span', String(count(room.total)))),
    text('small', room.words),
    el('span', { cls: 'sq', attrs: { 'aria-hidden': 'true' } }, ...squaresOf(room).map((cls) => el('i', { cls }))),
  );
  node.addEventListener('click', () => {
    kept.setOpenRoom(kept.openRoom() === key ? null : key);
    kept.keepFocus(key);
    kept.changed();
  });
  return node;
}

const deviceRow = (ctx) => (found) => {
  const id = typeof found?.device_id === 'string' && found.device_id ? found.device_id : null;
  const said = [found?.name ?? '', ...list(found?.sentences).map((sentence) => text('small', sentence))];
  // Somebody who only reads gets no link to a page below /config.
  const head = id && !ctx.reader
    ? linkTo(`/config/devices/device/${encodeURIComponent(id)}`, { cls: 'dev', attrs: { 'data-keep': `dev:${id}` } }, ...said)
    : el('div', { cls: 'dev' }, ...said);
  const quip = typeof found?.quip === 'string' && found.quip ? text('span', found.quip, { cls: 'quip' }) : null;
  return el('li', {}, head, quip);
};

function details(room, ctx) {
  const devices = list(room.devices);
  const more = count(room.more_unknown);
  return el(
    'div',
    { cls: 'here', attrs: { id: `here:${keyOf(room)}` } },
    text('h2', room.name),
    devices.length ? el('ul', {}, ...devices.map(deviceRow(ctx))) : null,
    more ? text('small', ctx.words.moreDevices(more)) : null,
    !devices.length && !more ? text('small', ctx.words.allFineHere) : null,
  );
}

/** A tile, and right after it its details when it is the open one. */
function tileWithDetails(room, wide, ctx) {
  return [tile(room, wide, ctx), kept.openRoom() === keyOf(room) ? details(room, ctx) : null];
}

const box = (title, ...children) =>
  el('section', { cls: 'box' }, title ? text('h2', title) : null, ...children);

function legend(words) {
  const item = (cls, label) => el('span', {}, el('i', { cls }), label);
  return el(
    'div',
    { cls: 'legend', attrs: { style: 'padding:0 4px' } },
    text('span', words.legendTitle),
    item('problem', words.legendNow),
    item('notice', words.legendSoon),
    item('know', words.legendKnow),
    item('unknown', words.legendUnknown),
    item('', words.legendFine),
  );
}

function notChecked(content, words) {
  const groups = list(content.not_checked).filter((found) => found && typeof found.title === 'string');
  const others = count(content.others);
  if (!groups.length && !others) return null;
  return box(
    words.notChecked,
    ...groups.map((found) => {
      const names = list(found.names).map(String).join(', ');
      const more = count(found.more);
      return el(
        'div',
        { cls: 'row', attrs: { 'data-reason': found.reason ?? null } },
        mark('unknown', true),
        el('div', { cls: 't' }, found.title, text('small', more ? `${names} ${words.andMore(more)}` : names)),
      );
    }),
    others ? el('div', { cls: 'row' }, text('small', words.others(others))) : null,
  );
}

/** The content of the tab, drawn into a new element. */
export function renderHouse(content, lang, { reader = false } = {}) {
  const words = labels(lang);
  const floors = list(content?.floors).filter((floor) => floor && list(floor.rooms).length);
  const lone = content?.no_room && typeof content.no_room === 'object' ? content.no_room : null;
  if (!floors.length && !lone) {
    return emptyTab(words.noHouseTitle, words.noHouseSentence, words.openDevices, reader ? null : DEVICES);
  }
  const ctx = { words, reader };
  const onlyOne = floors.length === 1 && floors[0].floor_id === null;
  const parts = [];
  if (content?.has_rooms === false && !reader) {
    parts.push(box(words.noRoomsTitle, text('p', words.noRoomsSentence, { attrs: { style: 'margin-bottom:12px' } }), link(words.openAreas, AREAS)));
  }
  for (const floor of floors) {
    const name = onlyOne ? null : floor.name || words.otherRooms;
    parts.push(box(name, el('div', { cls: 'floor' }, ...list(floor.rooms).map((room) => tileWithDetails(room, false, ctx)))));
  }
  if (lone) parts.push(box(words.withoutRoom, el('div', { cls: 'floor' }, tileWithDetails(lone, true, ctx))));
  parts.push(legend(words));
  parts.push(notChecked(content ?? {}, words));
  return el('div', { cls: 'gap' }, ...parts);
}
