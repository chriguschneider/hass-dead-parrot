// @vitest-environment jsdom
// Setup step by step (#226, ADR-0014 section 8): five steps and a summary, the
// first start of a new installation and the rows shared with the areas.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';

const USERS = {
  users: [
    { id: 'u_robin', name: 'Robin', admin: true, sees: true, pending: false },
    { id: 'u_kim', name: 'Kim', admin: false, sees: true, pending: false },
  ],
  show_in_sidebar: true,
};

const bat = (id, name, type) => ({ device_id: id, name, room: 'Hall', type, quantity: type ? 1 : null, source: null });

const content = (over = {}) => ({
  messages: {
    targets: [
      { target: 'notify.phone_alex', name: 'Alex phone', chosen: true },
      { target: 'notify.phone_mia', name: 'Mia phone', chosen: false },
    ],
    summary_time: '08:00:00',
    urgent_breaks_through: true,
    say_when_over: false,
    language: 'de',
  },
  groups: [
    { group_id: 'g_net', name: 'Network', level: 'critical', level_set: false, own: false, default: { level: 'critical' }, devices: 3, after: 30 },
    { group_id: 'g_lamps', name: 'Lamps', level: 'daily', level_set: false, own: false, default: { level: 'daily' }, devices: 1, after: 60 },
  ],
  muted: [],
  page: { plain: false },
  devices: {
    checked: 12,
    left_out: [{ device_id: 'd_test', name: 'Test button', room: null }],
    radios: [
      { radio: 'wifi', on: true },
      { radio: 'zwave', on: false },
    ],
  },
  batteries: [bat('b_gate', 'Gate contact', null), bat('b_door', 'Door sensor', 'CR2032')],
  battery_types: ['AA', 'CR2032'],
  areas: { devices: '12 checked, 1 left out', groups: '2 groups', batteries: '1 type missing', messages: 'Alex phone', muted: 'nothing is muted' },
  setup: { pending: false, step: 0 },
  needs_you: 0,
  ...over,
});

async function open(path, first = content(), { language = 'en' } = {}) {
  const subs = [];
  history.replaceState(null, '', `/dead_parrot${path}`);
  const hass = {
    user: { is_admin: true },
    locale: { language, time_format: '24', time_zone: 'server' },
    config: { time_zone: 'UTC' },
    language,
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: {
      sendMessagePromise: vi.fn(async () => USERS),
      subscribeMessage: vi.fn(async (callback, msg) => {
        subs.push({ callback, msg });
        return () => {};
      }),
    },
    callService: vi.fn(async () => ({})),
  };
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path };
  document.body.append(page);
  await vi.advanceTimersByTimeAsync(0);
  subs.at(-1).callback(first);
  await vi.advanceTimersByTimeAsync(0);
  const go = async (next) => {
    page.route = { prefix: '/dead_parrot', path: next };
    await vi.advanceTimersByTimeAsync(0);
  };
  return { page, hass, go, calls: () => hass.callService.mock.calls.map(([domain, service, data]) => [`${domain}.${service}`, data]) };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const tick = () => vi.advanceTimersByTimeAsync(0);
const button = (page, label) => $$(page, 'button').find((node) => node.textContent.trim() === label);
const press = async (page, label) => {
  const node = button(page, label);
  expect(node, label).toBeDefined();
  node.click();
  await tick();
};
const title = (page) => $(page, 'h2[data-keep="area-name"]')?.textContent;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 2, 10, 0, 0));
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
});

describe('the steps by their address', () => {
  it.each([
    [1, 'Is there anything Dead Parrot should not check?'],
    [2, 'What is urgent, what can wait?'],
    [3, 'Which batteries are missing?'],
    [4, 'Who gets the messages, and when?'],
    [5, 'Who should see the page?'],
  ])('opens step %i with its question, its place in the bar and the line above', async (step, question) => {
    const { page } = await open(`/setup/start-${step}`);
    expect(title(page)).toBe(question);
    expect($(page, '.steps li[aria-current="step"]')).toBe($$(page, '.steps li')[step - 1]);
    expect($$(page, '.steps li')).toHaveLength(5);
    expect($(page, '.ways small').textContent).toBe(`Step ${step} of 5`);
    expect($$(page, '.ways [role="radio"]').map((node) => [node.textContent, node.getAttribute('aria-checked')])).toEqual([
      ['Overview', 'false'],
      ['Step by step', 'true'],
    ]);
    // The focus goes to the title.
    expect(page.shadowRoot.activeElement).toBe($(page, 'h2[data-keep="area-name"]'));
  });

  it('marks what is done with a check and lets a done step be pressed', async () => {
    const { page } = await open('/setup/start-3');
    const items = $$(page, '.steps li');
    expect(items.map((item) => item.className)).toEqual(['done', 'done', '', '', '']);
    expect(items[0].querySelector('button')).not.toBeNull();
    expect(items[2].querySelector('button')).toBeNull();
    items[0].querySelector('button').click();
    expect(location.pathname).toBe('/dead_parrot/setup/start-1');
  });

  it('has the main button of step 1 say what it takes over, and no Back', async () => {
    const { page } = await open('/setup/start-1');
    expect(button(page, 'Use 12 devices')).toBeDefined();
    expect(button(page, 'Back')).toBeUndefined();
    expect(button(page, 'Leave out')).toBeUndefined();
  });

  it('goes forward and back, and only step 3 can be left out', async () => {
    const { page, go, calls } = await open('/setup/start-2');
    await press(page, 'Next');
    // Not pending: going through the steps again changes nothing by itself.
    expect(calls()).toEqual([]);
    expect(location.pathname).toBe('/dead_parrot/setup/start-3');
    await go('/setup/start-3');
    expect(title(page)).toBe('Which batteries are missing?');
    expect(button(page, 'Leave out')).toBeDefined();
    await press(page, 'Leave out');
    expect(location.pathname).toBe('/dead_parrot/setup/start-4');
    await go('/setup/start-4');
    await press(page, 'Back');
    expect(location.pathname).toBe('/dead_parrot/setup/start-3');
  });

  it('says Finish on the last step and opens the summary', async () => {
    const { page, go } = await open('/setup/start-5');
    expect(button(page, 'Next')).toBeUndefined();
    await press(page, 'Finish');
    expect(location.pathname).toBe('/dead_parrot/setup/start-6');
    await go('/setup/start-6');
    expect($(page, '.status').textContent).toContain('Dead Parrot is set up');
  });

  it('is in German', async () => {
    const { page } = await open('/setup/start-1', content(), { language: 'de' });
    expect(title(page)).toBe('Soll Dead Parrot etwas nicht prüfen?');
    expect(button(page, '12 Geräte übernehmen')).toBeDefined();
    expect($$(page, '.ways [role="radio"]').map((node) => node.textContent)).toEqual(['Übersicht', 'Schritt für Schritt']);
    expect($(page, '.ways small').textContent).toBe('Schritt 1 von 5');
  });
});

describe('a new installation', () => {
  const pending = (step) => content({ setup: { pending: true, step } });

  it('shows the first start at step 1 and goes on with Step by step', async () => {
    const { page, calls } = await open('/setup', pending(1));
    const box = $(page, '[data-box="first"]');
    expect(box.querySelector('p').textContent).toBe('Dead Parrot has found 12 devices and is watching them. 5 short steps set up the rest.');
    expect(box.textContent).toContain('Messages start only when you have finished the last step.');
    expect($(page, '.ways')).toBeNull();
    await press(page, 'Step by step');
    expect(location.pathname).toBe('/dead_parrot/setup/start-1');
    expect(calls()).toEqual([]);
  });

  it('sends done with Do it myself, and the overview follows', async () => {
    const { page, calls, hass } = await open('/setup', pending(1));
    expect(button(page, 'Do it myself')).toBeDefined();
    await press(page, 'Do it myself');
    expect(calls()).toEqual([['dead_parrot.set_setup', { done: true }]]);
    expect(hass.callService).toHaveBeenCalledTimes(1);
    expect($(page, '[data-box="areas"]')).not.toBeNull();
    expect($(page, '[data-box="first"]')).toBeNull();
  });

  it('opens the step it is at, at the address of the tab', async () => {
    const { page } = await open('/setup', pending(3));
    expect(title(page)).toBe('Which batteries are missing?');
    expect($(page, '[data-box="first"]')).toBeNull();
  });

  it('saves the step it moves to, and Finish with done', async () => {
    const { page, go, calls } = await open('/setup/start-4', pending(4));
    await press(page, 'Next');
    expect(calls()).toEqual([['dead_parrot.set_setup', { step: 5 }]]);
    expect(location.pathname).toBe('/dead_parrot/setup/start-5');
    await go('/setup/start-5');
    await press(page, 'Finish');
    expect(calls().at(-1)).toEqual(['dead_parrot.set_setup', { done: true }]);
    expect(location.pathname).toBe('/dead_parrot/setup/start-6');
  });

  it('stays at the step and says why when the call is refused', async () => {
    const { page, hass } = await open('/setup/start-2', pending(2));
    hass.callService.mockRejectedValueOnce(new Error('Nope'));
    await press(page, 'Next');
    expect(location.pathname).toBe('/dead_parrot/setup/start-2');
    expect($(page, '[data-box="step"]').textContent).toContain('Nope');
  });

  it('opens the overview when it is not pending, with the choice at the top', async () => {
    const { page } = await open('/setup');
    expect($(page, '[data-box="areas"]')).not.toBeNull();
    expect($$(page, '.ways [role="radio"]').map((node) => node.getAttribute('aria-checked'))).toEqual(['true', 'false']);
    await press(page, 'Step by step');
    expect(location.pathname).toBe('/dead_parrot/setup/start-1');
  });

  it('leads back to the overview from a step, also while pending', async () => {
    const { page, go } = await open('/setup/start-2', pending(2));
    await press(page, 'Overview');
    expect(location.pathname).toBe('/dead_parrot/setup/overview');
    await go('/setup/overview');
    expect($(page, '[data-box="areas"]')).not.toBeNull();
  });
});

describe('the rows of the areas in the steps', () => {
  it('step 1: a radio sends what it sends in its area', async () => {
    const step = await open('/setup/start-1');
    $(step.page, '[data-radio="zwave"] .switch').click();
    await tick();
    const fromStep = step.calls();
    document.body.replaceChildren();
    kept.forget();
    const area = await open('/setup/devices');
    $(area.page, '[data-radio="zwave"] .switch').click();
    await tick();
    expect(fromStep).toEqual([['dead_parrot.set_watching', { radios: ['wifi', 'zwave'] }]]);
    expect(area.calls()).toEqual(fromStep);
  });

  it('step 2: the list of a group sends what it sends on its page', async () => {
    const { page, calls } = await open('/setup/start-2');
    expect($$(page, '[data-group]').map((row) => row.querySelector('.t').textContent)).toEqual(['Network3 devices', 'Lamps1 device']);
    const select = $(page, '#f-level-g_lamps');
    select.value = 'critical';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    await tick();
    expect(calls()).toEqual([['dead_parrot.set_check', { check: 'offline', group_id: 'g_lamps', level: 'critical' }]]);
  });

  it('step 3: only the devices without a type, each with its list', async () => {
    const { page, calls } = await open('/setup/start-3');
    expect($$(page, '[data-device]').map((row) => row.querySelector('.t span').textContent)).toEqual(['Gate contact']);
    const select = $(page, '#f-type-b_gate');
    select.value = 'AA';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    await tick();
    expect(calls()).toEqual([['dead_parrot.set_battery', { device_id: 'b_gate', type: 'AA' }]]);
  });

  it('step 4: a target and a switch send what they send in the area', async () => {
    const { page, calls } = await open('/setup/start-4');
    $(page, '[data-target="notify.phone_mia"] .switch').click();
    await tick();
    $(page, '[data-field="over"] .switch').click();
    await tick();
    expect(calls()).toEqual([
      ['dead_parrot.set_messages', { targets: ['notify.phone_alex', 'notify.phone_mia'] }],
      ['dead_parrot.set_messages', { say_when_over: true }],
    ]);
  });

  it('step 5: the people and the switch for the sidebar, without the row that leads to the page', async () => {
    const { page, hass } = await open('/setup/start-5');
    expect($$(page, '[data-user]').map((row) => row.getAttribute('data-user'))).toEqual(['u_robin', 'u_kim']);
    expect($(page, '[data-field="sidebar"]')).not.toBeNull();
    expect($(page, '[data-row="seers"]')).toBeNull();
    $(page, '[data-user="u_kim"] .switch').click();
    await tick();
    expect(hass.connection.sendMessagePromise).toHaveBeenCalledWith({
      type: 'dead_parrot/viewers/save',
      changes: [{ user_id: 'u_kim', sees: false }],
    });
  });
});

describe('the summary', () => {
  const rows = (page) => $$(page, '[data-box="set"] [data-setting]').map((row) => [row.getAttribute('data-setting'), row.querySelector('small').textContent, row.querySelector('button').textContent]);

  it('says where messages go, and one row per setting with Change', async () => {
    const { page } = await open('/setup/start-6');
    expect($(page, '.status h1').textContent).toBe('Dead Parrot is set up');
    expect($(page, '.status p').textContent).toBe('Messages go to Alex phone from now on.');
    expect(rows(page)).toEqual([
      ['Devices', '12 checked, 1 left out', 'Change'],
      ['Compare signal', 'Wi-Fi', 'Change'],
      ['Report at once', 'Network', 'Change'],
      ['Battery types', '1 type missing', 'Catch up'],
      ['Send to', 'Alex phone', 'Change'],
      ['Daily summary', '08:00 · Language: Deutsch', 'Change'],
      ['Break through a silent phone', 'on', 'Change'],
      ['Also say when it is over', 'off', 'Change'],
      ['This page', 'in the sidebar, Kim', 'Change'],
    ]);
  });

  it('a row leads to its step, and Go to Today leads to Today', async () => {
    const { page } = await open('/setup/start-6');
    $$(page, '[data-setting="Send to"] button')[0].click();
    expect(location.pathname).toBe('/dead_parrot/setup/start-4');
    await press(page, 'Go to Today');
    expect(location.pathname).toBe('/dead_parrot/today');
  });

  it('says that no message is sent without a target, and Change when no type is missing', async () => {
    const none = content();
    none.messages.targets = none.messages.targets.map((target) => ({ ...target, chosen: false }));
    none.batteries = [bat('b_door', 'Door sensor', 'CR2032')];
    none.areas.batteries = 'every type entered';
    const { page } = await open('/setup/start-6', none);
    expect($(page, '.status p').textContent).toBe('No phone chosen: no message is sent.');
    const found = rows(page);
    expect(found.find(([name]) => name === 'Send to')).toEqual(['Send to', 'nobody', 'Change']);
    expect(found.find(([name]) => name === 'Battery types')).toEqual(['Battery types', 'all entered', 'Change']);
  });

  it('dashes the step of the batteries when types are missing after it', async () => {
    const { page } = await open('/setup/start-6');
    expect($$(page, '.steps li').map((item) => item.className)).toEqual(['done', 'done', 'left-out', 'done', 'done']);
  });
});
