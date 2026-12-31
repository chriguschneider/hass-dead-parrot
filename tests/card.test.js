// The bundled card in Node: pure helpers and version sync. No browser.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import {
  CARD_TAG,
  CARD_VERSION,
  DEFAULT_ENTITY,
  TEXTS,
  DeadParrotCard,
  barsInfo,
  canOpen,
  entityOf,
  formatSince,
  headline,
  languageOf,
  levelsText,
  localeContext,
  signalBars,
  summarize,
  validateConfig,
} from '../custom_components/dead_parrot/frontend/dead-parrot-card.js';
import {
  NOW,
  YESTERDAY,
  attributes,
  betterDevice,
  ctx,
  device,
  drawing,
  garden,
  incident,
} from './card.data.js';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const line = (attrs, language = 'en') => headline(summarize(attrs), ctx(language));

describe('metadata', () => {
  it('keeps CARD_VERSION, package.json and manifest.json in sync', () => {
    const pkg = JSON.parse(read('package.json'));
    const manifest = JSON.parse(read('custom_components/dead_parrot/manifest.json'));
    expect(CARD_VERSION).toBe(pkg.version);
    expect(CARD_VERSION).toBe(manifest.version);
  });

  it('uses a valid custom element name', () => {
    expect(CARD_TAG).toMatch(/^[a-z][a-z0-9._]*-[a-z0-9._-]*$/);
  });

  it('loads in Node without defining an element', () => {
    expect(globalThis.customCards).toBeUndefined();
  });

  it('never calls get_devices (ADR-0007 amendment)', () => {
    const source = read('custom_components/dead_parrot/frontend/dead-parrot-card.js');
    expect(source).not.toContain('get_devices');
    expect(source).not.toContain('callWS');
  });

  it('has the same texts in English and German', () => {
    expect(Object.keys(TEXTS.de).sort()).toEqual(Object.keys(TEXTS.en).sort());
    expect(JSON.stringify(TEXTS.de)).not.toContain('ß');
  });
});

describe('closed line', () => {
  const wifi = (kind, n) =>
    attributes({
      incidents: [
        incident({
          kind,
          shared: true,
          devices: Array.from({ length: n }, () =>
            device({ kind, current: kind === 'gone' ? null : -80 }),
          ),
        }),
      ],
    });
  const several = () =>
    attributes({
      incidents: [
        incident({ kind: 'gone', devices: [device({ kind: 'gone', current: null })] }),
        incident({ devices: [device(), device()] }),
      ],
    });

  it('nothing open, some devices still learning', () => {
    const attrs = attributes({ normal: 135, learning: 43 });
    expect(line(attrs)).toEqual({
      tone: 'ok',
      badge: 'check',
      title: 'Wireless as usual',
      secondary: '135 as usual · 43 learning',
    });
    expect(line(attrs, 'de')).toMatchObject({ title: 'Funk wie üblich', secondary: '135 wie üblich · 43 lernen noch' });
    expect(line(attributes({ normal: 135, learning: 1 }), 'de').secondary).toBe('135 wie üblich · 1 lernt noch');
  });

  it('nothing open, nobody learning', () => {
    const attrs = attributes({ normal: 178, learning: 0 });
    expect(line(attrs)).toEqual({ tone: 'ok', badge: 'check', title: 'Wireless as usual', secondary: '178 devices' });
    expect(line(attrs, 'de')).toMatchObject({ title: 'Funk wie üblich', secondary: '178 Geräte' });
    expect(line(attributes({ normal: 1, learning: 0 }), 'de').secondary).toBe('1 Gerät');
    expect(line(attributes({ normal: 1, learning: 0 })).secondary).toBe('1 device');
  });

  it('nothing open, older sensor without `normal`', () => {
    const old = { incidents: [], watched: 178, learning: 43 };
    expect(line(old)).toEqual({ tone: 'ok', badge: 'check', title: 'Wireless as usual', secondary: '178 devices' });
    expect(line(old, 'de')).toMatchObject({ title: 'Funk wie üblich', secondary: '178 Geräte' });
  });

  it('one device', () => {
    const weaker = attributes({ incidents: [incident({ devices: [garden()] })] });
    expect(line(weaker)).toEqual({
      tone: 'weaker',
      badge: '1',
      title: 'Garden sensor weaker',
      secondary: 'Garden · since 11:49',
    });
    expect(line(weaker, 'de')).toMatchObject({ title: 'Garden sensor schlechter', secondary: 'Garden · seit 11:49' });

    const gone = attributes({
      incidents: [incident({ kind: 'gone', devices: [garden({ kind: 'gone', current: null })] })],
    });
    expect(line(gone)).toMatchObject({ tone: 'gone', badge: '1', title: 'Garden sensor gone' });
    expect(line(gone, 'de')).toMatchObject({ title: 'Garden sensor weg' });
  });

  it('several devices', () => {
    expect(line(several())).toEqual({
      tone: 'gone',
      badge: '3',
      title: '3 devices with problems',
      secondary: '1 gone · 2 weaker',
    });
    expect(line(several(), 'de')).toMatchObject({
      title: '3 Geräte mit Problemen',
      secondary: '1 weg · 2 schlechter',
    });
    const twoWeaker = attributes({ incidents: [incident({ devices: [device(), device()] })] });
    expect(line(twoWeaker)).toMatchObject({ tone: 'weaker', secondary: '2 weaker' });
  });

  it('exactly one shared incident, nothing else', () => {
    expect(line(wifi('weaker', 12))).toEqual({
      tone: 'weaker',
      badge: '12',
      title: '12 Wi-Fi devices weaker together',
      secondary: 'probably one cause',
    });
    expect(line(wifi('gone', 12))).toMatchObject({ tone: 'gone', title: '12 Wi-Fi devices gone together' });
    expect(line(wifi('weaker', 12), 'de')).toMatchObject({
      title: '12 WLAN-Geräte zugleich schlechter',
      secondary: 'vermutlich eine gemeinsame Ursache',
    });
    expect(line(wifi('gone', 12), 'de').title).toBe('12 WLAN-Geräte zugleich weg');

    const bluetooth = wifi('weaker', 5);
    bluetooth.incidents[0].radio = 'bluetooth';
    expect(line(bluetooth).title).toBe('5 Bluetooth devices weaker together');
    expect(line(bluetooth, 'de').title).toBe('5 Bluetooth-Geräte zugleich schlechter');
  });

  it('a shared incident next to another problem counts as several', () => {
    const attrs = wifi('weaker', 5);
    attrs.incidents.push(incident());
    expect(line(attrs)).toMatchObject({ badge: '6', title: '6 devices with problems', secondary: '6 weaker' });
  });

  it('no data', () => {
    expect(headline(null, ctx())).toEqual({ tone: 'none', badge: '?', title: 'No data', secondary: '' });
    expect(headline(null, ctx('de')).title).toBe('Keine Daten');
  });

  it('counts neither recovered devices nor ongoing incidents nor better devices', () => {
    const attrs = attributes({
      incidents: [
        incident({ devices: [garden(), device({ recovered: true })] }),
        incident({ ongoing: true, kind: 'gone', devices: [device({ kind: 'gone', current: null })] }),
        incident({ devices: [device({ recovered: true })] }),
      ],
      better: [betterDevice()],
    });
    expect(line(attrs)).toMatchObject({ badge: '1', title: 'Garden sensor weaker' });
  });

  it('is green when only ongoing problems are left', () => {
    const attrs = attributes({ incidents: [incident({ ongoing: true })] });
    expect(line(attrs)).toMatchObject({ tone: 'ok', badge: 'check', title: 'Wireless as usual' });
  });
});

describe('groups', () => {
  it('sorts by the largest difference, then the newest since', () => {
    const { groups } = summarize(drawing());
    expect(groups.gone.map((e) => e.device.name)).toEqual(['Doorbell']);
    expect(groups.weaker.map((e) => e.device.name)).toEqual(['Awning buttons', 'Heating valve']);
    expect(groups.better.map((e) => e.device.name)).toEqual(['Fridge plug']);
    expect(groups.ongoing.map((e) => e.device.name)).toHaveLength(2);

    const gone = summarize(
      attributes({
        incidents: [
          incident({ kind: 'gone', devices: [device({ name: 'Old', kind: 'gone', current: null, since: YESTERDAY })] }),
          incident({ kind: 'gone', devices: [device({ name: 'New', kind: 'gone', current: null })] }),
        ],
      }),
    );
    expect(gone.groups.gone.map((e) => e.device.name)).toEqual(['New', 'Old']);
  });

  it('puts a device in the group of its own kind', () => {
    const attrs = attributes({
      incidents: [incident({ kind: 'weaker', devices: [device(), device({ kind: 'gone', current: null })] })],
    });
    const { groups } = summarize(attrs);
    expect(groups.weaker).toHaveLength(1);
    expect(groups.gone).toHaveLength(1);
  });

  it('works without `better` and `normal` (older integration)', () => {
    const summary = summarize({ incidents: [], watched: 40, learning: 3 });
    expect(summary.groups.better).toEqual([]);
    expect(summary.normal).toBeNull();
  });

  it('opens only when a group has a device', () => {
    expect(canOpen(null)).toBe(false);
    expect(canOpen(summarize(attributes()))).toBe(false);
    expect(canOpen(summarize(attributes({ incidents: [incident({ devices: [device({ recovered: true })] })] })))).toBe(
      false,
    );
    expect(canOpen(summarize(attributes({ better: [betterDevice()] })))).toBe(true);
    expect(canOpen(summarize(attributes({ incidents: [incident({ ongoing: true })] })))).toBe(true);
    expect(canOpen(summarize(drawing()))).toBe(true);
  });
});

describe('since', () => {
  it('shows a time today, yesterday, then days', () => {
    expect(formatSince('2026-12-30T10:49:00+00:00', ctx())).toBe('since 11:49');
    expect(formatSince(YESTERDAY, ctx())).toBe('since yesterday');
    expect(formatSince('2026-12-27T23:30:00+00:00', ctx())).toBe('for 2 days');
    expect(formatSince('2026-12-30T10:49:00+00:00', ctx('de'))).toBe('seit 11:49');
    expect(formatSince(YESTERDAY, ctx('de'))).toBe('seit gestern');
    expect(formatSince('2026-12-25T10:00:00+00:00', ctx('de'))).toBe('seit 5 Tagen');
  });

  it('uses the time zone for the day', () => {
    // 23:30 UTC on the 29th is already the 30th in Zurich.
    expect(formatSince('2026-12-29T23:30:00+00:00', ctx())).toBe('since 00:30');
    expect(formatSince('2026-12-29T23:30:00+00:00', { ...ctx(), timeZone: 'UTC' })).toBe('since yesterday');
  });

  it('shows a date without a time as today', () => {
    expect(formatSince('2026-12-30', ctx())).toBe('since today');
    expect(formatSince('2026-12-29', ctx())).toBe('since yesterday');
    expect(formatSince('2026-12-28', ctx())).toBe('for 2 days');
    expect(formatSince('2026-12-30', ctx('de'))).toBe('seit heute');
  });

  it('shows nothing without a valid time', () => {
    expect(formatSince(undefined, ctx())).toBe('');
    expect(formatSince('soon', ctx())).toBe('');
  });

  it('reads language, time zone and clock from hass', () => {
    const hass = {
      language: 'en',
      locale: { language: 'de-CH', time_format: '24', time_zone: 'server' },
      config: { time_zone: 'Europe/Zurich' },
    };
    expect(localeContext(hass, NOW)).toEqual({
      language: 'de',
      locale: 'de-CH',
      timeZone: 'Europe/Zurich',
      hour12: false,
      now: NOW,
    });
    expect(localeContext({ locale: { language: 'en', time_zone: 'local', time_format: '12' } }).timeZone).toBeUndefined();
    expect(localeContext({ locale: { time_format: '12' } }).hour12).toBe(true);
    expect(languageOf({ locale: { language: 'fr' } })).toBe('en');
    expect(languageOf(undefined)).toBe('en');
  });
});

describe('signal bars', () => {
  it('fills four from -55 dBm, three from -65, two from -75, one below', () => {
    expect([-40, -55, -56, -65, -66, -75, -76, -95].map(signalBars)).toEqual([4, 4, 3, 3, 2, 2, 1, 1]);
    expect(signalBars(null)).toBe(0);
  });

  it('writes the difference only when both pictures are the same', () => {
    expect(barsInfo({ usual: -76, current: -87 }, ctx())).toEqual({
      usual: 1,
      current: 1,
      diff: '-11 dB',
      label: 'usual weak, now weak',
    });
    expect(barsInfo({ usual: -52, current: -74 }, ctx())).toMatchObject({ diff: null, label: 'usual strong, now fair' });
    expect(barsInfo({ usual: -52, current: -74 }, ctx('de')).label).toBe('sonst stark, jetzt mässig');
  });

  it('writes the exact levels', () => {
    expect(levelsText({ usual: -52.4, current: -74 }, ctx())).toBe('usual -52 · now -74 dBm');
    expect(levelsText({ usual: -52, current: -74 }, ctx('de'))).toBe('sonst -52 · jetzt -74 dBm');
    expect(levelsText({ usual: -52, current: null }, ctx())).toBe('usual -52 · no signal');
    expect(levelsText({ usual: -52, current: null }, ctx('de'))).toBe('sonst -52 · kein Empfang');
  });
});

describe('config', () => {
  it('defaults to the incidents sensor and closed', () => {
    expect(validateConfig({})).toEqual({ entity: null, expanded: false });
    expect(entityOf(validateConfig({}), {})).toBe(DEFAULT_ENTITY);
    expect(validateConfig({ entity: 'sensor.other', expanded: true })).toEqual({
      entity: 'sensor.other',
      expanded: true,
    });
  });

  it('finds a renamed incidents sensor by platform and translation key', () => {
    const hass = {
      entities: {
        'sensor.dead_parrot_health': {
          entity_id: 'sensor.dead_parrot_health',
          platform: 'dead_parrot',
          translation_key: 'health',
        },
        'sensor.other_incidents': {
          entity_id: 'sensor.other_incidents',
          platform: 'other',
          translation_key: 'incidents',
        },
        'sensor.wireless_trouble': {
          entity_id: 'sensor.wireless_trouble',
          platform: 'dead_parrot',
          translation_key: 'incidents',
        },
      },
    };
    expect(entityOf(validateConfig({}), hass)).toBe('sensor.wireless_trouble');
    // The configured entity still wins.
    expect(entityOf(validateConfig({ entity: 'sensor.mine' }), hass)).toBe('sensor.mine');
    // Without a registry entry, the id the integration suggests.
    expect(entityOf(validateConfig({}), { entities: {} })).toBe(DEFAULT_ENTITY);
  });

  it('throws on an entity that is no string', () => {
    expect(() => validateConfig({ entity: 5 })).toThrow(/entity/);
    expect(() => validateConfig({ entity: ['sensor.a'] })).toThrow(/entity/);
  });

  it('offers an empty stub config and a form with both keys', () => {
    expect(DeadParrotCard.getStubConfig()).toEqual({});
    const form = DeadParrotCard.getConfigForm();
    expect(form.schema.map((s) => s.name)).toEqual(['entity', 'expanded']);
  });
});
