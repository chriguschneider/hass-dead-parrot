// @vitest-environment jsdom
// The tab `overview` (ADR-0014 sections 3 to 5): its boxes, rows, details and
// buttons, drawn in the page, with a test house (panel-overview.data.js).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { ACTIONS, drawable, makeCalls, renderOverview } from '../custom_components/dead_parrot/frontend/panel/overview.js';
import { barHeights, visibleNumbers } from '../custom_components/dead_parrot/frontend/panel/ui.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';
import { labels } from '../custom_components/dead_parrot/frontend/panel/texts.js';
import { CONTROLLERS, FAN, QUESTION, SWITCH, VACUUMS, WEAK, house, without } from './panel-overview.data.js';

function makeConnection() {
  const subs = [];
  // The questions for the bars, each waiting until the test answers it.
  const asked = [];
  return {
    subs,
    asked,
    sendMessagePromise: vi.fn(
      (msg) =>
        new Promise((resolve, reject) => {
          asked.push({ msg, resolve, reject });
        }),
    ),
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

function makeHass({ language = 'en', timeFormat, connection, calls } = {}) {
  return {
    user: { is_admin: true },
    locale: { language, time_format: timeFormat },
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
async function open(content = house(), { language = 'en', timeFormat } = {}) {
  const connection = makeConnection();
  const calls = makeCalls_();
  const page = mount(makeHass({ language, timeFormat, connection, calls }));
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
    // The line is a link to the area `muted` of the settings tab.
    expect($(page, 'p.all a').getAttribute('href')).toBe('/dead_parrot/setup/muted');
    send(house({ muted: 0 }));
    expect($(page, 'p.all')).toBeNull();
  });

  it('makes the muted line a link once there is a settings tab', () => {
    const drawn = renderOverview(house(), 'en', { settings: '/dead_parrot/setup' });
    const link = drawn.querySelector('p.all a.more');
    expect(link.textContent).toBe('2 problems are muted');
    expect(link.getAttribute('href')).toBe('/dead_parrot/setup/muted');
    // Without a settings tab it is a plain line.
    expect(renderOverview(house(), 'en').querySelector('p.all a')).toBeNull();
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

  it('keeps the focus when the browser sends focusout while the control is removed', async () => {
    const { page, accept } = await openFan();
    // Like Chromium: `focusout` comes while the focused element is still
    // connected and `relatedTarget` is null.
    const main = page.shadowRoot.querySelector('main');
    const replace = main.replaceChildren.bind(main);
    main.replaceChildren = (...nodes) => {
      page.shadowRoot.activeElement?.dispatchEvent(
        new FocusEvent('focusout', { bubbles: true, composed: true, relatedTarget: null }),
      );
      replace(...nodes);
    };
    accept().focus();
    accept().click();
    const keep = rowOf(page, FAN.id).querySelector('.ask button');
    expect(keep.textContent).toBe('Keep reporting');
    expect(active(page)).toBe(keep);
    keep.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect(rowOf(page, FAN.id).querySelector('.ask')).toBeNull();
    expect(active(page)).toBe(accept());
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

describe('the dropouts as bars', () => {
  // 19 dropouts, the worst hour 7, two hours without data.
  const HOURS = [3, 0, 0, 1, null, null, 0, 0, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0, 0, 0, 7, 2, 1];
  const START = new Date(2026, 11, 31, 10, 57).toISOString();
  const HINT = 'It has not restarted since 4 November, so it was not without power.';
  const answer = (over = {}) => ({ hours: HOURS, start: START, total: 19, hint: HINT, ...over });
  const view = (page, id = SWITCH.id) => rowOf(page, id).querySelector('button[aria-expanded]').click();
  const block = (page) => $(page, '[data-bars]');
  const columns = (page) => $$(page, '.bars > div');

  /** The details of the switch are open and its bars answered. */
  async function opened(data = answer(), options) {
    const found = await open(house(), options);
    view(found.page);
    await tick();
    found.connection.asked[0].resolve(data);
    await tick();
    return found;
  }

  it('asks once when the details open, and never for closed ones', async () => {
    const { page, connection, send } = await open();
    await tick(5000);
    expect(connection.asked).toEqual([]);
    view(page);
    await tick();
    expect(connection.asked.map((q) => q.msg)).toEqual([{ type: 'dead_parrot/history', device_id: 'sw1', language: 'en' }]);
    // The same sentence in a new content, and more draws, do not ask again.
    connection.asked[0].resolve(answer());
    await tick();
    send(house());
    send({ ...house(), muted: 5 });
    await tick(5000);
    expect(connection.asked).toHaveLength(1);
    expect(connection.sendMessagePromise).toHaveBeenCalledTimes(1);
  });

  it('asks again when the sentence of the problem changes while the details are open', async () => {
    const { page, connection, send } = await open();
    view(page);
    await tick();
    connection.asked[0].resolve(answer());
    await tick();
    send(house({ blocks: { now: [{ ...SWITCH, subtitle: 'Keeps dropping out: 6 times in the last hour · Utility room' }], soon: [FAN] } }));
    await tick();
    expect(connection.asked).toHaveLength(2);
    // The old bars stay until the new ones come.
    expect(block(page).getAttribute('data-bars')).toBe('done');
    connection.asked[1].resolve(answer({ hint: 'New hint.' }));
    await tick();
    expect($(page, '[data-bars] p').textContent).toBe('New hint.');
  });

  it('asks for an entry whose dropouts are over too', async () => {
    const over = { ...SWITCH, id: 'device:sw2', level: null, subtitle: 'Kept dropping out until 06:40', history: 'sw2' };
    const { page, connection } = await open(house({ blocks: { know: [over] } }));
    view(page, over.id);
    await tick();
    expect(connection.asked.map((q) => q.msg.device_id)).toEqual(['sw2']);
  });

  it('draws 24 bars in proportion, the line above, the time below, the label and the hint', async () => {
    const { page } = await opened(answer(), { timeFormat: '24' });
    expect(columns(page)).toHaveLength(24);
    const height = (i) => columns(page)[i].querySelector('u')?.style.height || null;
    expect(height(21)).toBe('60px');
    expect(height(13)).toBe('43px');
    expect(height(22)).toBe('17px');
    expect(height(3)).toBe('9px');
    // An hour with 0 has no bar and no number; one without data is hatched.
    expect(columns(page)[1].children).toHaveLength(0);
    expect(height(4)).toBe(null);
    expect(columns(page)[4].querySelector('u').className).toBe('unknown');
    expect($$(page, '.bars u.unknown')).toHaveLength(2);
    expect(columns(page)[21].querySelector('span').textContent).toBe('7');
    expect($(page, '[data-bars] > small').textContent).toBe('Dropouts per hour, last 24 hours: 19');
    const bars = $(page, '.bars');
    expect(bars.getAttribute('role')).toBe('img');
    expect(bars.getAttribute('aria-label')).toBe('19 dropouts in the last 24 hours, 7 in the worst hour, 2 hours without data');
    expect($$(page, '.axis span').map((s) => s.textContent)).toEqual(['10:57', '16:57', '22:57', '04:57', 'now']);
    expect($(page, '.legend').textContent).toBe('no data');
    expect($(page, '[data-bars] p').textContent).toBe(HINT);
    // The bars are above the sentences of the details.
    const inside = $(page, '.more-in');
    expect(inside.firstElementChild).toBe(block(page));
  });

  it('is in German, with the time as the user has it', async () => {
    const { page } = await opened(answer(), { language: 'de', timeFormat: '12' });
    expect($(page, '[data-bars] > small').textContent).toBe('Aussetzer pro Stunde, letzte 24 Stunden: 19');
    expect($(page, '.bars').getAttribute('aria-label')).toBe(
      '19 Aussetzer in den letzten 24 Stunden, 7 in der schlechtesten Stunde, 2 Stunden ohne Daten',
    );
    expect($(page, '.axis span:last-child').textContent).toBe('jetzt');
    expect($(page, '.axis span').textContent).toMatch(/^10:57/);
    expect($(page, '.axis span').textContent).not.toBe('10:57');
    expect($(page, '.legend').textContent).toBe('keine Daten');
  });

  it('keeps a small hour visible beside one with 400 dropouts', async () => {
    const hours = Array.from({ length: 24 }, (_, i) => (i === 10 ? 400 : i % 3 === 0 ? 1 : 0));
    expect(barHeights(hours)[10]).toBe(60);
    expect(barHeights(hours)[0]).toBe(2);
    const { page } = await opened(answer({ hours, total: 400 + 8 }));
    expect(columns(page)[10].querySelector('u').style.height).toBe('60px');
    expect(columns(page)[0].querySelector('u').style.height).toBe('2px');
    expect(columns(page)[3].querySelector('u').style.height).toBe('2px');
  });

  it('writes no two numbers that touch at 320 px, and the highest always', () => {
    const hours = Array.from({ length: 24 }, () => 0);
    Object.assign(hours, { 4: 12, 5: 345, 6: 99, 9: 7, 10: 8, 20: 150, 21: 151, 23: 3 });
    const shown = visibleNumbers(hours, 232);
    expect(shown.has(5)).toBe(true);
    // Of two neighbours only the higher one, of two far apart both.
    expect(shown.has(4)).toBe(false);
    expect(shown.has(6)).toBe(false);
    expect(shown.has(21)).toBe(true);
    expect(shown.has(20)).toBe(false);
    expect(shown.has(23)).toBe(true);
    // Every pair of the numbers written is apart by more than their widths.
    const pitch = (232 - 2 * 23) / 24 + 2;
    const written = [...shown];
    for (const a of written) {
      for (const b of written) {
        if (a >= b) continue;
        const need = (String(hours[a]).length + String(hours[b]).length) * 4;
        expect((b - a) * pitch).toBeGreaterThanOrEqual(need);
      }
    }
    // On a wide screen every number has room.
    expect(visibleNumbers(hours, 1000).size).toBe(8);
    // The highest has one even when it is the only one, and of equal hours the first wins the place.
    expect([...visibleNumbers(hours.map((n) => (n === 345 ? 345 : 0)), 100)]).toEqual([5]);
    const equal = [...visibleNumbers(Array.from({ length: 24 }, () => 1000), 232)];
    expect(equal[0]).toBe(0);
    expect(equal.some((i, k) => k > 0 && i - equal[k - 1] < 3)).toBe(false);
  });

  it('hides the numbers that touch in the page, measured', async () => {
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(232);
    try {
      const hours = Array.from({ length: 24 }, () => 0);
      Object.assign(hours, { 4: 12, 5: 345, 6: 99 });
      const { page } = await opened(answer({ hours, total: 456 }));
      const numbers = $$(page, '.bars span').map((n) => [n.textContent, n.hidden]);
      expect(numbers).toEqual([
        ['12', true],
        ['345', false],
        ['99', true],
      ]);
      // The bars of the hidden numbers are there.
      expect($$(page, '.bars u')).toHaveLength(3);
    } finally {
      width.mockRestore();
    }
  });

  it('hatches an hour without data over the full height, never zero', async () => {
    const hours = [...HOURS];
    hours[0] = null;
    const { page } = await opened(answer({ hours }));
    expect($$(page, '.bars u.unknown')).toHaveLength(3);
    expect(columns(page)[0].children).toHaveLength(1);
    expect($(page, '.bars').getAttribute('aria-label')).toContain('3 hours without data');
    expect(STYLE).toContain('.bars u.unknown{height:60px');
  });

  it('says so when all 24 hours are without data', async () => {
    const { page } = await opened(answer({ hours: Array.from({ length: 24 }, () => null), total: null, hint: null }));
    expect($$(page, '.bars u.unknown')).toHaveLength(24);
    expect($(page, '[data-bars] > small').textContent).toBe('Dropouts per hour: no data');
    expect($(page, '.bars').getAttribute('aria-label')).toBe('No data for the last 24 hours');
    expect($(page, '.legend').textContent).toBe('no data');
    expect($(page, '[data-bars] p')).toBeNull();
  });

  it('shows the details at once, and a grey shape only after a second', async () => {
    const { page, connection } = await open();
    view(page);
    expect($(page, '.more-in')).not.toBeNull();
    expect(block(page).getAttribute('data-bars')).toBe('loading');
    expect($(page, '.more-in ul')).not.toBeNull();
    await tick(900);
    expect($(page, '[data-bars] .loading')).toBeNull();
    await tick(200);
    expect($(page, '[data-bars] .loading')).not.toBeNull();
    expect(block(page).getAttribute('aria-busy')).toBe('true');
    connection.asked[0].resolve(answer());
    await tick();
    expect(block(page).getAttribute('data-bars')).toBe('done');
    expect($(page, '[data-bars] .loading')).toBeNull();
  });

  it('says the bars cannot be loaded, with the reason and Try again, and keeps the rest', async () => {
    const { page, connection } = await open();
    view(page);
    await tick();
    connection.asked[0].reject(new Error('Not found'));
    await tick();
    const failed = block(page);
    expect(failed.getAttribute('data-bars')).toBe('error');
    expect(failed.getAttribute('role')).toBe('alert');
    expect(failed.textContent).toBe('The bars cannot be loaded. Not foundTry again');
    expect($(page, '.more-in ul')).not.toBeNull();
    // It does not ask again by itself.
    await tick(5000);
    expect(connection.asked).toHaveLength(1);
    [...failed.querySelectorAll('button')].find((b) => b.textContent === 'Try again').click();
    await tick();
    expect(connection.asked).toHaveLength(2);
    expect(block(page).getAttribute('data-bars')).toBe('loading');
    connection.asked[1].resolve(answer());
    await tick();
    expect(block(page).getAttribute('data-bars')).toBe('done');
  });

  it('in German the error says it in German', async () => {
    const { page, connection } = await open(house(), { language: 'de' });
    view(page);
    await tick();
    connection.asked[0].reject(new Error('Nicht gefunden'));
    await tick();
    expect(block(page).textContent).toBe('Die Balken lassen sich nicht laden. Nicht gefundenNochmals versuchen');
  });

  it('drops an answer that comes after the details were closed', async () => {
    const { page, connection } = await open();
    view(page);
    await tick();
    view(page);
    expect($(page, '.more-in')).toBeNull();
    connection.asked[0].resolve(answer());
    await tick();
    expect($(page, '[data-bars]')).toBeNull();
    // Opened again, it asks again and shows the new answer.
    view(page);
    await tick();
    expect(connection.asked).toHaveLength(2);
    connection.asked[1].resolve(answer({ hint: 'Second.' }));
    await tick();
    expect($(page, '[data-bars] p').textContent).toBe('Second.');
  });

  it('draws nothing for an entry without history', async () => {
    const { page, connection } = await open();
    view(page, VACUUMS.id);
    await tick();
    expect($(page, '.more-in')).not.toBeNull();
    expect($(page, '[data-bars]')).toBeNull();
    expect(connection.asked).toEqual([]);
  });
});
