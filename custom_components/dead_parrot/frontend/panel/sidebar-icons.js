// The symbols of the entry in the sidebar (ADR-0014 section 13): the set
// `dead-parrot` in `window.customIcons`. Loaded on every dashboard with
// `add_extra_js_url`, also for users who are not administrators: it has only
// drawings and imports nothing. The paths are BIRD of
// docs/adr/0014-page-draft.html; the second one is drawn at half strength.
// It also tells the server once which pages this browser hides.

export const SET = 'dead-parrot';
export const ENTRY = '#sidebar-panel-dead_parrot';
const BIRD = 'mdi:bird';

export const PATHS = {
  // Flies: nothing needs you.
  ok: [
    'M9.23 13.54C5.79 10.44 4.81 5.97 6 1.8C10.5 3 14 6.2 15 10.2C13.35 10.7 11.69 11.47 10.21 12.74C11.9 11.55 14.09 10.86 16 10.4C17 8.8 20 8.4 21.2 10.2C22.8 10.8 23 12.6 21.8 14.2C21.4 13.2 20.8 13 20.2 13C19 16 15 18.3 11 17.6C8 19.3 4.5 20 1.8 19.8C1 19.7 0.8 18.7 1.5 18.5C5 17.8 7 16 8.8 14C8.94 13.84 9.08 13.69 9.23 13.54ZM19.8 11.3C19.8 11.14 19.76 10.99 19.68 10.85C19.6 10.71 19.49 10.6 19.35 10.52C19.21 10.44 19.06 10.4 18.9 10.4C18.74 10.4 18.59 10.44 18.45 10.52C18.31 10.6 18.2 10.71 18.12 10.85C18.04 10.99 18 11.14 18 11.3C18 11.46 18.04 11.61 18.12 11.75C18.2 11.89 18.31 12 18.45 12.08C18.59 12.16 18.74 12.2 18.9 12.2C19.06 12.2 19.21 12.16 19.35 12.08C19.49 12 19.6 11.89 19.68 11.75C19.76 11.61 19.8 11.46 19.8 11.3Z',
    'M17.9 8.2C17 8.5 16.3 9 15.9 9.6C15.6 8.5 15 7.5 14.2 6.6C14.9 4.4 16.5 2.6 18.9 1.6C19.6 4 19.2 6.4 17.9 8.2Z',
  ],
  // Sits: something for soon.
  notice: [
    'M17.4 4.6C19.6 5 20 7.4 18.4 9.6C18 8.6 17.4 8.3 16.8 8.3C17.32 11.53 16.32 14.6 13.8 16.2L7.59 16.2L7.6 16C7.19 14.53 7.47 13.06 7.77 11.48C7.98 10.38 8.2 9.23 8.2 8C8 4 10.5 1.8 13.2 1.8C15.6 1.8 17 3.2 17.4 4.6ZM21.42 17.28Q21.62 17.37 21.78 17.52Q21.93 17.68 22.02 17.88Q22.1 18.08 22.1 18.3Q22.1 18.52 22.02 18.72Q21.93 18.92 21.78 19.08Q21.62 19.23 21.42 19.32Q21.22 19.4 21 19.4L3 19.4Q2.78 19.4 2.58 19.32Q2.38 19.23 2.22 19.08Q2.07 18.92 1.98 18.72Q1.9 18.52 1.9 18.3Q1.9 18.08 1.98 17.88Q2.07 17.68 2.22 17.52Q2.38 17.37 2.58 17.28Q2.78 17.2 3 17.2L21 17.2Q21.22 17.2 21.42 17.28ZM9.31 14.56Q9.05 14.59 8.88 14.81Q8.72 15.02 8.76 15.29Q8.79 15.55 9.01 15.72Q9.22 15.88 9.49 15.84Q12 15.51 13.11 13.6Q14.15 11.83 13.64 9.27Q13.58 9.01 13.36 8.86Q13.14 8.71 12.87 8.76Q12.61 8.82 12.46 9.04Q12.31 9.26 12.36 9.53Q12.78 11.6 11.99 12.95Q11.19 14.31 9.31 14.56ZM9.2 22.6C8.6 23.4 7.4 23 7.4 22L7.45 20.4L10.49 20.4L9.2 22.6ZM15.3 5.3C15.3 5.12 15.25 4.95 15.17 4.8C15.08 4.65 14.95 4.52 14.8 4.43C14.65 4.35 14.48 4.3 14.3 4.3C14.12 4.3 13.95 4.35 13.8 4.43C13.65 4.52 13.52 4.65 13.43 4.8C13.35 4.95 13.3 5.12 13.3 5.3C13.3 5.48 13.35 5.65 13.43 5.8C13.52 5.95 13.65 6.08 13.8 6.17C13.95 6.25 14.12 6.3 14.3 6.3C14.48 6.3 14.65 6.25 14.8 6.17C14.95 6.08 15.08 5.95 15.17 5.8C15.25 5.65 15.3 5.48 15.3 5.3Z',
  ],
  // Hangs: something needs you now.
  problem: [
    'M8.2 16C8.2 14.77 7.98 13.62 7.77 12.52C7.47 10.94 7.19 9.47 7.6 8L7.59 7.8L13.8 7.8C16.32 9.4 17.32 12.47 16.8 15.7C17.4 15.7 18 15.4 18.4 14.4C20 16.6 19.6 19 17.4 19.4C17 20.8 15.6 22.2 13.2 22.2C10.5 22.2 8 20 8.2 16ZM21.42 4.68Q21.62 4.77 21.78 4.92Q21.93 5.08 22.02 5.28Q22.1 5.48 22.1 5.7Q22.1 5.92 22.02 6.12Q21.93 6.32 21.78 6.48Q21.62 6.63 21.42 6.72Q21.22 6.8 21 6.8L3 6.8Q2.78 6.8 2.58 6.72Q2.38 6.63 2.22 6.48Q2.07 6.32 1.98 6.12Q1.9 5.92 1.9 5.7Q1.9 5.48 1.98 5.28Q2.07 5.08 2.22 4.92Q2.38 4.77 2.58 4.68Q2.78 4.6 3 4.6L21 4.6Q21.22 4.6 21.42 4.68ZM12.36 14.47Q12.31 14.74 12.46 14.96Q12.61 15.18 12.87 15.24Q13.14 15.29 13.36 15.14Q13.58 14.99 13.64 14.73Q14.15 12.17 13.11 10.4Q12 8.49 9.49 8.16Q9.22 8.12 9.01 8.28Q8.79 8.45 8.76 8.71Q8.72 8.98 8.88 9.19Q9.05 9.41 9.31 9.44Q11.19 9.69 11.99 11.05Q12.78 12.4 12.36 14.47ZM15.01 20.19Q15.17 20.35 15.4 20.35Q15.63 20.35 15.79 20.19Q15.95 20.03 15.95 19.8Q15.95 19.57 15.79 19.41L15.08 18.7L15.79 17.99Q15.95 17.83 15.95 17.6Q15.95 17.37 15.79 17.21Q15.63 17.05 15.4 17.05Q15.17 17.05 15.01 17.21L14.3 17.92L13.59 17.21Q13.43 17.05 13.2 17.05Q12.97 17.05 12.81 17.21Q12.65 17.37 12.65 17.6Q12.65 17.83 12.81 17.99L13.52 18.7L12.81 19.41Q12.65 19.57 12.65 19.8Q12.65 20.03 12.81 20.19Q12.97 20.35 13.2 20.35Q13.43 20.35 13.59 20.19L14.3 19.48L15.01 20.19ZM7.4 2C7.4 1 8.6 0.6 9.2 1.4L10.49 3.6L7.45 3.6L7.4 2Z',
  ],
};

/** The drawing of one symbol of the set; an unknown name is an empty one. */
export async function getIcon(name) {
  const [path = '', secondaryPath = ''] = Object.hasOwn(PATHS, name) ? PATHS[name] : [];
  return { path, secondaryPath };
}

/**
 * Add the set to the object Home Assistant keeps, with the sets already there.
 * A new object in its place would not be seen (docs/upstream.md, "Panels").
 */
export function install(win) {
  if (!win) return;
  win.customIcons ??= {};
  win.customIcons[SET] = { getIcon };
}

/**
 * When this module came after the sidebar was drawn, our symbol stayed empty
 * and Home Assistant does not ask again: switch it to the bird and back, once.
 * A symbol of the user, or a sidebar built differently, is left alone.
 */
export async function redraw(doc) {
  const icon = doc
    ?.querySelector?.('home-assistant')
    ?.shadowRoot?.querySelector?.('home-assistant-main')
    ?.shadowRoot?.querySelector?.('ha-sidebar')
    ?.shadowRoot?.querySelector?.(`${ENTRY} ha-icon`);
  const ours = icon?.icon;
  if (typeof ours !== 'string' || !ours.startsWith(`${SET}:`)) return;
  icon.icon = BIRD;
  await icon.updateComplete;
  icon.icon = ours;
}

// Home Assistant's own key for the hidden pages of this browser
// (docs/upstream.md, "Panels").
const HIDDEN = 'sidebarHiddenPanels';
export const TRIES = 10;
export const WAIT_MS = 1000;

/** The hidden pages this browser keeps; none when there is no valid list. */
export function known(win) {
  try {
    const found = JSON.parse(win?.localStorage?.getItem(HIDDEN) ?? '[]');
    return Array.isArray(found) ? found.filter((p) => typeof p === 'string') : [];
  } catch {
    return [];
  }
}

/**
 * Tell the server, once, which pages this browser hides: without a list of its
 * own on the server, the entry of a user who may not see the page is hidden in
 * that list (viewers.py). Waits a few times for Home Assistant, then gives up quietly;
 * an error changes nothing here.
 */
export async function announce(win, tries = TRIES, wait = WAIT_MS) {
  for (let i = 0; i < tries; i += 1) {
    const hass = win?.document?.querySelector?.('home-assistant')?.hass;
    if (typeof hass?.callWS === 'function') {
      try {
        await hass.callWS({ type: 'dead_parrot/entry', known: known(win) });
      } catch {
        // The server decides; the lock there does not depend on this.
      }
      return true;
    }
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
  return false;
}

install(globalThis.window);
redraw(globalThis.document);
announce(globalThis.window);
