// @vitest-environment jsdom
// The expressions of the parrot and the switch "I have no sense of humour"
// (#186): drawn as text next to the title, in no label, and the joke on the
// switch with a false clock. The names are invented.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { renderHouse } from '../custom_components/dead_parrot/frontend/panel/house.js';
import { renderOverview } from '../custom_components/dead_parrot/frontend/panel/overview.js';
import { renderSettings } from '../custom_components/dead_parrot/frontend/panel/settings.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';
import { labels } from '../custom_components/dead_parrot/frontend/panel/texts.js';

const BOLD = 'Only <b>resting</b>';

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 1, 10, 57, 30));
  history.replaceState(null, '', '/dead_parrot/setup');
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const device = (quip) => ({
  device_id: 'dev_flap',
  name: 'Cat flap',
  room: 'Hall',
  sentences: ['Not reachable'],
  quip,
  actions: [],
});
const entry = (quip, deviceQuip = quip) => ({
  id: 'e1',
  title: 'Cat flap',
  subtitle: 'Not reachable · Workshop',
  quip,
  devices: [device(deviceQuip)],
  actions: [{ kind: 'mute', calls: [{ action: 'dead_parrot.mute', data: {} }], undo: [{ action: 'dead_parrot.unmute', data: {} }] }],
});
const overview = (quip) => ({ state: 'ok', tone: 'problem', title: 'T', subtitle: 'S', needs_you: 1, blocks: { now: [entry(quip)] } });
const room = (quip) => ({
  area_id: 'hall',
  name: 'Hall',
  total: 1,
  tone: 'problem',
  words: 'one problem',
  counts: { critical: 1 },
  devices: [device(quip)],
});
const house = (quip) => ({ floors: [{ floor_id: null, name: '', rooms: [room(quip)] }], has_rooms: true });
const muted = (quip) => ({
  messages: { targets: [] },
  groups: [],
  areas: {},
  muted: [{ device_id: 'dev_flap', check: 'offline', name: 'Cat flap', room: 'Hall', about: 'offline', until: null, quip }],
});

const names = (root) => [...root.querySelectorAll('button, a')].map((node) => node.textContent);
const quips = (root) => [...root.querySelectorAll('.quip')].map((node) => node.textContent);

describe('the expression in rows, details, rooms and Muted', () => {
  it('is behind the title, with " · ", when there is one', () => {
    kept.setOpen('e1', true);
    const root = renderOverview(overview('Ex-Papagei'), 'de');
    const title = root.querySelector('[data-entry] .t > span');
    expect(title.textContent).toBe('Cat flap · Ex-Papagei');
    expect(title.querySelector('.quip').textContent).toBe('Ex-Papagei');
    expect(quips(root)).toEqual(['Ex-Papagei', 'Ex-Papagei']);
  });

  it('is not there when `quip` is null or missing', () => {
    kept.setOpen('e1', true);
    const root = renderOverview(overview(null), 'en');
    expect(root.querySelector('[data-entry] .t > span').textContent).toBe('Cat flap');
    expect(quips(root)).toEqual([]);
    expect(quips(renderHouse(house(undefined), 'en'))).toEqual([]);
    expect(quips(renderSettings(muted(null), 'en', { part: 'muted' }))).toEqual([]);
  });

  it('is in a room of the tab House and in Muted', () => {
    kept.setOpenRoom('room:hall');
    expect(quips(renderHouse(house('Resting'), 'en'))).toEqual(['Resting']);
    const list = renderSettings(muted('Only resting'), 'en', { part: 'muted' });
    expect(list.querySelector('[data-mute] .t > span').textContent).toBe('Cat flap · Hall · Only resting');
  });

  it('shows markup as text', () => {
    kept.setOpen('e1', true);
    kept.setOpenRoom('room:hall');
    for (const root of [
      renderOverview(overview(BOLD), 'en'),
      renderHouse(house(BOLD), 'en'),
      renderSettings(muted(BOLD), 'en', { part: 'muted' }),
    ]) {
      expect(root.querySelector('b')).toBeNull();
      expect(quips(root).every((found) => found === BOLD)).toBe(true);
    }
  });

  it('changes no name of a button or link', () => {
    kept.setOpen('e1', true);
    kept.setOpenRoom('room:hall');
    const pairs = [
      [renderOverview(overview('Ex-Papagei'), 'en'), renderOverview(overview(null), 'en')],
      [renderHouse(house('Resting'), 'en'), renderHouse(house(null), 'en')],
      [renderSettings(muted('Only resting'), 'en', { part: 'muted' }), renderSettings(muted(null), 'en', { part: 'muted' })],
    ];
    for (const [with_, without] of pairs) {
      expect(names(with_)).toEqual(names(without));
      expect(with_.querySelectorAll('button .quip, a .quip')).toHaveLength(0);
    }
  });

  it('cannot push the page sideways at 320 px: long words may break', () => {
    expect(STYLE).toMatch(/\.row>\.t\{[^}]*overflow-wrap:anywhere/);
    expect(STYLE).toMatch(/li>\.quip\{[^}]*overflow-wrap:anywhere/);
    expect(STYLE).toMatch(/a\.dev\{[^}]*overflow-wrap:anywhere/);
  });
});

// --- the switch ------------------------------------------------------------------

function open({ plain = false, reduced = false } = {}) {
  vi.stubGlobal('matchMedia', (query) => ({ matches: reduced && query.includes('reduce'), media: query }));
  const subs = [];
  const made = [];
  const hass = {
    user: { is_admin: true },
    locale: { language: 'en', time_format: '24', time_zone: 'server' },
    config: { time_zone: 'UTC' },
    language: 'en',
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: { subscribeMessage: vi.fn(async (callback) => (subs.push(callback), () => {})) },
    callService: vi.fn((domain, service, data) => {
      const found = { domain, service, data };
      found.promise = new Promise((resolve, reject) => Object.assign(found, { resolve, reject }));
      made.push(found);
      return found.promise;
    }),
  };
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path: '/setup' };
  document.body.append(page);
  const content = { messages: { targets: [] }, groups: [], muted: [], areas: {}, page: { plain }, needs_you: 0 };
  return vi.advanceTimersByTimeAsync(0).then(() => {
    subs.at(-1)(content);
    return { page, made, send: (next) => subs.at(-1)(next), content };
  });
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const sheet = (page) => $(page, '[data-field="plain"] .joke').getAttribute('data-state');
const toggle = (page) => $(page, '[data-field="plain"] button.switch');
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const words = labels('en');

describe('the switch "I have no sense of humour"', () => {
  it('is the last row of "This page", off from the start, with its line below', async () => {
    const { page } = await open();
    const rows = page.shadowRoot.querySelectorAll('[data-box="page"] .row');
    expect(rows[rows.length - 1].getAttribute('data-field')).toBe('plain');
    expect(toggle(page).getAttribute('aria-checked')).toBe('false');
    expect(toggle(page).getAttribute('aria-labelledby')).toBe('l-plain');
    expect($(page, '#l-plain').textContent).toBe('I have no sense of humour');
    expect($(page, '[data-field="plain"] small').textContent).toBe('Plain words only, and no dead birds.');
    expect(sheet(page)).toBe('open');
    expect($(page, '[data-field="plain"] .joke').getAttribute('aria-hidden')).toBe('true');
  });

  it('sends exactly set_page with plain, at once, and laughs 0.8 s before it locks', async () => {
    const { page, made } = await open();
    toggle(page).click();
    await tick();
    expect(made.map(({ domain, service, data }) => [domain, service, data])).toEqual([['dead_parrot', 'set_page', { plain: true }]]);
    // The action is on its way while the sheet still laughs.
    expect(sheet(page)).toBe('laughing');
    made[0].resolve();
    await tick(799);
    expect(sheet(page)).toBe('laughing');
    await tick(1);
    expect(sheet(page)).toBe('locked');
    expect(toggle(page).getAttribute('aria-checked')).toBe('true');
    const line = $(page, '[data-field="plain"] [role="status"]');
    expect(line.textContent).toBe(words.noHumourOn);
    expect(line.textContent).toBe('Saved. The funniest joke in the world is locked away. Nobody was hurt.');
  });

  it('opens again when switched off, with the other line', async () => {
    const { page, made } = await open({ plain: true });
    toggle(page).click();
    await tick();
    expect(made[0].data).toEqual({ plain: false });
    made[0].resolve();
    await tick();
    expect(sheet(page)).toBe('open');
    expect($(page, '[data-field="plain"] [role="status"]').textContent).toBe(
      'Saved. Careful, a deadly joke: read one word at a time.',
    );
  });

  it('ends in the right state when switched twice within 0.8 s', async () => {
    const { page, made } = await open();
    toggle(page).click();
    await tick();
    made[0].resolve();
    await tick(300);
    toggle(page).click();
    await tick();
    made[1].resolve();
    await tick(2000);
    expect(made.map((call) => call.data)).toEqual([{ plain: true }, { plain: false }]);
    expect(sheet(page)).toBe('open');
    expect(toggle(page).getAttribute('aria-checked')).toBe('false');
    // And on again: it laughs anew and ends locked.
    toggle(page).click();
    await tick();
    made[2].resolve();
    await tick(800);
    expect(sheet(page)).toBe('locked');
  });

  it('does not laugh with reduced motion', async () => {
    const { page, made } = await open({ reduced: true });
    toggle(page).click();
    await tick();
    expect(made).toHaveLength(1);
    expect(sheet(page)).toBe('locked');
    made[0].resolve();
    await tick();
    expect(sheet(page)).toBe('locked');
  });

  it('is locked from the start, without a laugh, when the setting is on', async () => {
    const { page } = await open({ plain: true });
    expect(sheet(page)).toBe('locked');
    expect(toggle(page).getAttribute('aria-checked')).toBe('true');
    await tick(1000);
    expect(sheet(page)).toBe('locked');
  });

  it('goes back when refused: switch and sheet, with a sentence, and the focus stays', async () => {
    const { page, made } = await open();
    toggle(page).focus();
    toggle(page).click();
    await tick();
    expect(sheet(page)).toBe('laughing');
    made[0].reject(new Error('Not allowed'));
    await tick();
    expect(sheet(page)).toBe('open');
    expect(toggle(page).getAttribute('aria-checked')).toBe('false');
    expect($(page, '[data-field="plain"] [role="alert"]').textContent).toContain('Not allowed');
    expect($(page, '[data-field="plain"] [role="status"]')).toBeNull();
    expect(page.shadowRoot.activeElement?.getAttribute('data-keep')).toBe('field:plain');
    await tick(2000);
    expect(sheet(page)).toBe('open');
  });
});
