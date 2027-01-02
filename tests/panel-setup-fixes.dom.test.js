// @vitest-environment jsdom
// Fixes to *Setup* found while trying it before a release (#243), with invented
// devices and groups.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';

const group = (id, name, own) => ({
  group_id: id,
  key: own ? null : id,
  name,
  own,
  devices: 2,
  level: 'daily',
  after: 60,
  level_set: false,
  after_set: false,
  default: { level: 'daily', after: 60 },
});
const LAMPS = group('g_lamps', 'Holiday lamps', true);
const WIFI = group('g_wifi', 'Wi-Fi', false);

const content = (over = {}) => ({
  messages: { targets: [], summary_time: '08:00:00', urgent_breaks_through: true, say_when_over: false, language: 'auto' },
  groups: [WIFI, LAMPS],
  muted: [{ device_id: 'd_lamp', name: 'Hall lamp', check: null, until: null }],
  devices: {
    checked: 11,
    left_out: [{ device_id: 'd_test', name: 'Test button', room: null }],
    radios: ['wifi', 'bluetooth', 'zwave', 'zigbee'].map((radio) => ({ radio, on: true })),
  },
  batteries: [{ device_id: 'd_gate', name: 'Gate contact', room: 'Garden', type: null, quantity: null, source: null }],
  battery_types: ['AA'],
  setup: { pending: false, step: 0 },
  areas: {},
  needs_you: 0,
  ...over,
});

const USERS = { users: [{ id: 'u_kim', name: 'Kim', admin: false, sees: false, pending: false }], show_in_sidebar: true };

async function open(path, { language = 'en', subscribe, admin = true, first = content() } = {}) {
  const subs = [];
  const made = [];
  history.replaceState(null, '', `/dead_parrot${path}`);
  const hass = {
    user: { is_admin: admin },
    locale: { language, time_format: '24', time_zone: 'server' },
    config: { time_zone: 'UTC' },
    language,
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: {
      sendMessagePromise: vi.fn(async (msg) => (msg.type === 'dead_parrot/viewers' ? USERS : { devices: [] })),
      subscribeMessage:
        subscribe ??
        vi.fn(async (callback, msg) => {
          subs.push({ callback, msg });
          return () => {};
        }),
    },
    callService: vi.fn((domain, service, data) => {
      let settle;
      const promise = new Promise((resolve, reject) => {
        settle = { resolve, reject };
      });
      made.push({ action: `${domain}.${service}`, data, ...settle });
      return promise;
    }),
  };
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path };
  document.body.append(page);
  await tick();
  subs.at(-1)?.callback(first);
  await tick();
  const go = async (next) => {
    page.route = { prefix: '/dead_parrot', path: next };
    await tick();
  };
  return { page, hass, made, subs, go, send: (next) => subs.at(-1).callback(next) };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const tick = () => vi.advanceTimersByTimeAsync(0);
const keyed = (page, key) => $$(page, '[data-keep]').find((node) => node.getAttribute('data-keep') === key);

/** The selectors of the style rules that set `declaration`. */
const rulesWith = (declaration) =>
  STYLE.replace(/\/\*[\s\S]*?\*\//g, '')
    .split('}')
    .filter((rule) => rule.includes(declaration))
    .map((rule) => rule.split('{').at(-2).trim())
    .filter((selector) => !selector.startsWith('@'));
const noLineAbove = (node) => rulesWith('border-top:0').some((selector) => node.matches(selector));

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 2, 10, 0, 0));
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('a setup that is not finished', () => {
  const pending = content({ setup: { pending: true, step: 2 } });
  const notice = (page) => $(page, '[data-box="pending"]');

  it.each(['/setup/overview', '/setup/messages'])('says at %s that no message is sent, and finishes there', async (path) => {
    const { page, made } = await open(path, { first: pending });
    expect(notice(page).textContent).toContain('No messages yet');
    expect(notice(page).textContent).toContain('Dead Parrot sends nothing, not even what is critical.');
    keyed(page, 'pending:finish').click();
    await tick();
    expect(made.map((call) => [call.action, call.data])).toEqual([['dead_parrot.set_setup', { done: true }]]);
    made[0].resolve();
    await tick();
    expect(notice(page)).toBeNull();
    expect(location.pathname).toBe(`/dead_parrot${path}`);
  });

  it('keeps the notice and says why when finishing is refused', async () => {
    const { page, made } = await open('/setup/overview', { first: pending });
    keyed(page, 'pending:finish').click();
    await tick();
    made[0].reject({ message: 'Not loaded' });
    await tick();
    expect(notice(page).textContent).toContain('Not loaded');
  });

  it('says it in German', async () => {
    const { page } = await open('/setup/overview', { first: pending, language: 'de' });
    expect(notice(page).textContent).toContain('Noch keine Meldungen');
  });

  it('says nothing once the setup is done', async () => {
    const { page } = await open('/setup/overview');
    expect(notice(page)).toBeNull();
  });
});

describe('deleting a group', () => {
  it('goes back one entry only, although the group is gone before the action answers', async () => {
    const { page, made, send, go } = await open('/setup/groups');
    keyed(page, 'group:g_lamps:open').click();
    await go('/setup/group/g_lamps');
    const back = vi.spyOn(history, 'back').mockImplementation(() => {});
    keyed(page, 'group:g_lamps:delete').click();
    await tick();
    $$(page, 'button').find((node) => node.textContent === 'Delete group').click();
    await tick();
    send(content({ groups: [WIFI] }));
    await tick();
    send(content({ groups: [WIFI], needs_you: 1 }));
    await tick();
    made[0].resolve();
    await tick();
    expect(back).toHaveBeenCalledTimes(1);
  });
});

describe('switched off while the page is open', () => {
  it('loses what was read and says the page is not shared', async () => {
    let shared = true;
    let push;
    const subscribe = vi.fn(async (callback) => {
      if (!shared) throw { code: 'unauthorized', message: 'Not allowed to see Dead Parrot' };
      push = callback;
      callback({ floors: [{ floor_id: 'f', name: 'Secret floor', rooms: [{ area_id: 'a', name: 'Secret room', devices: [] }] }], no_room: null, needs_you: 3 });
      return () => {};
    });
    const { page } = await open('/house', { admin: false, subscribe });
    expect($(page, 'main').textContent).toContain('Secret floor');
    shared = false;
    push({ state: 'revoked' });
    await tick();
    expect($(page, 'main').textContent).toBe('This page is not shared with you.');
    expect($$(page, '[role=tab]')).toHaveLength(0);
    expect(kept.contentOf('house')).toBeNull();
  });
});

describe('looks', () => {
  it('does not dim Check again next to a device left out', async () => {
    const { page } = await open('/setup/devices');
    const button = keyed(page, 'back:d_test');
    const pale = rulesWith('opacity:.6').filter((selector) => selector.includes('.pale'));
    for (let node = button; node && !node.matches('.row'); node = node.parentElement) {
      expect(pale.some((selector) => node.matches(selector))).toBe(false);
    }
    expect(pale.some((selector) => $(page, '[data-device="d_test"] > .t').matches(selector))).toBe(true);
  });

  it('shows no empty box Entered', async () => {
    const { page } = await open('/setup/batteries');
    expect($(page, '[data-box="missing"]')).not.toBeNull();
    expect($(page, '[data-box="entered"]')).toBeNull();
  });

  it.each([
    ['/setup/group/g_wifi', 'group'],
    ['/setup/group/g_lamps', 'group'],
    ['/setup/muted', 'muted'],
    ['/setup/seers', 'seers'],
  ])('has no line above the first row of %s', async (path, box) => {
    const { page } = await open(path);
    const first = $(page, `[data-box="${box}"] > :first-child`);
    expect(first.matches('.row')).toBe(true);
    expect(noLineAbove(first)).toBe(true);
    if (first.nextElementSibling?.matches('.row')) expect(noLineAbove(first.nextElementSibling)).toBe(false);
  });

  it('has the radios in the order of the shared design, each with its symbol', async () => {
    const { page, made } = await open('/setup/devices');
    const rows = $$(page, '[data-radio]');
    expect(rows.map((row) => row.getAttribute('data-radio'))).toEqual(['zigbee', 'wifi', 'bluetooth', 'zwave']);
    expect(rows.every((row) => row.querySelector('.round svg'))).toBe(true);
    keyed(page, 'radio:zwave').click();
    expect(made[0].data).toEqual({ radios: ['wifi', 'bluetooth', 'zigbee'] });
  });
});

describe('step 1 with a device left out', () => {
  it.each([
    ['en', 'Found: 12 devices. 11 are checked, 1 is left out. Take away only what should not be.'],
    ['de', 'Gefunden: 12 Geräte. 11 werden geprüft, 1 ist ausgelassen. Nimm nur weg, was nicht geprüft werden soll.'],
  ])('does not say that all are checked (%s)', async (language, sentence) => {
    const { page } = await open('/setup/start-1', { language });
    expect($(page, '[data-box="step"] > p').textContent).toBe(sentence);
  });
});
