// @vitest-environment jsdom
// What the browser does to the page: a new element while the user has the focus,
// the Back button after the arrow of an area, and long words at 320 px.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';

const subs = [];

function makeHass(language = 'en') {
  return {
    user: { is_admin: true },
    locale: { language, time_format: '24', time_zone: 'server' },
    config: { time_zone: 'UTC' },
    language,
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    connected: true,
    connection: {
      sendMessagePromise: vi.fn(async () => ({ devices: [] })),
      subscribeMessage: vi.fn(async (callback, msg) => {
        subs.push({ callback, msg });
        return () => {};
      }),
    },
    callService: vi.fn(async () => {}),
  };
}

const SETUP = {
  messages: {
    targets: [{ target: 'notify.example_phone', name: 'Example phone', chosen: true }],
    summary_time: '08:00:00',
    urgent_breaks_through: true,
    say_when_over: false,
    language: 'auto',
  },
  groups: [],
  muted: [],
  areas: { messages: '1 phone', groups: '0 groups', muted: 'nothing' },
  needs_you: 0,
};
const TODAY = {
  state: 'empty',
  tone: 'unknown',
  title: 'New',
  subtitle: 'Nothing yet',
  link: '/config/integrations/dashboard',
  needs_you: 0,
};

async function mount(path, content, hass = makeHass()) {
  const page = document.createElement(PANEL_TAG);
  // The address first: without it the page starts at the location of the test window.
  page.route = { prefix: '/dead_parrot', path };
  page.hass = hass;
  page.narrow = false;
  document.body.append(page);
  await vi.advanceTimersByTimeAsync(0);
  subs.at(-1).callback(content);
  return page;
}

const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const keyed = (page, key) => $$(page, '[data-keep]').find((node) => node.getAttribute('data-keep') === key);

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 1, 10, 57, 30));
  subs.length = 0;
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('a new element while the focus is in the old one', () => {
  /** Like Chromium: `focusout` comes with no target while the element is removed, still connected. */
  async function rebuild(page, path, content) {
    const focused = page.shadowRoot.activeElement;
    focused.dispatchEvent(new FocusEvent('focusout', { bubbles: true, composed: true, relatedTarget: null }));
    page.remove();
    const again = await mount(path, content);
    return { again, key: focused.getAttribute('data-keep') };
  }

  it('gives the focus back to the same control in Today', async () => {
    const page = await mount('/today', TODAY);
    $(page, '.empty a').focus();
    const { again, key } = await rebuild(page, '/today', TODAY);
    expect(key).toBe('empty');
    expect(again.shadowRoot.activeElement).toBe(keyed(again, key));
  });

  it('gives the focus back to the same field in Setup', async () => {
    const page = await mount('/setup/messages', SETUP);
    const field = $$(page, 'main [data-keep]').find((node) => node.tagName === 'INPUT' || node.getAttribute('role') === 'switch');
    field.focus();
    const { again, key } = await rebuild(page, '/setup/messages', SETUP);
    expect(again.shadowRoot.activeElement).toBe(keyed(again, key));
  });

  it('still forgets the focus when the user clicks away and the element stays', async () => {
    const page = await mount('/today', TODAY);
    $(page, '.empty a').focus();
    $(page, '.empty a').blur();
    $(page, '.empty a').dispatchEvent(new FocusEvent('focusout', { bubbles: true, composed: true, relatedTarget: null }));
    await Promise.resolve();
    expect(kept.focus()).toBeNull();
  });
});

describe('Back after the arrow of an area', () => {
  it('goes back in the history when the area was opened from the page', async () => {
    history.replaceState(null, '', '/dead_parrot/setup');
    const page = await mount('/setup', SETUP);
    keyed(page, 'area:groups').click();
    expect(location.pathname).toBe('/dead_parrot/setup/groups');
    page.route = { prefix: '/dead_parrot', path: '/setup/groups' };
    const back = vi.spyOn(history, 'back').mockImplementation(() => {});
    const push = vi.spyOn(history, 'pushState');
    keyed(page, 'area-back').click();
    expect(back).toHaveBeenCalledTimes(1);
    expect(push).not.toHaveBeenCalled();
  });

  it('replaces the address when the area was opened by its address', async () => {
    history.replaceState(null, '', '/dead_parrot/setup/groups');
    const before = history.length;
    const page = await mount('/setup/groups', SETUP);
    const back = vi.spyOn(history, 'back').mockImplementation(() => {});
    keyed(page, 'area-back').click();
    expect(back).not.toHaveBeenCalled();
    expect(location.pathname).toBe('/dead_parrot/setup');
    expect(history.length).toBe(before);
  });

  it('never leaves an entry of the area behind the page', async () => {
    history.replaceState(null, '', '/dead_parrot/setup/muted');
    const page = await mount('/setup/muted', SETUP);
    keyed(page, 'area-back').click();
    // Opened by address, left with the arrow, opened again from the page, left again.
    page.route = { prefix: '/dead_parrot', path: '/setup' };
    keyed(page, 'area:muted').click();
    page.route = { prefix: '/dead_parrot', path: '/setup/muted' };
    const back = vi.spyOn(history, 'back').mockImplementation(() => {});
    keyed(page, 'area-back').click();
    expect(back).toHaveBeenCalledTimes(1);
  });
});

describe('long words', () => {
  it('break only when they do not fit, and hyphenate in the language of the page', () => {
    const rule = (selector) => STYLE.split('}').find((part) => part.includes(selector));
    for (const selector of ['.here h2', '.room .n span:first-child']) {
      const found = rule(selector);
      expect(found).toContain('overflow-wrap:break-word');
      expect(found).toContain('hyphens:auto');
      expect(found).toContain('min-width:0');
      expect(found).not.toContain('anywhere');
    }
    expect(STYLE).toMatch(/\.here\{[^}]*min-width:0/);
  });

  it('tells the browser the language', async () => {
    const page = await mount('/today', TODAY, makeHass('de'));
    expect(page.lang).toBe('de');
  });
});
