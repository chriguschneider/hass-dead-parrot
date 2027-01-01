// @vitest-environment jsdom
// The states of the page (ADR-0014 section 10): loading, old data, error, and
// what outlives the element. With a false clock.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, SHAPES_AFTER, STYLE } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import * as kept from '../custom_components/dead_parrot/frontend/panel/state.js';

/** A connection that records every subscription; `refuse` makes the next one fail. */
function makeConnection() {
  const subs = [];
  const connection = {
    subs,
    refuse: null,
    subscribeMessage: vi.fn(async (callback, msg) => {
      const sub = { callback, msg, ended: false };
      subs.push(sub);
      if (connection.refuse) {
        const error = connection.refuse;
        connection.refuse = null;
        throw error;
      }
      return () => {
        sub.ended = true;
      };
    }),
  };
  return connection;
}

function makeHass({ language = 'en', connected = true, connection, locale = {} } = {}) {
  return {
    user: { is_admin: true },
    locale: { language, time_format: '24', time_zone: 'local', ...locale },
    config: { time_zone: 'Europe/Zurich' },
    language,
    themes: { darkMode: false },
    dockedSidebar: 'docked',
    kioskMode: false,
    connected,
    connection: connection ?? makeConnection(),
  };
}

function mount(hass) {
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = false;
  page.route = { prefix: '/dead_parrot', path: '/today' };
  document.body.append(page);
  return page;
}

const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms);
const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];
const last = (hass) => hass.connection.subs.at(-1);

const content = (over = {}) => ({
  state: 'problems',
  tone: 'problem',
  title: '1 device needs you now',
  subtitle: 'You can look at 2 more today.',
  needs_you: 1,
  link: null,
  blocks: {},
  ...over,
});

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2027, 0, 1, 10, 57, 30));
});

afterEach(() => {
  document.body.replaceChildren();
  kept.forget();
  kept.clearDrafts();
  vi.useRealTimers();
});

describe('loading', () => {
  it('shows nothing for a second, then the shapes, gone with the first content', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await tick(SHAPES_AFTER - 1);
    expect($(page, 'main').children).toHaveLength(0);
    expect($(page, '[aria-busy]')).toBeNull();

    await tick(1);
    const busy = $(page, '[aria-busy="true"]');
    expect(busy).not.toBeNull();
    expect(busy.getAttribute('aria-label')).toBe('Loading');
    expect($$(page, '.loading').length).toBeGreaterThan(0);

    last(hass).callback(content());
    expect($(page, '.loading')).toBeNull();
    expect($(page, '[aria-busy]')).toBeNull();
    expect($(page, 'h1').textContent).toBe('1 device needs you now');
  });

  it('shows no shapes when there was content', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content());
    // Another language subscribes anew; what was there stays meanwhile.
    page.hass = makeHass({ connection, language: 'de' });
    await tick(SHAPES_AFTER * 5);
    expect(connection.subs).toHaveLength(2);
    expect($(page, '.loading')).toBeNull();
    expect($(page, 'h1').textContent).toBe('1 device needs you now');
  });

  it('has the shapes in German with a German label', async () => {
    const page = mount(makeHass({ language: 'de-CH' }));
    await tick(SHAPES_AFTER);
    expect($(page, '[aria-busy]').getAttribute('aria-label')).toBe('Wird geladen');
  });
});

describe('old data', () => {
  it('keeps the content, says since when as not known, and goes with the new content', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content({ tone: 'ok', title: 'Everything is fine' }));
    expect($(page, '.status').classList.contains('ok')).toBe(true);

    page.hass = makeHass({ connection, connected: false });
    const status = $(page, '.status');
    expect(status.classList.contains('ok')).toBe(false);
    expect(status.classList.contains('unknown')).toBe(true);
    expect($(page, '.status h1').textContent).toBe('No connection since 10:57');
    expect($(page, '.status p').textContent).toBe('What you see is from then.');
    expect($$(page, '.status')).toHaveLength(1);

    // Later hass objects keep the time it was lost.
    await tick(5 * 60_000);
    page.hass = makeHass({ connection, connected: false });
    expect($(page, '.status h1').textContent).toBe('No connection since 10:57');

    // Back again: the line stays until the first new content.
    page.hass = makeHass({ connection, connected: true });
    expect($(page, '.status h1').textContent).toBe('No connection since 10:57');
    connection.subs[0].callback(content({ tone: 'notice', title: 'Nothing urgent' }));
    expect($(page, '.status h1').textContent).toBe('Nothing urgent');
    expect($(page, '.status').classList.contains('notice')).toBe(true);
    expect(page.shadowRoot.textContent).not.toContain('No connection');
  });

  it('says the time as the user has set it: 12 hours, the time zone of the server', async () => {
    vi.setSystemTime(new Date(Date.UTC(2027, 0, 1, 10, 57, 30)));
    const connection = makeConnection();
    const locale = { time_format: '12', time_zone: 'server' };
    const page = mount(makeHass({ connection, locale: { ...locale } }));
    await tick();
    connection.subs[0].callback(content());
    page.hass = makeHass({ connection, connected: false, locale });
    // 10:57 UTC is 11:57 in Zurich in winter.
    expect($(page, '.status h1').textContent).toBe('No connection since 11:57 AM');
  });

  it('is in German', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection, language: 'de' }));
    await tick();
    connection.subs[0].callback(content());
    page.hass = makeHass({ connection, language: 'de', connected: false });
    expect($(page, '.status h1').textContent).toBe('Keine Verbindung seit 10:57');
    expect($(page, '.status p').textContent).toBe('Was du siehst, ist von dann.');
  });

  it('stands above the content of a tab without a status field', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(
      content({ state: 'empty', tone: 'unknown', title: 'No device yet', link: '/config/integrations/dashboard' }),
    );
    page.hass = makeHass({ connection, connected: false });
    const main = $(page, 'main');
    expect(main.firstElementChild.getAttribute('data-stale')).toBe('true');
    expect(main.firstElementChild.classList.contains('ok')).toBe(false);
    expect(main.firstElementChild.textContent).toContain('No connection since 10:57');
    expect($(page, '.empty h1').textContent).toBe('No device yet');
  });
});

describe('error', () => {
  it('shows title, reason and button, and the button subscribes once more', async () => {
    const connection = makeConnection();
    connection.refuse = { code: 'unknown_command', message: 'Unknown command.' };
    const page = mount(makeHass({ connection }));
    await tick();
    const alert = $(page, '[role="alert"]');
    expect(alert).not.toBeNull();
    expect(alert.classList.contains('problem')).toBe(true);
    expect(alert.querySelector('h1').textContent).toBe('This page cannot be loaded');
    expect(alert.querySelector('p').textContent).toBe('Unknown command.');
    expect($(page, 'header .name').textContent).toBe('Dead Parrot');
    // No shapes after a second either: the error stays.
    await tick(SHAPES_AFTER * 2);
    expect($(page, '.loading')).toBeNull();

    const button = alert.querySelector('button');
    expect(button.textContent).toBe('Try again');
    button.click();
    await tick();
    expect(connection.subscribeMessage).toHaveBeenCalledTimes(2);
    expect(connection.subs[1].msg).toEqual(connection.subs[0].msg);
    expect($(page, '[role="alert"]')).toBeNull();
    connection.subs[1].callback(content());
    expect($(page, 'h1').textContent).toBe('1 device needs you now');
  });

  it('writes a reason with <b> as text', async () => {
    const connection = makeConnection();
    connection.refuse = { message: '<b>Garden sensor</b>' };
    const page = mount(makeHass({ connection }));
    await tick();
    expect($(page, '[role="alert"] p').textContent).toBe('<b>Garden sensor</b>');
    expect($(page, 'b')).toBeNull();
  });

  it('is in German', async () => {
    const connection = makeConnection();
    connection.refuse = new Error('Nicht erlaubt');
    const page = mount(makeHass({ connection, language: 'de' }));
    await tick();
    expect($(page, '[role="alert"] h1').textContent).toBe('Diese Seite lässt sich nicht laden');
    expect($(page, '[role="alert"] p').textContent).toBe('Nicht erlaubt');
    expect($(page, '[role="alert"] button').textContent).toBe('Nochmals versuchen');
  });

  it('is one line above the content already there, with the same button', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content());
    // A new subscription for another language is refused.
    connection.refuse = { message: 'Unknown command.' };
    page.hass = makeHass({ connection, language: 'de' });
    await tick();
    const main = $(page, 'main');
    const line = main.firstElementChild;
    expect(line.getAttribute('role')).toBe('alert');
    expect(line.textContent).toContain('Diese Seite lässt sich nicht laden');
    expect(line.textContent).toContain('Unknown command.');
    expect($(page, '.status h1').textContent).toBe('1 device needs you now');
    line.querySelector('button').click();
    await tick();
    expect(connection.subscribeMessage).toHaveBeenCalledTimes(3);
  });
});

describe('what outlives the element', () => {
  it('draws the last content in a new element before the first message', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content({ title: 'Kept title' }));
    page.remove();
    await tick(kept.FORGET_AFTER - 1);
    const again = mount(makeHass({ connection }));
    expect($(again, 'h1').textContent).toBe('Kept title');
    await tick(SHAPES_AFTER * 2);
    expect($(again, '.loading')).toBeNull();
  });

  it('a new element after a change in the sidebar shows what was open, dimmed and typed', async () => {
    // Home Assistant removes the element and creates a new one with the new
    // entry of the panel, at once (ADR-0014 section 13).
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    page.panel = { title: 'Dead Parrot (1)', icon: 'dead-parrot:notice' };
    await tick();
    connection.subs[0].callback(content({ title: 'Kept title' }));
    kept.setOpen('device:garden', true);
    kept.setDimmed('device:garden', true);
    kept.setDraft('group-name', 'Garden');
    page.remove();

    const again = mount(makeHass({ connection }));
    again.panel = { title: 'Dead Parrot', icon: 'dead-parrot:ok' };
    expect($(again, 'h1').textContent).toBe('Kept title');
    expect(kept.isOpen('device:garden')).toBe(true);
    expect(kept.isDimmed('device:garden')).toBe(true);
    expect(kept.draft('group-name')).toBe('Garden');
    await tick(kept.FORGET_AFTER * 2);
    expect(kept.isOpen('device:garden')).toBe(true);
    expect(kept.isDimmed('device:garden')).toBe(true);
  });

  it('starts empty after more than 10 seconds, but text not yet saved is still there', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content({ title: 'Kept title' }));
    kept.setOpen('incident:1', true);
    kept.setDimmed('row:1', true);
    kept.setDraft('group-name', 'Garden');
    page.remove();
    await tick(kept.FORGET_AFTER + 1);
    const again = mount(makeHass({ connection }));
    expect($(again, 'main').children).toHaveLength(0);
    expect(kept.isOpen('incident:1')).toBe(false);
    expect(kept.isDimmed('row:1')).toBe(false);
    expect(kept.draft('group-name')).toBe('Garden');
  });

  it('keeps everything while an element is there', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content({ title: 'Kept title' }));
    kept.setOpen('incident:1', true);
    await tick(kept.FORGET_AFTER * 3);
    expect(kept.isOpen('incident:1')).toBe(true);
    page.remove();
    mount(makeHass({ connection }));
    await tick(kept.FORGET_AFTER * 3);
    expect(kept.contentOf('overview').title).toBe('Kept title');
  });

  it('gives the focus back, after an update and in a new element', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content({ state: 'empty', tone: 'unknown', link: '/config/integrations/dashboard' }));
    $(page, '.empty a').focus();
    expect(page.shadowRoot.activeElement).toBe($(page, '.empty a'));

    connection.subs[0].callback(content({ state: 'empty', tone: 'unknown', title: 'New', link: '/config/integrations/dashboard' }));
    expect($(page, '.empty h1').textContent).toBe('New');
    expect(page.shadowRoot.activeElement).toBe($(page, '.empty a'));

    page.remove();
    await tick();
    const again = mount(makeHass({ connection }));
    expect(again.shadowRoot.activeElement).toBe($(again, '.empty a'));
  });

  it('does not take the focus back once the user moved it away', async () => {
    const connection = makeConnection();
    const outside = document.createElement('button');
    document.body.append(outside);
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content({ state: 'empty', tone: 'unknown', link: '/config/integrations/dashboard' }));
    $(page, '.empty a').focus();
    outside.focus();
    connection.subs[0].callback(content({ state: 'empty', tone: 'unknown', title: 'New', link: '/config/integrations/dashboard' }));
    expect(document.activeElement).toBe(outside);
    expect(kept.focus()).toBeNull();
  });

  it('gives the position back in a new element, at once', async () => {
    // jsdom has no `scrollTo` on an element.
    const scrollTo = vi.fn();
    Element.prototype.scrollTo = scrollTo;
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await tick();
    connection.subs[0].callback(content());
    const scroller = page.shadowRoot.querySelector('.scroll');
    scroller.scrollTop = 480;
    scroller.dispatchEvent(new Event('scroll'));
    page.remove();
    expect(scrollTo).not.toHaveBeenCalled();

    mount(makeHass({ connection }));
    expect(scrollTo).toHaveBeenCalledTimes(1);
    expect(scrollTo).toHaveBeenCalledWith({ top: 480, behavior: 'instant' });
    delete Element.prototype.scrollTo;
  });

  it('is as high as the screen, and one element as wide as the page scrolls', () => {
    const host = STYLE.match(/:host\{[^}]*\}/)[0];
    expect(host).toContain('overflow:hidden');
    expect(host).not.toContain('min-height');
    const scroll = STYLE.match(/\.scroll\{[^}]*\}/)[0];
    expect(scroll).toContain('overflow-y:auto');
    expect(scroll).toContain('height:100%');
    expect(scroll).not.toContain('max-width');
    expect(STYLE).toMatch(/header\{position:sticky;top:0/);
    const page = mount(makeHass());
    expect(page.shadowRoot.querySelector('.scroll > header')).not.toBeNull();
    expect(page.shadowRoot.querySelector('.scroll > main')).not.toBeNull();
  });

  it('takes both safe areas off its height and pads nothing with them', () => {
    const host = STYLE.match(/:host\{[^}]*\}/)[0];
    expect(host).toContain('height:calc(100dvh - var(--safe-area-inset-top,0px) - var(--safe-area-inset-bottom,0px))');
    expect(host).toContain('height:calc(100vh - var(--safe-area-inset-top,0px) - var(--safe-area-inset-bottom,0px))');
    for (const rule of STYLE.split('}')) {
      if (/padding|margin/.test(rule)) expect(rule).not.toMatch(/safe-area-inset/);
    }
    expect(STYLE).not.toContain('env(safe-area');
  });

  it('lets the button of an empty page wrap and stay inside it', () => {
    expect(STYLE).toContain('.empty .btn{white-space:normal;max-width:100%}');
  });
});

describe('motion', () => {
  it('stops every animation and transition with prefers-reduced-motion', () => {
    expect(STYLE).toContain('@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}');
    // The shapes only breathe, they never move.
    const rule = STYLE.match(/\.loading\{[^}]*\}/)[0];
    expect(rule).not.toMatch(/transform|transition/);
  });
});
