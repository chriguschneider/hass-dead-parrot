// @vitest-environment jsdom
// The tab bar of the page: with invented tabs, so it does not depend on the real ones.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { useTabs } from '../custom_components/dead_parrot/frontend/panel/tabs.js';
import { forget } from '../custom_components/dead_parrot/frontend/panel/state.js';

const mk = (key, path, de, en, parts = []) => ({
  key,
  path: `/dead_parrot/${path}`,
  svg: 'M1,1H2V2H1Z',
  name: { de, en },
  parts,
  render: (content, lang, ctx) => {
    const node = document.createElement('div');
    node.className = 'body';
    node.textContent = `${key}:${content.label ?? ''}:${ctx.part ?? ''}`;
    return node;
  },
});
const ONE = mk('alpha', 'one', 'Eins', 'One');
const TWO = mk('beta', 'two', 'Zwei', 'Two', ['extra']);
const THREE = mk('gamma', 'three', 'Einrichten', 'Setup');

function makeConnection() {
  const subs = [];
  return {
    subs,
    subscribeMessage: vi.fn(async (callback, msg) => {
      const sub = { callback, msg, ended: false };
      subs.push(sub);
      return () => {
        sub.ended = true;
      };
    }),
  };
}

const makeHass = (language = 'en') => ({
  user: { is_admin: true },
  locale: { language },
  language,
  themes: { darkMode: false },
  dockedSidebar: 'docked',
  connection: makeConnection(),
});

function mount(hass, { narrow = false, path = 'one' } = {}) {
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = narrow;
  page.route = { prefix: '/dead_parrot', path: `/${path}` };
  document.body.append(page);
  return page;
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const route = (page, path) => {
  page.route = { prefix: '/dead_parrot', path: `/${path}` };
};
const key = (page, name) => {
  $(page, '[role=tab][aria-selected=true]').dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
};
const selected = (page) => $(page, '[role=tab][aria-selected=true]').id;

beforeEach(() => {
  useTabs([ONE, TWO, THREE]);
});

afterEach(() => {
  useTabs(null);
  document.body.replaceChildren();
  history.replaceState(null, '', '/');
  forget();
});

describe('the bar', () => {
  it.each([[[ONE, TWO]], [[ONE, TWO, THREE]]])('is in the head when wide, with %j tabs', async (tabs) => {
    useTabs(tabs);
    const page = mount(makeHass());
    await flush();
    expect($$(page, 'header [role=tab]')).toHaveLength(tabs.length);
    expect($(page, 'header [role=tablist]')).not.toBeNull();
    expect($$(page, '[role=tab]').map((t) => t.textContent)).toEqual(tabs.map((t) => t.name.en));
    expect(selected(page)).toBe('tab-alpha');
    expect($(page, 'main').getAttribute('role')).toBe('tabpanel');
    expect($(page, 'main').getAttribute('aria-labelledby')).toBe('tab-alpha');
    expect($(page, '[role=tab]').getAttribute('aria-controls')).toBe($(page, 'main').id);
  });

  it('is missing with one tab', async () => {
    useTabs([ONE]);
    const page = mount(makeHass());
    await flush();
    expect($(page, '[role=tablist]')).toBeNull();
    expect($(page, 'main').getAttribute('role')).toBeNull();
  });

  it('is after the content when narrow, and keeps content and focus when `narrow` changes', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback({ label: 'x', needs_you: 0 });
    $(page, '[role=tab][aria-selected=false]').focus();
    page.narrow = true;
    expect($(page, 'header [role=tablist]')).toBeNull();
    const bar = $(page, '.scroll > [role=tablist]');
    expect(bar.previousElementSibling).toBe($(page, 'main'));
    expect($(page, '.body').textContent).toBe('alpha:x:');
    expect(page.shadowRoot.activeElement.getAttribute('data-keep')).toBe('tab:beta');
    page.narrow = false;
    expect($(page, 'header [role=tablist]')).not.toBeNull();
    expect($(page, '.body').textContent).toBe('alpha:x:');
    expect(page.shadowRoot.activeElement.getAttribute('data-keep')).toBe('tab:beta');
    expect(hass.connection.subs).toHaveLength(1);
  });

  it('has names in German, and only the active tab in the tab order', async () => {
    const page = mount(makeHass('de'));
    await flush();
    expect($$(page, '[role=tab]').map((t) => t.textContent)).toEqual(['Eins', 'Zwei', 'Einrichten']);
    expect($$(page, '[role=tab]').map((t) => t.getAttribute('tabindex'))).toEqual(['0', '-1', '-1']);
  });

  it('is built for 320 px and touch: 44 px high, names that wrap, no sideways scroll', () => {
    expect(STYLE).toMatch(/\.tabs a\{[^}]*min-height:44px/);
    expect(STYLE).toMatch(/:host\(\.narrow\) \.tabs a\{[^}]*min-width:0[^}]*overflow-wrap:anywhere/);
    expect(STYLE).toMatch(/\.scroll\{[^}]*overflow-x:hidden/);
    expect(STYLE).toMatch(/:host\(\.narrow\) \.tabs\{position:sticky;bottom:0/);
    // ha-panel-custom pads the page with the safe areas (ADR-0014 section 2); the bar adds none.
    expect(STYLE).not.toContain('safe-area-inset-bottom,env(');
  });
});

describe('the number', () => {
  it('is on the first tab, follows the content of any tab and is missing with 0', async () => {
    const hass = makeHass('de');
    const page = mount(hass);
    await flush();
    expect($(page, '.count')).toBeNull();
    hass.connection.subs[0].callback({ needs_you: 6 });
    expect($(page, '.count').textContent).toBe('6');
    expect($(page, '#tab-alpha').getAttribute('aria-label')).toBe('Eins, 6 Einträge');
    expect($$(page, '.count')).toHaveLength(1);
    route(page, 'two');
    await flush();
    expect($(page, '#tab-beta .count')).toBeNull();
    expect($(page, '.count').textContent).toBe('6');
    hass.connection.subs[1].callback({ needs_you: 2 });
    expect($(page, '.count').textContent).toBe('2');
    hass.connection.subs[1].callback({ needs_you: 0 });
    expect($(page, '.count')).toBeNull();
    expect($(page, '#tab-alpha').getAttribute('aria-label')).toBeNull();
  });

  it('is read out in English', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback({ needs_you: 6 });
    expect($(page, '#tab-alpha').getAttribute('aria-label')).toBe('One, 6 entries');
    hass.connection.subs[0].callback({ needs_you: 1 });
    expect($(page, '#tab-alpha').getAttribute('aria-label')).toBe('One, 1 entry');
  });
});

describe('changing the tab', () => {
  it('follows a plain click with pushState and location-changed', async () => {
    const page = mount(makeHass());
    await flush();
    const seen = vi.fn();
    window.addEventListener('location-changed', seen);
    const before = history.length;
    const click = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 });
    $(page, '#tab-beta').dispatchEvent(click);
    window.removeEventListener('location-changed', seen);
    expect(click.defaultPrevented).toBe(true);
    expect(location.pathname).toBe('/dead_parrot/two');
    expect(history.length).toBe(before + 1);
    expect(seen).toHaveBeenCalledTimes(1);
    expect($(page, '#tab-beta').getAttribute('href')).toBe('/dead_parrot/two');
  });

  it.each([{ ctrlKey: true }, { shiftKey: true }, { metaKey: true }, { button: 1 }])(
    'leaves %j to the browser',
    async (init) => {
      const page = mount(makeHass());
      await flush();
      const click = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, ...init });
      $(page, '#tab-beta').dispatchEvent(click);
      expect(click.defaultPrevented).toBe(false);
      expect(location.pathname).toBe('/');
    },
  );

  it('moves with the arrow keys, Home and End, and takes the focus along', async () => {
    const page = mount(makeHass());
    await flush();
    $(page, '#tab-alpha').focus();
    key(page, 'ArrowRight');
    expect(location.pathname).toBe('/dead_parrot/two');
    expect(page.shadowRoot.activeElement.id).toBe('tab-beta');
    route(page, 'two');
    key(page, 'End');
    expect(location.pathname).toBe('/dead_parrot/three');
    route(page, 'three');
    expect(page.shadowRoot.activeElement.id).toBe('tab-gamma');
    key(page, 'ArrowRight');
    expect(location.pathname).toBe('/dead_parrot/one');
    route(page, 'one');
    key(page, 'ArrowLeft');
    expect(location.pathname).toBe('/dead_parrot/three');
    route(page, 'three');
    key(page, 'Home');
    expect(location.pathname).toBe('/dead_parrot/one');
    route(page, 'one');
    expect(page.shadowRoot.activeElement.id).toBe('tab-alpha');
    expect($$(page, '[role=tab]').map((t) => t.getAttribute('tabindex'))).toEqual(['0', '-1', '-1']);
  });

  it('ignores other keys', async () => {
    const page = mount(makeHass());
    await flush();
    key(page, 'constructor');
    key(page, 'a');
    expect(location.pathname).toBe('/');
  });

  it('follows a new route without a new entry, and replaces an unknown one', async () => {
    const page = mount(makeHass());
    await flush();
    const before = history.length;
    route(page, 'three');
    await flush();
    expect(selected(page)).toBe('tab-gamma');
    expect(history.length).toBe(before);
    route(page, 'nowhere');
    expect(location.pathname).toBe('/dead_parrot/one');
    expect(history.length).toBe(before);
  });

  it('ends the old subscription, starts the new one, shows the last content at once and starts at the top', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback({ label: 'one' });
    route(page, 'two');
    await flush();
    expect(hass.connection.subs.map((s) => [s.msg.tab, s.ended])).toEqual([
      ['alpha', true],
      ['beta', false],
    ]);
    hass.connection.subs[1].callback({ label: 'two' });
    page._scroll.scrollTop = 120;
    route(page, 'one');
    await flush();
    expect($(page, '.body').textContent).toBe('alpha:one:');
    expect(page._scroll.scrollTop).toBe(0);
  });

  it('keeps one subscription after quick changes, and drops a late answer for the old tab', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    route(page, 'two');
    route(page, 'three');
    route(page, 'two');
    await flush();
    expect(hass.connection.subs.filter((s) => !s.ended)).toHaveLength(1);
    expect(hass.connection.subs.find((s) => !s.ended).msg.tab).toBe('beta');
    hass.connection.subs[0].callback({ label: 'late' });
    hass.connection.subs[0].callback({ needs_you: 9 });
    expect($(page, '.body')).toBeNull();
    expect($(page, '.count')).toBeNull();
  });
});

describe('a second part of the address', () => {
  it('is given to the tab when opened directly', async () => {
    const page = mount(makeHass(), { path: 'two/extra' });
    await flush();
    expect(selected(page)).toBe('tab-beta');
    expect(location.pathname).toBe('/');
    const hass = page.hass;
    hass.connection.subs[0].callback({ label: 'x' });
    expect($(page, '.body').textContent).toBe('beta:x:extra');
  });

  it('is replaced by the address of the tab when unknown', async () => {
    mount(makeHass(), { path: 'two/other' });
    await flush();
    expect(location.pathname).toBe('/dead_parrot/two');
  });

  it('comes and goes with a click and Back, without a new subscription', async () => {
    const hass = makeHass();
    const page = mount(hass, { path: 'two' });
    await flush();
    hass.connection.subs[0].callback({ label: 'x' });
    route(page, 'two/extra');
    await flush();
    expect($(page, '.body').textContent).toBe('beta:x:extra');
    route(page, 'two');
    await flush();
    expect($(page, '.body').textContent).toBe('beta:x:');
    expect(hass.connection.subs).toHaveLength(1);
    expect(hass.connection.subs[0].ended).toBe(false);
  });
});
