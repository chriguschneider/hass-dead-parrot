// @vitest-environment jsdom
// The bundled card in a DOM: what it shows, what stays open, what it calls.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CARD_TAG } from '../custom_components/dead_parrot/frontend/dead-parrot-card.js';
import { ENTITY, NOW, attributes, betterDevice, device, drawing, garden, incident } from './card.data.js';

function makeHass(attrs, { state, language = 'en', admin = true } = {}) {
  return {
    states: {
      [ENTITY]: {
        entity_id: ENTITY,
        state: state ?? String(attrs?.incidents?.filter((i) => !i.ongoing).length ?? 0),
        attributes: attrs,
      },
    },
    locale: { language, time_format: '24', time_zone: 'server' },
    config: { time_zone: 'Europe/Zurich' },
    user: { is_admin: admin },
    callService: vi.fn(async () => ({})),
    callWS: vi.fn(async () => ({ response: { devices: [] } })),
  };
}

/** The same hass with a new state object for the sensor, as HA does on an update. */
function update(hass, attrs) {
  return { ...hass, states: { [ENTITY]: { ...hass.states[ENTITY], attributes: attrs } } };
}

function mount(hass, config = { expanded: true }) {
  const card = document.createElement(CARD_TAG);
  document.body.append(card);
  card.setConfig(config);
  card.hass = hass;
  return card;
}

const $ = (card, selector) => card.shadowRoot.querySelector(selector);
const $$ = (card, selector) => [...card.shadowRoot.querySelectorAll(selector)];
const texts = (card, selector) => $$(card, selector).map((n) => n.textContent);
const entryNames = (card) => texts(card, '.body > .group > .item > .entry .name');
const button = (card, label) => $$(card, 'button').find((b) => b.textContent === label);
const entry = (card, name) => $$(card, '.entry').find((b) => b.querySelector('.name')?.textContent === name);

/** Nothing to open: no button, no chevron, no aria-expanded, a tap changes nothing. */
function expectPlain(card) {
  expect($$(card, 'button')).toHaveLength(0);
  expect($(card, '.chevron')).toBeNull();
  expect($(card, '[aria-expanded]')).toBeNull();
  expect($(card, '.body')).toBeNull();
  const before = $(card, 'ha-card');
  $(card, '.head').click();
  expect($(card, 'ha-card')).toBe(before);
  expect($(card, '.body')).toBeNull();
}

const flush = () => new Promise((resolve) => queueMicrotask(resolve)).then(() => Promise.resolve());

beforeEach(() => {
  vi.useFakeTimers({ now: NOW, toFake: ['setTimeout', 'clearTimeout', 'Date'] });
});

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe('closed', () => {
  it('is one line that opens and closes the card', () => {
    const card = mount(makeHass(drawing()), {});
    const head = $(card, 'button.head');
    expect(head.getAttribute('aria-expanded')).toBe('false');
    expect($(card, '.title').textContent).toBe('3 devices with problems');
    expect($(card, '.badge').textContent).toBe('3');
    expect(head.classList.contains('tone-gone')).toBe(true);
    expect($(card, '.body')).toBeNull();
    head.click();
    expect($(card, 'button.head').getAttribute('aria-expanded')).toBe('true');
    expect($(card, '.body')).not.toBeNull();
    $(card, 'button.head').click();
    expect($(card, '.body')).toBeNull();
  });

  it('shows no data for an unavailable or missing sensor, as a plain line', () => {
    const card = mount(makeHass(attributes(), { state: 'unavailable' }));
    expect($(card, '.title').textContent).toBe('No data');
    expect($(card, '.badge').textContent).toBe('?');
    expectPlain(card);
    const missing = mount({ ...makeHass(attributes()), states: {} });
    expect($(missing, '.title').textContent).toBe('No data');
    expectPlain(missing);
  });

  it('speaks German', () => {
    const card = mount(makeHass(drawing(), { language: 'de' }));
    expect($(card, '.title').textContent).toBe('3 Geräte mit Problemen');
    expect(texts(card, '.group-head .name')).toEqual(['Weg · ', 'Schlechter · ', 'Besser · ', 'Seit langem · ']);
  });
});

describe('nothing unusual', () => {
  it('is a plain line with the numbers', () => {
    const card = mount(makeHass(attributes({ normal: 135, learning: 43 })), {});
    expect($(card, '.title').textContent).toBe('Wireless as usual');
    expect($(card, '.head .secondary').textContent).toBe('135 as usual · 43 learning');
    expect($(card, '.head').classList.contains('tone-ok')).toBe(true);
    expectPlain(card);

    const german = mount(makeHass(attributes({ normal: 135, learning: 43 }), { language: 'de' }), {});
    expect($(german, '.title').textContent).toBe('Funk wie üblich');
    expect($(german, '.head .secondary').textContent).toBe('135 wie üblich · 43 lernen noch');
    expectPlain(german);
  });

  it('counts all devices when nobody learns or `normal` is missing', () => {
    const nobody = mount(makeHass(attributes({ normal: 178, learning: 0 })), {});
    expect($(nobody, '.head .secondary').textContent).toBe('178 devices');
    expectPlain(nobody);
    const old = mount(makeHass({ incidents: [], watched: 178, learning: 43 }, { language: 'de' }), {});
    expect($(old, '.head .secondary').textContent).toBe('178 Geräte');
    expectPlain(old);
  });

  it('opens for only better devices, or only ongoing problems', () => {
    for (const attrs of [
      attributes({ better: [betterDevice({ name: 'Fridge plug' })] }),
      attributes({ incidents: [incident({ ongoing: true })] }),
    ]) {
      const card = mount(makeHass(attrs), {});
      const head = $(card, 'button.head');
      expect(head.classList.contains('tone-ok')).toBe(true);
      expect($(card, '.title').textContent).toBe('Wireless as usual');
      expect(head.getAttribute('aria-expanded')).toBe('false');
      expect(head.querySelector('.chevron')).not.toBeNull();
      head.click();
      expect($(card, 'button.head').getAttribute('aria-expanded')).toBe('true');
      expect($$(card, '.group')).toHaveLength(1);
    }
  });

  it('shows no body with expanded and nothing to show, and opens when a problem arrives', () => {
    const hass = makeHass(attributes());
    const card = mount(hass, { expanded: true });
    expectPlain(card);
    expect(card.getCardSize()).toBe(1);
    card.hass = update(hass, attributes({ incidents: [incident({ devices: [garden()] })] }));
    expect($(card, 'button.head').getAttribute('aria-expanded')).toBe('true');
    expect(entry(card, 'Garden sensor')).toBeDefined();
  });

  it('keeps a card closed by hand closed across going back to normal and a new problem', () => {
    const hass = makeHass(drawing());
    const card = mount(hass, { expanded: true });
    $(card, 'button.head').click();
    expect($(card, '.body')).toBeNull();
    card.hass = update(hass, attributes());
    expectPlain(card);
    card.hass = update(hass, attributes({ incidents: [incident({ devices: [garden()] })] }));
    expect($(card, 'button.head').getAttribute('aria-expanded')).toBe('false');
    expect($(card, '.body')).toBeNull();
  });
});

describe('open', () => {
  it('groups by change in the order gone, weaker, better, for a long time', () => {
    const card = mount(makeHass(drawing()));
    expect(texts(card, '.group-head .text')).toEqual(['Gone · 1', 'Weaker · 2', 'Better · 1', 'For a long time · 2']);
    expect(entryNames(card)).toEqual(['Doorbell', 'Awning buttons', 'Heating valve', 'Fridge plug']);
    expect(texts(card, '.entry .secondary')).toEqual([
      'Entrance · since 14:20',
      'Terrace · since yesterday',
      'Living room · since 11:49',
      'Cellar · for 2 days',
    ]);
    expect(entry(card, 'Doorbell').querySelector('.change').textContent).toBe('no signal');
    expect($(card, '.body').lastElementChild.classList.contains('group')).toBe(true);
  });

  it('keeps the ongoing group collapsed until tapped', () => {
    const card = mount(makeHass(drawing()));
    const ongoing = $(card, 'button.group-head');
    expect(ongoing.getAttribute('aria-expanded')).toBe('false');
    expect(entry(card, 'Shed plug')).toBeUndefined();
    ongoing.click();
    expect($(card, 'button.group-head').getAttribute('aria-expanded')).toBe('true');
    expect(entry(card, 'Shed plug')).toBeDefined();
  });

  it('leaves out empty groups', () => {
    const card = mount(makeHass(attributes({ better: [betterDevice()] })));
    expect(texts(card, '.group-head .name')).toEqual(['Better · ']);
  });

  it('counts neither recovered devices nor ongoing incidents', () => {
    const attrs = attributes({
      incidents: [
        incident({ devices: [garden(), device({ name: 'Back again', recovered: true })] }),
        incident({ ongoing: true, devices: [device({ name: 'Old trouble' })] }),
      ],
    });
    const card = mount(makeHass(attrs));
    expect($(card, '.title').textContent).toBe('Garden sensor weaker');
    expect(texts(card, '.group-head .text')).toEqual(['Weaker · 1', 'For a long time · 1']);
    expect(entry(card, 'Back again')).toBeUndefined();
  });

  it('shows a shared incident as one entry that lists its devices', async () => {
    const devices = Array.from({ length: 12 }, (_, i) => device({ name: `Wifi plug ${i + 1}` }));
    const attrs = attributes({
      incidents: [incident({ id: '7', shared: true, since: '2026-12-30T08:10:00+00:00', devices }), incident()],
    });
    const hass = makeHass(attrs);
    const card = mount(hass);
    expect(texts(card, '.group-head .text')).toEqual(['Weaker · 13']);
    expect(entryNames(card)).toHaveLength(2);
    const shared = entry(card, '12 Wi-Fi devices together');
    expect(shared.querySelector('.secondary').textContent).toBe('since 09:10 · check the access point');
    expect(shared.querySelector('.chevron')).not.toBeNull();

    shared.click();
    expect($$(card, '.inner .entry')).toHaveLength(12);
    button(card, 'All of these: normal now').click();
    expect(hass.callService).not.toHaveBeenCalled();
    button(card, 'Sure? Learns again for 7 days').click();
    expect(hass.callService).toHaveBeenCalledTimes(1);
    expect(hass.callService).toHaveBeenCalledWith('dead_parrot', 'accept', { incident_id: '7' });
  });

  it('names the receiver for a shared Bluetooth incident', () => {
    const attrs = attributes({
      incidents: [incident({ shared: true, radio: 'bluetooth', devices: [device(), device()] })],
    });
    const card = mount(makeHass(attrs, { language: 'de' }));
    const shared = entry(card, '2 Bluetooth-Geräte zugleich');
    expect(shared.querySelector('.secondary').textContent).toBe('seit 11:49 · Empfänger prüfen');
  });

  it('draws bars with a text alternative and writes dB when both look the same', () => {
    const attrs = attributes({
      incidents: [incident({ devices: [garden({ usual: -76, current: -87 }), device({ name: 'Plain' })] })],
    });
    const card = mount(makeHass(attrs));
    const same = entry(card, 'Garden sensor').querySelector('.change');
    expect(same.querySelector('[role="img"]').getAttribute('aria-label')).toBe('usual weak, now weak');
    expect(same.querySelector('.diff').textContent).toBe('-11 dB');
    const plain = entry(card, 'Plain').querySelector('.change');
    expect(plain.querySelector('.diff')).toBeNull();
    expect(plain.querySelector('.bars.muted').dataset.bars).toBe('4');
    expect(plain.querySelector('.bars.now').dataset.bars).toBe('2');
  });

  it('opens one device at a time with its levels', () => {
    const card = mount(makeHass(drawing()));
    entry(card, 'Awning buttons').click();
    expect(entry(card, 'Awning buttons').getAttribute('aria-expanded')).toBe('true');
    expect(texts(card, '.detail > .secondary')).toEqual(['usual -50 · now -74 dBm']);
    entry(card, 'Heating valve').click();
    expect(entry(card, 'Awning buttons').getAttribute('aria-expanded')).toBe('false');
    expect(entry(card, 'Heating valve').getAttribute('aria-expanded')).toBe('true');
    expect($$(card, '.detail')).toHaveLength(1);
  });

  it('offers no accept for a better device', () => {
    const card = mount(makeHass(drawing()));
    entry(card, 'Fridge plug').click();
    expect(button(card, 'This is normal now')).toBeUndefined();
    expect(button(card, 'Open device')).toBeDefined();
  });
});

describe('accept', () => {
  const one = () => attributes({ incidents: [incident({ devices: [garden()] })] });

  it('needs a second tap and calls the action once', async () => {
    const hass = makeHass(one());
    const card = mount(hass);
    entry(card, 'Garden sensor').click();
    button(card, 'This is normal now').click();
    expect(hass.callService).not.toHaveBeenCalled();
    button(card, 'Sure? Learns again for 7 days').click();
    await flush();
    expect(hass.callService).toHaveBeenCalledTimes(1);
    expect(hass.callService).toHaveBeenCalledWith('dead_parrot', 'accept', { device_id: 'dev_garden' });
    expect(button(card, 'This is normal now')).toBeDefined();
  });

  it('falls back after 5 seconds', () => {
    const hass = makeHass(one());
    const card = mount(hass);
    entry(card, 'Garden sensor').click();
    button(card, 'This is normal now').click();
    vi.advanceTimersByTime(4999);
    expect(button(card, 'Sure? Learns again for 7 days')).toBeDefined();
    vi.advanceTimersByTime(1);
    expect(button(card, 'This is normal now')).toBeDefined();
    button(card, 'This is normal now').click();
    expect(hass.callService).not.toHaveBeenCalled();
  });

  it('shows the message of a failed call in the entry', async () => {
    const hass = makeHass(one());
    hass.callService.mockRejectedValue({ code: 'service_validation_error', message: 'No open incident' });
    const card = mount(hass);
    entry(card, 'Garden sensor').click();
    button(card, 'This is normal now').click();
    button(card, 'Sure? Learns again for 7 days').click();
    await flush();
    expect($(card, '.detail .error').textContent).toBe('No open incident');
  });

  it('is for administrators only', () => {
    const shared = attributes({ incidents: [incident({ id: '7', shared: true, devices: [device(), device()] })] });
    const hass = makeHass(shared, { admin: false });
    const card = mount(hass);
    entry(card, '2 Wi-Fi devices together').click();
    expect(button(card, 'All of these: normal now')).toBeUndefined();
    card.hass = update(hass, one());
    entry(card, 'Garden sensor').click();
    expect(button(card, 'This is normal now')).toBeUndefined();
    expect(button(card, 'Open device')).toBeDefined();
    expect(hass.callService).not.toHaveBeenCalled();
  });

  it('speaks German', () => {
    const card = mount(makeHass(one(), { language: 'de' }));
    entry(card, 'Garden sensor').click();
    expect(texts(card, '.detail > .secondary')).toEqual(['sonst -52 · jetzt -74 dBm']);
    button(card, 'Das ist jetzt normal').click();
    expect(button(card, 'Sicher? Lernt 7 Tage neu')).toBeDefined();
    expect(button(card, 'Gerät öffnen')).toBeDefined();
  });
});

describe('open device', () => {
  const one = () => attributes({ incidents: [incident({ devices: [garden({ entity: 'sensor.garden_signal' })] })] });

  it('goes to the device page for an admin', () => {
    const card = mount(makeHass(one()));
    const changed = vi.fn();
    window.addEventListener('location-changed', changed);
    entry(card, 'Garden sensor').click();
    button(card, 'Open device').click();
    window.removeEventListener('location-changed', changed);
    expect(window.location.pathname).toBe('/config/devices/device/dev_garden');
    expect(changed).toHaveBeenCalledTimes(1);
  });

  it('opens the more-info dialog otherwise', () => {
    const card = mount(makeHass(one(), { admin: false }));
    const moreInfo = vi.fn();
    document.body.addEventListener('hass-more-info', (ev) => moreInfo(ev.detail));
    entry(card, 'Garden sensor').click();
    button(card, 'Open device').click();
    expect(moreInfo).toHaveBeenCalledWith({ entityId: 'sensor.garden_signal' });
  });
});

describe('devices as usual', () => {
  it('never calls get_devices', async () => {
    const hass = makeHass(drawing());
    const card = mount(hass, {});
    // Tap everything that can be tapped, a few rounds deep, accept included.
    for (let round = 0; round < 4; round += 1) {
      for (const b of $$(card, 'button')) {
        if (b.isConnected) b.click();
      }
    }
    await flush();
    card.hass = update(hass, attributes());
    card.hass = update(hass, drawing());
    expect(hass.callWS).not.toHaveBeenCalled();
    const services = hass.callService.mock.calls.map((call) => call[1]);
    expect(services).not.toContain('get_devices');
    expect(services.every((s) => s === 'accept')).toBe(true);
  });
});

describe('rendering', () => {
  it('writes names as text, never as markup', () => {
    const evil = '<img src=x onerror=alert(1)>';
    const attrs = attributes({
      incidents: [incident({ devices: [device({ name: evil, area: evil })] })],
      better: [betterDevice({ name: evil })],
    });
    const card = mount(makeHass(attrs));
    entry(card, evil).click();
    expect(card.shadowRoot.querySelector('img')).toBeNull();
    expect(entryNames(card)).toContain(evil);
  });

  it('does not rebuild for a new hass object with the same sensor state', () => {
    const hass = makeHass(drawing());
    const card = mount(hass);
    const before = $(card, 'ha-card');
    card.hass = { ...hass, states: { ...hass.states, 'light.other': { state: 'on' } } };
    expect($(card, 'ha-card')).toBe(before);
    card.hass = { ...hass, locale: { ...hass.locale, language: 'de' } };
    expect($(card, 'ha-card')).not.toBe(before);
  });

  it('keeps the open device open on new data and closes one that left', () => {
    const attrs = drawing();
    const hass = makeHass(attrs);
    const card = mount(hass);
    entry(card, 'Heating valve').click();
    const next = structuredClone(attrs);
    next.incidents[1].devices[0].current = -80;
    card.hass = update(hass, next);
    expect(entry(card, 'Heating valve').getAttribute('aria-expanded')).toBe('true');
    expect(texts(card, '.detail > .secondary')).toEqual(['usual -52 · now -80 dBm']);

    const gone = structuredClone(next);
    gone.incidents[1].devices.splice(0, 1);
    card.hass = update(hass, gone);
    expect(entry(card, 'Heating valve')).toBeUndefined();
    gone.incidents[1].devices.unshift(next.incidents[1].devices[0]);
    card.hass = update(hass, structuredClone(gone));
    expect(entry(card, 'Heating valve').getAttribute('aria-expanded')).toBe('false');
  });

  it('starts closed unless expanded is set', () => {
    expect($(mount(makeHass(drawing()), {}), '.body')).toBeNull();
    expect($(mount(makeHass(drawing()), { expanded: true }), '.body')).not.toBeNull();
  });

  it('is in the card picker with a preview and takes the full width', () => {
    expect(window.customCards).toContainEqual(
      expect.objectContaining({ type: CARD_TAG, name: 'Dead Parrot', preview: true }),
    );
    const card = mount(makeHass(drawing()), {});
    expect(card.getGridOptions()).toMatchObject({ columns: 'full', rows: 'auto' });
    expect(card.getCardSize()).toBe(1);
    expect(() => card.setConfig({ entity: 5 })).toThrow(/entity/);
  });

  it('uses theme variables only', () => {
    const card = mount(makeHass(drawing()));
    const css = $(card, 'style').textContent;
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(|box-shadow/i);
    expect(css).toContain('var(--error-color)');
  });
});
