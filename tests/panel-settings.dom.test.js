// @vitest-environment jsdom
// The tab `settings` (ADR-0014 section 8): the first view, the areas Messages
// and Muted, and what each control calls, with invented phones and devices.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { untilText } from '../custom_components/dead_parrot/frontend/panel/settings.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';
import { labels } from '../custom_components/dead_parrot/frontend/panel/texts.js';
import { knownPath, partOfPath, tabOfPath } from '../custom_components/dead_parrot/frontend/panel/tabs.js';

const messages = (over = {}) => ({
  targets: [
    { target: 'notify.example_phone', name: 'Example phone', chosen: true },
    { target: 'notify.example_tablet', name: 'Example tablet', chosen: false },
  ],
  summary_time: '08:00:00',
  urgent_breaks_through: true,
  say_when_over: false,
  language: 'auto',
  ...over,
});

const ICE = {
  device_id: 'dev_ice',
  check: 'offline',
  name: 'Ice cream maker',
  room: 'Dining room',
  about: 'offline',
  until: '2027-03-21T12:00:00+00:00',
};
const LAMP = { device_id: 'dev_lamp', check: null, name: 'Old lamp', room: 'Shed', about: 'everything', until: null };

const content = (over = {}) => ({
  messages: messages(),
  groups: [],
  muted: [ICE, LAMP],
  areas: { devices: '40 checked, 2 left out', groups: '8 groups', batteries: '1 type missing', messages: '1 phone, summary at 08:00', muted: '2 problems' },
  needs_you: 0,
  ...over,
});

function makeCalls() {
  const made = [];
  const callService = vi.fn((domain, service, data) => {
    let settle;
    const promise = new Promise((resolve, reject) => {
      settle = { resolve, reject };
    });
    made.push({ domain, service, data, ...settle });
    return promise;
  });
  return { made, callService };
}

async function open(path = '/setup', first = content(), { language = 'en' } = {}) {
  const subs = [];
  const calls = makeCalls();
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
    callService: calls.callService,
  };
  hass.connection.sendMessagePromise = vi.fn(async (msg) => {
    if (msg.type === 'dead_parrot/viewers') return { users: [], show_in_sidebar: true };
    throw new Error(`unexpected ${msg.type}`);
  });
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path };
  document.body.append(page);
  await vi.advanceTimersByTimeAsync(0);
  const send = (next) => subs.at(-1).callback(next);
  send(first);
  const go = (next) => {
    page.route = { prefix: '/dead_parrot', path: next };
  };
  return { page, subs, calls, send, go };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const keyed = (page, key) => $$(page, '[data-keep]').find((node) => node.getAttribute('data-keep') === key);
const active = (page) => page.shadowRoot.activeElement;
const fieldRow = (page, field) => $(page, `[data-field="${field}"]`);
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const made = (calls) => calls.made.map(({ domain, service, data }) => ({ action: `${domain}.${service}`, data }));
const savedRows = (page) => $$(page, '.saved').map((node) => node.closest('.row, .box').getAttribute('data-field') ?? 'box');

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
});

describe('the first view', () => {
  it('has the areas and this page in two boxes', async () => {
    const { page } = await open();
    await tick();
    const [areas, own] = $$(page, 'section.box');
    expect(areas.querySelector('h2').textContent).toBe('Areas');
    const rows = [...areas.querySelectorAll('button.row')];
    expect(rows.map((row) => [...row.querySelector('.t').childNodes].map((n) => n.textContent))).toEqual([
      ['Devices', '40 checked, 2 left out'],
      ['Groups', '8 groups'],
      ['Battery types', '1 type missing'],
      ['Messages', '1 phone, summary at 08:00'],
      ['Muted', '2 problems'],
    ]);
    expect(rows.map((row) => row.querySelector('.round svg path').getAttribute('d').slice(0, 4))).toEqual(['M11,', 'M12,', 'M16,', 'M21,', 'M12,']);
    expect(own.querySelector('h2').textContent).toBe('This page');
    expect([...own.querySelectorAll('.row .t')].map((t) => t.textContent)).toEqual([
      'Show in the sidebar',
      'Who sees the pageonly administrators',
      'All other optionsMinutes until a device counts as gone and more, on the page of the integration',
      'I have no sense of humourPlain words only, and no dead birds.',
    ]);
    expect(own.querySelector('a.row').getAttribute('href')).toBe('/config/integrations/integration/dead_parrot');
    expect([...own.querySelectorAll('[role=switch]')].map((s) => s.getAttribute('aria-labelledby'))).toEqual(['l-sidebar', 'l-plain']);
  });

  it('says it in German', async () => {
    const { page } = await open('/setup', content(), { language: 'de' });
    expect($$(page, 'section.box h2').map((h) => h.textContent)).toEqual(['Bereiche', 'Diese Seite']);
    expect($$(page, '[data-area] .t').map((t) => t.firstChild.textContent)).toEqual(['Geräte', 'Gruppen', 'Batterietypen', 'Meldungen', 'Stumm']);
  });

  it('opens an area by a press on its row, and the whole row is the button', async () => {
    const { page, go } = await open();
    $(page, '[data-area="messages"]').click();
    expect(window.location.pathname).toBe('/dead_parrot/setup/messages');
    go('/setup/messages');
    expect($(page, 'h1').textContent).toBe('Messages');
    expect(active(page)).toBe($(page, 'h1'));
  });
});

describe('the address', () => {
  it('opens an area by its address and puts the focus on its name', async () => {
    const { page } = await open('/setup/muted');
    expect($(page, 'h1').textContent).toBe('Muted');
    expect(active(page)).toBe($(page, 'h1'));
    expect($(page, 'section.box[data-box="muted"]')).not.toBeNull();
  });

  it('draws the row of the way back: a round arrow button, then the title', async () => {
    const { page } = await open('/setup/muted');
    const way = $(page, '.way-back');
    expect([...way.children].map((child) => child.tagName)).toEqual(['BUTTON', 'H1']);
    expect(way.querySelector('button path').getAttribute('d')).toBe(
      'M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z',
    );
    expect(way.querySelector('h1').textContent).toBe('Muted');
  });

  it('knows only the areas that work', () => {
    expect(tabOfPath('/dead_parrot/setup/messages').key).toBe('settings');
    expect(tabOfPath('/dead_parrot/setup').parts).toEqual(['devices', 'groups', 'batteries', 'messages', 'muted', 'newgroup', 'leaveout', 'seers', 'overview', 'start-1', 'start-2', 'start-3', 'start-4', 'start-5', 'start-6']);
    expect(tabOfPath('/dead_parrot/setup').idParts).toEqual(['group', 'editgroup']);
  });

  it('knows a group or its form by an id, and nothing else with one', () => {
    for (const path of ['/setup/group/g_wifi', '/setup/editgroup/g_wifi', '/setup/newgroup', '/setup/groups/']) {
      expect(knownPath(`/dead_parrot${path}`), path).toBe(true);
    }
    for (const path of ['/setup/group', '/setup/group/', '/setup/group/a/b', '/setup/newgroup/x', '/setup/messages/x', '/setup/other/x']) {
      expect(knownPath(`/dead_parrot${path}`), path).toBe(false);
    }
    expect(partOfPath('/dead_parrot/setup/group/g_wifi')).toBe('group/g_wifi');
  });

  it('goes back with the arrow and with the Back button, the focus on the row', async () => {
    const { page, go } = await open('/setup/messages');
    const arrow = keyed(page, 'area-back');
    expect(arrow.getAttribute('aria-label')).toBe('Back');
    arrow.click();
    expect(window.location.pathname).toBe('/dead_parrot/setup');
    go('/setup');
    expect($(page, 'h1')).toBeNull();
    expect(active(page)).toBe(keyed(page, 'area:messages'));
  });

  it('goes back with the Back button of the browser to the row too', async () => {
    const { page, go } = await open('/setup');
    $(page, '[data-area="muted"]').click();
    go('/setup/muted');
    expect(active(page)).toBe($(page, 'h1'));
    go('/setup');
    expect(active(page)).toBe(keyed(page, 'area:muted'));
  });
});

describe('Messages: send to', () => {
  const on = (page, target) => keyed(page, `target:${target}`).getAttribute('aria-checked');

  it('is one switch per target, and no checkbox and no Save', async () => {
    const { page } = await open('/setup/messages');
    const rows = $$(page, '[data-box="targets"] .row');
    expect(rows.map((row) => row.querySelector('.t').textContent)).toEqual(['Example phone', 'Example tablet']);
    expect(rows.map((row) => row.querySelector('[role=switch]').getAttribute('aria-checked'))).toEqual(['true', 'false']);
    expect($(page, '[data-box="targets"] input')).toBeNull();
    expect(keyed(page, 'save:targets')).toBeUndefined();
    expect($(page, '[data-box="targets"] small')).toBeNull();
  });

  it('sends the full list of the targets that are on, at once, and says Saved below the box', async () => {
    const { page, calls } = await open('/setup/messages');
    keyed(page, 'target:notify.example_tablet').click();
    expect(made(calls)).toEqual([
      { action: 'dead_parrot.set_messages', data: { targets: ['notify.example_phone', 'notify.example_tablet'] } },
    ]);
    // Busy meanwhile, with the old value; pressed twice: one call.
    expect(keyed(page, 'target:notify.example_tablet').getAttribute('aria-disabled')).toBe('true');
    expect(on(page, 'notify.example_tablet')).toBe('false');
    keyed(page, 'target:notify.example_phone').click();
    expect(calls.made).toHaveLength(1);
    calls.made[0].resolve();
    await tick();
    expect(on(page, 'notify.example_tablet')).toBe('true');
    expect($(page, '[data-box="targets"]').nextElementSibling.querySelector('.saved').textContent).toBe('Saved');
    // Turning one off sends the list without it.
    keyed(page, 'target:notify.example_phone').click();
    expect(calls.made[1].data).toEqual({ targets: ['notify.example_tablet'] });
  });

  it('says so when no phone is on, and sends the empty list when the last one is switched off', async () => {
    const { page, calls } = await open('/setup/messages');
    keyed(page, 'target:notify.example_phone').click();
    expect(made(calls)[0].data).toEqual({ targets: [] });
    calls.made[0].resolve();
    await tick();
    expect($(page, '[data-box="targets"] small').textContent).toBe('No phone chosen: no message is sent.');
  });

  it('puts the old value back and says why below the box when it is refused', async () => {
    const { page, calls } = await open('/setup/messages');
    keyed(page, 'target:notify.example_tablet').click();
    calls.made[0].reject(new Error('Unknown target'));
    await tick();
    expect(on(page, 'notify.example_tablet')).toBe('false');
    expect($(page, '[data-box="targets"]').nextElementSibling.querySelector('.error').textContent).toContain('Unknown target');
    expect($(page, '.saved')).toBeNull();
  });

  it('says so when Home Assistant offers no target', async () => {
    const { page } = await open('/setup/messages', content({ messages: messages({ targets: [] }) }));
    expect($(page, '[data-box="targets"] p').textContent).toBe('Home Assistant offers no target for messages yet.');
    expect($(page, '[data-box="targets"] small')).toBeNull();
  });
});

describe('Messages: when and how', () => {
  it('a switch sends exactly its one field at once, and there is no Save for it', async () => {
    const { page, calls } = await open('/setup/messages');
    const urgent = keyed(page, 'field:urgent');
    expect(urgent.getAttribute('role')).toBe('switch');
    expect(urgent.getAttribute('aria-checked')).toBe('true');
    // A press moves the focus to the switch, as in a browser.
    urgent.focus();
    urgent.click();
    expect(made(calls)).toEqual([{ action: 'dead_parrot.set_messages', data: { urgent_breaks_through: false } }]);
    // Disabled while saving, and it keeps the old value until the answer.
    expect(keyed(page, 'field:urgent').getAttribute('aria-disabled')).toBe('true');
    expect(keyed(page, 'field:urgent').getAttribute('aria-checked')).toBe('true');
    keyed(page, 'field:urgent').click();
    expect(calls.made).toHaveLength(1);
    expect($$(page, 'button').filter((b) => b.textContent === 'Save')).toHaveLength(0);
    calls.made[0].resolve();
    await tick();
    expect(keyed(page, 'field:urgent').getAttribute('aria-checked')).toBe('false');
    expect(keyed(page, 'field:urgent').hasAttribute('aria-disabled')).toBe(false);
    expect(savedRows(page)).toEqual(['urgent']);
    expect(active(page)).toBe(keyed(page, 'field:urgent'));
  });

  it('shows the value of the server when it comes, and nothing jumps before', async () => {
    const { page, calls, send } = await open('/setup/messages');
    keyed(page, 'field:over').click();
    calls.made[0].resolve();
    await tick();
    expect(made(calls)[0].data).toEqual({ say_when_over: true });
    expect(keyed(page, 'field:over').getAttribute('aria-checked')).toBe('true');
    // Not yet confirmed: the same content again does not take it back.
    expect($(page, '[data-field="over"] .saved')).not.toBeNull();
    send(content({ messages: messages({ say_when_over: true }) }));
    expect(keyed(page, 'field:over').getAttribute('aria-checked')).toBe('true');
    // The server says something else than was sent: that is what is shown.
    keyed(page, 'field:over').click();
    calls.made[1].resolve();
    await tick();
    send(content({ messages: messages({ say_when_over: true }) }));
    expect(keyed(page, 'field:over').getAttribute('aria-checked')).toBe('true');
  });

  it('brings the old value back and shows the error in the row when refused', async () => {
    const { page, calls } = await open('/setup/messages');
    keyed(page, 'field:over').click();
    calls.made[0].reject(new Error('Refused by the entry'));
    await tick();
    expect(keyed(page, 'field:over').getAttribute('aria-checked')).toBe('false');
    expect(fieldRow(page, 'over').querySelector('.error').textContent).toBe('Refused by the entry');
    expect(fieldRow(page, 'urgent').querySelector('.error')).toBeNull();
    expect(savedRows(page)).toEqual([]);
    // A second try clears the error.
    keyed(page, 'field:over').click();
    expect(fieldRow(page, 'over').querySelector('.error')).toBeNull();
  });

  it('says Saved in the row that was changed, and in no other', async () => {
    const { page, calls } = await open('/setup/messages');
    keyed(page, 'field:urgent').click();
    calls.made[0].resolve();
    await tick();
    expect(savedRows(page)).toEqual(['urgent']);
    keyed(page, 'field:over').click();
    expect(savedRows(page)).toEqual([]);
    calls.made[1].resolve();
    await tick();
    expect(savedRows(page)).toEqual(['over']);
  });

  it('sends the time of the summary when it is changed', async () => {
    const { page, calls } = await open('/setup/messages');
    const input = keyed(page, 'field:time');
    expect(input.type).toBe('time');
    expect(input.value).toBe('08:00');
    input.value = '07:30';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    expect(made(calls)).toEqual([{ action: 'dead_parrot.set_messages', data: { summary_time: '07:30' } }]);
    calls.made[0].resolve();
    await tick();
    expect(keyed(page, 'field:time').value).toBe('07:30');
    expect(savedRows(page)).toEqual(['time']);
  });

  it('puts the old time back when it is refused', async () => {
    const { page, calls } = await open('/setup/messages');
    const input = keyed(page, 'field:time');
    input.value = '07:30';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    calls.made[0].reject(new Error('No'));
    await tick();
    expect(keyed(page, 'field:time').value).toBe('08:00');
    expect(fieldRow(page, 'time').querySelector('.error').textContent).toBe('No');
  });

  it('does not lose what is typed when new content comes while the field has the focus', async () => {
    const { page, send } = await open('/setup/messages');
    const input = keyed(page, 'field:time');
    input.focus();
    input.value = '09:15';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    send(content({ messages: messages({ summary_time: '08:05:00' }), areas: { messages: 'other', muted: 'x' } }));
    expect(keyed(page, 'field:time').value).toBe('09:15');
    expect(active(page)).toBe(keyed(page, 'field:time'));
  });

  it('has the language in a rounded group that works with the arrow keys', async () => {
    const { page, calls } = await open('/setup/messages');
    const group = $(page, '[role=radiogroup]');
    const radios = [...group.querySelectorAll('[role=radio]')];
    expect(radios.map((r) => r.textContent)).toEqual(['Auto', 'Deutsch', 'English']);
    expect(radios.map((r) => r.getAttribute('aria-checked'))).toEqual(['true', 'false', 'false']);
    expect(radios.map((r) => r.tabIndex)).toEqual([0, -1, -1]);
    expect(group.getAttribute('aria-labelledby')).toBe('l-language');
    radios[0].focus();
    group.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    expect(made(calls)).toEqual([{ action: 'dead_parrot.set_messages', data: { language: 'de' } }]);
    calls.made[0].resolve();
    await tick();
    const after = [...$(page, '[role=radiogroup]').querySelectorAll('[role=radio]')];
    expect(after.map((r) => r.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false']);
    expect(active(page)).toBe(after[1]);
    $(page, '[role=radiogroup]').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(calls.made[1].data).toEqual({ language: 'auto' });
    calls.made[1].resolve();
    await tick();
    $(page, '[role=radiogroup]').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(calls.made[2].data).toEqual({ language: 'en' });
  });

  it('puts the language back when it is refused', async () => {
    const { page, calls } = await open('/setup/messages');
    keyed(page, 'lang:en').click();
    calls.made[0].reject(new Error('Not a language'));
    await tick();
    expect(keyed(page, 'lang:auto').getAttribute('aria-checked')).toBe('true');
    expect(fieldRow(page, 'language').querySelector('.error').textContent).toBe('Not a language');
  });

  it('gives every control a name and a size of at least 44 px', async () => {
    const { page } = await open('/setup/messages');
    const named = (node) =>
      Boolean(
        node.getAttribute('aria-label') ||
          node.textContent.trim() ||
          node.closest('label')?.textContent.trim() ||
          node.labels?.length ||
          node.getAttribute('aria-labelledby') &&
            page.shadowRoot.getElementById?.(node.getAttribute('aria-labelledby'))?.textContent,
      );
    const controls = $$(page, 'button, input, [role=switch], [role=radio]');
    expect(controls.length).toBeGreaterThan(8);
    for (const node of controls) expect(named(node), node.outerHTML).toBe(true);
    for (const node of $$(page, '[role=switch]')) {
      expect(page.shadowRoot.getElementById(node.getAttribute('aria-labelledby')).textContent).not.toBe('');
    }
    const style = $(page, 'style').textContent;
    for (const rule of ['.btn{', '.switch{', '.choice button{', '.check{', '.field input,.field select,.time{', '.row{']) {
      expect(style.slice(style.indexOf(rule), style.indexOf('}', style.indexOf(rule))), rule).toMatch(/(?:min-)?(?:height|width):44px/);
    }
  });
});

describe('Muted', () => {
  it('lists name, room, what and until when, or nothing', async () => {
    const { page } = await open('/setup/muted');
    const rows = $$(page, '[data-box="muted"] .row');
    expect(rows.map((row) => [...row.querySelector('.t').children].map((c) => c.textContent))).toEqual([
      ['Ice cream maker · Dining room', 'offline · until Mar 21, 2027, 12:00'],
      ['Old lamp · Shed', 'everything · no end'],
    ]);
    expect(rows.map((row) => row.querySelector('button').textContent)).toEqual(['Report again', 'Report again']);
  });

  it('says so when nothing is muted', async () => {
    const { page } = await open('/setup/muted', content({ muted: [] }));
    expect($(page, '[data-box="muted"] p').textContent).toBe(
      'Nothing is muted. Here stands what you have muted: it stays quiet until you let it report again.',
    );
  });

  it('Report again calls unmute with exactly the check and the device', async () => {
    const { page, calls } = await open('/setup/muted');
    $$(page, '[data-box="muted"] button')[0].click();
    expect(made(calls)).toEqual([{ action: 'dead_parrot.unmute', data: { device_id: 'dev_ice', check: 'offline' } }]);
    expect($$(page, '[data-box="muted"] button')[0].textContent).toBe('Saving');
    calls.made[0].resolve();
    await tick();
    // A mute of the whole device names no check.
    $$(page, '[data-box="muted"] button')[0].click();
    expect(made(calls)[1]).toEqual({ action: 'dead_parrot.unmute', data: { device_id: 'dev_lamp' } });
  });

  it('keeps the row dimmed with Saved until the area is left', async () => {
    const { page, calls, send, go } = await open('/setup/muted');
    $$(page, '[data-box="muted"] button')[0].click();
    calls.made[0].resolve();
    await tick();
    let row = $$(page, '[data-box="muted"] .row')[0];
    expect(row.classList.contains('done')).toBe(true);
    expect(row.querySelector('.saved').textContent).toBe('Saved');
    expect(row.querySelector('button')).toBeNull();
    // The server no longer sends it: it stays where it was.
    send(content({ muted: [LAMP] }));
    const rows = $$(page, '[data-box="muted"] .row');
    expect(rows).toHaveLength(2);
    expect(rows[0].classList.contains('done')).toBe(true);
    expect(rows[1].classList.contains('done')).toBe(false);
    go('/setup');
    go('/setup/muted');
    expect($$(page, '[data-box="muted"] .row')).toHaveLength(1);
  });

  it('shows the error in the row and leaves the rest alone when refused', async () => {
    const { page, calls } = await open('/setup/muted');
    $$(page, '[data-box="muted"] button')[1].click();
    calls.made[0].reject(new Error('Gone'));
    await tick();
    const rows = $$(page, '[data-box="muted"] .row');
    expect(rows[1].querySelector('.error').textContent).toBe('Gone');
    expect(rows[1].classList.contains('done')).toBe(false);
    expect(rows[1].querySelector('button').textContent).toBe('Report again');
    expect(rows[0].querySelector('.error')).toBeNull();
  });
});

describe('untilText', () => {
  it('writes the end as Home Assistant writes dates, and no end as such', () => {
    const words = labels('en');
    expect(untilText(null, {}, words)).toBe('no end');
    expect(untilText('nonsense', {}, words)).toBe('no end');
    expect(untilText('2027-03-21T12:00:00+00:00', { locale: { language: 'en', time_zone: 'server', time_format: '24' }, config: { time_zone: 'UTC' } }, words)).toBe(
      'until Mar 21, 2027, 12:00',
    );
  });
});

describe('content that comes while the time is being set', () => {
  it('does not replace the focused time input, and draws once it is left', async () => {
    const { page, send } = await open('/setup/messages');
    const input = keyed(page, 'field:time');
    input.focus();
    send(content({ messages: messages({ summary_time: '09:00:00' }) }));
    await tick();
    expect(keyed(page, 'field:time')).toBe(input);
    expect(input.value).toBe('08:00');
    input.blur();
    await tick();
    expect(keyed(page, 'field:time').value).toBe('09:00');
  });
});

describe('the line after the humour switch', () => {
  const more = 'Plain words only, and no dead birds.';

  it.each([[false], [true]])('stands below the row and leaves the text below the name (on=%s)', async (on) => {
    const { page, calls } = await open('/setup', content({ page: { plain: on } }));
    keyed(page, 'field:plain').click();
    await tick();
    calls.made[0].resolve();
    await tick(1000);
    const row = fieldRow(page, 'plain');
    expect(row.querySelector('.t small').textContent).toBe(more);
    const line = row.lastElementChild;
    expect(line.getAttribute('role')).toBe('status');
    expect(line.textContent).toBe(on ? labels('en').noHumourOff : labels('en').noHumourOn);
  });

  it('keeps the text below the name when saving failed', async () => {
    const { page, calls } = await open('/setup', content({ page: { plain: false } }));
    keyed(page, 'field:plain').click();
    await tick();
    calls.made[0].reject(new Error('Not allowed'));
    await tick();
    expect(fieldRow(page, 'plain').querySelector('.t small').textContent).toBe(more);
    expect(fieldRow(page, 'plain').querySelector('[role="alert"]')).not.toBeNull();
  });
});

describe('the integration is not loaded', () => {
  const gone = {
    state: 'not_loaded',
    tone: 'unknown',
    title: 'Not loaded',
    subtitle: 'Open it.',
    needs_you: 0,
    link: '/config/integrations/integration/dead_parrot',
  };

  it.each(['/setup', '/setup/groups', '/setup/messages', '/setup/muted', '/house'])(
    'shows the empty state on %s, and no forms',
    async (path) => {
      const { page } = await open(path, gone);
      expect($(page, '.empty h1').textContent).toBe('Not loaded');
      expect($(page, '.empty a').getAttribute('href')).toBe(gone.link);
      expect($(page, 'input, select, [data-form], [data-field], .room')).toBeNull();
    },
  );
});
