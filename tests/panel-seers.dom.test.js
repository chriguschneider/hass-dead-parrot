// @vitest-environment jsdom
// Who sees the page (#225): the box *This page*, the page behind its row, and a
// user who is no administrator and only reads.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';

const USERS = {
  users: [
    { id: 'u_robin', name: 'Robin', admin: true, sees: true, pending: false },
    { id: 'u_kim', name: 'Kim', admin: false, sees: true, pending: false },
    { id: 'u_alex', name: 'Alex', admin: false, sees: false, pending: true },
  ],
  show_in_sidebar: true,
};

const settingsContent = () => ({
  messages: { targets: [], summary_time: '08:00:00', urgent_breaks_through: true, say_when_over: false, language: 'auto' },
  groups: [],
  muted: [],
  areas: { devices: '', groups: '', batteries: '', messages: '', muted: '' },
  needs_you: 0,
});

function makeSender({ answer = USERS, refuse = null } = {}) {
  const sent = [];
  const send = vi.fn(async (msg) => {
    sent.push(msg);
    if (msg.type === 'dead_parrot/viewers') return answer;
    if (refuse) throw { code: 'not_allowed', message: refuse };
    const users = USERS.users.map((user) => {
      const change = (msg.changes ?? []).find((one) => one.user_id === user.id);
      return change ? { ...user, sees: change.sees, pending: false } : user;
    });
    return { users, show_in_sidebar: msg.show_in_sidebar ?? true };
  });
  return { sent, send };
}

async function open({ path = '/setup', admin = true, sender = makeSender(), content = settingsContent(), subscribe } = {}) {
  const subs = [];
  const hass = {
    user: { is_admin: admin },
    locale: { language: 'en' },
    language: 'en',
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: {
      subscribeMessage: subscribe ?? vi.fn(async (callback, msg) => {
        subs.push({ callback, msg });
        return () => {};
      }),
      sendMessagePromise: sender.send,
    },
    callService: vi.fn(async () => ({})),
  };
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path };
  document.body.append(page);
  await vi.advanceTimersByTimeAsync(0);
  if (subs.length) subs.at(-1).callback(content);
  await vi.advanceTimersByTimeAsync(0);
  const go = (next) => {
    page.route = { prefix: '/dead_parrot', path: next };
  };
  return { page, subs, sender, go, send: (next) => subs.at(-1).callback(next) };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 2, 10, 0, 0));
  history.replaceState(null, '', '/dead_parrot/setup');
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
});

describe('the box This page', () => {
  it('has the switch, who sees the page with the names, all other options and the humour, in this order', async () => {
    const { page } = await open();
    const box = $(page, '[data-box="page"]');
    expect([...box.querySelectorAll('.row .t')].map((t) => t.firstChild.textContent)).toEqual([
      'Show in the sidebar',
      'Who sees the page',
      'All other options',
      'I have no sense of humour',
    ]);
    expect(box.querySelector('[data-names]').textContent).toBe('Kim');
    expect(box.querySelector('[data-field="sidebar"] [role=switch]').getAttribute('aria-checked')).toBe('true');
    expect(box.textContent).not.toContain('Hide or move it');
  });

  it('says only administrators while nobody else is switched on', async () => {
    const answer = { users: [USERS.users[0]], show_in_sidebar: true };
    const { page } = await open({ sender: makeSender({ answer }) });
    expect($(page, '[data-names]').textContent).toBe('only administrators');
  });

  it('leads to its page by a press on the row', async () => {
    const { page, go } = await open();
    $(page, '[data-row="seers"]').click();
    expect(window.location.pathname).toBe('/dead_parrot/setup/seers');
    go('/setup/seers');
    await tick();
    expect($(page, 'h1').textContent).toBe('Who sees the page');
  });

  it('sends exactly one change for the sidebar switch and says Saved', async () => {
    const { page, sender } = await open();
    $(page, '[data-field="sidebar"] [role=switch]').click();
    await tick();
    const saves = sender.sent.filter((msg) => msg.type === 'dead_parrot/viewers/save');
    expect(saves).toEqual([{ type: 'dead_parrot/viewers/save', show_in_sidebar: false }]);
    expect($(page, '[data-field="sidebar"] .saved').textContent).toBe('Saved');
    expect($(page, '[data-field="sidebar"] [role=switch]').getAttribute('aria-checked')).toBe('false');
  });

  it('puts the old value back and says why when the server refuses', async () => {
    const { page } = await open({ sender: makeSender({ refuse: 'No way' }) });
    $(page, '[data-field="sidebar"] [role=switch]').click();
    await tick();
    expect($(page, '[data-field="sidebar"] [role=switch]').getAttribute('aria-checked')).toBe('true');
    expect($(page, '[data-field="sidebar"] .error').textContent).toBe('No way');
    expect($(page, '[data-field="sidebar"] .saved')).toBeNull();
  });
});

describe('the page Who sees the page', () => {
  it('has one row per user: a letter, the name, Administrator, and a switch only for the others', async () => {
    const { page } = await open({ path: '/setup/seers' });
    const rows = $$(page, '[data-user]');
    expect(rows.map((row) => row.getAttribute('data-user'))).toEqual(['u_robin', 'u_kim', 'u_alex']);
    expect(rows.map((row) => row.querySelector('.person').textContent)).toEqual(['R', 'K', 'A']);
    expect(rows[0].querySelector('.t').textContent).toBe('RobinAdministrator');
    expect(rows[0].querySelector('[role=switch]')).toBeNull();
    expect(rows[0].querySelector('.always').textContent).toBe('always');
    expect(rows.slice(1).map((row) => row.querySelector('[role=switch]').getAttribute('aria-checked'))).toEqual(['true', 'false']);
    const notes = $$(page, '.note').map((n) => n.textContent);
    expect(notes).toEqual([
      'Who is switched off has no entry in the sidebar and cannot open the page by its address either.',
      'Who is switched on can read the page. Only administrators can change something.',
    ]);
    expect(rows[2].textContent).toContain('The entry goes when this person opens Home Assistant the next time.');
    expect(rows[1].textContent).not.toContain('The entry goes');
  });

  it('sends exactly one change per switch', async () => {
    const { page, sender } = await open({ path: '/setup/seers' });
    $(page, '[data-user="u_alex"] [role=switch]').click();
    await tick();
    const saves = sender.sent.filter((msg) => msg.type === 'dead_parrot/viewers/save');
    expect(saves).toEqual([{ type: 'dead_parrot/viewers/save', changes: [{ user_id: 'u_alex', sees: true }] }]);
    expect($(page, '[data-user="u_alex"] .saved').textContent).toBe('Saved');
    expect($(page, '[data-user="u_alex"] [role=switch]').getAttribute('aria-checked')).toBe('true');
    expect($(page, '[data-user="u_alex"]').textContent).not.toContain('The entry goes');
  });

  it('puts the old value back and says why on a refusal', async () => {
    const { page } = await open({ path: '/setup/seers', sender: makeSender({ refuse: 'Unknown user' }) });
    $(page, '[data-user="u_kim"] [role=switch]').click();
    await tick();
    expect($(page, '[data-user="u_kim"] [role=switch]').getAttribute('aria-checked')).toBe('true');
    expect($(page, '[data-user="u_kim"] .error').textContent).toBe('Unknown user');
  });

  it('goes back to the first view', async () => {
    const { page, go } = await open({ path: '/setup/seers' });
    $(page, '.way-back button').click();
    expect(window.location.pathname).toBe('/dead_parrot/setup');
    go('/setup');
    await tick();
    expect($(page, '[data-box="page"]')).not.toBeNull();
  });
});

describe('a user who is no administrator', () => {
  const overview = () => ({
    state: 'problems',
    tone: 'problem',
    title: '1 device needs you now',
    subtitle: 'and one more',
    needs_you: 2,
    link: '/config/integrations/integration/dead_parrot',
    muted: 2,
    blocks: {
      now: [
        {
          id: 'e1',
          title: 'Garden sensor',
          subtitle: 'offline',
          link: '/config/integrations/integration/zha',
          history: null,
          text: 'Nobody has seen it.',
          devices: [{ device_id: 'dev_garden', name: 'Garden sensor', room: 'Garden', sentences: [] }],
        },
      ],
      soon: [],
      know: [],
    },
  });

  const house = () => ({
    has_rooms: false,
    floors: [
      {
        floor_id: null,
        name: '',
        rooms: [
          {
            area_id: 'garden',
            name: 'Garden',
            total: 1,
            tone: 'problem',
            words: '1 problem',
            counts: { critical: 1 },
            devices: [{ device_id: 'dev_garden', name: 'Garden sensor', sentences: ['offline'] }],
          },
        ],
      },
    ],
  });

  it('subscribes, has no Setup tab, and is taken from its address to Today', async () => {
    const { page, subs } = await open({ path: '/setup/seers', admin: false });
    expect(subs[0].msg.tab).toBe('overview');
    expect($$(page, '[role=tab]').map((tab) => tab.textContent)).toEqual(['Today', 'House']);
    expect(window.location.pathname).toBe('/dead_parrot/today');
  });

  it('has no button with a call and no link below /config on Today, with a battery question and a mute', async () => {
    const content = overview();
    // A server that wrongly sent actions: the page still draws no button for them.
    content.blocks.now[0].actions = [
      { kind: 'mute', calls: [{ action: 'dead_parrot.mute', data: {} }], undo: [{ action: 'dead_parrot.unmute', data: {} }] },
      { kind: 'battery_yes', calls: [{ action: 'dead_parrot.answer_battery', data: {} }] },
    ];
    const { page } = await open({ path: '/today', admin: false, content });
    const view = $(page, '[data-entry="e1"] button[aria-expanded]');
    expect(view.textContent).toBe('View');
    view.click();
    await tick();
    expect($$(page, 'a[href^="/config"]')).toHaveLength(0);
    expect($$(page, '[data-entry="e1"] .acts button').map((b) => b.textContent)).toEqual(['View']);
    expect($(page, '[data-entry="e1"] .more-in').textContent).toContain('Garden sensor');
    expect($(page, '[data-keep="muted"]')).toBeNull();
    expect($(page, 'p.all small').textContent).not.toBe('');
    expect($(page, 'p.all a')).toBeNull();
  });

  it('has no link below /config on House', async () => {
    const { page } = await open({ path: '/house', admin: false, content: house() });
    $(page, '.room').click();
    await tick();
    expect($(page, '.here')).not.toBeNull();
    expect($$(page, 'a[href^="/config"]')).toHaveLength(0);
    expect($$(page, '.here li').map((li) => li.textContent)).toContain('Garden sensoroffline');
  });

  it('has no link on an empty House or a page that is not loaded', async () => {
    const empty = await open({ path: '/house', admin: false, content: { floors: [], no_room: null } });
    expect($$(empty.page, 'main a')).toHaveLength(0);
    expect($$(empty.page, '[role=tab]')).toHaveLength(2);
    document.body.replaceChildren();
    kept.forget();
    const notLoaded = await open({
      path: '/today',
      admin: false,
      content: { state: 'not_loaded', title: 'Not set up', subtitle: 'Wait.', link: '/config/integrations/integration/dead_parrot' },
    });
    expect($$(notLoaded.page, 'main a[href^="/config"]')).toHaveLength(0);
  });

  it('is told the page is not shared with it when the server says unauthorized', async () => {
    const subscribe = vi.fn(async () => {
      throw { code: 'unauthorized', message: 'Not allowed to see Dead Parrot' };
    });
    const { page } = await open({ path: '/today', admin: false, subscribe });
    expect($(page, 'main').textContent).toBe('This page is not shared with you.');
    expect($(page, 'main img.logo')).not.toBeNull();
    expect($$(page, '[role=tab]')).toHaveLength(0);
  });
});
