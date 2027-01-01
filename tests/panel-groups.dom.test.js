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

async function open(first = content(), language = 'en', devices = DEVICES) {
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
    const { page } = await open(content(), 'de');
    opens(page, 'g_network');
    expect([...afterSelect(page, 'g_network').options].map((o) => o.textContent).slice(-3)).toEqual([
      '1 Tag', '2 Tagen', '7 Tagen',
    ]);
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

const byId = (page, id) => $(page, `[data-device="${id}"] input`);
const nameInput = (page, id = 'new') => $(page, `#f-gname-${id}`);
const typeIn = (input, value) => {
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
};
const addButton = (page) => $(page, '[data-keep="group:add"]');
const buttonNamed = (page, label) => $$(page, 'button').find((node) => node.textContent === label);
const ownContent = () => content([group(), WIFI, HOLIDAY]);

describe("adding a group of one's own", () => {
  it('opens a form in place of the button, with the devices, their room and present group', async () => {
    const { page } = await open(ownContent());
    expect(addButton(page).textContent).toBe('Add a group of your own');
    addButton(page).click();
    await tick();
    expect(addButton(page)).toBeNull();
    const labelsOf = $$(page, '[data-form="new"] label.field > span').map((node) => node.textContent);
    expect(labelsOf).toEqual(['Name', 'Search']);
    expect(page.shadowRoot.activeElement).toBe(nameInput(page));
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
  });

  it('sends set_group with exactly what was chosen, in the order of the list', async () => {
    const { page, made } = await open(ownContent());
    addButton(page).click();
    await tick();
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

  it('closes after saving, says Saved in the row of the new group and puts the focus on it', async () => {
    const { page, made, send } = await open(ownContent());
    addButton(page).click();
    await tick();
    typeIn(nameInput(page), 'Cellar');
    buttonNamed(page, 'Save').click();
    made[0].resolve({ response: { group_id: 'g_cellar' } });
    await tick();
    expect($(page, '[data-form]')).toBeNull();
    expect(addButton(page)).not.toBeNull();
    send(content([group(), WIFI, HOLIDAY, group({ group_id: 'g_cellar', key: null, name: 'Cellar', own: true, devices: 0 })]));
    await tick();
    expect(row(page, 'g_cellar').querySelector('.saved').textContent).toBe('Saved');
    expect(page.shadowRoot.activeElement).toBe(row(page, 'g_cellar').querySelector('button'));
  });

  it('says where a device moves from, only once it is chosen', async () => {
    const { page } = await open(ownContent());
    addButton(page).click();
    await tick();
    expect(byId(page, 'd_lamp_2').closest('label').querySelector('small').textContent).toBe('Garden · Holiday lamps');
    byId(page, 'd_lamp_2').click();
    expect(byId(page, 'd_lamp_2').closest('label').querySelector('small').textContent).toBe('Garden · moves from Holiday lamps');
    byId(page, 'd_sensor').click();
    expect(byId(page, 'd_sensor').closest('label').querySelector('small').textContent).toBe('Garden · Network');
  });

  it('shows the error of an existing name at the field and keeps what was typed', async () => {
    const { page, made } = await open(ownContent());
    addButton(page).click();
    await tick();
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
    expect(page.shadowRoot.activeElement).toBe(input);
  });

  it('cancel changes nothing and forgets the form', async () => {
    const { page, made } = await open(ownContent());
    addButton(page).click();
    await tick();
    typeIn(nameInput(page), 'Cellar');
    byId(page, 'd_plug').click();
    buttonNamed(page, 'Cancel').click();
    await tick();
    expect(made).toHaveLength(0);
    expect($(page, '[data-form]')).toBeNull();
    expect(page.shadowRoot.activeElement).toBe(addButton(page));
    addButton(page).click();
    await tick();
    expect(nameInput(page).value).toBe('');
    expect(byId(page, 'd_plug').checked).toBe(false);
  });
});

describe('the list of devices', () => {
  const many = Array.from({ length: 450 }, (_, i) => dev(`d_${i}`, `Lamp ${i}`, i % 2 ? 'Garden' : 'Hall'));

  it('is built once: searching hides rows and never loses a chosen device', async () => {
    const { page, made } = await open(ownContent(), 'en', many);
    addButton(page).click();
    await tick();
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

  it('keeps the name, search and chosen devices when new content comes while typing, and after a new element', async () => {
    const { page, send } = await open(ownContent());
    addButton(page).click();
    await tick();
    typeIn(nameInput(page), 'Cel');
    byId(page, 'd_plug').click();
    typeIn($(page, '[data-form="new"] input[type=search]'), 'plug');
    nameInput(page).focus();
    send(content([group({ name: 'Network gear' }), WIFI, HOLIDAY]));
    await tick();
    expect(nameInput(page).value).toBe('Cel');
    expect(words(row(page, 'g_network'))[0]).toBe('Network');
    document.body.replaceChildren();
    const again = await open(ownContent());
    await tick();
    expect(nameInput(again.page).value).toBe('Cel');
    expect($(again.page, '[data-form="new"] input[type=search]').value).toBe('plug');
    expect(byId(again.page, 'd_plug').checked).toBe(true);
  });

  it('says why it is empty when the devices cannot be loaded', async () => {
    const { page } = await open(ownContent());
    page.hass.connection.sendMessagePromise.mockRejectedValueOnce(new Error('Dead Parrot is not loaded'));
    addButton(page).click();
    await tick();
    expect($(page, '[data-form] .error').textContent).toContain('The devices cannot be loaded. Dead Parrot is not loaded');
  });
});

describe("a group of one's own", () => {
  it('has Name and devices and Delete group, only when it is its own', async () => {
    const { page } = await open(ownContent());
    opens(page, 'g_network');
    expect(buttonNamed(page, 'Delete group')).toBeUndefined();
    opens(page, 'g_holiday');
    expect(row(page, 'g_holiday').querySelector('.acts button.plain').textContent).toBe('Name and devices');
    expect(buttonNamed(page, 'Delete group').classList.contains('plain')).toBe(true);
  });

  it('changes the name and the devices: the form has what is in the group', async () => {
    const { page, made } = await open(ownContent());
    opens(page, 'g_holiday');
    buttonNamed(page, 'Name and devices').click();
    await tick();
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
    expect($(page, '[data-form]')).toBeNull();
    expect(row(page, 'g_holiday').querySelector('.saved').textContent).toBe('Saved');
    expect(page.shadowRoot.activeElement).toBe(row(page, 'g_holiday').querySelector('button'));
  });

  it('asks before deleting, with the number of devices, and sends remove_group only after Delete group', async () => {
    const { page, made } = await open(ownContent());
    opens(page, 'g_holiday');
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
    expect(page.shadowRoot.activeElement).toBe(asking.querySelector('button'));
    asking.querySelectorAll('button')[1].click();
    expect(calls(made)).toEqual([{ action: 'dead_parrot.remove_group', data: { group_id: 'g_holiday' } }]);
    made[0].resolve();
    await tick();
    expect($(page, '.ask')).toBeNull();
  });

  it('sends nothing on Keep and on Escape', async () => {
    const { page, made } = await open(ownContent());
    opens(page, 'g_holiday');
    buttonNamed(page, 'Delete group').click();
    await tick();
    buttonNamed(page, 'Keep').click();
    await tick();
    expect($(page, '.ask')).toBeNull();
    expect(page.shadowRoot.activeElement).toBe(buttonNamed(page, 'Delete group'));
    buttonNamed(page, 'Delete group').click();
    await tick();
    $(page, '.ask').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await tick();
    expect($(page, '.ask')).toBeNull();
    expect(made).toHaveLength(0);
  });

  it('says it in German', async () => {
    const { page } = await open(ownContent(), 'de');
    expect(addButton(page).textContent).toBe('Eigene Gruppe hinzufügen');
    opens(page, 'g_holiday');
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
    const { page, made } = await open(ownContent(), language);
    const table = TEXTS[language];
    // Like Home Assistant: the localize function comes with the loaded translations.
    page.hass.loadBackendTranslation = vi.fn(async () => (key, ...pairs) => {
      let said = table[key] ?? '';
      for (let i = 0; i < pairs.length; i += 2) said = said.replace(`{${pairs[i]}}`, pairs[i + 1]);
      return said;
    });
    addButton(page).click();
    await tick();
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
    const opened = await open(ownContent());
    addButton(opened.page).click();
    await tick();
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
    expect($(page, '[data-form="new"]')).toBeNull();
  });

  it('does not draw when the focus moves to another field of the form', async () => {
    const { page } = await openForm();
    const form = $(page, '[data-form="new"]');
    const box = byId(page, 'd_plug');
    box.focus();
    nameInput(page).dispatchEvent(new FocusEvent('focusout', { bubbles: true, composed: true, relatedTarget: box }));
    await tick();
    expect($(page, '[data-form="new"]')).toBe(form);
    expect(words(row(page, 'g_network'))[0]).toBe('Network');
  });

  it('draws the held content once the user leaves the form', async () => {
    const { page } = await openForm();
    nameInput(page).blur();
    await tick();
    expect(words(row(page, 'g_network'))[0]).toBe('Network gear');
  });
});
