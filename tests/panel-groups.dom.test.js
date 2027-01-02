// @vitest-environment jsdom
// The area Groups of the tab `settings` (ADR-0014 section 8): the list that only
// leads on, a page for every group, and the form of a group of one's own on a
// page of its own, with invented groups.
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

const HOLIDAY = group({ group_id: 'g_holiday', key: null, name: 'Holiday lamps', own: true, devices: 2, level: 'daily', after: 720 });
const dev = (id, name, room, group_id = null) => ({ device_id: id, name, room, group_id });
const DEVICES = [
  dev('d_lamp_1', 'Hall lamp', 'Hall', 'g_wifi'),
  dev('d_lamp_2', 'Garden lamp', 'Garden', 'g_holiday'),
  dev('d_lamp_3', 'Porch lamp', 'Garden', 'g_holiday'),
  dev('d_sensor', 'Garden sensor', 'Garden', 'g_network'),
  dev('d_plug', 'Kitchen plug', null, null),
];

const content = (groups = [group(), WIFI, OFTEN]) => ({
  messages: { targets: [], summary_time: '08:00:00', urgent_breaks_through: true, say_when_over: false, language: 'auto' },
  groups,
  muted: [],
  areas: { messages: '0 phones', groups: '3 groups', muted: 'nothing' },
  needs_you: 0,
});
const ownContent = () => content([group(), WIFI, HOLIDAY]);

async function open({ path = '/setup/groups', first = content(), language = 'en', devices = DEVICES } = {}) {
  const subs = [];
  const made = [];
  // Home Assistant has put the address in the browser before it gives it to the page.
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
  // The route as Home Assistant gives it after the page navigated.
  const go = (next) => {
    page.route = { prefix: '/dead_parrot', path: next };
  };
  await vi.advanceTimersByTimeAsync(0);
  return { page, made, send, go };
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const row = (page, id) => $(page, `[data-group="${id}"]`);
const tick = () => vi.advanceTimersByTimeAsync(0);
const calls = (made) => made.map(({ action, data }) => ({ action, data }));
const words = (node) => [...node.querySelector('.t').childNodes].map((n) => n.textContent);
const levelSelect = (page, id) => $(page, `#f-level-${id}`);
const afterSelect = (page, id) => $(page, `#f-after-${id}`);
const keyed = (page, key) => $$(page, '[data-keep]').find((node) => node.getAttribute('data-keep') === key);
const active = (page) => page.shadowRoot.activeElement;
const choose = (select, value) => {
  select.value = value;
  select.dispatchEvent(new Event('change', { bubbles: true }));
};
const options = (select) => [...select.options].map((o) => o.textContent);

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
  it('only leads on: a row per group, no select and no input', async () => {
    const { page } = await open();
    expect($$(page, '[data-group]:not(.pale)').map((found) => words(found))).toEqual([
      ['Network', 'Report at once, after 15 minutes · 14 devices'],
      ['Wi-Fi', 'Once a day, after 12 hours · 98 devices'],
    ]);
    expect($(page, '[data-box="groups"] > small').textContent).toBe(labels('en').groupsNote);
    expect($$(page, 'select, input, textarea')).toHaveLength(0);
    expect($$(page, '[data-group]').every((node) => node.tagName === 'BUTTON')).toBe(true);
  });

  it('puts the groups that are not checked at the end, pale, under their heading', async () => {
    const { page } = await open();
    const heading = $(page, '[data-box="groups"] h3');
    expect(heading.textContent).toBe('Not checked');
    expect(row(page, 'g_often').classList.contains('pale')).toBe(true);
    expect(words(row(page, 'g_often'))).toEqual(['Often off', 'Do not check · 6 devices']);
    expect(heading.compareDocumentPosition(row(page, 'g_often')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(heading.compareDocumentPosition(row(page, 'g_wifi')) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
  });

  it('says what a group of your own is for, until there is one, and ends with Add', async () => {
    const { page } = await open();
    expect($(page, '[data-box="groups"]').textContent).toContain(labels('en').ownGroupsFor);
    const add = keyed(page, 'group:add');
    expect(add.textContent).toBe('Add a group of your own');
    expect(add.querySelector('svg')).not.toBeNull();
    expect(add.closest('[data-box]').lastElementChild.contains(add)).toBe(true);
    const own = await open({ first: ownContent() });
    expect($(own.page, '[data-box="groups"]').textContent).not.toContain(labels('en').ownGroupsFor);
  });

  it('says it in German', async () => {
    const { page } = await open({ language: 'de' });
    expect(words(row(page, 'g_network'))[1]).toBe('Sofort melden, nach 15 Minuten · 14 Geräte');
    expect(words(row(page, 'g_often'))[1]).toBe('Nicht prüfen · 6 Geräte');
    expect($(page, '[data-box="groups"] h3').textContent).toBe('Nicht geprüft');
    expect(keyed(page, 'group:add').textContent).toBe('Eigene Gruppe hinzufügen');
  });

  it('leads to the address of the group with a press on the row, and to the form with Add', async () => {
    const { page } = await open();
    row(page, 'g_wifi').click();
    expect(location.pathname).toBe('/dead_parrot/setup/group/g_wifi');
    expect(history.state).toEqual({ deadParrotFrom: '/dead_parrot/setup/groups' });
    history.replaceState(null, '', '/dead_parrot/setup/groups');
    keyed(page, 'group:add').click();
    expect(location.pathname).toBe('/dead_parrot/setup/newgroup');
  });

  it('puts every duration after "nach" in the dative, from 1 to several', async () => {
    const { duration, groupLine } = labels('de');
    const line = (minutes) => groupLine('Sofort melden', duration(minutes), '1 Gerät');
    expect(line(1)).toContain('nach 1 Minute ·');
    expect(line(2)).toContain('nach 2 Minuten ·');
    expect(line(60)).toContain('nach 1 Stunde ·');
    expect(line(120)).toContain('nach 2 Stunden ·');
    expect(line(1440)).toContain('nach 1 Tag ·');
    expect(line(2880)).toContain('nach 2 Tagen ·');
    expect(line(10080)).toContain('nach 7 Tagen ·');
    const { page } = await open({ path: '/setup/group/g_network', language: 'de' });
    expect(options(afterSelect(page, 'g_network')).slice(-3)).toEqual(['1 Tag', '2 Tagen', '7 Tagen']);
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

describe('the page of a group', () => {
  it('has one row per setting, each with a select of 44 px that has a label', async () => {
    const { page } = await open({ path: '/setup/group/g_network' });
    expect($(page, '.way-back h1').textContent).toBe('Network');
    const rows = $$(page, '[data-box="group"] .row.setting');
    expect(rows.map((found) => found.querySelector('.t span').textContent)).toEqual(['When offline', 'Waiting time']);
    expect(levelSelect(page, 'g_network').getAttribute('aria-label')).toBe('When offline');
    expect(afterSelect(page, 'g_network').getAttribute('aria-label')).toBe('Waiting time');
    expect(options(levelSelect(page, 'g_network'))).toEqual([
      'Default: report at once',
      'Report at once',
      'Once a day',
      'Only show',
      'Do not check',
    ]);
    expect(options(afterSelect(page, 'g_network'))).toEqual([
      '5 minutes', '15 minutes', '30 minutes', '1 hour', '4 hours', '12 hours', '20 hours', '1 day', '2 days', '7 days',
    ]);
    expect(levelSelect(page, 'g_network').value).toBe('default');
    expect(afterSelect(page, 'g_network').value).toBe('15');
    expect($(page, '[data-box="group"] [data-keep="group:g_network:edit"]')).toBeNull();
  });

  it('has no Default for a group of your own, but Name and devices first, and Delete group last', async () => {
    const { page } = await open({ path: '/setup/group/g_holiday', first: ownContent() });
    expect(options(levelSelect(page, 'g_holiday'))[0]).toBe('Report at once');
    expect(levelSelect(page, 'g_holiday').value).toBe('daily');
    const first = $(page, '[data-box="group"]').firstElementChild;
    expect(first.getAttribute('data-keep')).toBe('group:g_holiday:edit');
    expect(words(first)).toEqual(['Name and devices', 'Holiday lamps, 2 devices']);
    const end = $(page, '.gap').lastElementChild;
    expect(end.querySelector('button').textContent).toBe('Delete group');
    const automatic = await open({ path: '/setup/group/g_wifi' });
    expect($(automatic.page, '.gap').textContent).not.toContain('Delete group');
  });

  it('hides the waiting time for a group that is not checked', async () => {
    const { page } = await open({ path: '/setup/group/g_often' });
    expect(levelSelect(page, 'g_often').value).toBe('off');
    expect(afterSelect(page, 'g_often')).toBeNull();
  });

  it('sends exactly one action with the one field that changed', async () => {
    const { page, made } = await open({ path: '/setup/group/g_network' });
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

  it('is busy while saving, then says Saved below the box, only there', async () => {
    const { page, made } = await open({ path: '/setup/group/g_network' });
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
    expect($$(page, '.saved')).toHaveLength(1);
    expect($(page, '.saved').textContent).toBe('Saved');
    expect($(page, '[data-box="group"]').contains($(page, '.saved'))).toBe(false);
    expect(active(page)).toBe(levelSelect(page, 'g_network'));
  });

  it('takes the default back with reset_check for the level only, and a waiting time that is set stays', async () => {
    const WAITING = group({ level: 'info', after: 240, level_set: true, after_set: true });
    const { page, made } = await open({ path: '/setup/group/g_network', first: content([WAITING]) });
    expect(levelSelect(page, 'g_network').value).toBe('info');
    choose(levelSelect(page, 'g_network'), 'default');
    expect(calls(made)).toEqual([
      { action: 'dead_parrot.reset_check', data: { check: 'offline', group_id: 'g_network', fields: ['level'] } },
    ]);
    made[0].resolve();
    await tick();
    expect(levelSelect(page, 'g_network').value).toBe('default');
    expect(afterSelect(page, 'g_network').value).toBe('240');
  });

  it('shows a waiting time that is not in the list, and it stays when only the level changes', async () => {
    const { page, made } = await open({ path: '/setup/group/g_network', first: content([group({ after: 45, after_set: true })]) });
    expect(options(afterSelect(page, 'g_network'))).toContain('45 minutes');
    expect(afterSelect(page, 'g_network').value).toBe('45');
    choose(levelSelect(page, 'g_network'), 'daily');
    expect(made[0].data).toEqual({ check: 'offline', group_id: 'g_network', level: 'daily' });
    made[0].resolve();
    await tick();
    expect(afterSelect(page, 'g_network').value).toBe('45');
  });

  it('brings the old value back and says why in the same place when it is refused', async () => {
    const { page, made } = await open({ path: '/setup/group/g_network' });
    choose(levelSelect(page, 'g_network'), 'off');
    made[0].reject(new Error('Unknown group'));
    await tick();
    expect(levelSelect(page, 'g_network').value).toBe('default');
    expect(afterSelect(page, 'g_network').value).toBe('15');
    expect($(page, '.error').textContent).toContain('Unknown group');
    expect($(page, '.saved')).toBeNull();
  });

  it('does not close a select that has the focus when new content comes, and draws it when it is left', async () => {
    const { page, send } = await open({ path: '/setup/group/g_network' });
    const select = levelSelect(page, 'g_network');
    select.focus();
    send(content([group({ name: 'Network gear' }), WIFI, OFTEN]));
    await tick();
    expect(levelSelect(page, 'g_network')).toBe(select);
    expect($(page, '.way-back h1').textContent).toBe('Network');
    select.blur();
    await tick();
    expect($(page, '.way-back h1').textContent).toBe('Network gear');
  });

  it('lists the devices of the group with their room, and no others', async () => {
    const { page } = await open({ path: '/setup/group/g_holiday', first: ownContent() });
    const box = $(page, '[data-box="devices"]');
    expect($(page, '[data-box="devices"] h2').textContent).toBe('Devices');
    expect($$(page, '[data-box="devices"] [data-device]').map((node) => [...node.querySelectorAll('.t > *')].map((n) => n.textContent))).toEqual([
      ['Garden lamp', 'Garden'],
      ['Porch lamp', 'Garden'],
    ]);
    expect(box.textContent).not.toContain('Hall lamp');
  });

  it('lists at most 20 devices, then says how many more', async () => {
    const many = Array.from({ length: 27 }, (_, i) => dev(`d_${i}`, `Lamp ${i}`, 'Garden', 'g_wifi'));
    const { page } = await open({ path: '/setup/group/g_wifi', devices: many });
    expect($$(page, '[data-box="devices"] [data-device]')).toHaveLength(20);
    expect($(page, '[data-box="devices"]').textContent).toContain('and 7 more');
  });

  it('says so when it has no device yet', async () => {
    const { page } = await open({ path: '/setup/group/g_often', devices: [] });
    expect($(page, '[data-box="devices"] p').textContent).toBe(labels('en').noDeviceYet);
  });
});

describe('the way through the pages', () => {
  it('opens by its address, and the arrow leads to the list with the focus on the row', async () => {
    const { page, go } = await open({ path: '/setup/group/g_wifi' });
    expect(active(page)).toBe($(page, 'h1'));
    keyed(page, 'area-back').click();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    go('/setup/groups');
    expect($(page, 'h1').textContent).toBe('Groups');
    expect(active(page)).toBe(keyed(page, 'group:g_wifi:open'));
  });

  it('follows Back of the browser to the list with the focus on the row', async () => {
    const { page, go } = await open();
    row(page, 'g_often').click();
    go('/setup/group/g_often');
    expect(active(page)).toBe($(page, 'h1'));
    go('/setup/groups');
    expect(active(page)).toBe(keyed(page, 'group:g_often:open'));
  });

  it('leads to the list when the group is not there any more', async () => {
    const { page, go } = await open({ path: '/setup/group/g_gone' });
    await tick();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    go('/setup/groups');
    expect($(page, '[data-box="groups"]')).not.toBeNull();
    const edit = await open({ path: '/setup/editgroup/g_gone' });
    await tick();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    expect(edit.page).toBeDefined();
  });

  it('is replaced by the address of the tab when the id has a part more', async () => {
    await open({ path: '/setup/group/g_wifi/x' });
    await tick();
    expect(location.pathname).toBe('/dead_parrot/setup');
  });
});

const byId = (page, id) => $(page, `[data-device="${id}"] input`);
const nameInput = (page, id = 'new') => $(page, `#f-gname-${id}`);
const typeIn = (input, value) => {
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
};
const buttonNamed = (page, label) => $$(page, 'button').find((node) => node.textContent === label);

describe('a new group, on its own page', () => {
  it('has the form of today with the devices, their room and present group', async () => {
    const { page } = await open({ path: '/setup/newgroup', first: ownContent() });
    expect($(page, '.way-back h1').textContent).toBe('New group');
    expect($$(page, '[data-form="new"] label.field > span').map((node) => node.textContent)).toEqual(['Name', 'Search']);
    expect($$(page, '[data-device]').map((node) => node.textContent)).toEqual([
      'Hall lampHall · Wi-Fi',
      'Garden lampGarden · Holiday lamps',
      'Porch lampGarden · Holiday lamps',
      'Garden sensorGarden · Network',
      'Kitchen plug',
    ]);
    expect($(page, '[data-form="new"] [role=status]').textContent).toBe('0 chosen');
    expect(buttonNamed(page, 'Cancel')).toBeDefined();
    expect(buttonNamed(page, 'Save')).toBeDefined();
    expect(active(page)).toBe($(page, 'h1'));
  });

  it('sends set_group with exactly what was chosen, in the order of the list', async () => {
    const { page, made } = await open({ path: '/setup/newgroup', first: ownContent() });
    typeIn(nameInput(page), '  Cellar  ');
    byId(page, 'd_plug').click();
    byId(page, 'd_lamp_1').click();
    expect($(page, '[data-form="new"] [role=status]').textContent).toBe('2 chosen');
    buttonNamed(page, 'Save').click();
    expect(calls(made)).toEqual([
      { action: 'dead_parrot.set_group', data: { name: 'Cellar', devices: ['d_lamp_1', 'd_plug'] } },
    ]);
    expect(buttonNamed(page, 'Saving')).toBeDefined();
  });

  it('goes back to the list after saving, says Saved in the row of the new group and puts the focus on it', async () => {
    const { page, made, send, go } = await open({ path: '/setup/newgroup', first: ownContent() });
    typeIn(nameInput(page), 'Cellar');
    buttonNamed(page, 'Save').click();
    made[0].resolve({ response: { group_id: 'g_cellar' } });
    await tick();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    send(content([group(), WIFI, HOLIDAY, group({ group_id: 'g_cellar', key: null, name: 'Cellar', own: true, devices: 0 })]));
    go('/setup/groups');
    await tick();
    expect($(page, '[data-form]')).toBeNull();
    expect(row(page, 'g_cellar').querySelector('.saved').textContent).toBe('Saved');
    expect(active(page)).toBe(row(page, 'g_cellar'));
  });

  it('says where a device moves from, only once it is chosen', async () => {
    const { page } = await open({ path: '/setup/newgroup', first: ownContent() });
    expect(byId(page, 'd_lamp_2').closest('label').querySelector('small').textContent).toBe('Garden · Holiday lamps');
    byId(page, 'd_lamp_2').click();
    expect(byId(page, 'd_lamp_2').closest('label').querySelector('small').textContent).toBe('Garden · moves from Holiday lamps');
    byId(page, 'd_sensor').click();
    expect(byId(page, 'd_sensor').closest('label').querySelector('small').textContent).toBe('Garden · Network');
  });

  it('shows the error of an existing name at the field and keeps what was typed', async () => {
    const { page, made } = await open({ path: '/setup/newgroup', first: ownContent() });
    typeIn(nameInput(page), 'Holiday lamps');
    byId(page, 'd_plug').click();
    buttonNamed(page, 'Save').click();
    made[0].reject(Object.assign(new Error('Another group is called Holiday lamps.'), { translation_key: 'group_name_exists' }));
    await tick();
    const input = nameInput(page);
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(input.value).toBe('Holiday lamps');
    expect(byId(page, 'd_plug').checked).toBe(true);
    const error = $(page, '[data-form] .error');
    expect(error.textContent).toContain('Another group is called');
    expect(input.getAttribute('aria-describedby')).toBe(error.id);
    expect(active(page)).toBe(input);
    expect(location.pathname).toBe('/dead_parrot/setup/newgroup');
  });

  it('cancel and the arrow change nothing and forget the form', async () => {
    const { page, made, go } = await open({ path: '/setup/newgroup', first: ownContent() });
    typeIn(nameInput(page), 'Cellar');
    byId(page, 'd_plug').click();
    buttonNamed(page, 'Cancel').click();
    await tick();
    expect(made).toHaveLength(0);
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    go('/setup/groups');
    expect(active(page)).toBe(keyed(page, 'group:add'));
    history.replaceState(null, '', '/dead_parrot/setup/newgroup');
    go('/setup/newgroup');
    await tick();
    expect(nameInput(page).value).toBe('');
    expect(byId(page, 'd_plug').checked).toBe(false);
    typeIn(nameInput(page), 'Again');
    keyed(page, 'area-back').click();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    go('/setup/groups');
    history.replaceState(null, '', '/dead_parrot/setup/newgroup');
    go('/setup/newgroup');
    await tick();
    expect(nameInput(page).value).toBe('');
  });
});

describe('name and devices of a group of your own, on its own page', () => {
  it('has what is in the group, and Save leads back to the page of the group', async () => {
    const { page, made, go } = await open({ path: '/setup/editgroup/g_holiday', first: ownContent() });
    expect($(page, '.way-back h1').textContent).toBe('Name and devices');
    expect(nameInput(page, 'g_holiday').value).toBe('Holiday lamps');
    expect($(page, '[data-form="g_holiday"] [role=status]').textContent).toBe('2 chosen');
    expect(byId(page, 'd_lamp_2').checked).toBe(true);
    expect(byId(page, 'd_lamp_1').checked).toBe(false);
    typeIn(nameInput(page, 'g_holiday'), 'Summer lamps');
    byId(page, 'd_lamp_3').click();
    byId(page, 'd_plug').click();
    buttonNamed(page, 'Save').click();
    expect(calls(made)).toEqual([
      { action: 'dead_parrot.set_group', data: { name: 'Summer lamps', group_id: 'g_holiday', devices: ['d_lamp_2', 'd_plug'] } },
    ]);
    made[0].resolve({ response: { group_id: 'g_holiday' } });
    await tick();
    expect(location.pathname).toBe('/dead_parrot/setup/group/g_holiday');
    go('/setup/group/g_holiday');
    expect($(page, '[data-form]')).toBeNull();
    expect($(page, '.saved').textContent).toBe('Saved');
    expect(active(page)).toBe(keyed(page, 'group:g_holiday:edit'));
  });

  it('is opened from the page of the group, and Cancel leads back to it', async () => {
    const { page, go } = await open({ path: '/setup/group/g_holiday', first: ownContent() });
    keyed(page, 'group:g_holiday:edit').click();
    expect(location.pathname).toBe('/dead_parrot/setup/editgroup/g_holiday');
    go('/setup/editgroup/g_holiday');
    await tick();
    buttonNamed(page, 'Cancel').click();
    await tick();
    go('/setup/group/g_holiday');
    expect($(page, '.way-back h1').textContent).toBe('Holiday lamps');
    expect(active(page)).toBe(keyed(page, 'group:g_holiday:edit'));
  });

  it('keeps the name, search and chosen devices when new content comes while typing, and after a new element', async () => {
    const { page, send } = await open({ path: '/setup/newgroup', first: ownContent() });
    typeIn(nameInput(page), 'Cel');
    byId(page, 'd_plug').click();
    typeIn($(page, '[data-form="new"] input[type=search]'), 'plug');
    nameInput(page).focus();
    send(content([group({ name: 'Network gear' }), WIFI, HOLIDAY]));
    await tick();
    expect(nameInput(page).value).toBe('Cel');
    document.body.replaceChildren();
    const again = await open({ path: '/setup/newgroup', first: ownContent() });
    expect(nameInput(again.page).value).toBe('Cel');
    expect($(again.page, '[data-form="new"] input[type=search]').value).toBe('plug');
    expect(byId(again.page, 'd_plug').checked).toBe(true);
  });
});

describe('the list of devices in the form', () => {
  const many = Array.from({ length: 450 }, (_, i) => dev(`d_${i}`, `Lamp ${i}`, i % 2 ? 'Garden' : 'Hall'));

  it('is built once: searching hides rows and never loses a chosen device', async () => {
    const { page, made } = await open({ path: '/setup/newgroup', first: ownContent(), devices: many });
    const first = $(page, '[data-device="d_7"]');
    expect($$(page, '[data-device]')).toHaveLength(450);
    byId(page, 'd_7').click();
    const search = $(page, '[data-form="new"] input[type=search]');
    typeIn(search, 'LAMP 44');
    expect($(page, '[data-device="d_7"]')).toBe(first);
    expect($$(page, '[data-device]').filter((node) => !node.hidden)).toHaveLength(11);
    typeIn(search, 'garden');
    expect($$(page, '[data-device]').filter((node) => !node.hidden)).toHaveLength(225);
    typeIn(search, 'nothing like it');
    expect($$(page, '[data-device]').filter((node) => !node.hidden)).toHaveLength(0);
    expect($(page, '[data-form] .pick > p').hidden).toBe(false);
    typeIn(search, '');
    byId(page, 'd_9').click();
    expect($(page, '[data-form="new"] [role=status]').textContent).toBe('2 chosen');
    typeIn(nameInput(page), 'Two');
    buttonNamed(page, 'Save').click();
    expect(made[0].data).toEqual({ name: 'Two', devices: ['d_7', 'd_9'] });
  });

  it('says why it is empty when the devices cannot be loaded', async () => {
    const { page } = await open({ path: '/setup/groups', first: ownContent() });
    page.hass.connection.sendMessagePromise.mockRejectedValueOnce(new Error('Dead Parrot is not loaded'));
    keyed(page, 'group:add').click();
    page.route = { prefix: '/dead_parrot', path: '/setup/newgroup' };
    await tick();
    expect($(page, '[data-form] .error').textContent).toContain('The devices cannot be loaded. Dead Parrot is not loaded');
  });
});

describe("deleting a group of one's own", () => {
  it('asks before deleting, with the number of devices, and sends remove_group only after Delete group', async () => {
    const { page, made } = await open({ path: '/setup/group/g_holiday', first: ownContent() });
    buttonNamed(page, 'Delete group').click();
    await tick();
    expect(made).toHaveLength(0);
    const asking = $(page, '.ask');
    expect(asking.querySelector('strong').textContent).toBe('Delete “Holiday lamps”?');
    expect(asking.querySelector('p').textContent).toBe(
      'Its 2 devices go back to their automatic groups, and what is set here is gone. This cannot be undone.',
    );
    expect([...asking.querySelectorAll('button')].map((node) => node.textContent)).toEqual(['Keep', 'Delete group']);
    expect(asking.querySelectorAll('button')[1].classList.contains('danger')).toBe(true);
    expect(active(page)).toBe(asking.querySelector('button'));
    asking.querySelectorAll('button')[1].click();
    expect(calls(made)).toEqual([{ action: 'dead_parrot.remove_group', data: { group_id: 'g_holiday' } }]);
    made[0].resolve();
    await tick();
    expect($(page, '.ask')).toBeNull();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
  });

  it('sends nothing on Keep and on Escape', async () => {
    const { page, made } = await open({ path: '/setup/group/g_holiday', first: ownContent() });
    buttonNamed(page, 'Delete group').click();
    await tick();
    buttonNamed(page, 'Keep').click();
    await tick();
    expect($(page, '.ask')).toBeNull();
    expect(active(page)).toBe(buttonNamed(page, 'Delete group'));
    buttonNamed(page, 'Delete group').click();
    await tick();
    $(page, '.ask').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await tick();
    expect($(page, '.ask')).toBeNull();
    expect(made).toHaveLength(0);
  });

  it('says it in German', async () => {
    const { page } = await open({ path: '/setup/group/g_holiday', first: ownContent(), language: 'de' });
    expect($(page, '[data-box="group"]').textContent).toContain('Name und Geräte');
    buttonNamed(page, 'Gruppe löschen').click();
    await tick();
    expect($(page, '.ask strong').textContent).toBe('«Holiday lamps» löschen?');
    expect($(page, '.ask p').textContent).toBe(
      'Ihre 2 Geräte gehen zurück in ihre automatischen Gruppen, und was hier eingestellt ist, ist weg. Das lässt sich nicht rückgängig machen.',
    );
    expect(buttonNamed(page, 'Behalten')).toBeDefined();
  });
});

describe('the error of an action, in the language of the page', () => {
  const TEXTS = {
    de: {
      'component.dead_parrot.exceptions.no_group_name.message': 'Gib der Gruppe einen Namen.',
      'component.dead_parrot.exceptions.group_name_exists.message': 'Eine andere Gruppe heisst {name}.',
    },
    en: {
      'component.dead_parrot.exceptions.no_group_name.message': 'Give the group a name.',
      'component.dead_parrot.exceptions.group_name_exists.message': 'Another group is called {name}.',
    },
  };
  const failing = (key, placeholders, message = `Validation error: English ${key}`) => ({
    code: 'service_validation_error',
    message,
    translation_domain: 'dead_parrot',
    translation_key: key,
    translation_placeholders: placeholders,
  });

  async function saveWith(error, language) {
    const { page, made } = await open({ path: '/setup/newgroup', first: ownContent(), language });
    const table = TEXTS[language];
    // Like Home Assistant: the localize function comes with the loaded translations.
    page.hass.loadBackendTranslation = vi.fn(async () => (key, ...pairs) => {
      let said = table[key] ?? '';
      for (let i = 0; i < pairs.length; i += 2) said = said.replace(`{${pairs[i]}}`, pairs[i + 1]);
      return said;
    });
    typeIn(nameInput(page), 'Holiday lamps');
    buttonNamed(page, language === 'de' ? 'Speichern' : 'Save').click();
    made[0].reject(error);
    await tick();
    return page;
  }

  it('says it in German, without "Validation error:"', async () => {
    const page = await saveWith(failing('no_group_name'), 'de');
    expect(page.hass.loadBackendTranslation).toHaveBeenCalledWith('exceptions', 'dead_parrot');
    expect($(page, '[data-form] .error').textContent).toBe('Gib der Gruppe einen Namen.');
    expect(nameInput(page).getAttribute('aria-invalid')).toBe('true');
  });

  it('says it in English', async () => {
    const page = await saveWith(failing('no_group_name'), 'en');
    expect($(page, '[data-form] .error').textContent).toBe('Give the group a name.');
  });

  it('fills in the placeholders', async () => {
    const page = await saveWith(failing('group_name_exists', { name: 'Holiday lamps' }), 'de');
    expect($(page, '[data-form] .error').textContent).toBe('Eine andere Gruppe heisst Holiday lamps.');
  });

  it('shows the message as it comes when the key is not known', async () => {
    const page = await saveWith(failing('something_new', undefined, 'Validation error: Something new'), 'de');
    expect($(page, '[data-form] .error').textContent).toBe('Validation error: Something new');
  });

  it('shows a message with markup as text', async () => {
    const page = await saveWith(new Error('<b>bold</b>'), 'en');
    const error = $(page, '[data-form] .error');
    expect(error.textContent).toBe('<b>bold</b>');
    expect(error.querySelector('b')).toBeNull();
  });
});

describe('content that comes while a field of the form has the focus', () => {
  // A press as the browser sends it: the focus leaves between mousedown and click.
  const press = (node) => {
    node.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, composed: true }));
    node.dispatchEvent(new FocusEvent('focusout', { bubbles: true, composed: true, relatedTarget: node }));
    node.click();
  };

  async function openForm() {
    const opened = await open({ path: '/setup/newgroup', first: ownContent() });
    typeIn(nameInput(opened.page), 'Cellar');
    nameInput(opened.page).focus();
    opened.send(content([group({ name: 'Network gear' }), WIFI, HOLIDAY]));
    await tick();
    return opened;
  }

  it('does not lose the click on Save between mousedown and click', async () => {
    const { page, made } = await openForm();
    press(buttonNamed(page, 'Save'));
    await tick();
    expect(calls(made)).toEqual([{ action: 'dead_parrot.set_group', data: { name: 'Cellar', devices: [] } }]);
  });

  it('does not lose the click on a device checkbox or on Cancel', async () => {
    const { page } = await openForm();
    press(byId(page, 'd_plug'));
    await tick();
    expect($(page, '[data-form="new"] [role=status]').textContent).toBe('1 chosen');
    press(buttonNamed(page, 'Cancel'));
    await tick();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
  });

  it('does not draw when the focus moves to another field of the form', async () => {
    const { page } = await openForm();
    const form = $(page, '[data-form="new"]');
    const box = byId(page, 'd_plug');
    box.focus();
    nameInput(page).dispatchEvent(new FocusEvent('focusout', { bubbles: true, composed: true, relatedTarget: box }));
    await tick();
    expect($(page, '[data-form="new"]')).toBe(form);
  });
});

describe('updates of a group (ADR-0013 section 1)', () => {
  const CAN = {
    can: true,
    install: 'manual',
    install_set: false,
    wait: 7,
    wait_set: false,
    waits: [0, 1, 3, 7, 14, 30, 60],
    default: { install: 'manual', wait: 7 },
  };
  const WITH = (over = {}) => content([group({ updates: { ...CAN, ...over } })]);
  const installSelect = (page) => $(page, '#f-install-g_network');
  const waitSelect = (page) => $(page, '#f-uwait-g_network');

  it('has the list Updates with the default first, and no waiting time while manual', async () => {
    const { page } = await open({ path: '/setup/group/g_network', first: WITH() });
    expect(options(installSelect(page))).toEqual(['Default: manual', 'Manual', 'Automatic']);
    expect(installSelect(page).value).toBe('default');
    expect(installSelect(page).getAttribute('aria-label')).toBe('Updates');
    expect(waitSelect(page)).toBeNull();
    expect($(page, '[data-box="group"]').textContent).toContain('Nothing is installed without the automation from the blueprint');
  });

  it('shows the waiting time when automatic, with the value that is set if it is another one', async () => {
    const { page } = await open({ path: '/setup/group/g_network', first: WITH({ install: 'automatic', install_set: true, wait: 5, waits: [0, 1, 3, 5, 7, 14, 30, 60] }) });
    expect(installSelect(page).value).toBe('automatic');
    expect(options(waitSelect(page))).toEqual(['0 days', '1 day', '3 days', '5 days', '7 days', '14 days', '30 days', '60 days']);
    expect(waitSelect(page).value).toBe('5');
  });

  it('sends one call for Automatic, one for a waiting time and one for the default', async () => {
    const { page, made } = await open({ path: '/setup/group/g_network', first: WITH() });
    choose(installSelect(page), 'automatic');
    expect(calls(made)).toEqual([{ action: 'dead_parrot.set_check', data: { check: 'update', group_id: 'g_network', install: 'automatic' } }]);
    made[0].resolve();
    await tick();
    expect(waitSelect(page).value).toBe('7');
    choose(waitSelect(page), '14');
    expect(calls(made).at(-1)).toEqual({ action: 'dead_parrot.set_check', data: { check: 'update', group_id: 'g_network', wait: 14 } });
    made[1].resolve();
    await tick();
    choose(installSelect(page), 'default');
    expect(calls(made).at(-1)).toEqual({ action: 'dead_parrot.reset_check', data: { check: 'update', group_id: 'g_network', fields: ['install', 'wait'] } });
    expect(made).toHaveLength(3);
    made[2].resolve();
    await tick();
    expect(waitSelect(page)).toBeNull();
  });

  it('names Automatic in the line of the group in the list', async () => {
    const { page } = await open({ first: WITH({ install: 'automatic', install_set: true }) });
    expect(words(row(page, 'g_network'))[1]).toBe('Report at once, after 15 minutes · 14 devices · updates automatic');
  });

  it('has no list but one sentence and the reason for a group without such a device', async () => {
    const { page } = await open({ path: '/setup/group/g_network', first: content([group({ updates: { can: false, why: 'kind' } })]) });
    expect(installSelect(page)).toBeNull();
    const found = $(page, '[data-box="group"]').textContent;
    expect(found).toContain('Updates are installed by hand');
    expect(found).toContain(labels('en').updatesWhy.kind);
  });
});
