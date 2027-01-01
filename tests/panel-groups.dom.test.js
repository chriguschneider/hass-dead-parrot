// @vitest-environment jsdom
// The area Groups of the tab `settings` (ADR-0014 section 8): what each group
// says, the two selects under its row and what they call, with invented groups.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { afterChoices } from '../custom_components/dead_parrot/frontend/panel/groups.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';
import { labels } from '../custom_components/dead_parrot/frontend/panel/texts.js';

const group = (over = {}) => ({
  group_id: 'g_network',
  key: 'network',
  name: 'Network',
  own: false,
  devices: 14,
  level: 'critical',
  after: 15,
  level_set: false,
  after_set: false,
  default: { level: 'critical', after: 15 },
  ...over,
});

const WIFI = group({
  group_id: 'g_wifi',
  key: 'wifi',
  name: 'Wi-Fi',
  devices: 98,
  level: 'daily',
  after: 720,
  default: { level: 'daily', after: 720 },
});
const OFTEN = group({ group_id: 'g_often', key: 'often_off', name: 'Often off', devices: 6, level: 'off', after: 720, level_set: true, default: { level: 'daily', after: 720 } });

const content = (groups = [group(), WIFI, OFTEN]) => ({
  messages: { targets: [], summary_time: '08:00:00', urgent_breaks_through: true, say_when_over: false, language: 'auto' },
  groups,
  muted: [],
  areas: { messages: '0 phones', groups: '3 groups', muted: 'nothing' },
  needs_you: 0,
});

async function open(first = content(), language = 'en') {
  const subs = [];
  const made = [];
  const hass = {
    user: { is_admin: true },
    locale: { language, time_format: '24', time_zone: 'server' },
    config: { time_zone: 'UTC' },
    language,
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: {
      subscribeMessage: vi.fn(async (callback, msg) => {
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
  page.route = { prefix: '/dead_parrot', path: '/setup/groups' };
  document.body.append(page);
  await vi.advanceTimersByTimeAsync(0);
  const send = (next) => subs.at(-1).callback(next);
  send(first);
  return { page, made, send };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const row = (page, id) => $(page, `[data-group="${id}"]`);
const tick = () => vi.advanceTimersByTimeAsync(0);
const calls = (made) => made.map(({ action, data }) => ({ action, data }));
const words = (node) => [...node.querySelector('.t').childNodes].map((n) => n.textContent);
const opens = (page, id) => row(page, id).querySelector('button').click();
const levelSelect = (page, id) => $(page, `#f-level-${id}`);
const afterSelect = (page, id) => $(page, `#f-after-${id}`);
const choose = (select, value) => {
  select.value = value;
  select.dispatchEvent(new Event('change', { bubbles: true }));
};

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 1, 10, 57, 30));
  history.replaceState(null, '', '/dead_parrot/setup/groups');
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
});

describe('the list', () => {
  it('has a row per group with level, waiting time and the number of devices', async () => {
    const { page } = await open();
    expect($$(page, '[data-group]').map((found) => words(found))).toEqual([
      ['Network', 'Report at once, after 15 minutes · 14 devices'],
      ['Wi-Fi', 'Once a day, after 12 hours · 98 devices'],
      ['Often off', 'Do not check · 6 devices'],
    ]);
    expect($(page, '[data-box="groups"] > small').textContent).toBe(labels('en').groupsNote);
    expect($$(page, 'select')).toHaveLength(0);
  });

  it('says it in German', async () => {
    const { page } = await open(content(), 'de');
    expect(words(row(page, 'g_network'))[1]).toBe('Sofort melden, nach 15 Minuten · 14 Geräte');
    expect(words(row(page, 'g_often'))[1]).toBe('Nicht prüfen · 6 Geräte');
    expect($(page, '[data-box="groups"] > small').textContent).toBe(
      'Gilt für alle Geräte darin. Ein einzelnes Gerät kann auf seiner Seite abweichen.',
    );
  });

  it('opens two labelled fields of 44 px under the row, the level first', async () => {
    const { page } = await open();
    opens(page, 'g_network');
    const fields = $$(page, '[data-group="g_network"] .more-in label.field');
    expect(fields.map((field) => field.querySelector('span').textContent)).toEqual(['When offline', 'After']);
    expect(levelSelect(page, 'g_network').closest('label')).toBe(fields[0]);
    expect([...levelSelect(page, 'g_network').options].map((o) => o.textContent)).toEqual([
      'Default: report at once',
      'Report at once',
      'Once a day',
      'Only show',
      'Do not check',
    ]);
    expect([...afterSelect(page, 'g_network').options].map((o) => o.textContent)).toEqual([
      '5 minutes', '15 minutes', '30 minutes', '1 hour', '4 hours', '12 hours', '20 hours', '1 day', '2 days', '7 days',
    ]);
    expect(levelSelect(page, 'g_network').value).toBe('default');
    expect(afterSelect(page, 'g_network').value).toBe('15');
    expect(row(page, 'g_network').querySelector('button').getAttribute('aria-expanded')).toBe('true');
  });

  it('hides the waiting time for a group that is not checked', async () => {
    const { page } = await open();
    opens(page, 'g_often');
    expect(levelSelect(page, 'g_often').value).toBe('off');
    expect(afterSelect(page, 'g_often')).toBeNull();
  });

  it('offers a waiting time that is not in the list', () => {
    expect(afterChoices(45)).toEqual([5, 15, 30, 45, 60, 240, 720, 1200, 1440, 2880, 10080]);
    expect(afterChoices(15)).toHaveLength(10);
  });

  it('has the words of the levels once, in texts.js', async () => {
    const { readFileSync } = await import('node:fs');
    const source = readFileSync('custom_components/dead_parrot/frontend/panel/groups.js', 'utf8');
    for (const word of ['Report at once', 'Once a day', 'Only show', 'Do not check', 'Sofort melden']) {
      expect(source).not.toContain(word);
    }
  });
});

describe('a change', () => {
  it('sends exactly one action with the one field that changed', async () => {
    const { page, made } = await open();
    opens(page, 'g_network');
    choose(levelSelect(page, 'g_network'), 'daily');
    expect(calls(made)).toEqual([
      { action: 'dead_parrot.set_check', data: { check: 'offline', group_id: 'g_network', level: 'daily' } },
    ]);
    made[0].resolve();
    await tick();
    choose(afterSelect(page, 'g_network'), '240');
    expect(calls(made).at(-1)).toEqual({
      action: 'dead_parrot.set_check',
      data: { check: 'offline', group_id: 'g_network', after: 240 },
    });
    expect(made).toHaveLength(2);
  });

  it('is disabled while saving, then says Saved in the row and shows the new value', async () => {
    const { page, made } = await open();
    opens(page, 'g_network');
    levelSelect(page, 'g_network').focus();
    choose(levelSelect(page, 'g_network'), 'info');
    expect(levelSelect(page, 'g_network').getAttribute('aria-disabled')).toBe('true');
    expect(afterSelect(page, 'g_network').getAttribute('aria-disabled')).toBe('true');
    // A second choice while saving is taken back and sends nothing.
    choose(afterSelect(page, 'g_network'), '30');
    expect(made).toHaveLength(1);
    expect(afterSelect(page, 'g_network').value).toBe('15');
    made[0].resolve();
    await tick();
    expect(levelSelect(page, 'g_network').hasAttribute('aria-disabled')).toBe(false);
    expect(levelSelect(page, 'g_network').value).toBe('info');
    expect(row(page, 'g_network').querySelector('.saved').textContent).toBe('Saved');
    expect(words(row(page, 'g_network'))[1]).toBe('Only show, after 15 minutes · 14 devices');
    expect(page.shadowRoot.activeElement).toBe(levelSelect(page, 'g_network'));
    expect($$(page, '.saved')).toHaveLength(1);
  });

  it('takes the default back with reset_check for the level only, and a waiting time that is set stays', async () => {
    const WAITING = group({ level: 'info', after: 240, level_set: true, after_set: true });
    const { page, made } = await open(content([WAITING]));
    opens(page, 'g_network');
    expect(levelSelect(page, 'g_network').value).toBe('info');
    choose(levelSelect(page, 'g_network'), 'default');
    expect(calls(made)).toEqual([
      { action: 'dead_parrot.reset_check', data: { check: 'offline', group_id: 'g_network', fields: ['level'] } },
    ]);
    made[0].resolve();
    await tick();
    expect(levelSelect(page, 'g_network').value).toBe('default');
    expect(afterSelect(page, 'g_network').value).toBe('240');
    expect(words(row(page, 'g_network'))[1]).toBe('Report at once, after 4 hours · 14 devices');
  });

  it('shows a waiting time that is not in the list, and it stays when only the level changes', async () => {
    const { page, made } = await open(content([group({ after: 45, after_set: true })]));
    opens(page, 'g_network');
    expect([...afterSelect(page, 'g_network').options].map((o) => o.textContent)).toContain('45 minutes');
    expect(afterSelect(page, 'g_network').value).toBe('45');
    choose(levelSelect(page, 'g_network'), 'daily');
    expect(made[0].data).toEqual({ check: 'offline', group_id: 'g_network', level: 'daily' });
    expect(made[0].data.after).toBeUndefined();
    made[0].resolve();
    await tick();
    expect(afterSelect(page, 'g_network').value).toBe('45');
  });

  it('brings the old value back and shows the error in that row when it is refused', async () => {
    const { page, made } = await open();
    opens(page, 'g_network');
    opens(page, 'g_wifi');
    choose(levelSelect(page, 'g_network'), 'off');
    made[0].reject(new Error('Unknown group'));
    await tick();
    expect(levelSelect(page, 'g_network').value).toBe('default');
    expect(afterSelect(page, 'g_network').value).toBe('15');
    expect(row(page, 'g_network').querySelector('.error').textContent).toContain('Unknown group');
    expect(row(page, 'g_wifi').querySelector('.error')).toBeNull();
    expect($(page, '.saved')).toBeNull();
    expect(words(row(page, 'g_network'))[1]).toBe('Report at once, after 15 minutes · 14 devices');
  });
});

describe('new content', () => {
  it('does not close a select that has the focus, and is drawn when it loses it', async () => {
    const { page, send } = await open();
    opens(page, 'g_network');
    const select = levelSelect(page, 'g_network');
    select.focus();
    send(content([group({ name: 'Network gear' }), WIFI, OFTEN]));
    await tick();
    expect(levelSelect(page, 'g_network')).toBe(select);
    expect(select.isConnected).toBe(true);
    expect(words(row(page, 'g_network'))[0]).toBe('Network');
    select.blur();
    await tick();
    expect(words(row(page, 'g_network'))[0]).toBe('Network gear');
    expect(levelSelect(page, 'g_network').isConnected).toBe(true);
  });

  it('is drawn at once when no select has the focus, and the open rows stay open', async () => {
    const { page, send } = await open();
    opens(page, 'g_network');
    send(content([group({ name: 'Network gear' }), WIFI, OFTEN]));
    await tick();
    expect(words(row(page, 'g_network'))[0]).toBe('Network gear');
    expect(levelSelect(page, 'g_network')).not.toBeNull();
  });
});
