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

/**
 * The status field: the surface and the mark of its tone, title and subtitle.
 * With old data it says since when, as not known.
 */
export function statusField(content, stale = null) {
  const said = stale ?? content;
  const tone = toneOf(said?.tone);
  return el(
    'section',
    { cls: `status all ${tone}`, attrs: { 'data-tone': tone } },
    mark(tone),
    el('div', {}, text('h1', said?.title), text('p', said?.subtitle)),
  );
}

/** The content of the tab, drawn into a new element; `stale` as in ui.js staleNotice. */
export function renderOverview(content, lang, { stale = null } = {}) {
  const empty = EMPTY_STATES.find(([state]) => state === content?.state);
  if (empty) {
    return emptyTab(content.title, content.subtitle, labels(lang)[empty[1]], internal(content.link));
  }
  return el('div', { cls: 'cols' }, statusField(content, stale));
}
