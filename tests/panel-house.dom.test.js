// @vitest-environment jsdom
// The tab `house` (ADR-0014 section 7): floors, tiles, squares, details, the
// legend and the box "Not checked", with an invented house.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { SQUARES, renderHouse, squaresOf } from '../custom_components/dead_parrot/frontend/panel/house.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';
import { tabOfPath } from '../custom_components/dead_parrot/frontend/panel/tabs.js';

const COUNTS = { critical: 0, daily: 0, info: 0, affected: 0, muted: 0, unknown: 0, ok: 0 };

function room(name, counts = {}, extra = {}) {
  const all = { ...COUNTS, ...counts };
  const total = Object.values(all).reduce((a, b) => a + b, 0);
  const tone = all.critical ? 'problem' : all.daily ? 'notice' : all.unknown === total ? 'unknown' : null;
  return {
    area_id: name.toLowerCase().replaceAll(' ', '_'),
    name,
    total,
    counts: all,
    words: `words of ${name}`,
    tone,
    devices: [],
    more_unknown: 0,
    ...extra,
  };
}

const LIBRARY = room('Library', { critical: 1, daily: 2, info: 1, affected: 1, unknown: 1, ok: 3, muted: 1 }, {
  devices: [
    { device_id: 'dev 1', name: 'Garden sensor', state: 'critical', sentences: ['Offline for 2 days. Needs you now.'] },
    { device_id: null, name: 'Own check', state: 'daily', sentences: ['Own sentence.'] },
  ],
});
const STUDIO = room('Studio', { unknown: 3 }, {
  devices: [{ device_id: 'dev 2', name: 'Wall remote', state: 'unknown', sentences: ['Cannot be judged: it has only events.'] }],
  more_unknown: 12,
});
const PORCH = room('Porch', { ok: 4 });
const SHED = room('Shed', { daily: 1, ok: 2 });

const house = (over = {}) => ({
  has_rooms: true,
  floors: [
    { floor_id: 'up', name: 'Upstairs', rooms: [LIBRARY, STUDIO] },
    { floor_id: 'down', name: 'Downstairs', rooms: [PORCH, SHED] },
  ],
  no_room: room('No room', { ok: 2, info: 1 }, { area_id: null }),
  not_checked: [
    { reason: 'often_off', title: 'This kind of device is often switched off', names: ['Television', 'Speaker'], more: 3 },
    { reason: 'switched_off', title: 'You switched the check off', names: ['Lamp'], more: 0 },
  ],
  others: 143,
  ...over,
});

const draw = (content, lang = 'en') => {
  const node = renderHouse(content, lang);
  document.body.replaceChildren(node);
  return node;
};
const tiles = () => [...document.querySelectorAll('button.room')];
const tileOf = (name) => tiles().find((node) => node.querySelector('.n span').textContent === name);
const redraw = (content) => draw(content);

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
});

describe('floors and tiles', () => {
  it('has a box per floor with its tiles in the order sent', () => {
    draw(house());
    const boxes = [...document.querySelectorAll('section.box')];
    expect(boxes.map((b) => b.querySelector('h2').textContent)).toEqual(['Upstairs', 'Downstairs', 'Without a room', 'Not checked']);
    expect(tiles().map((t) => t.querySelector('.n span').textContent)).toEqual(['Library', 'Studio', 'Porch', 'Shed', 'No room']);
  });

  it('has the number of squares of each state from the counts, in order', () => {
    draw(house());
    const squares = [...tileOf('Library').querySelectorAll('.sq i')].map((i) => i.className);
    expect(squares).toEqual(['problem', 'notice', 'notice', 'know', 'know', 'unknown', '', '', '', '']);
    expect(squares).toHaveLength(LIBRARY.total);
    expect(tileOf('Library').querySelector('.sq').getAttribute('aria-hidden')).toBe('true');
    expect(tileOf('Library').querySelector('small').textContent).toBe('words of Library');
    expect(squaresOf(STUDIO)).toEqual(['unknown', 'unknown', 'unknown']);
    expect(SQUARES.map(([state]) => state)).toEqual(['critical', 'daily', 'info', 'affected', 'unknown', 'ok', 'muted']);
  });

  it('gives each tone its class, and none to a quiet tile', () => {
    draw(house());
    expect(tileOf('Library').classList.contains('problem')).toBe(true);
    expect(tileOf('Shed').classList.contains('notice')).toBe(true);
    expect(tileOf('Studio').classList.contains('unknown')).toBe(true);
    expect(tileOf('Porch').className).toBe('room');
    for (const cls of ['.room.problem', '.room.notice', '.room.unknown', 'i.problem', 'i.notice', 'i.know', 'i.unknown']) {
      expect(STYLE).toContain(cls);
    }
  });

  it('names a floor only when it is not the only one without a name', () => {
    draw(house({ floors: [{ floor_id: null, name: null, rooms: [PORCH] }] }));
    expect(document.querySelectorAll('.floor')[0].closest('section').querySelector('h2')).toBeNull();
    draw(house({ floors: [{ floor_id: 'up', name: 'Upstairs', rooms: [PORCH] }, { floor_id: null, name: null, rooms: [SHED] }] }));
    expect([...document.querySelectorAll('section.box h2')].map((h) => h.textContent)).toContain('Other rooms');
  });

  it('puts the tile without a room over the full width, and leaves it out when empty', () => {
    draw(house());
    expect(tileOf('No room').getAttribute('style')).toContain('grid-column:1/-1');
    draw(house({ no_room: null }));
    expect(document.body.textContent).not.toContain('Without a room');
  });

  it('says the words in German', () => {
    draw(house(), 'de');
    const heads = [...document.querySelectorAll('section.box h2')].map((h) => h.textContent);
    expect(heads).toContain('Ohne Raum');
    expect(heads).toContain('Nicht geprüft');
  });
});

describe('the legend', () => {
  it('names all five kinds of squares, each with its square', () => {
    draw(house());
    const items = [...document.querySelectorAll('.legend > span')].filter((s) => s.querySelector('i'));
    expect(items.map((s) => [s.querySelector('i').className, s.textContent])).toEqual([
      ['problem', 'now'],
      ['notice', 'soon'],
      ['know', 'good to know'],
      ['unknown', 'cannot be judged'],
      ['', 'fine or muted'],
    ]);
  });
});

describe('the details', () => {
  const click = (name) => {
    tileOf(name).click();
    redraw(house());
  };

  it('open directly after the tile, move to another and close on a second tap', () => {
    draw(house());
    click('Library');
    expect(tileOf('Library').getAttribute('aria-expanded')).toBe('true');
    expect(tileOf('Library').nextElementSibling.classList.contains('here')).toBe(true);
    expect(document.querySelectorAll('.here')).toHaveLength(1);
    click('Studio');
    expect(tileOf('Library').getAttribute('aria-expanded')).toBe('false');
    expect(tileOf('Studio').nextElementSibling.classList.contains('here')).toBe(true);
    expect(document.querySelectorAll('.here')).toHaveLength(1);
    click('Studio');
    expect(document.querySelectorAll('.here')).toHaveLength(0);
    expect(tileOf('Studio').getAttribute('aria-expanded')).toBe('false');
  });

  it('name the room, link each device to its page and say the reason of an unknown one', () => {
    draw(house());
    click('Library');
    const here = document.querySelector('.here');
    expect(here.querySelector('h2').textContent).toBe('Library');
    const links = [...here.querySelectorAll('a')];
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['/config/devices/device/dev%201']);
    expect(here.textContent).toContain('Offline for 2 days. Needs you now.');
    expect(here.textContent).toContain('Own check');
    click('Studio');
    expect(document.querySelector('.here').textContent).toContain('Cannot be judged: it has only events.');
    expect(document.querySelector('.here').textContent).toContain('and 12 more');
  });

  it('say that everything is fine when no device is named', () => {
    draw(house());
    click('Porch');
    expect(document.querySelector('.here').textContent).toContain('Everything is fine here.');
    draw(house());
    kept.setOpenRoom(null);
    kept.setOpenRoom('room:porch');
    draw(house());
    expect(document.querySelector('.here').textContent).toContain('Everything is fine here.');
  });

  it('survive a new content, and close without an error when the room is gone', () => {
    draw(house());
    click('Library');
    draw(house());
    expect(tileOf('Library').getAttribute('aria-expanded')).toBe('true');
    expect(() => draw(house({ floors: [{ floor_id: 'down', name: 'Downstairs', rooms: [PORCH] }] }))).not.toThrow();
    expect(document.querySelectorAll('.here')).toHaveLength(0);
  });

  it('remember the focus of the tile', () => {
    draw(house());
    click('Library');
    expect(kept.focus()).toBe('room:library');
    expect(tileOf('Library').getAttribute('data-keep')).toBe('room:library');
  });
});

describe('the box "Not checked"', () => {
  it('has a row per reason with its names, and how many others are none to watch', () => {
    draw(house());
    const box = [...document.querySelectorAll('section.box')].pop();
    const rows = [...box.querySelectorAll('.row')];
    expect(rows).toHaveLength(3);
    expect(rows[0].textContent).toContain('This kind of device is often switched off');
    expect(rows[0].textContent).toContain('Television, Speaker and 3 more');
    expect(rows[0].querySelector('.mark.unknown')).not.toBeNull();
    expect(rows[1].textContent).toContain('Lamp');
    expect(rows[2].textContent).toContain('143 more things');
  });

  it('is missing without a reason and without others', () => {
    draw(house({ not_checked: [], others: 0 }));
    expect(document.body.textContent).not.toContain('Not checked');
  });
});

describe('the states', () => {
  it('without rooms: a box with a button to the areas, then the devices', () => {
    draw(house({ has_rooms: false, floors: [], no_room: room('No room', { ok: 5 }, { area_id: null }) }));
    const first = document.querySelector('section.box');
    expect(first.querySelector('h2').textContent).toBe('No rooms yet');
    expect(first.querySelector('a').getAttribute('href')).toBe('/config/areas/dashboard');
    expect(tiles().map((t) => t.querySelector('.n span').textContent)).toEqual(['No room']);
  });

  it('without a device at all: the empty tab', () => {
    draw(house({ has_rooms: false, floors: [], no_room: null, not_checked: [], others: 0 }));
    expect(document.querySelector('.empty')).not.toBeNull();
    expect(document.querySelector('.empty a').getAttribute('href')).toBe('/config/devices/dashboard');
  });

  it('without floors: the rooms are in the box without a room', () => {
    draw(house({ floors: [], no_room: room('No room', { ok: 5 }, { area_id: null }) }));
    expect(tiles()).toHaveLength(1);
  });

  it('with nothing wrong anywhere: plain tiles', () => {
    draw(house({ floors: [{ floor_id: null, name: null, rooms: [PORCH] }], no_room: null }));
    expect(tileOf('Porch').className).toBe('room');
    expect(document.querySelectorAll('.sq i:not([class])').length + document.querySelectorAll('.sq i[class=""]').length).toBe(4);
  });

  it('with everything unknown: hatched tiles with dashed squares', () => {
    draw(house({ floors: [{ floor_id: null, name: null, rooms: [STUDIO] }], no_room: null }));
    expect(tileOf('Studio').classList.contains('unknown')).toBe(true);
    expect(document.querySelectorAll('.sq i.unknown')).toHaveLength(3);
  });

  it('writes names as text, never as HTML', () => {
    draw(house({ floors: [{ floor_id: 'x', name: '<b>Hall</b>', rooms: [room('<i>Den</i>', { ok: 1 })] }] }));
    expect(document.querySelector('b')).toBeNull();
    expect(tiles()[0].textContent).toContain('<i>Den</i>');
  });

  it('draws 450 devices in under 100 ms', () => {
    const rooms = Array.from({ length: 45 }, (_, i) => room(`Room ${i}`, { critical: 1, daily: 1, unknown: 1, ok: 7 }));
    const content = house({ floors: [{ floor_id: 'a', name: 'All', rooms }] });
    const start = performance.now();
    draw(content);
    expect(performance.now() - start).toBeLessThan(100);
    expect(document.querySelectorAll('.sq i').length).toBeGreaterThanOrEqual(450);
  });
});

describe('in the page', () => {
  const hass = (path) => ({
    user: { is_admin: true },
    locale: { language: 'en' },
    language: 'en',
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: {
      subscribeMessage: vi.fn(async (callback, msg) => {
        callback(msg.tab === 'house' ? house() : { state: 'empty', title: 'T', subtitle: 'S', blocks: {} });
        return () => {};
      }),
    },
  });

  it('knows the address of the tab and shows the bar with three tabs', async () => {
    expect(tabOfPath('/dead_parrot/house').key).toBe('house');
    const page = document.createElement(PANEL_TAG);
    page.hass = hass();
    page.narrow = false;
    page.route = { prefix: '/dead_parrot', path: '/house' };
    document.body.append(page);
    await new Promise((resolve) => setTimeout(resolve, 0));
    const root = page.shadowRoot;
    expect([...root.querySelectorAll('[role=tab]')].map((t) => t.textContent)).toEqual(['Today', 'House', 'Setup']);
    expect(root.querySelector('[role=tab][aria-selected=true]').id).toBe('tab-house');
    expect(root.querySelectorAll('button.room').length).toBe(5);
  });
});
