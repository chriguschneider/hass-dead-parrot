// @vitest-environment jsdom
// The tab `overview` (ADR-0014 sections 3 to 5): its boxes, rows, details and
// buttons, drawn in the page, with a test house (panel-overview.data.js).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { ACTIONS, drawable, makeCalls, renderOverview } from '../custom_components/dead_parrot/frontend/panel/overview.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';
import { labels } from '../custom_components/dead_parrot/frontend/panel/texts.js';
import { CONTROLLERS, FAN, QUESTION, SWITCH, VACUUMS, WEAK, house, without } from './panel-overview.data.js';

function makeConnection() {
  const subs = [];
  return {
    subs,
    subscribeMessage: vi.fn(async (callback, msg) => {
      subs.push({ callback, msg });
      return () => {};
    }),
  };
}

/** A call that waits until the test lets it end, or fails. */
function makeCalls_() {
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

function makeHass({ language = 'en', connection, calls } = {}) {
  return {
    user: { is_admin: true },
    locale: { language },
    language,
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    kioskMode: false,
    connected: true,
    connection: connection ?? makeConnection(),
    callService: calls?.callService ?? vi.fn(async () => {}),
  };
}

function mount(hass) {
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path: '/today' };
  document.body.append(page);
  return page;
}

const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const rowOf = (page, id) => $$(page, '.row').find((row) => row.getAttribute('data-entry') === id);
const buttonOf = (row, label) => [...row.querySelectorAll(':scope > .acts > button')].find((b) => b.textContent === label);
const keyed = (page, key) => $$(page, '[data-keep]').find((node) => node.getAttribute('data-keep') === key);
const active = (page) => page.shadowRoot.activeElement;
const made = (calls) => calls.made.map(({ domain, service, data }) => ({ action: `${domain}.${service}`, data }));

/** The page with the test house (or `content`) and a way to send more. */
async function open(content = house(), { language = 'en' } = {}) {
  const connection = makeConnection();
  const calls = makeCalls_();
  const page = mount(makeHass({ language, connection, calls }));
  await tick();
  const send = (next) => connection.subs.at(-1).callback(next);
  send(content);
  return { page, connection, calls, send };
}

/** Let every waiting call end well, one after the other. */
async function answerAll(calls) {
  for (let i = 0; i < 20; i += 1) {
    const open = calls.made.filter((c) => !c.done);
    if (!open.length) break;
    for (const c of open) {
      c.done = true;
      c.resolve();
    }
    await tick();
  }
}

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

describe('the boxes', () => {
  it('shows every entry, in order, with its texts', async () => {
    const { page } = await open();
    const [needs, know] = $$(page, 'section.box');
    expect(needs.querySelector('h2').textContent).toBe('Needs you4');
    expect([...needs.querySelectorAll('h2 span')].map((s) => s.textContent)).toEqual(['Needs you', '4']);
    expect([...needs.querySelectorAll('h3')].map((h) => h.textContent)).toEqual(['Now', 'Soon']);
    const said = (box) =>
      [...box.querySelectorAll('.row')].map((row) => [...row.querySelector('.t').children].map((c) => c.textContent));
    expect(said(needs)).toEqual([
      [SWITCH.title, SWITCH.subtitle],
      [VACUUMS.title, VACUUMS.subtitle],
      [CONTROLLERS.title, CONTROLLERS.subtitle],
      [FAN.title, FAN.subtitle],
    ]);
    // Now and Soon stand before their rows.
    expect(needs.querySelector('h3 + .row').getAttribute('data-entry')).toBe(SWITCH.id);
    expect(needs.querySelectorAll('h3')[1].nextElementSibling.getAttribute('data-entry')).toBe(VACUUMS.id);
    expect(know.querySelector('h2').textContent).toBe('Good to know');
    expect(know.querySelector('h2 span')).toBeNull();
    expect(said(know)).toEqual([
      ['2 devices are not back since the restart', 'Home Assistant started at 08:02'],
      [WEAK.title, WEAK.subtitle],
      [QUESTION.title, QUESTION.subtitle, QUESTION.text],
    ]);
    expect($(page, 'p.all').textContent).toBe('2 problems are muted');
    // The status field above both, the boxes beside each other.
    const cols = $(page, '.cols');
    expect([...cols.children].map((c) => c.className)).toEqual(['status all problem', 'box', 'box', 'all']);
  });

  it('has a cross in Now, an exclamation mark in Soon and a neutral symbol in Good to know, and the heading in words', async () => {
    const { page } = await open();
    const lead = (id) => rowOf(page, id).firstElementChild;
    expect(lead(SWITCH.id).className).toBe('mark problem little');
    expect(lead(VACUUMS.id).className).toBe('mark notice little');
    expect(lead(WEAK.id).className).toBe('sym');
    for (const id of [SWITCH.id, VACUUMS.id, WEAK.id]) {
      expect(lead(id).getAttribute('aria-hidden')).toBe('true');
      expect(lead(id).textContent).toBe('');
    }
  });

  it('fills only View of the first entry in Now, also with three', async () => {
    const three = [SWITCH, { ...SWITCH, id: 'device:b', title: 'Smoke alarm' }, { ...SWITCH, id: 'device:c', title: 'Gas sensor' }];
    const { page } = await open(house({ blocks: { now: three, soon: [FAN] } }));
    const filled = $(page, '[data-box="needs"]').querySelectorAll('.main');
    expect(filled).toHaveLength(1);
    expect(filled[0].textContent).toBe('View');
    expect(filled[0].closest('.row').getAttribute('data-entry')).toBe(SWITCH.id);
    expect($(page, '[data-box="know"]')).toBeNull();
  });

  it('has the number of needs_you; only Now, only Soon, neither', async () => {
    const { page, send } = await open(house({ needs_you: 7, blocks: { now: [SWITCH] } }));
    expect($(page, '[data-box="needs"] h2 span + span').textContent).toBe('7');
    expect($$(page, '[data-box="needs"] h3').map((h) => h.textContent)).toEqual(['Now']);

    send(house({ needs_you: 1, blocks: { soon: [FAN] } }));
    expect($$(page, '[data-box="needs"] h3').map((h) => h.textContent)).toEqual(['Soon']);
    expect($(page, '[data-box="needs"] h2 span + span').textContent).toBe('1');
    // In Soon no button is filled.
    expect($(page, '.main')).toBeNull();

    send(house({ needs_you: 0, blocks: { know: [WEAK] } }));
    expect($(page, '[data-box="needs"]')).toBeNull();
    expect($$(page, 'section.box')).toHaveLength(1);
  });

  it('is in German, the same entries', async () => {
    const { page } = await open(house(), { language: 'de' });
    expect($$(page, 'section.box h2 span').map((s) => s.textContent)).toEqual(['Braucht dich', '4']);
    expect($$(page, 'h3').map((h) => h.textContent)).toEqual(['Jetzt', 'Bald']);
    expect($(page, '[data-box="know"] h2').textContent).toBe('Gut zu wissen');
    expect(buttonOf(rowOf(page, SWITCH.id), 'Ansehen')).toBeDefined();
    expect(buttonOf(rowOf(page, SWITCH.id), 'Stumm')).toBeDefined();
    expect(buttonOf(rowOf(page, QUESTION.id), 'Ja')).toBeDefined();
    expect(buttonOf(rowOf(page, QUESTION.id), 'Nein')).toBeDefined();
    expect($(page, 'p.all').textContent).toBe('2 Probleme sind stumm');
  });

  it('says one muted problem in the singular, and nothing without', async () => {
    const { page, send } = await open(house({ muted: 1 }));
    expect($(page, 'p.all').textContent).toBe('1 problem is muted');
    // The settings tab is not there yet: no link.
    expect($(page, 'p.all a')).toBeNull();
    send(house({ muted: 0 }));
    expect($(page, 'p.all')).toBeNull();
  });

  it('makes the muted line a link once there is a settings tab', () => {
    const drawn = renderOverview(house(), 'en', { settings: '/dead_parrot/setup' });
    const link = drawn.querySelector('p.all a.more');
    expect(link.textContent).toBe('2 problems are muted');
    expect(link.getAttribute('href')).toBe('/dead_parrot/setup');
  });
});

describe('the states', () => {
  it('fine: the status field, Good to know and the muted line', async () => {
    const { page } = await open(
      house({ state: 'fine', tone: 'ok', title: 'Everything is fine', needs_you: 0, blocks: { know: [WEAK] } }),
    );
    expect($(page, '.status').classList.contains('ok')).toBe(true);
    expect($(page, '[data-box="needs"]')).toBeNull();
    expect($(page, '[data-box="know"] .row').getAttribute('data-entry')).toBe(WEAK.id);
    expect($(page, 'p.all').textContent).toBe('2 problems are muted');
  });

  it('fine without anything to know: only the status field', async () => {
    const { page } = await open(house({ state: 'fine', tone: 'ok', muted: 0, needs_you: 0, blocks: {} }));
    expect([...$(page, '.cols').children].map((c) => c.className)).toEqual(['status all ok']);
  });

  it('starting: the blocks that exist', async () => {
    const { page } = await open(
      house({ state: 'starting', tone: 'problem', needs_you: 1, blocks: { now: [SWITCH], know: [WEAK] } }),
    );
    expect($(page, '[data-box="needs"] .row').getAttribute('data-entry')).toBe(SWITCH.id);
    expect($(page, '[data-box="know"] .row').getAttribute('data-entry')).toBe(WEAK.id);
  });

  it('unknown: the status field as not known, and what there is to know', async () => {
    const { page } = await open(
      house({ state: 'unknown', tone: 'unknown', muted: 0, needs_you: 0, blocks: { know: [QUESTION] } }),
    );
    expect($(page, '.status').classList.contains('unknown')).toBe(true);
    expect($(page, '[data-box="know"] .row').getAttribute('data-entry')).toBe(QUESTION.id);
  });

  it('empty and not_loaded are the empty tab', async () => {
    const { page, send } = await open({
      state: 'empty',
      tone: 'unknown',
      title: 'Nothing to watch yet',
      subtitle: 'Devices show here as soon as Home Assistant has some.',
      link: '/config/integrations/dashboard',
      needs_you: 0,
      muted: 0,
      blocks: {},
    });
    expect($(page, '.empty h1').textContent).toBe('Nothing to watch yet');
    expect($(page, '.box')).toBeNull();
    send({
      state: 'not_loaded',
      tone: 'unknown',
      title: 'Dead Parrot is not running',
      subtitle: 'Its integration is not loaded.',
      needs_you: 0,
      link: '/config/integrations/integration/dead_parrot',
    });
    expect($(page, '.empty a').textContent).toBe('Open Dead Parrot in Home Assistant');
    expect($(page, '.box')).toBeNull();
  });
});

describe('View', () => {
  it('opens the details under the row: devices with their links, rooms and sentences', async () => {
    const { page } = await open();
    const row = rowOf(page, CONTROLLERS.id);
    const view = buttonOf(row, 'View');
    expect(view.getAttribute('aria-expanded')).toBe('false');
    view.focus();
    view.click();
    const again = rowOf(page, CONTROLLERS.id);
    expect(buttonOf(again, 'View').getAttribute('aria-expanded')).toBe('true');
    expect(active(page)).toBe(buttonOf(again, 'View'));
    const links = [...again.querySelectorAll('.more-in a.dev')];
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/config/devices/device/c1',
      '/config/devices/device/c2',
      '/config/devices/device/c3',
    ]);
    expect([...links[0].childNodes].map((n) => n.textContent)).toEqual(['Aquarium controller', 'Lounge', 'Offline for 3 days.']);
    // A merged entry has no link of its own.
    expect(again.querySelector('.more-in > a')).toBeNull();
    buttonOf(again, 'View').click();
    expect(rowOf(page, CONTROLLERS.id).querySelector('.more-in')).toBeNull();
  });

  it('opens several at once', async () => {
    const { page } = await open();
    buttonOf(rowOf(page, SWITCH.id), 'View').click();
    buttonOf(rowOf(page, WEAK.id), 'View').click();
    expect($$(page, '.more-in')).toHaveLength(2);
  });

  it('shows an integration with its text, the reason as text, its devices and the link', async () => {
    const { page } = await open();
    buttonOf(rowOf(page, VACUUMS.id), 'View').click();
    const more = rowOf(page, VACUUMS.id).querySelector('.more-in');
    const [said, devices, link] = more.children;
    expect(said.textContent).toBe(VACUUMS.text);
    expect(said.textContent).toContain('"<b>Timeout</b> while signing in"');
    expect(page.shadowRoot.querySelector('b')).toBeNull();
    expect([...devices.querySelectorAll('a.dev')].map((a) => a.firstChild.textContent)).toEqual([
      'Library vacuum',
      'Lounge vacuum',
      'Workshop vacuum',
    ]);
    expect(link.textContent).toBe('Open the integration in Home Assistant');
    expect(link.getAttribute('href')).toBe('/config/integrations/integration/acme');
    // No actions: only View.
    expect([...rowOf(page, VACUUMS.id).querySelectorAll(':scope > .acts > *')].map((b) => b.textContent)).toEqual(['View']);
  });

  it('shows a device without a device page without a link', async () => {
    const { page } = await open();
    const missing = rowOf(page, 'missing');
    buttonOf(missing, 'View').click();
    const items = [...rowOf(page, 'missing').querySelectorAll('.more-in li')];
    expect(items[0].querySelector('a.dev')).not.toBeNull();
    expect(items[1].querySelector('a')).toBeNull();
    expect(items[1].textContent).toBe('Pool pumpNot back yet.');
  });

  it('keeps open details, dimmed rows and the focus with new content and in a new element', async () => {
    const { page, calls, send, connection } = await open();
    buttonOf(rowOf(page, CONTROLLERS.id), 'View').click();
    const mute = buttonOf(rowOf(page, WEAK.id), 'Mute');
    mute.focus();
    mute.click();
    await answerAll(calls);
    expect(active(page).getAttribute('data-keep')).toBe(`${WEAK.id}|mute`);

    send(without(house({ title: 'New' }), WEAK.id));
    expect($(page, '.status h1').textContent).toBe('New');
    expect(rowOf(page, CONTROLLERS.id).querySelector('.more-in')).not.toBeNull();
    expect(rowOf(page, WEAK.id).classList.contains('done')).toBe(true);
    expect(active(page)).toBe(buttonOf(rowOf(page, WEAK.id), 'Undo'));

    page.remove();
    await tick();
    const again = mount(makeHass({ connection, calls }));
    expect(rowOf(again, CONTROLLERS.id).querySelector('.more-in')).not.toBeNull();
    expect(rowOf(again, WEAK.id).classList.contains('done')).toBe(true);
    expect(active(again)).toBe(buttonOf(rowOf(again, WEAK.id), 'Undo'));
  });
});

describe('Mute and Undo', () => {
  it('sends exactly the calls of the entry, keeps the row dimmed where it was, and Undo sends the calls of undo', async () => {
    const { page, calls, send } = await open();
    const mute = buttonOf(rowOf(page, CONTROLLERS.id), 'Mute');
    mute.focus();
    mute.click();
    // Busy: turns, says Saving, keeps the focus.
    const busy = keyed(page, `${CONTROLLERS.id}|mute`);
    expect(busy.getAttribute('aria-disabled')).toBe('true');
    expect(busy.textContent).toBe('Saving');
    expect(busy.querySelector('.busy')).not.toBeNull();
    expect(active(page)).toBe(busy);
    // One after the other: the second call waits for the first.
    expect(calls.made).toHaveLength(1);
    await answerAll(calls);
    expect(made(calls)).toEqual(CONTROLLERS.actions[0].calls);

    let row = rowOf(page, CONTROLLERS.id);
    expect(row.classList.contains('done')).toBe(true);
    expect(row.querySelector('small').textContent).toBe(`Muted: ${CONTROLLERS.subtitle}`);
    expect(buttonOf(row, 'Undo')).toBeDefined();

    // The next content is without it: the row stays where it was.
    send(without(house(), CONTROLLERS.id));
    const order = () => $$(page, '[data-box="needs"] .row').map((r) => r.getAttribute('data-entry'));
    expect(order()).toEqual([SWITCH.id, VACUUMS.id, CONTROLLERS.id, FAN.id]);
    row = rowOf(page, CONTROLLERS.id);
    expect(row.classList.contains('done')).toBe(true);

    calls.made.length = 0;
    buttonOf(row, 'Undo').click();
    await answerAll(calls);
    expect(made(calls)).toEqual(CONTROLLERS.actions[0].undo);
    row = rowOf(page, CONTROLLERS.id);
    expect(row.classList.contains('done')).toBe(false);
    expect(buttonOf(row, 'Mute')).toBeDefined();
    // The content with it again.
    send(house());
    expect(order()).toEqual([SWITCH.id, VACUUMS.id, CONTROLLERS.id, FAN.id]);
    expect(rowOf(page, CONTROLLERS.id).classList.contains('done')).toBe(false);
  });

  it('keeps the muted last entry, also in a new element', async () => {
    const one = house({ needs_you: 1, blocks: { now: [SWITCH] } });
    const { page, calls, send, connection } = await open(one);
    buttonOf(rowOf(page, SWITCH.id), 'Mute').click();
    await answerAll(calls);
    send({ ...house({ state: 'fine', tone: 'ok', needs_you: 0, muted: 3 }), blocks: {} });
    page.remove();
    const again = mount(makeHass({ connection, calls }));
    expect(rowOf(again, SWITCH.id).classList.contains('done')).toBe(true);
    expect($(again, '[data-box="needs"]')).not.toBeNull();
  });

  it('sends the calls once for two quick presses', async () => {
    const { page, calls } = await open();
    const mute = buttonOf(rowOf(page, SWITCH.id), 'Mute');
    mute.click();
    mute.click();
    keyed(page, `${SWITCH.id}|mute`).click();
    await answerAll(calls);
    expect(made(calls)).toEqual(SWITCH.actions[0].calls);
  });

  it('shows an error in the row, read out, and the button works again', async () => {
    const { page, calls } = await open();
    const mute = buttonOf(rowOf(page, SWITCH.id), 'Mute');
    mute.focus();
    mute.click();
    calls.made[0].reject({ code: 'not_found', message: 'Device <b>sw1</b> has no check dropouts' });
    await tick();
    const row = rowOf(page, SWITCH.id);
    const alert = row.querySelector('[role="alert"]');
    expect(alert.textContent).toBe('Device <b>sw1</b> has no check dropouts');
    expect(page.shadowRoot.querySelectorAll('[role="alert"]')).toHaveLength(1);
    expect(row.classList.contains('done')).toBe(false);
    const button = buttonOf(row, 'Mute');
    expect(button.getAttribute('aria-disabled')).toBeNull();
    expect(active(page)).toBe(button);

    button.click();
    expect(rowOf(page, SWITCH.id).querySelector('[role="alert"]')).toBeNull();
    await answerAll(calls);
    expect(calls.made).toHaveLength(2);
    expect(rowOf(page, SWITCH.id).classList.contains('done')).toBe(true);
  });
});

describe('This is normal now', () => {
  async function openFan() {
    const opened = await open();
    buttonOf(rowOf(opened.page, FAN.id), 'View').click();
    const accept = () =>
      [...rowOf(opened.page, FAN.id).querySelectorAll('.more-in button')].find((b) => b.textContent === 'This is normal now');
    return { ...opened, accept };
  }

  it('asks first, in place of the button, and sends nothing before the answer', async () => {
    const { page, calls, accept } = await openFan();
    accept().focus();
    accept().click();
    expect(calls.made).toHaveLength(0);
    const box = rowOf(page, FAN.id).querySelector('.ask');
    expect(box.getAttribute('role')).toBe('group');
    expect(box.querySelector('strong').textContent).toBe('Is this signal normal from now on?');
    expect(box.querySelector('p').textContent).toBe(
      'Dead Parrot forgets the signal it knew and learns the usual one again. That takes 7 days and cannot be undone.',
    );
    const [keep, go] = box.querySelectorAll('button');
    expect(keep.textContent).toBe('Keep reporting');
    expect(go.textContent).toBe('Learn again');
    expect(go.classList.contains('main')).toBe(true);
    expect(accept()).toBeUndefined();
    expect(active(page)).toBe(keep);
  });

  it('sends nothing with Keep reporting, and the focus goes back', async () => {
    const { page, calls, accept } = await openFan();
    accept().focus();
    accept().click();
    rowOf(page, FAN.id).querySelector('.ask button').click();
    expect(rowOf(page, FAN.id).querySelector('.ask')).toBeNull();
    expect(active(page)).toBe(accept());
    await tick();
    expect(calls.made).toHaveLength(0);
  });

  it('sends nothing with Escape, and the focus goes back', async () => {
    const { page, calls, accept } = await openFan();
    accept().focus();
    accept().click();
    const go = rowOf(page, FAN.id).querySelectorAll('.ask button')[1];
    go.focus();
    go.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(rowOf(page, FAN.id).querySelector('.ask')).toBeNull();
    expect(active(page)).toBe(accept());
    await tick();
    expect(calls.made).toHaveLength(0);
  });

  it('sends accept with Learn again, and says Saved', async () => {
    const { page, calls, accept } = await openFan();
    accept().click();
    const go = rowOf(page, FAN.id).querySelectorAll('.ask button')[1];
    go.focus();
    go.click();
    const busy = rowOf(page, FAN.id).querySelectorAll('.ask button')[1];
    expect(busy.textContent).toBe('Saving');
    expect(active(page)).toBe(busy);
    await answerAll(calls);
    expect(made(calls)).toEqual(FAN.devices[0].actions[0].calls);
    const details = rowOf(page, FAN.id).querySelector('.more-in');
    expect(details.querySelector('.ask')).toBeNull();
    expect(details.querySelector('[role="status"]').textContent).toBe('Saved');
    expect(active(page)).toBe(buttonOf(rowOf(page, FAN.id), 'View'));
  });
});

describe('the battery question', () => {
  it('has Yes and No and no View; each calls answer_battery_change with the device', async () => {
    const { page, calls } = await open();
    const row = rowOf(page, QUESTION.id);
    expect([...row.querySelectorAll(':scope > .acts > button')].map((b) => b.textContent)).toEqual(['Yes', 'No']);
    expect(buttonOf(row, 'Yes').querySelector('svg')).not.toBeNull();
    buttonOf(row, 'Yes').click();
    await answerAll(calls);
    expect(made(calls)).toEqual([
      { action: 'dead_parrot.answer_battery_change', data: { device_id: 'win', changed: true } },
    ]);
    const done = rowOf(page, QUESTION.id);
    expect(done.classList.contains('done')).toBe(true);
    expect(done.querySelector('.acts').textContent).toBe('Saved');
    expect(done.querySelector('.acts [role="status"] svg')).not.toBeNull();
  });

  it('sends No, and stays after the next content without it', async () => {
    const { page, calls, send } = await open();
    buttonOf(rowOf(page, QUESTION.id), 'No').click();
    await answerAll(calls);
    expect(made(calls)).toEqual([
      { action: 'dead_parrot.answer_battery_change', data: { device_id: 'win', changed: false } },
    ]);
    send(without(house(), QUESTION.id));
    expect(rowOf(page, QUESTION.id).querySelector('.acts').textContent).toBe('Saved');
  });

  it('is forgotten when the tab is left', async () => {
    const { page, calls } = await open();
    buttonOf(rowOf(page, QUESTION.id), 'No').click();
    await answerAll(calls);
    kept.leave();
    kept.changed();
    expect(rowOf(page, QUESTION.id).classList.contains('done')).toBe(false);
  });
});

describe('what is drawn of actions', () => {
  const entry = (actions) => ({ ...WEAK, id: 'same:x', actions });
  const buttons = (page) => [...rowOf(page, 'same:x').querySelectorAll(':scope > .acts > *')].map((b) => b.textContent);

  it('draws only View without actions, and nothing for an unknown kind or one that cannot be undone without a question', async () => {
    const actions = [
      { kind: 'restart', calls: [{ action: 'dead_parrot.mute', data: {} }], undo: null },
      { kind: 'mute', calls: [{ action: 'dead_parrot.mute', data: {} }], undo: null },
      { kind: 'confirm', calls: [{ action: 'dead_parrot.mute', data: {} }], undo: [{ action: 'dead_parrot.unmute', data: {} }] },
    ];
    const { page } = await open(house({ blocks: { know: [entry(actions)] } }));
    expect(buttons(page)).toEqual(['View']);
  });

  it('does not make a call to another domain', async () => {
    const foreign = [{ kind: 'mute', calls: [{ action: 'light.turn_off', data: {} }], undo: [{ action: 'dead_parrot.unmute', data: {} }] }];
    const { page, calls } = await open(house({ blocks: { know: [entry(foreign)] } }));
    expect(buttons(page)).toEqual(['View']);
    expect(drawable(foreign[0])).toBe(false);
    const hass = { callService: vi.fn(async () => {}) };
    await expect(
      makeCalls(hass, [{ action: 'dead_parrot.mute', data: {} }, { action: 'lock.unlock', data: {} }]),
    ).rejects.toThrow();
    await expect(makeCalls(hass, [{ action: 'dead_parrotx.mute', data: {} }])).rejects.toThrow();
    expect(hass.callService).not.toHaveBeenCalled();
    expect(calls.made).toHaveLength(0);
  });

  it('has one table for the kinds', () => {
    expect(Object.keys(ACTIONS)).toEqual(['mute', 'accept', 'yes', 'no']);
    expect(ACTIONS.accept.ask.de.go).toBe('Neu lernen');
  });
});

describe('reachable and said in words', () => {
  it('has every button and link at least 44 px high and reachable with Tab', async () => {
    const { page } = await open();
    for (const row of $$(page, '.row')) {
      const view = buttonOf(row, 'View');
      if (view) view.click();
    }
    const controls = $$(page, 'main button, main a');
    expect(controls.length).toBeGreaterThan(20);
    for (const node of controls) {
      expect(node.hasAttribute('disabled')).toBe(false);
      expect(node.getAttribute('tabindex')).not.toBe('-1');
      if (node.tagName === 'A') expect(node.hasAttribute('href')).toBe(true);
      const cls = node.classList;
      expect(cls.contains('btn') || cls.contains('dev') || cls.contains('more')).toBe(true);
    }
    expect(STYLE).toMatch(/\.btn\{[^}]*min-height:44px/);
    expect(STYLE).toMatch(/a\.dev\{[^}]*min-height:44px/);
    expect(STYLE).toMatch(/a\.more\{[^}]*min-height:44px/);
  });

  it('puts no text about a device together: every text is from the content or a fixed label', async () => {
    const content = house();
    const { page } = await open(content);
    for (const row of $$(page, '.row')) {
      const view = buttonOf(row, 'View');
      if (view) view.click();
    }
    const given = new Set();
    const walk = (value) => {
      if (typeof value === 'string') given.add(value);
      else if (value && typeof value === 'object') Object.values(value).forEach(walk);
    };
    walk(content);
    walk(labels('en'));
    walk(ACTIONS);
    given.add(labels('en').mutedCount(2));
    given.add(String(content.needs_you));
    const walker = document.createTreeWalker($(page, 'main'), NodeFilter.SHOW_TEXT);
    const found = [];
    while (walker.nextNode()) found.push(walker.currentNode.textContent);
    expect(found.length).toBeGreaterThan(30);
    expect(found.filter((t) => !given.has(t))).toEqual([]);
  });
});
