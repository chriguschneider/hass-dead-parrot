// The content of the tab `overview` for a test house, written by hand in the
// shape of `overview.overview` (custom_components/dead_parrot/overview.py) and
// with the words of texts.py. Every name is invented. An entry has a `quip`
// (`null`: none), as `overview._entry` builds it.

const call = (action, data) => ({ action: `dead_parrot.${action}`, data });
const mute = (...targets) => ({
  kind: 'mute',
  calls: targets.map((t) => call('mute', t)),
  undo: targets.map((t) => call('unmute', t)),
});
const device = (device_id, name, room, level, sentences, actions = []) => ({
  device_id,
  name,
  room,
  level,
  sentences,
  actions,
});

export const SWITCH = {
  id: 'device:sw1',
  level: 'critical',
  title: 'Example switch',
  subtitle: 'Keeps dropping out: 5 times in the last hour · Utility room',
  quip: null,
  text: '',
  devices: [device('sw1', 'Example switch', 'Utility room', 'critical', ['Keeps dropping out: 5 times in the last hour.'])],
  actions: [mute({ device_id: 'sw1', check: 'dropouts' })],
  history: 'sw1',
  link: '/config/devices/device/sw1',
};

export const VACUUMS = {
  id: 'integration:acme',
  level: 'daily',
  title: 'Example Vacuums',
  subtitle: 'integration is not running · 3 devices · for 25 minutes',
  quip: null,
  text: 'Home Assistant cannot start the integration and keeps trying. Reason given by Home Assistant: "<b>Timeout</b> while signing in"',
  devices: [
    device('vac1', 'Library vacuum', 'Library', null, []),
    device('vac2', 'Lounge vacuum', 'Lounge', null, []),
    device('vac3', 'Workshop vacuum', 'Shed', null, []),
  ],
  actions: [],
  history: null,
  link: '/config/integrations/integration/acme',
};

export const CONTROLLERS = {
  id: 'model:daily:offline::Example Mini Controller',
  level: 'daily',
  title: 'Example Mini Controller',
  subtitle: 'Offline · 3 devices',
  quip: null,
  text: '',
  devices: [
    device('c1', 'Aquarium controller', 'Lounge', 'daily', ['Offline for 3 days.']),
    device('c2', 'Awning controller', 'Terrace', 'daily', ['Offline for 14 hours.']),
    device('c3', 'Plotter controller', 'Studio', 'daily', ['Offline for 2 days.']),
  ],
  actions: [mute({ device_id: 'c1', check: 'offline' }, { device_id: 'c2', check: 'offline' }, { device_id: 'c3', check: 'offline' })],
  history: null,
  link: null,
};

export const FAN = {
  id: 'device:fan',
  level: 'daily',
  title: 'Fan button',
  subtitle: 'Signal weaker than usual · Greenhouse',
  quip: null,
  text: '',
  devices: [
    device('fan', 'Fan button', 'Greenhouse', 'daily', ['Signal weaker than usual: -84 dBm, usually -62 dBm.'], [
      { kind: 'accept', calls: [call('accept', { device_id: 'fan' })], undo: null },
    ]),
  ],
  actions: [mute({ device_id: 'fan', check: 'signal' })],
  history: null,
  link: '/config/devices/device/fan',
};

export const WEAK = {
  id: 'same:info:signal:weak',
  level: 'info',
  title: 'Signal weak',
  subtitle: '2 devices',
  quip: null,
  text: '',
  devices: [
    device('hum', 'Humidity sensor', 'Greenhouse', 'info', ['Signal weak: -82 dBm.']),
    device('par', 'Parasol light', 'Terrace', 'info', ['Signal weak: -81 dBm.']),
  ],
  actions: [mute({ device_id: 'hum', check: 'signal' }, { device_id: 'par', check: 'signal' })],
  history: null,
  link: null,
};

export const QUESTION = {
  id: 'question:q1',
  level: null,
  title: 'Window sensor',
  subtitle: 'Battery replaced on 30 December?',
  quip: null,
  text: 'It went from 12 to 100 %.',
  devices: [device('win', 'Window sensor', 'Library', null, [])],
  actions: [
    { kind: 'yes', calls: [call('answer_battery_change', { device_id: 'win', changed: true })], undo: null },
    { kind: 'no', calls: [call('answer_battery_change', { device_id: 'win', changed: false })], undo: null },
  ],
  history: null,
  link: '/config/devices/device/win',
};

export const MISSING = {
  id: 'missing',
  level: null,
  title: '2 devices are not back since the restart',
  subtitle: 'Home Assistant started at 08:02',
  quip: null,
  text: '',
  devices: [
    device('desk', 'Desk light', 'Studio', null, ['Offline since the restart.']),
    // An own check without a device has no device page (overview.py `_is_own`).
    device(null, 'Pool pump', null, null, ['Not back yet.']),
  ],
  actions: [],
  history: null,
  link: null,
};

/** The test house: one now, three soon, three to know, two devices muted. */
export function house(over = {}) {
  return {
    state: 'problems',
    tone: 'problem',
    title: '1 device needs you now',
    subtitle: 'You can look at 5 more today. 1 integration is not running.',
    muted: 2,
    link: null,
    needs_you: 4,
    blocks: {
      now: [SWITCH],
      soon: [VACUUMS, CONTROLLERS, FAN],
      know: [MISSING, WEAK, QUESTION],
    },
    ...over,
  };
}

/** The same house without the entry `id`, as after muting it. */
export function without(content, id) {
  const blocks = {};
  for (const [name, entries] of Object.entries(content.blocks)) {
    const left = entries.filter((entry) => entry.id !== id);
    if (left.length) blocks[name] = left;
  }
  return { ...content, blocks };
}
