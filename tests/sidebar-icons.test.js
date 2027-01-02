// @vitest-environment jsdom
// The symbols of the entry in the sidebar (ADR-0014 section 13, #148): the set
// in `window.customIcons`, and the symbol drawn once more when the module came
// after the sidebar.
import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';

const FILE = 'custom_components/dead_parrot/frontend/panel/sidebar-icons.js';
const MODULE = `../${FILE}`;

/** BIRD of the draft, read from its script. */
function draftBirds() {
  const draft = readFileSync('docs/adr/0014-page-draft.html', 'utf8');
  const literal = draft.match(/BIRD=(\{ok:.*?\]\})/s)[1];
  return new Function(`return ${literal}`)();
}

/** A fresh copy of the module, run as the browser runs it. */
async function load() {
  vi.resetModules();
  return import(MODULE);
}

// A stand-in for Home Assistant's `ha-icon`: it records every symbol it is given.
class FakeIcon extends HTMLElement {
  constructor() {
    super();
    this.given = [];
    this.updateComplete = Promise.resolve(true);
  }

  get icon() {
    return this._icon;
  }

  set icon(value) {
    this._icon = value;
    this.given.push(value);
    this.updateComplete = Promise.resolve(true);
  }
}
customElements.define('ha-icon', FakeIcon);

/** The shadow roots of `home-assistant`, `home-assistant-main` and `ha-sidebar`. */
function sidebar(symbol, id = 'sidebar-panel-dead_parrot') {
  const app = document.createElement('home-assistant');
  const main = document.createElement('home-assistant-main');
  const bar = document.createElement('ha-sidebar');
  app.attachShadow({ mode: 'open' }).append(main);
  main.attachShadow({ mode: 'open' }).append(bar);
  const item = document.createElement('a');
  item.id = id;
  const icon = document.createElement('ha-icon');
  icon.icon = symbol;
  icon.given = [];
  item.append(icon);
  const other = document.createElement('ha-icon');
  other.icon = 'dead-parrot:ok';
  other.given = [];
  bar.attachShadow({ mode: 'open' }).append(item, other);
  document.body.append(app);
  return { icon, other };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  document.body.replaceChildren();
  delete window.customIcons;
});

describe('the set', () => {
  it('has exactly the paths of the draft', async () => {
    const { PATHS } = await load();
    const birds = draftBirds();
    expect(Object.keys(PATHS)).toEqual(['ok', 'notice', 'problem']);
    for (const name of Object.keys(PATHS)) expect(PATHS[name], name).toEqual(birds[name]);
  });

  it('promises path and secondary path; an unknown name is empty, not an error', async () => {
    const { getIcon, PATHS } = await load();
    await expect(getIcon('ok')).resolves.toEqual({ path: PATHS.ok[0], secondaryPath: PATHS.ok[1] });
    await expect(getIcon('problem')).resolves.toEqual({ path: PATHS.problem[0], secondaryPath: '' });
    await expect(getIcon('attic')).resolves.toEqual({ path: '', secondaryPath: '' });
    await expect(getIcon('toString')).resolves.toEqual({ path: '', secondaryPath: '' });
  });

  it('is added to the object that is there and keeps the sets of others', async () => {
    const theirs = { getIcon: async () => ({ path: 'M0 0' }) };
    const icons = { silly: theirs };
    window.customIcons = icons;
    const { getIcon } = await load();
    expect(window.customIcons).toBe(icons);
    expect(window.customIcons.silly).toBe(theirs);
    expect(window.customIcons['dead-parrot'].getIcon).toBe(getIcon);
  });

  it('works when window.customIcons is missing', async () => {
    delete window.customIcons;
    await load();
    expect(Object.keys(window.customIcons)).toEqual(['dead-parrot']);
  });

  it('does nothing without a window', async () => {
    const { install } = await load();
    expect(() => install(undefined)).not.toThrow();
  });

  it('imports nothing', () => {
    const text = readFileSync(FILE, 'utf8');
    expect(text).not.toMatch(/^\s*import\b/m);
    expect(text).not.toMatch(/\bimport\(/);
  });
});

describe('the hidden pages of this browser', () => {
  afterEach(() => localStorage.clear());

  /** A window whose `home-assistant` has `hass` with `callWS`. */
  function withHass(callWS = vi.fn(async () => null)) {
    const app = document.createElement('home-assistant');
    app.hass = { callWS };
    document.body.append(app);
    return callWS;
  }

  it('sends the list of this browser once', async () => {
    localStorage.setItem('sidebarHiddenPanels', JSON.stringify(['energy', 'map']));
    const callWS = withHass();
    const { announce } = await load();
    await expect(announce(window, 3, 0)).resolves.toBe(true);
    expect(callWS).toHaveBeenCalledWith({ type: 'dead_parrot/entry', known: ['energy', 'map'] });
  });

  it('sends an empty list without one, or with one that is not valid', async () => {
    const { known } = await load();
    expect(known(window)).toEqual([]);
    localStorage.setItem('sidebarHiddenPanels', '{not json');
    expect(known(window)).toEqual([]);
    localStorage.setItem('sidebarHiddenPanels', JSON.stringify({ energy: true }));
    expect(known(window)).toEqual([]);
    localStorage.setItem('sidebarHiddenPanels', JSON.stringify(['energy', 3]));
    expect(known(window)).toEqual(['energy']);
    expect(known(undefined)).toEqual([]);
  });

  it('waits for Home Assistant a few times, then gives up quietly', async () => {
    const { announce } = await load();
    await expect(announce(window, 3, 0)).resolves.toBe(false);
    await expect(announce(undefined, 2, 0)).resolves.toBe(false);
  });

  it('ignores an error of the server', async () => {
    withHass(vi.fn(async () => Promise.reject(new Error('unknown_command'))));
    const { announce } = await load();
    await expect(announce(window, 1, 0)).resolves.toBe(true);
  });
});

describe('when the module comes after the sidebar', () => {
  it('sets our symbol once more, through the bird', async () => {
    const { icon, other } = sidebar('dead-parrot:notice');
    await load();
    await settle();
    expect(icon.given).toEqual(['mdi:bird', 'dead-parrot:notice']);
    expect(icon.icon).toBe('dead-parrot:notice');
    // Nothing else there is touched.
    expect(other.given).toEqual([]);
  });

  it('leaves a symbol of the user alone', async () => {
    const { icon } = sidebar('mdi:parrot');
    await load();
    await settle();
    expect(icon.given).toEqual([]);
    expect(icon.icon).toBe('mdi:parrot');
  });

  it('gives no error for a sidebar that looks different', async () => {
    const { redraw } = await load();
    await expect(redraw(document)).resolves.toBeUndefined();
    const { icon } = sidebar('dead-parrot:ok', 'sidebar-panel-other');
    await expect(redraw(document)).resolves.toBeUndefined();
    expect(icon.given).toEqual([]);
    const bare = document.createElement('home-assistant');
    document.body.replaceChildren(bare);
    await expect(redraw(document)).resolves.toBeUndefined();
    await expect(redraw(undefined)).resolves.toBeUndefined();
    await expect(redraw({})).resolves.toBeUndefined();
  });
});
