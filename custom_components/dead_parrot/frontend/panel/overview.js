// The first tab, `overview` (ADR-0014 section 4). What it says comes from Python
// (overview.py); this only draws it. Blocks and entries follow (page 7 of 17).
import { labels } from './texts.js';
import { el, emptyTab, mark, text, toneOf } from './ui.js';

// The states that are an empty tab instead of the status field, with the
// label of their one button.
const EMPTY_STATES = Object.freeze([
  ['empty', 'openDevices'],
  ['not_loaded', 'openIntegration'],
]);

// Only an address inside Home Assistant is a link.
const internal = (path) => (typeof path === 'string' && /^\/(?![/\\])/.test(path) ? path : null);

/** The status field: the surface and the mark of its tone, title and subtitle. */
export function statusField(content) {
  const tone = toneOf(content?.tone);
  return el(
    'section',
    { cls: `status all ${tone}`, attrs: { 'data-tone': tone } },
    mark(tone),
    el('div', {}, text('h1', content?.title), text('p', content?.subtitle)),
  );
}

/** The content of the tab, drawn into a new element. */
export function renderOverview(content, lang) {
  const empty = EMPTY_STATES.find(([state]) => state === content?.state);
  if (empty) {
    return emptyTab(content.title, content.subtitle, labels(lang)[empty[1]], internal(content.link));
  }
  return el('div', { cls: 'cols' }, statusField(content));
}
