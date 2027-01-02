// Small helpers to build the page. Text is only ever written with
// textContent: names come from the user's Home Assistant.
import { labels } from './texts.js';

const SVG_NS = 'http://www.w3.org/2000/svg';

// The colour icon of the repo, a copy of docs/images/icon.svg.
export const LOGO_URL = new URL('./icon.svg', import.meta.url).href;

// Symbol paths from docs/adr/0014-page-draft.html: mdi:check,
// mdi:exclamation-thick, mdi:close, mdi:help, mdi:menu, mdi:refresh,
// mdi:information-outline.
export const SYMBOLS = Object.freeze({
  ok: 'M21,7L9,19L3.5,13.5L4.91,12.09L9,16.17L19.59,5.59L21,7Z',
  notice: 'M10 3H14V14H10V3M10 21V17H14V21H10Z',
  problem:
    'M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z',
  unknown:
    'M10,19H13V22H10V19M12,2C17.35,2.22 19.68,7.62 16.5,11.67C15.67,12.67 14.33,13.33 13.67,14.17C13,15 13,16 13,17H10C10,15.33 10,13.92 10.67,12.92C11.33,11.92 12.67,11.33 13.5,10.67C15.92,8.43 15.32,5.26 12,5A3,3 0 0,0 9,8H6A6,6 0 0,1 12,2Z',
  menu: 'M3,6H21V8H3V6M3,11H21V13H3V11M3,16H21V18H3V16Z',
  again:
    'M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z',
  know: 'M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z',
  // mdi:chevron-right, mdi:arrow-left, mdi:bell, mdi:account-group, mdi:eye.
  go: 'M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z',
  back: 'M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z',
  messages:
    'M21,19V20H3V19L5,17V11C5,7.9 7.03,5.17 10,4.29C10,4.19 10,4.1 10,4A2,2 0 0,1 12,2A2,2 0 0,1 14,4C14,4.1 14,4.19 14,4.29C16.97,5.17 19,7.9 19,11V17L21,19M14,21A2,2 0 0,1 12,23A2,2 0 0,1 10,21',
  groups:
    'M12,5.5A3.5,3.5 0 0,1 15.5,9A3.5,3.5 0 0,1 12,12.5A3.5,3.5 0 0,1 8.5,9A3.5,3.5 0 0,1 12,5.5M5,8C5.56,8 6.08,8.15 6.53,8.42C6.38,9.85 6.8,11.27 7.66,12.38C7.16,13.34 6.16,14 5,14A3,3 0 0,1 2,11A3,3 0 0,1 5,8M19,8A3,3 0 0,1 22,11A3,3 0 0,1 19,14C17.84,14 16.84,13.34 16.34,12.38C17.2,11.27 17.62,9.85 17.47,8.42C17.92,8.15 18.44,8 19,8M5.5,18.25C5.5,16.18 8.41,14.5 12,14.5C15.59,14.5 18.5,16.18 18.5,18.25V20H5.5V18.25M0,20V18.5C0,17.11 1.89,15.94 4.45,15.6C3.86,16.28 3.5,17.22 3.5,18.25V20H0M24,20H20.5V18.25C20.5,17.22 20.14,16.28 19.55,15.6C22.11,15.94 24,17.11 24,18.5V20Z',
  // mdi:plus, mdi:chevron-down
  // mdi:link-variant
  'link-variant': 'M10.59,13.41C11,13.8 11,14.44 10.59,14.83C10.2,15.22 9.56,15.22 9.17,14.83C7.22,12.88 7.22,9.71 9.17,7.76V7.76L12.71,4.22C14.66,2.27 17.83,2.27 19.78,4.22C21.73,6.17 21.73,9.34 19.78,11.29L18.29,12.78C18.3,11.96 18.17,11.14 17.89,10.36L18.36,9.88C19.54,8.71 19.54,6.81 18.36,5.64C17.19,4.46 15.29,4.46 14.12,5.64L10.59,9.17C9.41,10.34 9.41,12.24 10.59,13.41M13.41,9.17C13.8,8.78 14.44,8.78 14.83,9.17C16.78,11.12 16.78,14.29 14.83,16.24V16.24L11.29,19.78C9.34,21.73 6.17,21.73 4.22,19.78C2.27,17.83 2.27,14.66 4.22,12.71L5.71,11.22C5.7,12.04 5.83,12.86 6.11,13.65L5.64,14.12C4.46,15.29 4.46,17.19 5.64,18.36C6.81,19.54 8.71,19.54 9.88,18.36L13.41,14.83C14.59,13.66 14.59,11.76 13.41,10.59C13,10.2 13,9.56 13.41,9.17Z',
  // mdi:web
  'web': 'M16.36,14C16.44,13.34 16.5,12.68 16.5,12C16.5,11.32 16.44,10.66 16.36,10H19.74C19.9,10.64 20,11.31 20,12C20,12.69 19.9,13.36 19.74,14M14.59,19.56C15.19,18.45 15.65,17.25 15.97,16H18.92C17.96,17.65 16.43,18.93 14.59,19.56M14.34,14H9.66C9.56,13.34 9.5,12.68 9.5,12C9.5,11.32 9.56,10.65 9.66,10H14.34C14.43,10.65 14.5,11.32 14.5,12C14.5,12.68 14.43,13.34 14.34,14M12,19.96C11.17,18.76 10.5,17.43 10.09,16H13.91C13.5,17.43 12.83,18.76 12,19.96M8,8H5.08C6.03,6.34 7.57,5.06 9.4,4.44C8.8,5.55 8.35,6.75 8,8M5.08,16H8C8.35,17.25 8.8,18.45 9.4,19.56C7.57,18.93 6.03,17.65 5.08,16M4.26,14C4.1,13.36 4,12.69 4,12C4,11.31 4.1,10.64 4.26,10H7.64C7.56,10.66 7.5,11.32 7.5,12C7.5,12.68 7.56,13.34 7.64,14M12,4.03C12.83,5.23 13.5,6.57 13.91,8H10.09C10.5,6.57 11.17,5.23 12,4.03M18.92,8H15.97C15.65,6.75 15.19,5.55 14.59,4.44C16.43,5.07 17.96,6.34 18.92,8M12,2C6.47,2 2,6.5 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2Z',
  // mdi:radar
  'radar': 'M19.07,4.93L17.66,6.34C19.1,7.79 20,9.79 20,12A8,8 0 0,1 12,20A8,8 0 0,1 4,12C4,7.92 7.05,4.56 11,4.07V6.09C8.16,6.57 6,9.03 6,12A6,6 0 0,0 12,18A6,6 0 0,0 18,12C18,10.34 17.33,8.84 16.24,7.76L14.83,9.17C15.55,9.9 16,10.9 16,12A4,4 0 0,1 12,16A4,4 0 0,1 8,12C8,10.14 9.28,8.59 11,8.14V10.28C10.4,10.63 10,11.26 10,12A2,2 0 0,0 12,14A2,2 0 0,0 14,12C14,11.26 13.6,10.62 13,10.28V2H12A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12C22,9.24 20.88,6.74 19.07,4.93Z',
  // mdi:home
  'home': 'M10,20V14H14V20H19V12H22L12,3L2,12H5V20H10Z',
  plus: 'M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z',
  'chevron-down': 'M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z',
  muted:
    'M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17M12,4.5C7,4.5 2.73,7.61 1,12C2.73,16.39 7,19.5 12,19.5C17,19.5 21.27,16.39 23,12C21.27,7.61 17,4.5 12,4.5Z',
  // mdi:shape, mdi:battery-70
  devices: 'M11,13.5V21.5H3V13.5H11M12,2L17.5,11H6.5L12,2M17.5,13C20,13 22,15 22,17.5C22,20 20,22 17.5,22C15,22 13,20 13,17.5C13,15 15,13 17.5,13Z',
  batteries:
    'M16,10H8V6H16M16.67,4H15V2H9V4H7.33A1.33,1.33 0 0,0 6,5.33V20.67C6,21.4 6.6,22 7.33,22H16.67A1.33,1.33 0 0,0 18,20.67V5.33C18,4.6 17.4,4 16.67,4Z',
});

// The tones of the status field and their marks; anything else is not known.
export const TONES = Object.freeze(['problem', 'notice', 'ok', 'unknown']);
export const toneOf = (tone) => (TONES.includes(tone) ? tone : 'unknown');

/**
 * An element with a class, attributes and children. A string child is a text
 * node, never HTML.
 */
export function el(tag, { cls, attrs } = {}, ...children) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  for (const [name, value] of Object.entries(attrs ?? {})) {
    if (value !== null && value !== undefined && value !== false) node.setAttribute(name, String(value));
  }
  append(node, children);
  return node;
}

/** A text element: `text` is written with textContent. */
export function text(tag, value, options) {
  const node = el(tag, options);
  node.textContent = value ?? '';
  return node;
}

function append(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(typeof child === 'string' ? document.createTextNode(child) : child);
  }
}

/** A symbol of 24 units, drawn `size` pixels wide. */
export function symbol(path, size) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const drawn = document.createElementNS(SVG_NS, 'path');
  drawn.setAttribute('d', path);
  svg.append(drawn);
  return svg;
}

/**
 * A title and, behind it on the same line, the expression of Python if there
 * is one. Both are text, never HTML; the expression is no part of any label.
 */
export function quipped(title, quip) {
  const said = typeof quip === 'string' && quip ? quip : null;
  return said ? [title ?? '', ' · ', text('span', said, { cls: 'quip' })] : [title ?? ''];
}

/** The sheet of the switch "I have no sense of humour" (joke.svg of the shared design); decoration only. */
export function jokeSheet(state) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'joke');
  svg.setAttribute('data-state', state);
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  for (const [cls, d] of [
    [null, 'M4 2.5h11l5 5v14H4zM15 2.5v5h5'],
    ['grin', 'M8.5 11.2l1.3-1.4 1.3 1.4M13 11.2l1.3-1.4 1.3 1.4M8 14.2h8c-.4 2.8-2 4.3-4 4.3s-3.6-1.5-4-4.3z'],
    ['censored', 'M6.5 10.4h11M6.5 14.4h11'],
    ['straight', 'M9 18.7h6'],
  ]) {
    const path = document.createElementNS(SVG_NS, 'path');
    if (cls) path.setAttribute('class', cls);
    path.setAttribute('d', d);
    svg.append(path);
  }
  return svg;
}

/** The colour icon, `size` pixels wide. */
export const logo = (size) =>
  el('img', { cls: 'logo', attrs: { src: LOGO_URL, width: size, height: size, alt: '' } });

/** The mark of a tone: check, exclamation mark, cross, or a question mark in a dashed ring. */
export function mark(tone, little = false) {
  const found = toneOf(tone);
  return el(
    'span',
    { cls: `mark ${found}${little ? ' little' : ''}`, attrs: { 'aria-hidden': 'true' } },
    symbol(SYMBOLS[found], little ? 14 : 22),
  );
}

/** Go to an address inside Home Assistant, as its own links do. */
export function navigate(path, { replace = false, state = null } = {}) {
  if (replace) history.replaceState(state ?? history.state, '', path);
  else history.pushState(state, '', path);
  window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace } }));
}

// What the history entry of a page behind a tab remembers: the address it was opened from.
export const FROM = 'deadParrotFrom';

/** Open a page behind a tab from the page `from`: Back leads there again. */
export const goOn = (path, from) => navigate(path, { state: { [FROM]: from } });

/**
 * Go back to `to`: one step when the page was opened from there, so that Back
 * does not lead into it again. Opened by its address there is nothing to go
 * back to: replace.
 */
export function goBackTo(to) {
  // `back()` takes effect later: until then the entry is still the same one, and
  // a second call would go one further. The browser reads the state of an entry
  // anew after every move, so the object tells whether we are still on it.
  const state = history.state;
  if (state && state === leaving) return;
  if (state?.[FROM] === to) {
    leaving = state;
    history.back();
  } else navigate(to, { replace: true });
}
let leaving = null;

/** The shared way back of a page behind a tab: the round button, then its title as `h1`. */
export function wayBack({ label, title, onBack }) {
  const back = el(
    'button',
    { cls: 'btn icon', attrs: { type: 'button', 'aria-label': label, title: label, 'data-keep': 'area-back' } },
    symbol(SYMBOLS.back, 24),
  );
  back.addEventListener('click', onBack);
  return el('div', { cls: 'way-back' }, back, text('h1', title, { attrs: { tabindex: '-1', 'data-keep': 'area-name' } }));
}

/** A link inside Home Assistant with children; a plain click does not load the page anew. */
export function linkTo(path, { cls, attrs } = {}, ...children) {
  const node = el('a', { cls, attrs: { ...attrs, href: path } }, ...children);
  node.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(path);
  });
  return node;
}

/**
 * The tab bar (ADR-0014 section 10): one link per tab, each with its symbol and
 * its word; `count` is the small number on the first tab, none with 0.
 * A plain click goes there without loading the page, Ctrl, Shift, the middle
 * button and a long press are left to the browser. Only the active tab is
 * reached with Tab; the arrow keys, Home and End open the next, first and last
 * one and take the focus along.
 */
export function tabBar({ tabs, active, lang, count, narrow, label, onGo }) {
  const words = labels(lang);
  const links = tabs.map((tab) => {
    const shown = tab === tabs[0] && count > 0;
    const name = lang === 'de' ? tab.name.de : tab.name.en;
    const node = el(
      'a',
      {
        attrs: {
          role: 'tab',
          id: `tab-${tab.key}`,
          'aria-controls': 'tab',
          'aria-selected': String(tab === active),
          'aria-label': shown ? `${name}, ${words.entries(count)}` : null,
          tabindex: tab === active ? '0' : '-1',
          href: tab.path,
          'data-keep': `tab:${tab.key}`,
        },
      },
      el('i', {}, symbol(tab.svg, narrow ? 24 : 20)),
      name,
      shown ? text('span', String(count), { cls: 'count', attrs: { 'aria-hidden': 'true' } }) : null,
    );
    node.addEventListener('click', (event) => {
      if (event.defaultPrevented || event.button !== 0) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (tab !== active) onGo(tab);
    });
    return node;
  });
  const bar = el('nav', { cls: 'tabs', attrs: { role: 'tablist', 'aria-label': label } }, ...links);
  bar.addEventListener('keydown', (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const at = tabs.indexOf(active);
    const last = tabs.length - 1;
    const forward = at === last ? 0 : at + 1;
    const back = at === 0 ? last : at - 1;
    const next = new Map([
      ['ArrowRight', forward],
      ['ArrowDown', forward],
      ['ArrowLeft', back],
      ['ArrowUp', back],
      ['Home', 0],
      ['End', last],
    ]).get(event.key);
    if (next === undefined) return;
    event.preventDefault();
    if (next !== at) {
      links[next].focus();
      onGo(tabs[next]);
    }
  });
  return bar;
}

/** A link inside Home Assistant with one label. */
export const link = (label, path, cls = 'btn main') => linkTo(path, { cls }, label);

/**
 * A button that keeps its place while its calls are on their way: it turns,
 * says `busyLabel` and ignores presses, but keeps the focus (`aria-disabled`,
 * not `disabled`).
 */
export function pressButton({ label, cls = 'btn', key, busy = false, busyLabel, icon = null, attrs, onPress }) {
  const node = el(
    'button',
    { cls, attrs: { type: 'button', 'data-keep': key, 'aria-disabled': busy ? 'true' : null, ...attrs } },
    ...(busy ? [el('span', { cls: 'busy', attrs: { 'aria-hidden': 'true' } }), busyLabel] : [icon ? symbol(icon, 20) : null, label]),
  );
  node.addEventListener('click', () => {
    if (node.getAttribute('aria-disabled') === 'true') return;
    onPress();
  });
  return node;
}

/**
 * What cannot be undone asks first, in place of its button: the question, a
 * sentence on what happens and two buttons that say what they do. Escape is
 * the first one. `key` names the two buttons for the focus.
 */
export function ask({ question, sentence, keep, go, goCls = 'btn main', key, busy = false, busyLabel, onKeep, onGo }) {
  const box = el(
    'div',
    { cls: 'ask', attrs: { role: 'group', 'aria-label': question } },
    text('strong', question),
    text('p', sentence),
    el(
      'div',
      { cls: 'acts' },
      pressButton({ label: keep, key: `${key}|keep`, onPress: onKeep }),
      pressButton({ label: go, cls: goCls, key: `${key}|go`, busy, busyLabel, onPress: onGo }),
    ),
  );
  box.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || busy) return;
    event.preventDefault();
    event.stopPropagation();
    onKeep();
  });
  return box;
}

/** What was saved: a check and the word, said once by assistive technology. */
export const savedMark = (label) =>
  el('span', { cls: 'saved', attrs: { role: 'status' } }, symbol(SYMBOLS.ok, 16), label);

/**
 * A switch that works at once: busy while its call is on its way (it keeps the
 * focus and the old value), `onFlip` with the value wanted. `labelId` is the id
 * of the element that names it.
 */
export function switchButton({ on, busy = false, key, labelId, onFlip }) {
  const node = el('button', {
    cls: 'switch',
    attrs: {
      type: 'button',
      role: 'switch',
      'aria-checked': String(on),
      'aria-labelledby': labelId,
      'aria-disabled': busy ? 'true' : null,
      'data-keep': key,
    },
  });
  node.addEventListener('click', () => {
    if (node.getAttribute('aria-disabled') === 'true') return;
    onFlip(!on);
  });
  return node;
}

/** The empty tab: the colour icon, a title, a sentence and one button to `path`. */
export function emptyTab(title, sentence, label, path) {
  const button = path ? link(label, path) : null;
  button?.setAttribute('data-keep', 'empty');
  return el(
    'div',
    { cls: 'empty' },
    logo(72),
    text('h1', title),
    text('p', sentence),
    button,
  );
}

// The states of a tab (ADR-0014 section 10), one function each, the same for
// every tab.

const grey = (width) => el('div', { cls: 'loading', attrs: { style: `width:${width}%;margin:16px 0` } });

/** Loading: the grey shapes of the draft, busy for assistive technology. */
export function loadingShapes(lang) {
  return el(
    'div',
    { cls: 'cols', attrs: { 'aria-busy': 'true', 'aria-label': labels(lang).loading } },
    el('div', { cls: 'loading all', attrs: { style: 'height:76px;border-radius:16px' } }),
    el('div', { cls: 'box' }, grey(40), grey(85), grey(70), grey(80)),
    el('div', { cls: 'box' }, grey(50), grey(75)),
  );
}

/** Old data: what the status field says instead, as not known; the time as `timeFormat(hass)` has it. */
export function staleNotice(lang, lostAt, hass) {
  const words = labels(lang);
  return { tone: 'unknown', title: words.noConnection(timeFormat(hass).format(new Date(lostAt))), subtitle: words.fromThen };
}

/** Old data on a tab without a status field: the same words, above the content. */
export function staleBox(notice) {
  return el(
    'section',
    { cls: 'status unknown', attrs: { 'data-tone': 'unknown', 'data-stale': 'true' } },
    mark('unknown'),
    el('div', {}, text('strong', notice.title), text('p', notice.subtitle)),
  );
}

/** The reason of a refused subscription, as Home Assistant gives it. */
export function reasonOf(error) {
  if (typeof error === 'string') return error;
  const reason = error?.message ?? error?.code;
  return reason === undefined || reason === null ? String(error) : String(reason);
}

// --- the dropouts as bars (ADR-0014 section 6) -------------------------------

export const BARS = 24;
export const BAR_HEIGHT = 60;
// A bar of one dropout beside one of 400 must still be seen.
export const MIN_BAR = 2;
// What a digit of 13 px takes, the gap between two bars, and the width of the
// bars when it cannot be measured: a phone of 320 px, the narrowest there is.
const DIGIT = 8;
const GAP = 2;
const FALLBACK_WIDTH = 232;
const HOUR_MS = 3_600_000;

/** The 24 hours of an answer: a count, or null where nobody knows. */
export function hoursOf(value) {
  const found = Array.isArray(value) ? value : [];
  return Array.from({ length: BARS }, (_, i) => (Number.isInteger(found[i]) && found[i] >= 0 ? found[i] : null));
}

/** The height of each bar in px: in proportion to the highest, 60 px at most, never under 2 px above 0. */
export function barHeights(hours) {
  const top = Math.max(0, ...hours.map((n) => n ?? 0));
  return hours.map((n) => (!n ? 0 : Math.max(MIN_BAR, Math.round((n * BAR_HEIGHT) / top))));
}

/**
 * The hours whose number is written, for bars `width` px wide: the highest
 * first, and one only if it does not touch a higher one already written. The
 * highest always has its number.
 */
export function visibleNumbers(hours, width) {
  const pitch = (width - GAP * (hours.length - 1)) / hours.length + GAP;
  const order = hours
    .map((n, i) => [n, i])
    .filter(([n]) => n > 0)
    .sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  const shown = [];
  for (const [n, i] of order) {
    const wide = String(n).length * DIGIT;
    const centre = i * pitch + pitch / 2;
    if (shown.every((other) => Math.abs(centre - other.centre) >= (wide + other.wide) / 2 + GAP)) {
      shown.push({ i, centre, wide });
    }
  }
  return new Set(shown.map((found) => found.i));
}

/** A time of day as the user has set it in Home Assistant (12 or 24 hours, its time zone). */
export function timeFormat(hass) {
  const locale = hass?.locale ?? {};
  const options = { hour: '2-digit', minute: '2-digit' };
  if (locale.time_format === '12') options.hour12 = true;
  else if (locale.time_format === '24') options.hourCycle = 'h23';
  if (locale.time_zone === 'server' && hass?.config?.time_zone) options.timeZone = hass.config.time_zone;
  const tag = locale.time_format === 'system' ? undefined : locale.language;
  try {
    return new Intl.DateTimeFormat(tag, options);
  } catch {
    return new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' });
  }
}

/** The bars with the line above, the time below, what is without data, and the hint. */
export function barsBlock(data, lang, hass) {
  const words = labels(lang);
  const hours = hoursOf(data?.hours);
  const known = hours.filter((n) => n !== null);
  const missing = hours.length - known.length;
  const worst = Math.max(0, ...known);
  const total = Number.isInteger(data?.total) && data.total >= 0 ? data.total : known.reduce((a, b) => a + b, 0);
  const heights = barHeights(hours);
  const columns = hours.map((n, i) => {
    if (n === null) return el('div', {}, el('u', { cls: 'unknown' }));
    if (n === 0) return el('div', {});
    return el('div', {}, text('span', String(n), { attrs: { 'data-hour': i } }), el('u', { attrs: { style: `height:${heights[i]}px` } }));
  });
  const bars = el(
    'div',
    { cls: 'bars', attrs: { role: 'img', 'aria-label': known.length ? words.barsLabel(total, worst, missing) : words.barsLabelNone } },
    ...columns,
  );
  const place = () => {
    const shown = visibleNumbers(hours, bars.clientWidth || FALLBACK_WIDTH);
    for (const number of bars.querySelectorAll('span[data-hour]')) {
      number.hidden = !shown.has(Number(number.getAttribute('data-hour')));
    }
  };
  place();
  if (typeof globalThis.ResizeObserver === 'function') new globalThis.ResizeObserver(place).observe(bars);
  const start = Date.parse(data?.start ?? '');
  const format = timeFormat(hass);
  const times = Number.isNaN(start) ? [] : [0, 6, 12, 18].map((i) => text('span', format.format(new Date(start + i * HOUR_MS))));
  const hint = typeof data?.hint === 'string' && data.hint ? data.hint : null;
  return el(
    'div',
    { attrs: { 'data-bars': 'done' } },
    text('small', known.length ? words.barsTitle(total) : words.barsNone),
    bars,
    el('div', { cls: 'axis' }, ...times, text('span', words.barsNow)),
    missing > 0 ? el('div', { cls: 'legend', attrs: { style: 'padding-top:8px' } }, el('span', {}, el('i', { cls: 'hatch' }), words.barsNoData)) : null,
    hint ? text('p', hint, { attrs: { style: 'padding:8px 0' } }) : null,
  );
}

/** The bars are on their way: nothing at first, after a second a grey shape where they will be. */
export function barsLoading(slow) {
  return el(
    'div',
    { attrs: { 'data-bars': 'loading', 'aria-busy': 'true' } },
    slow ? el('div', { cls: 'loading', attrs: { style: 'height:84px;margin-top:8px' } }) : null,
  );
}

/** The bars could not be loaded: what, why, and Try again; the rest of the details stays. */
export function barsError(lang, reason, onAgain, key) {
  const words = labels(lang);
  const button = el('button', { cls: 'btn plain', attrs: { type: 'button', 'data-keep': key } }, symbol(SYMBOLS.again, 20), words.tryAgain);
  button.addEventListener('click', onAgain);
  return el(
    'div',
    { cls: 'error', attrs: { role: 'alert', 'data-bars': 'error', style: 'padding:8px 0' } },
    mark('problem', true),
    el('span', { cls: 't' }, text('strong', words.barsCannotLoad), ' ', text('span', reason)),
    button,
  );
}

function againButton(lang, onAgain, cls) {
  const button = el(
    'button',
    { cls, attrs: { type: 'button', 'data-keep': 'again' } },
    symbol(SYMBOLS.again, 20),
    labels(lang).tryAgain,
  );
  button.addEventListener('click', onAgain);
  return button;
}

/** Error without content: what does not work, why, and Try again. */
export function failed(lang, reason, onAgain) {
  return el(
    'section',
    { cls: 'status problem', attrs: { role: 'alert', 'data-tone': 'problem' } },
    mark('problem'),
    el('div', {}, text('h1', labels(lang).cannotLoad), text('p', reason)),
    againButton(lang, onAgain, 'btn'),
  );
}

/** Error with content: one line above it, with the same button. */
export function failedLine(lang, reason, onAgain) {
  return el(
    'div',
    { cls: 'error', attrs: { role: 'alert' } },
    mark('problem', true),
    el('span', { cls: 't' }, text('strong', labels(lang).cannotLoad), ' ', text('span', reason)),
    againButton(lang, onAgain, 'btn plain'),
  );
}
