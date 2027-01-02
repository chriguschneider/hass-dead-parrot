// @vitest-environment jsdom
// The areas Devices and Battery types of the tab `settings` and the form that
// leaves a device out (ADR-0014 sections 8 and 9), with invented devices.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';

const dev = (id, name, room) => ({ device_id: id, name, room, group_id: null });
const WATCHED = [
  dev('d_sensor', 'Garden sensor', 'Garden'),
  dev('d_lamp', 'Hall lamp', 'Hall'),
  dev('d_plug', 'Kitchen plug', null),
];
const many = Array.from({ length: 12 }, (_, n) => dev(`d_${n}`, `Device ${n}`, n % 2 ? 'Hall' : 'Garden'));

const bat = (id, name, room, type, over = {}) => ({ device_id: id, name, room, type, quantity: type ? 1 : null, source: null, ...over });

const content = (over = {}) => ({
  messages: { targets: [], summary_time: '08:00:00', urgent_breaks_through: true, say_when_over: false, language: 'auto' },
  groups: [],
  muted: [],
  devices: {
    checked: 40,
    left_out: [
      { device_id: 'd_test', name: 'Test button', room: 'Utility room' },
      { device_id: 'd_remote', name: 'Remote', room: null },
    ],
    radios: [
      { radio: 'wifi', on: true },
      { radio: 'bluetooth', on: true },
      { radio: 'zwave', on: false },
      { radio: 'zigbee', on: true },
    ],
  },
  batteries: [
    bat('b_gate', 'Gate contact', 'Garden', null),
    bat('b_door', 'Door sensor', 'Hall', 'CR2032', { source: 'library' }),
    bat('b_valve', 'Valve', 'Bathroom', 'AA', { quantity: 2 }),
    bat('b_odd', 'Odd sensor', null, 'CR9999'),
  ],
  battery_types: ['AAA', 'AA', 'CR2032'],
  areas: {
    devices: '40 checked, 2 left out',
    groups: '0 groups',
    batteries: '1 type missing',
    messages: 'no phone chosen, no message is sent',
    muted: 'nothing is muted',
  },
  needs_you: 0,
  ...over,
});

async function open(path = '/setup/devices', first = content(), { language = 'en', devices = WATCHED } = {}) {
  const subs = [];
  const made = [];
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
      sendMessagePromise: vi.fn(async () => ({ devices })),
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
  page.route = { prefix: '/dead_parrot', path };
  document.body.append(page);
  await vi.advanceTimersByTimeAsync(0);
  const send = (next) => subs.at(-1).callback(next);
  send(first);
  const go = (next) => {
    page.route = { prefix: '/dead_parrot', path: next };
  };
  await vi.advanceTimersByTimeAsync(0);
  return { page, made, send, go };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const keyed = (page, key) => $$(page, '[data-keep]').find((node) => node.getAttribute('data-keep') === key);
const active = (page) => page.shadowRoot.activeElement;
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const sent = (made) => made.map(({ action, data }) => ({ action, data }));
const below = (page, box) => $(page, `[data-box="${box}"]`).nextElementSibling;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 1, 10, 57, 30));
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
});

describe('the first view', () => {
  it('has five rows in order, each with what is set', async () => {
    const { page } = await open('/setup');
    const rows = $$(page, '[data-box="areas"] button.row');
    expect(rows.map((row) => row.getAttribute('data-area'))).toEqual(['devices', 'groups', 'batteries', 'messages', 'muted']);
    expect(rows.map((row) => row.querySelector('.t').textContent)).toEqual([
      'Devices40 checked, 2 left out',
      'Groups0 groups',
      'Battery types1 type missing',
      'Messagesno phone chosen, no message is sent',
      'Mutednothing is muted',
    ]);
  });

  it.each([
    ['devices', 'Devices'],
    ['groups', 'Groups'],
    ['batteries', 'Battery types'],
    ['messages', 'Messages'],
    ['muted', 'Muted'],
  ])('opens %s by its row and by its address, and goes back to the row', async (area, title) => {
    const { page, go } = await open('/setup');
    $(page, `[data-area="${area}"]`).click();
    expect(window.location.pathname).toBe(`/dead_parrot/setup/${area}`);
    go(`/setup/${area}`);
    expect($(page, 'h1').textContent).toBe(title);
    expect(active(page)).toBe($(page, 'h1'));
    keyed(page, 'area-back').click();
    await tick(10);
    expect(window.location.pathname).toBe('/dead_parrot/setup');
    go('/setup');
    expect(active(page)).toBe(keyed(page, `area:${area}`));
    const again = await open(`/setup/${area}`);
    expect($(again.page, 'h1').textContent).toBe(title);
  });

  it('says it in German', async () => {
    const { page } = await open('/setup/devices', content(), { language: 'de' });
    expect($(page, 'h1').textContent).toBe('Geräte');
    expect($$(page, 'section.box h2').map((h) => h.textContent)).toEqual(['Geprüft', 'Funkbereiche, deren Empfang verglichen wird']);
    expect($(page, '[data-box="checked"] p').textContent).toBe('40 von 42 Geräten werden geprüft.');
    expect($$(page, '[data-radio] .t').map((t) => t.textContent)).toEqual(['WLAN', 'Bluetooth', 'Z-Wave', 'Zigbee']);
  });
});

describe('Devices', () => {
  it('counts checked of all, lists those left out pale, and offers to leave one out', async () => {
    const { page } = await open();
    expect($(page, '[data-box="checked"] p').textContent).toBe('40 of 42 devices are checked.');
    expect($(page, '[data-box="checked"] h3').textContent).toBe('Not checked');
    const rows = $$(page, '[data-box="checked"] .row.pale');
    expect(rows.map((row) => row.querySelector('.t').textContent)).toEqual(['Test buttonUtility room', 'Remote']);
    expect(rows.map((row) => row.querySelector('button').textContent)).toEqual(['Check again', 'Check again']);
    expect(keyed(page, 'leaveout:add').textContent).toBe('Leave a device out');
  });

  it('says so when nothing is left out', async () => {
    const { page } = await open('/setup/devices', content({ devices: { checked: 5, left_out: [], radios: [] } }));
    expect($(page, '[data-box="checked"]').textContent).toContain('Nothing is left out.');
    expect($(page, '[data-box="checked"] p').textContent).toBe('5 of 5 devices are checked.');
  });

  it('Check again calls set_watching with exactly that device and says Saved in its row', async () => {
    const { page, made, send } = await open();
    keyed(page, 'back:d_test').click();
    expect(sent(made)).toEqual([{ action: 'dead_parrot.set_watching', data: { check_again: ['d_test'] } }]);
    expect(keyed(page, 'back:d_test').textContent).toBe('Saving');
    made[0].resolve();
    await tick();
    const row = $(page, '[data-device="d_test"]');
    expect(row.querySelector('.saved').textContent).toBe('Saved');
    // The integration reloads: the row stays where it was and the count does not jump.
    send(content({ devices: { checked: 41, left_out: [{ device_id: 'd_remote', name: 'Remote', room: null }], radios: [] } }));
    expect($$(page, '[data-box="checked"] .row.pale')).toHaveLength(2);
    expect($(page, '[data-box="checked"] p').textContent).toBe('41 of 42 devices are checked.');
  });

  it('shows why Check again was refused and leaves the row', async () => {
    const { page, made } = await open();
    keyed(page, 'back:d_test').click();
    made[0].reject(new Error('Unknown device'));
    await tick();
    expect(below(page, 'checked').querySelector('.error').textContent).toBe('Unknown device');
    expect(keyed(page, 'back:d_test').textContent).toBe('Check again');
    expect($(page, '.saved')).toBeNull();
  });

  it('has one switch per radio and a note', async () => {
    const { page } = await open();
    const rows = $$(page, '[data-radio]');
    expect(rows.map((row) => row.querySelector('.t').textContent)).toEqual(['Wi-Fi', 'Bluetooth', 'Z-Wave', 'Zigbee']);
    expect(rows.map((row) => row.querySelector('[role=switch]').getAttribute('aria-checked'))).toEqual(['true', 'true', 'false', 'true']);
    expect($(page, '[data-box="radios"] small').textContent).toContain('Switched off means');
  });

  it('a radio sends exactly the full list of radios that stay on, at once', async () => {
    const { page, made } = await open();
    keyed(page, 'radio:bluetooth').click();
    expect(sent(made)).toEqual([{ action: 'dead_parrot.set_watching', data: { radios: ['wifi', 'zigbee'] } }]);
    expect(keyed(page, 'radio:bluetooth').getAttribute('aria-disabled')).toBe('true');
    expect(keyed(page, 'radio:bluetooth').getAttribute('aria-checked')).toBe('true');
    made[0].resolve();
    await tick();
    expect(keyed(page, 'radio:bluetooth').getAttribute('aria-checked')).toBe('false');
    expect(below(page, 'radios').querySelector('.saved').textContent).toBe('Saved');
    keyed(page, 'radio:zwave').click();
    expect(made[1].data).toEqual({ radios: ['wifi', 'zwave', 'zigbee'] });
  });

  it('a radio goes back and says why when it is refused', async () => {
    const { page, made } = await open();
    keyed(page, 'radio:zigbee').click();
    made[0].reject(new Error('At least one radio must stay on'));
    await tick();
    expect(keyed(page, 'radio:zigbee').getAttribute('aria-checked')).toBe('true');
    expect(below(page, 'radios').querySelector('.error').textContent).toBe('At least one radio must stay on');
    expect($(page, '.saved')).toBeNull();
  });
});

describe('Leave a device out', () => {
  it('is a form: nothing is sent before Save, and Cancel sends nothing', async () => {
    const { page, made, go } = await open('/setup/devices');
    keyed(page, 'leaveout:add').click();
    expect(window.location.pathname).toBe('/dead_parrot/setup/leaveout');
    go('/setup/leaveout');
    await tick();
    expect($(page, 'h1').textContent).toBe('Leave a device out');
    const boxes = $$(page, '[data-form="leaveout"] input[type=checkbox]');
    expect(boxes.map((box) => box.value)).toEqual(['d_sensor', 'd_lamp', 'd_plug']);
    expect($$(page, '[data-form="leaveout"] label.check').map((l) => l.textContent)).toEqual(['Garden sensorGarden', 'Hall lampHall', 'Kitchen plug']);
    expect(keyed(page, 'form:leaveout:save').getAttribute('aria-disabled')).toBe('true');
    expect($(page, 'input[type=search]')).toBeNull();
    boxes[1].checked = true;
    boxes[1].dispatchEvent(new Event('change', { bubbles: true }));
    expect(keyed(page, 'form:leaveout:save').hasAttribute('aria-disabled')).toBe(false);
    expect(made).toHaveLength(0);
    keyed(page, 'form:leaveout:cancel').click();
    await tick(10);
    expect(made).toHaveLength(0);
    expect(window.location.pathname).toBe('/dead_parrot/setup/devices');
  });

  it('Save sends exactly the chosen devices and goes back with them in the list', async () => {
    const { page, made, go } = await open('/setup/leaveout');
    await tick();
    const boxes = $$(page, '[data-form="leaveout"] input[type=checkbox]');
    for (const index of [0, 2]) {
      boxes[index].checked = true;
      boxes[index].dispatchEvent(new Event('change', { bubbles: true }));
    }
    expect($(page, '[data-form="leaveout"] [role=status]').textContent).toBe('2 chosen');
    keyed(page, 'form:leaveout:save').click();
    expect(sent(made)).toEqual([{ action: 'dead_parrot.set_watching', data: { leave_out: ['d_sensor', 'd_plug'] } }]);
    expect(keyed(page, 'form:leaveout:save').textContent).toBe('Saving');
    made[0].resolve();
    await tick();
    go('/setup/devices');
    await tick();
    expect($$(page, '[data-box="checked"] .row.pale').map((row) => row.querySelector('.t').firstChild.textContent)).toEqual([
      'Test button',
      'Remote',
      'Garden sensor',
      'Kitchen plug',
    ]);
    expect($(page, '[data-box="checked"] p').textContent).toBe('38 of 42 devices are checked.');
    expect(below(page, 'checked').querySelector('.saved').textContent).toBe('Saved');
  });

  it('keeps the form and says why when it is refused', async () => {
    const { page, made } = await open('/setup/leaveout');
    await tick();
    const box = $(page, '[data-form="leaveout"] input[type=checkbox]');
    box.checked = true;
    box.dispatchEvent(new Event('change', { bubbles: true }));
    keyed(page, 'form:leaveout:save').click();
    made[0].reject(new Error('Unknown device'));
    await tick();
    expect($(page, '[data-form="leaveout"] .error').textContent).toBe('Unknown device');
    expect($(page, 'h1').textContent).toBe('Leave a device out');
    expect(keyed(page, 'form:leaveout:save').textContent).toBe('Save');
  });

  it('has a search field from more than 10 devices', async () => {
    const { page } = await open('/setup/leaveout', content(), { devices: many });
    await tick();
    const search = $(page, 'input[type=search]');
    expect(search).not.toBeNull();
    search.value = 'device 1';
    search.dispatchEvent(new Event('input', { bubbles: true }));
    const shown = $$(page, '[data-form="leaveout"] label.check').filter((label) => !label.hidden);
    expect(shown.map((label) => label.querySelector('span span').textContent)).toEqual(['Device 1', 'Device 10', 'Device 11']);
  });

  it('forgets what was ticked when the form is left', async () => {
    const { page, go } = await open('/setup/leaveout');
    await tick();
    const box = $(page, '[data-form="leaveout"] input[type=checkbox]');
    box.checked = true;
    box.dispatchEvent(new Event('change', { bubbles: true }));
    go('/setup/devices');
    await tick();
    expect(kept.draft('leaveout:picks')).toBeNull();
  });
});

describe('Battery types', () => {
  it('has the sentence, then Missing and Entered with one row per device', async () => {
    const { page } = await open('/setup/batteries');
    expect($(page, '.all small').textContent).toContain('Dead Parrot takes the type from the device');
    expect($$(page, 'section.box h2').map((h) => h.textContent)).toEqual(['Missing', 'Entered']);
    const names = (box) => $$(page, `[data-box="${box}"] .row`).map((row) => row.querySelector('.t').textContent);
    expect(names('missing')).toEqual(['Gate contactGarden']);
    expect(names('entered')).toEqual(['Door sensorHall', 'ValveBathroom · 2 pieces', 'Odd sensor']);
  });

  it('offers the types, Not entered where it was entered by hand or is missing, and a type that is not in the list', async () => {
    const { page } = await open('/setup/batteries');
    const options = (id) => [...keyed(page, `type:${id}`).options].map((option) => option.value);
    expect(options('b_gate')).toEqual(['', 'AAA', 'AA', 'CR2032']);
    // From the library: no way to take it back.
    expect(options('b_door')).toEqual(['AAA', 'AA', 'CR2032']);
    expect(options('b_valve')).toEqual(['', 'AAA', 'AA', 'CR2032']);
    expect(options('b_odd')).toEqual(['', 'AAA', 'AA', 'CR2032', 'CR9999']);
    expect(keyed(page, 'type:b_odd').value).toBe('CR9999');
    expect(keyed(page, 'type:b_gate').value).toBe('');
    expect(keyed(page, 'type:b_gate').options[0].textContent).toBe('Not entered');
  });

  it('a choice sends exactly device and type, says Saved in its row and moves it to Entered', async () => {
    const { page, made } = await open('/setup/batteries');
    const select = keyed(page, 'type:b_gate');
    select.value = 'CR2032';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    expect(sent(made)).toEqual([{ action: 'dead_parrot.set_battery', data: { device_id: 'b_gate', type: 'CR2032' } }]);
    expect(keyed(page, 'type:b_gate').getAttribute('aria-disabled')).toBe('true');
    made[0].resolve();
    await tick();
    expect($(page, '[data-box="missing"] p').textContent).toBe('Every type is entered.');
    const row = $(page, '[data-box="entered"] [data-device="b_gate"]');
    expect(row.querySelector('.saved').textContent).toBe('Saved');
    expect(keyed(page, 'type:b_gate').value).toBe('CR2032');
  });

  it('Not entered sends an empty type', async () => {
    const { page, made } = await open('/setup/batteries');
    const select = keyed(page, 'type:b_odd');
    select.value = '';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    expect(sent(made)).toEqual([{ action: 'dead_parrot.set_battery', data: { device_id: 'b_odd', type: '' } }]);
  });

  it('goes back and says why in its row when it is refused', async () => {
    const { page, made } = await open('/setup/batteries');
    const select = keyed(page, 'type:b_gate');
    select.value = 'AA';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    made[0].reject(new Error('Unknown device'));
    await tick();
    expect(keyed(page, 'type:b_gate').value).toBe('');
    expect($(page, '[data-device="b_gate"] .error').textContent).toBe('Unknown device');
    expect($(page, '[data-box="missing"] [data-device="b_gate"]')).not.toBeNull();
    expect($(page, '.saved')).toBeNull();
  });

  it('gives every list a name', async () => {
    const { page } = await open('/setup/batteries');
    expect($$(page, 'select').map((select) => select.getAttribute('aria-label'))).toEqual(['Gate contact', 'Door sensor', 'Valve', 'Odd sensor']);
  });
});
