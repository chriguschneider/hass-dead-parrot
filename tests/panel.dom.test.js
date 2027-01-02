// @vitest-environment jsdom
// The page in the sidebar in a DOM: head, status field, empty tab, subscription.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PANEL_TAG, SUBSCRIBE, showsMenu } from '../custom_components/dead_parrot/frontend/panel/dead-parrot-panel.js';
import { TABS, tabFor, tabOfPath } from '../custom_components/dead_parrot/frontend/panel/tabs.js';
import { language } from '../custom_components/dead_parrot/frontend/panel/texts.js';
import { SYMBOLS, TONES } from '../custom_components/dead_parrot/frontend/panel/ui.js';
import { forget } from '../custom_components/dead_parrot/frontend/panel/state.js';

const FIRST = TABS[0];

/** A connection that records every subscription and hands out its callback. */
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

function makeHass({ language: lang = 'en', admin = true, dark = false, docked = 'docked', kiosk = false, connection } = {}) {
  return {
    user: { is_admin: admin },
    locale: { language: lang },
    language: lang,
    themes: { darkMode: dark },
    dockedSidebar: docked,
    kioskMode: kiosk,
    connection: connection ?? makeConnection(),
  };
}

function mount(hass, { narrow = false, path = '/today' } = {}) {
  const page = document.createElement(PANEL_TAG);
  page.hass = hass;
  page.narrow = narrow;
  page.route = { prefix: '/dead_parrot', path };
  document.body.append(page);
  return page;
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
const $ = (page, selector) => page.shadowRoot.querySelector(selector);
const $$ = (page, selector) => [...page.shadowRoot.querySelectorAll(selector)];

const content = (over = {}) => ({
  state: 'problems',
  tone: 'problem',
  title: '1 device needs you now',
  subtitle: 'You can look at 2 more today.',
  needs_you: 3,
  link: null,
  blocks: {},
  ...over,
});

afterEach(() => {
  document.body.replaceChildren();
  history.replaceState(null, '', '/');
  // The last content outlives the element; each test starts without it.
  forget();
});

describe('status field', () => {
  it('shows title and subtitle, the title as the h1', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback(content());
    expect($(page, 'h1').textContent).toBe('1 device needs you now');
    expect($(page, '.status p').textContent).toBe('You can look at 2 more today.');
  });

  it('writes a name with <b> as text', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback(content({ title: '<b>Garden sensor</b> is offline', subtitle: '<img src=x>' }));
    expect($(page, 'h1').textContent).toBe('<b>Garden sensor</b> is offline');
    expect($(page, 'b')).toBeNull();
    expect($(page, 'main img')).toBeNull();
  });

  it('replaces the first content by a second', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    const { callback } = hass.connection.subs[0];
    callback(content());
    callback(content({ tone: 'ok', title: 'Everything is fine', subtitle: '12 devices checked.' }));
    expect($$(page, '.status')).toHaveLength(1);
    expect($$(page, 'h1').map((h) => h.textContent)).toEqual(['Everything is fine']);
  });

  it.each(TONES)('gives the tone %s its class and its mark', async (tone) => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback(content({ tone }));
    const status = $(page, '.status');
    expect(status.classList.contains(tone)).toBe(true);
    const mark = status.querySelector('.mark');
    expect(mark.classList.contains(tone)).toBe(true);
    expect(mark.querySelector('path').getAttribute('d')).toBe(SYMBOLS[tone]);
  });

  it('draws a tone it does not know as not known', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback(content({ tone: 'green' }));
    expect($(page, '.status').className).toBe('status all unknown');
    expect($(page, '.mark path').getAttribute('d')).toBe(SYMBOLS.unknown);
  });
});

describe('subscription', () => {
  it('asks for the tab by its key and the language', async () => {
    const hass = makeHass();
    mount(hass);
    await flush();
    expect(hass.connection.subs.map((s) => s.msg)).toEqual([{ type: SUBSCRIBE, tab: 'overview', language: 'en' }]);
  });

  it('ends with the element, and a new element starts one', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    page.remove();
    await flush();
    expect(hass.connection.subs[0].ended).toBe(true);
    mount(hass);
    await flush();
    expect(hass.connection.subs).toHaveLength(2);
    expect(hass.connection.subs[1].ended).toBe(false);
  });

  it('does not subscribe again for a new hass object', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    page.hass = { ...hass };
    page.hass = { ...hass };
    await flush();
    expect(hass.connection.subs).toHaveLength(1);
  });

  it('subscribes anew when the language changes', async () => {
    const connection = makeConnection();
    const page = mount(makeHass({ connection }));
    await flush();
    page.hass = makeHass({ connection, language: 'de-CH' });
    await flush();
    expect(connection.subs[0].ended).toBe(true);
    expect(connection.subs[1].msg.language).toBe('de');
  });

  it('subscribes for a user who is no administrator and lets the server decide', async () => {
    const hass = makeHass({ admin: false });
    mount(hass);
    await flush();
    expect(hass.connection.subs).toHaveLength(1);
    expect(hass.connection.subs[0].msg.tab).toBe('overview');
  });

  it('says the page is not shared when the server answers unauthorized', async () => {
    const connection = {
      subscribeMessage: vi.fn(async () => {
        throw { code: 'unauthorized', message: 'Not allowed to see Dead Parrot' };
      }),
    };
    const page = mount(makeHass({ admin: false, language: 'de', connection }));
    await flush();
    expect($(page, 'main').textContent).toBe('Diese Seite ist für dich nicht freigegeben.');
    expect($(page, 'main img.logo')).not.toBeNull();
    expect($(page, 'nav.tabs')).toBeNull();
    page.hass = makeHass({ admin: false, language: 'en', connection });
    await flush();
    expect($(page, 'main').textContent).toBe('This page is not shared with you.');
  });
});

describe('language', () => {
  it('is German for de-CH and English for fr', () => {
    expect(language('de-CH')).toBe('de');
    expect(language('de')).toBe('de');
    expect(language('fr')).toBe('en');
    expect(language('dev')).toBe('en');
    expect(language(undefined)).toBe('en');
  });

  it('labels the head and the empty tab', async () => {
    const de = makeHass({ language: 'de-CH' });
    const page = mount(de, { narrow: true });
    await flush();
    de.connection.subs[0].callback(content({ state: 'not_loaded', tone: 'unknown', link: '/config/integrations/integration/dead_parrot' }));
    expect($(page, 'header button').getAttribute('aria-label')).toBe('Menü');
    expect($(page, '.empty a').textContent).toBe('Dead Parrot in Home Assistant öffnen');

    const fr = makeHass({ language: 'fr' });
    const other = mount(fr, { narrow: true });
    await flush();
    fr.connection.subs[0].callback(content({ state: 'empty', tone: 'unknown', link: '/config/integrations/dashboard' }));
    expect($(other, 'header button').getAttribute('aria-label')).toBe('Menu');
    expect($(other, '.empty a').textContent).toBe('Open Devices & services');
  });
});

describe('address', () => {
  it.each(['/constructor', '/__proto__', '/toString', '', '/', '/nowhere'])(
    'opens the first tab for %j without an error',
    async (path) => {
      const hass = makeHass();
      const page = mount(hass, { path });
      await flush();
      expect(hass.connection.subs[0].msg.tab).toBe(FIRST.key);
      expect(window.location.pathname).toBe(FIRST.path);
      hass.connection.subs[0].callback(content());
      expect($(page, 'h1').textContent).toBe('1 device needs you now');
    },
  );

  it('keeps the address of a tab that is there', async () => {
    const replace = vi.spyOn(history, 'replaceState');
    mount(makeHass(), { path: '/today' });
    await flush();
    expect(replace).not.toHaveBeenCalled();
    replace.mockRestore();
  });

  it.each(['/dead_parrot', '/dead_parrot/nowhere'])('replaces %s again after a known tab in between', async (start) => {
    const replace = vi.spyOn(history, 'replaceState');
    const page = document.createElement(PANEL_TAG);
    page.hass = makeHass();
    const at = (path) => {
      history.replaceState(null, '', path);
      replace.mockClear();
      page.route = { prefix: '/dead_parrot', path: path.slice('/dead_parrot'.length) };
    };
    document.body.append(page);
    for (let round = 0; round < 2; round += 1) {
      at(start);
      expect(window.location.pathname).toBe(FIRST.path);
      expect(replace).toHaveBeenCalledTimes(1);
      // The known tab in between, and the same address once more without a loop.
      page.route = { prefix: '/dead_parrot', path: '/today' };
      expect(replace).toHaveBeenCalledTimes(1);
    }
    replace.mockRestore();
  });

  it('finds tabs only by comparing with the table', () => {
    for (const name of ['constructor', '__proto__', 'toString', 'hasOwnProperty', 'overview']) {
      expect(tabOfPath(`/dead_parrot/${name}`)).toBeNull();
    }
    expect(tabOfPath(FIRST.path)).toBe(FIRST);
    expect(tabOfPath(`${FIRST.path}/`)).toBe(FIRST);
    expect(tabFor(undefined)).toBe(FIRST);
    expect(tabFor({ toString: () => FIRST.path })).toBe(FIRST);
  });
});

describe('menu button', () => {
  it('fires hass-toggle-menu, bubbling and composed', async () => {
    const page = mount(makeHass(), { narrow: true });
    const heard = vi.fn();
    document.addEventListener('hass-toggle-menu', heard);
    $(page, 'header button').click();
    document.removeEventListener('hass-toggle-menu', heard);
    expect(heard).toHaveBeenCalledTimes(1);
    expect(heard.mock.calls[0][0].bubbles).toBe(true);
    expect(heard.mock.calls[0][0].composed).toBe(true);
  });

  it('is there when narrow or the sidebar is always hidden, otherwise not, never in kiosk mode', () => {
    expect(showsMenu(makeHass(), true)).toBe(true);
    expect(showsMenu(makeHass({ docked: 'always_hidden' }), false)).toBe(true);
    expect(showsMenu(makeHass(), false)).toBe(false);
    expect(showsMenu(makeHass({ kiosk: true }), true)).toBe(false);
    expect(showsMenu(makeHass({ kiosk: true, docked: 'always_hidden' }), false)).toBe(false);

    expect($(mount(makeHass(), { narrow: true }), 'header button')).not.toBeNull();
    expect($(mount(makeHass({ docked: 'always_hidden' })), 'header button')).not.toBeNull();
    expect($(mount(makeHass()), 'header button')).toBeNull();
    expect($(mount(makeHass({ kiosk: true }), { narrow: true }), 'header button')).toBeNull();
  });

  it('comes and goes with narrow', () => {
    const page = mount(makeHass());
    expect($(page, 'header button')).toBeNull();
    page.narrow = true;
    expect($(page, 'header button')).not.toBeNull();
    expect(page.classList.contains('narrow')).toBe(true);
    page.narrow = false;
    expect($(page, 'header button')).toBeNull();
  });
});

describe('head', () => {
  it('has the colour icon and the name, and no main button', () => {
    const page = mount(makeHass());
    const icon = $(page, 'header img');
    // Vitest inlines the file; a browser gets its address next to the module.
    expect(icon.getAttribute('src')).toMatch(/\/icon\.svg$|^data:image\/svg\+xml,/);
    expect(icon.getAttribute('width')).toBe('34');
    expect($(page, 'header .name').textContent).toBe('Dead Parrot');
    expect($(page, 'header .main')).toBeNull();
  });

  it('follows the dark mode of the theme', () => {
    const page = mount(makeHass({ dark: true }));
    expect(page.classList.contains('dark')).toBe(true);
    page.hass = makeHass({ dark: false });
    expect(page.classList.contains('dark')).toBe(false);
  });
});

describe('empty tab', () => {
  it.each([
    ['empty', '/config/integrations/dashboard', 'Open Devices & services'],
    ['not_loaded', '/config/integrations/integration/dead_parrot', 'Open Dead Parrot in Home Assistant'],
  ])('shows %s in place of the status field, with its link', async (state, link, label) => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback(content({ state, tone: 'unknown', title: 'Nothing to watch yet', subtitle: 'Soon.', link }));
    expect($(page, '.status')).toBeNull();
    expect($(page, '.empty img')).not.toBeNull();
    expect($(page, '.empty h1').textContent).toBe('Nothing to watch yet');
    expect($(page, '.empty p').textContent).toBe('Soon.');
    const button = $$(page, '.empty a');
    expect(button).toHaveLength(1);
    expect(button[0].getAttribute('href')).toBe(link);
    expect(button[0].textContent).toBe(label);

    const changed = vi.fn();
    window.addEventListener('location-changed', changed);
    button[0].click();
    window.removeEventListener('location-changed', changed);
    expect(window.location.pathname).toBe(link);
    expect(changed).toHaveBeenCalledTimes(1);
  });

  it('has no button for a link outside Home Assistant', async () => {
    const hass = makeHass();
    const page = mount(hass);
    await flush();
    hass.connection.subs[0].callback(content({ state: 'empty', tone: 'unknown', link: '//example.invalid/x' }));
    expect($(page, '.empty a')).toBeNull();
  });
});
