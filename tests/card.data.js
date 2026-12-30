// Invented sensor attributes for the card tests, shaped exactly like ADR-0005
// (with its amendment "what the card needs"). No real household names.

export const ENTITY = 'sensor.wireless_baseline_incidents';
// 15:00 UTC is 16:00 in Zurich; 10:49 UTC is 11:49 there.
export const NOW = new Date('2026-12-30T15:00:00Z');
export const TODAY = '2026-12-30T10:49:00+00:00';
export const YESTERDAY = '2026-12-29T08:00:00+00:00';

export const ctx = (language = 'en') => ({
  language,
  locale: language,
  timeZone: 'Europe/Zurich',
  hour12: false,
  now: NOW,
});

let counter = 0;

export function device(overrides = {}) {
  counter += 1;
  return {
    name: `Test device ${counter}`,
    area: 'Hallway',
    entity: `sensor.test_device_${counter}_signal`,
    usual: -52,
    current: -74,
    device_id: `dev_${counter}`,
    kind: 'weaker',
    since: TODAY,
    recovered: false,
    ...overrides,
  };
}

export function incident(overrides = {}) {
  counter += 1;
  return {
    id: String(counter),
    kind: 'weaker',
    radio: 'wifi',
    since: TODAY,
    ongoing: false,
    shared: false,
    devices: [device()],
    ...overrides,
  };
}

export function betterDevice(overrides = {}) {
  counter += 1;
  return {
    device_id: `dev_${counter}`,
    name: `Better device ${counter}`,
    area: 'Cellar',
    entity: `sensor.better_device_${counter}_signal`,
    usual: -74,
    current: -60,
    since: '2026-12-28',
    ...overrides,
  };
}

/** `watched` is the sum of all groups (ADR-0005); a recovered device counts as normal. */
export function attributes(overrides = {}) {
  const attrs = { incidents: [], better: [], normal: 133, learning: 45, ...overrides };
  const devices = attrs.incidents.flatMap((i) => i.devices);
  attrs.watched ??= attrs.normal + attrs.learning + attrs.better.length + devices.length;
  return attrs;
}

export const garden = (overrides = {}) =>
  device({ name: 'Garden sensor', area: 'Garden', device_id: 'dev_garden', ...overrides });

/** The drawing of issue #33: 1 gone, 2 weaker, 1 better, 2 for a long time. */
export function drawing() {
  return attributes({
    incidents: [
      incident({
        kind: 'gone',
        devices: [
          device({
            name: 'Doorbell',
            area: 'Entrance',
            kind: 'gone',
            current: null,
            since: '2026-12-30T13:20:00+00:00',
          }),
        ],
      }),
      incident({
        devices: [
          device({ name: 'Heating valve', area: 'Living room', usual: -52, current: -70 }),
          device({ name: 'Awning buttons', area: 'Terrace', usual: -50, current: -74, since: YESTERDAY }),
        ],
      }),
      incident({
        ongoing: true,
        since: '2026-12-01T08:00:00+00:00',
        devices: [
          device({ name: 'Shed plug', since: '2026-12-01T08:00:00+00:00' }),
          device({ name: 'Mailbox sensor', since: '2026-12-01T08:00:00+00:00' }),
        ],
      }),
    ],
    better: [betterDevice({ name: 'Fridge plug', area: 'Cellar' })],
    normal: 128,
  });
}
