// Small helpers to build the page. Text is only ever written with
// textContent: names come from the user's Home Assistant.

const SVG_NS = 'http://www.w3.org/2000/svg';

// The colour icon of the repo, a copy of docs/images/icon.svg.
export const LOGO_URL = new URL('./icon.svg', import.meta.url).href;

// Symbol paths from docs/adr/0014-page-draft.html: mdi:check,
// mdi:exclamation-thick, mdi:close, mdi:help, mdi:menu.
export const SYMBOLS = Object.freeze({
  ok: 'M21,7L9,19L3.5,13.5L4.91,12.09L9,16.17L19.59,5.59L21,7Z',
  notice: 'M10 3H14V14H10V3M10 21V17H14V21H10Z',
  problem:
    'M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z',
  unknown:
    'M10,19H13V22H10V19M12,2C17.35,2.22 19.68,7.62 16.5,11.67C15.67,12.67 14.33,13.33 13.67,14.17C13,15 13,16 13,17H10C10,15.33 10,13.92 10.67,12.92C11.33,11.92 12.67,11.33 13.5,10.67C15.92,8.43 15.32,5.26 12,5A3,3 0 0,0 9,8H6A6,6 0 0,1 12,2Z',
  menu: 'M3,6H21V8H3V6M3,11H21V13H3V11M3,16H21V18H3V16Z',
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
  for (const child of children.flat()) {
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
export function navigate(path, { replace = false } = {}) {
  if (replace) history.replaceState(history.state, '', path);
  else history.pushState(null, '', path);
  window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace } }));
}

/** A link inside Home Assistant; a plain click does not load the page anew. */
export function link(label, path, cls = 'btn main') {
  const node = text('a', label, { cls, attrs: { href: path } });
  node.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(path);
  });
  return node;
}

/** The empty tab: the colour icon, a title, a sentence and one button to `path`. */
export function emptyTab(title, sentence, label, path) {
  return el(
    'div',
    { cls: 'empty' },
    logo(72),
    text('h1', title),
    text('p', sentence),
    path ? link(label, path) : null,
  );
}
