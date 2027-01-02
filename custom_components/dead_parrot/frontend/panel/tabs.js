// The tabs of the page: names, addresses and symbols, here and nowhere else
// (ADR-0014 section 10). Everything else calls a tab by its key.
import { renderHouse } from './house.js';
import { renderOverview } from './overview.js';
import { ID_PARTS, PARTS, renderSettings } from './settings.js';

export const BASE = '/dead_parrot';

// Symbol paths from docs/adr/0014-page-draft.html: mdi:calendar-today,
// mdi:home-floor-1, mdi:cog.
export const TABS = Object.freeze([
  Object.freeze({
    key: 'overview',
    path: `${BASE}/today`,
    icon: 'mdi:calendar-today',
    svg: 'M7,10H12V15H7M19,19H5V8H19M19,3H18V1H16V3H8V1H6V3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5A2,2 0 0,0 19,3Z',
    name: Object.freeze({ de: 'Heute', en: 'Today' }),
    render: renderOverview,
  }),
  Object.freeze({
    key: 'house',
    path: `${BASE}/house`,
    icon: 'mdi:home-floor-1',
    svg: 'M12,3L2,12H5V20H19V12H22L12,3M10,8H14V18H12V10H10V8Z',
    name: Object.freeze({ de: 'Haus', en: 'House' }),
    render: renderHouse,
  }),
  Object.freeze({
    key: 'settings',
    path: `${BASE}/setup`,
    icon: 'mdi:cog',
    svg: 'M12,15.5A3.5,3.5 0 0,1 8.5,12A3.5,3.5 0 0,1 12,8.5A3.5,3.5 0 0,1 15.5,12A3.5,3.5 0 0,1 12,15.5M19.43,12.97C19.47,12.65 19.5,12.33 19.5,12C19.5,11.67 19.47,11.34 19.43,11L21.54,9.37C21.73,9.22 21.78,8.95 21.66,8.73L19.66,5.27C19.54,5.05 19.27,4.96 19.05,5.05L16.56,6.05C16.04,5.66 15.5,5.32 14.87,5.07L14.5,2.42C14.46,2.18 14.25,2 14,2H10C9.75,2 9.54,2.18 9.5,2.42L9.13,5.07C8.5,5.32 7.96,5.66 7.44,6.05L4.95,5.05C4.73,4.96 4.46,5.05 4.34,5.27L2.34,8.73C2.21,8.95 2.27,9.22 2.46,9.37L4.57,11C4.53,11.34 4.5,11.67 4.5,12C4.5,12.33 4.53,12.65 4.57,12.97L2.46,14.63C2.27,14.78 2.21,15.05 2.34,15.27L4.34,18.73C4.46,18.95 4.73,19.03 4.95,18.95L7.44,17.94C7.96,18.34 8.5,18.68 9.13,18.93L9.5,21.58C9.54,21.82 9.75,22 10,22H14C14.25,22 14.46,21.82 14.5,21.58L14.87,18.93C15.5,18.67 16.04,18.34 16.56,17.94L19.05,18.95C19.27,19.03 19.54,18.95 19.66,18.73L21.66,15.27C21.78,15.05 21.73,14.78 21.54,14.63L19.43,12.97Z',
    name: Object.freeze({ de: 'Einrichten', en: 'Setup' }),
    // Somebody who only reads has no Setup; its address leads to the first tab.
    adminOnly: true,
    parts: PARTS,
    idParts: ID_PARTS,
    render: renderSettings,
  }),
]);

// Tests put their own tabs here; null is the table above.
let replaced = null;

/** For tests only: the tabs to use instead of the table, or null for the table. */
export function useTabs(tabs) {
  replaced = tabs;
}

/**
 * The tabs that are there. A tab may name second parts of its address
 * (`parts`, for instance `groups`) and second parts that carry an id
 * (`idParts`, for instance `group/<id>`).
 */
export const available = () => replaced ?? TABS;

const cleanPath = (path) => path.split(/[?#]/, 1)[0].replace(/\/+$/, '');

/**
 * The tab of an address, or null. The address is only compared with the
 * addresses of the table: it never picks a row, a function or a module by
 * itself.
 */
export function tabOfPath(path) {
  if (typeof path !== 'string') return null;
  const clean = cleanPath(path);
  return available().find((tab) => tab.path === clean || clean.startsWith(`${tab.path}/`)) ?? null;
}

/** What follows the address of the tab (`groups` in `/dead_parrot/setup/groups`), or null. */
export function partOfPath(path) {
  const tab = tabOfPath(path);
  if (tab === null) return null;
  return cleanPath(path).slice(tab.path.length + 1) || null;
}

/** An address of a tab, with no second part or one the tab names in `parts`. */
export function knownPath(path) {
  const tab = tabOfPath(path);
  if (tab === null) return false;
  const part = partOfPath(path);
  if (part === null || (tab.parts ?? []).some((known) => known === part)) return true;
  // A part with an id (`group/<id>`): the id is only carried to the tab, which
  // compares it with the ids of its content.
  const [name, id, ...rest] = part.split('/');
  return rest.length === 0 && Boolean(id) && (tab.idParts ?? []).some((known) => known === name);
}

/** The tabs somebody sees: all for an administrator, else those that are not only for one. */
export const tabsFor = (admin) => (admin ? available() : available().filter((tab) => !tab.adminOnly));

/** The tab to show for an address: its own, else the first. */
export const tabFor = (path) => tabOfPath(path) ?? available()[0];
