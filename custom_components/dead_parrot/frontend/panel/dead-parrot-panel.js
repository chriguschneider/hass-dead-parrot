// The page of Dead Parrot in the sidebar (ADR-0014): frame, tab and
// subscription. Plain ES module, no build step, no `ha-*` element, and no
// top-level await: Home Assistant creates the element as soon as this module
// has loaded. It decides nothing; what a tab says comes from Python.
import { BASE, available, knownPath, partOfPath, tabFor, tabsFor } from './tabs.js';
import { labels, languageOf } from './texts.js';
import * as kept from './state.js';
import { internal } from './overview.js';
import { SYMBOLS, el, emptyTab, failed, failedLine, loadingShapes, logo, navigate, reasonOf, staleBox, staleNotice, symbol, tabBar, text } from './ui.js';

export const PANEL_TAG = 'dead-parrot-panel';
export const SUBSCRIBE = 'dead_parrot/subscribe';
export const TITLE = 'Dead Parrot';
// Loading: nothing for this long, then the grey shapes.
export const SHAPES_AFTER = 1000;

// The page style of docs/adr/0014-page-draft.html, with `.dp` as `:host`, and
// `--page-width` for the width rule of the shared design.
export const STYLE = `
:host{--page-width:1240px;--accent:var(--ha-family-accent,#44739e);--accent-text:var(--ha-family-accent-text,#44739e);--accent-soft:rgba(68,115,158,.15);--primary-color:var(--accent);
--ok:#44739e;--ok-soft:rgba(132,209,253,.27);--notice:#ff9800;--notice-soft:rgba(255,152,0,.2);--problem:#db4437;--problem-soft:rgba(219,68,55,.17);--danger:#c62828;
--soft:rgba(0,0,0,.065);--soft-strong:rgba(0,0,0,.13);--field-line:rgba(0,0,0,.5);--s1:4px;--s2:8px;--s3:16px;--s4:24px;--part:8px;--box:16px;--tap:44px;--on-accent:#fff;
--hatch:repeating-linear-gradient(135deg,var(--soft-strong) 0 2px,transparent 2px 8px);
display:block;height:calc(100vh - var(--safe-area-inset-top,0px) - var(--safe-area-inset-bottom,0px));height:calc(100dvh - var(--safe-area-inset-top,0px) - var(--safe-area-inset-bottom,0px));overflow:hidden;box-sizing:border-box;font-size:15px;line-height:1.4;color:var(--primary-text-color);background:var(--primary-background-color);accent-color:var(--accent)}
:host(.dark){--accent-text:var(--ha-family-accent-text,#84d1fd);--accent-soft:rgba(132,209,253,.17);--soft:rgba(255,255,255,.1);--soft-strong:rgba(255,255,255,.2);--field-line:rgba(255,255,255,.5)}
*{box-sizing:border-box}
/* The page is as high as the screen and only this scrolls. It is as wide as the page, so the scrollbar stands at the edge of the window; head and content sit in the column inside it. */
.scroll{display:flex;flex-direction:column;height:100%;overflow-x:hidden;overflow-y:auto;overscroll-behavior:contain}
[hidden]{display:none!important}
h1,h2,h3,p,ul{margin:0;padding:0;font-size:inherit;font-weight:400}
h1,h2{font-size:18px;font-weight:600;line-height:1.3}
h3,strong{font-weight:600}
small{display:block;color:var(--secondary-text-color);font-size:13px}
svg{display:block;flex:none;fill:currentColor}
button,select,input{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--accent-text);outline-offset:2px}
[disabled],.switch[aria-disabled=true],.choice [aria-disabled=true]{opacity:.45;cursor:default}
/* pressing */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:8px 16px;border:0;border-radius:99px;background:var(--soft);color:inherit;text-decoration:none;white-space:nowrap;cursor:pointer}
.main{background:var(--accent);color:#fff;font-weight:600}
.danger{background:var(--danger);color:#fff;font-weight:600}
.plain{background:none;color:var(--accent-text);font-weight:600}
.icon{width:44px;padding:0;background:none}
.busy{width:16px;height:16px;border-radius:50%;border:2px solid currentColor;border-right-color:transparent;animation:dp-turn 1s linear infinite}
.saved{display:flex;align-items:center;gap:4px;font-size:13px;color:var(--secondary-text-color)}
.switch{flex:none;position:relative;width:44px;height:44px;padding:0;border:0;background:none;cursor:pointer}
.switch::before{content:"";position:absolute;inset:9px 0;border:2px solid var(--field-line);border-radius:99px}
.switch::after{content:"";position:absolute;left:6px;top:15px;width:14px;height:14px;border-radius:50%;background:var(--field-line)}
.switch[aria-checked=true]::before{background:var(--accent);border-color:var(--accent)}
.switch[aria-checked=true]::after{left:22px;top:13px;width:18px;height:18px;background:#fff}
.choice{display:inline-flex;max-width:100%;gap:2px;padding:0 4px;border-radius:99px;background:linear-gradient(var(--soft),var(--soft))}
.choice button{position:relative;min-height:44px;padding:0 16px;border:0;background:none;cursor:pointer;z-index:0}
.choice button::before{content:"";position:absolute;inset:4px 0;border-radius:99px;z-index:-1}
.choice [aria-checked=true]{color:#fff;font-weight:600}
.choice [aria-checked=true]::before{background:var(--accent)}
a.dev{display:block;min-height:44px;padding:4px 0;color:var(--accent-text);overflow-wrap:anywhere}
a.dev small{display:inline-block;width:100%}
a.more{display:inline-flex;align-items:center;min-height:44px;padding:0 8px;color:var(--accent-text)}
/* head and tabs */
/* One variable for the edge of head and content: on a wide screen both stand in the middle. */
header,main{width:100%;max-width:var(--page-width);margin-inline:auto}
header{position:sticky;top:0;z-index:2;background:var(--primary-background-color);display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:12px 16px}
.name{display:flex;align-items:center;gap:8px}
:host(.narrow) header{gap:4px;padding:8px 12px 8px 4px}
.tabs{display:flex;gap:2px;padding:4px;border-radius:99px;background:var(--soft)}
.tabs a{display:flex;align-items:center;gap:8px;min-height:44px;padding:0 16px;border-radius:99px;color:inherit;text-decoration:none}
.tabs a[aria-selected=true]{background:var(--accent);color:#fff;font-weight:600}
.count{display:inline-grid;place-items:center;min-width:18px;height:18px;padding:0 5px;border-radius:99px;background:var(--notice);color:#212121;font-size:12px;font-weight:600;line-height:1;font-variant-numeric:tabular-nums}
:host(.narrow) .tabs{position:sticky;bottom:0;z-index:1;gap:0;padding:8px 4px;border-radius:0;border-top:1px solid var(--divider-color);background:var(--card-background-color)}
:host(.narrow) .tabs a{position:relative;flex:1 1 0;min-width:0;flex-direction:column;justify-content:center;gap:0;padding:0;text-align:center;overflow-wrap:anywhere;font-size:12px;color:var(--secondary-text-color)}
:host(.narrow) .tabs i{padding:4px 16px;border-radius:99px}
:host(.narrow) .tabs a[aria-selected=true]{background:none;color:var(--accent-text)}
:host(.narrow) .tabs a[aria-selected=true] i{background:var(--accent-soft)}
:host(.narrow) .tabs .count{position:absolute;top:-2px;left:calc(50% + 6px)}
main{flex:1;width:100%;padding:4px 16px 24px}
:host(.narrow) main{padding:4px 12px 24px}
.cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;align-items:start}
.cols>.all{grid-column:1/-1}
:host(.narrow) .cols{grid-template-columns:minmax(0,1fr);gap:12px}
/* states */
.status{display:flex;flex-wrap:wrap;align-items:center;gap:16px;padding:16px;border-radius:16px;background:var(--soft)}
.status>div{flex:1;min-width:180px}
.status.ok{background:var(--ok-soft)}.status.notice{background:var(--notice-soft)}.status.problem{background:var(--problem-soft)}
.mark{flex:none;display:grid;place-items:center;width:38px;height:38px;border-radius:50%}
.mark.little{width:20px;height:20px}
.mark.ok{background:var(--ok);color:#fff}.mark.notice{background:var(--notice);color:#212121}.mark.problem{background:var(--problem);color:#fff}
.mark.unknown{border:2px dashed var(--secondary-text-color)}
.loading{min-height:15px;border-radius:8px;background:var(--soft);animation:dp-breathe 1.6s ease-in-out infinite alternate}
.empty{display:grid;justify-items:center;gap:8px;padding:48px 16px;text-align:center}
.empty .btn{white-space:normal;max-width:100%}
@keyframes dp-turn{to{transform:rotate(1turn)}}@keyframes dp-breathe{to{opacity:.4}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
/* expressions and the deadly joke (shared design a73b3e5) */
.quip{color:var(--secondary-text-color);font-weight:400}
li>.quip{display:block;overflow-wrap:anywhere}
.joke{flex:none;width:36px;height:36px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round;overflow:visible}
.joke .censored{stroke-width:2.8;stroke-linecap:butt;stroke-dasharray:11;stroke-dashoffset:11;transition:stroke-dashoffset .35s}
.joke :is(.grin,.straight){transition:opacity .2s}
.joke .straight,.joke[data-state=locked] .grin{opacity:0}
.joke[data-state=locked] .straight{opacity:1}
.joke[data-state=locked] .censored{stroke-dashoffset:0}
.joke[data-state=laughing]{animation:laugh .11s 7 alternate}
@keyframes laugh{from{transform:rotate(-7deg)}to{transform:rotate(7deg) translateY(-2px)}}
/* boxes and rows */
.box{min-width:0;padding:16px;border:1px solid var(--divider-color);border-radius:16px;background:var(--card-background-color)}
.box h2{display:flex;justify-content:space-between;gap:8px;margin-bottom:8px}
.box h2 span{font-variant-numeric:tabular-nums}
.box h3{padding:8px 0 0}
.row{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;width:100%;min-height:44px;padding:8px 0;border:0;border-top:1px solid var(--divider-color);background:none;color:inherit;text-align:start;text-decoration:none}
h2+.row,h3+.row,.box>.row:first-child{border-top:0}
button.row,a.row{flex-wrap:nowrap;cursor:pointer}
.row>.t{flex:1;min-width:130px;overflow-wrap:anywhere}
.row>.sym{flex:none;color:var(--secondary-text-color)}
.round{flex:none;display:grid;place-items:center;width:36px;height:36px;border-radius:50%;background:var(--soft)}
.acts{display:flex;flex-wrap:wrap;gap:8px;margin-left:auto}
.row.done>.t,.row.done>.mark,.row.done>.sym{opacity:.6}
.more-in{flex-basis:100%;min-width:0;padding:8px 16px;border-radius:8px;background:var(--soft)}
.more-in .btn{white-space:normal}
.ask{display:grid;gap:8px;flex-basis:100%;padding:16px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color)}
.ask .acts{margin:8px 0 0}
ul{list-style:none}
.bars{display:flex;align-items:flex-end;gap:2px;height:84px;margin-top:8px;border-bottom:1px solid var(--field-line)}
.bars div{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;font-size:13px;color:var(--secondary-text-color)}
.bars u{width:100%;background:var(--problem);border-radius:4px 4px 0 0}
.bars u.unknown{height:60px;border-radius:0;background:var(--hatch)}
.axis{display:flex;justify-content:space-between;font-size:12px;color:var(--secondary-text-color)}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--secondary-text-color)}
.legend span{display:inline-flex;align-items:center;gap:8px}
/* house */
.floor{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(140px,calc(50% - 4px)),1fr));grid-auto-flow:row dense;gap:8px}
.room{display:flex;flex-direction:column;align-items:stretch;justify-content:flex-start;text-align:start;min-height:76px;padding:8px 12px;border:1px solid var(--divider-color);border-radius:8px;background:none;cursor:pointer}
.room.problem{background:var(--problem-soft);border-color:transparent}.room.notice{background:var(--notice-soft);border-color:transparent}
.room.unknown{background:var(--hatch)}
.room.unknown .n,.room.unknown small{align-self:flex-start;padding:0 4px;margin-left:-4px;border-radius:4px;background:var(--card-background-color)}
.room[aria-expanded=true]{border:2px solid var(--accent-text);padding:7px 11px}
.room .n{display:flex;justify-content:space-between;gap:8px;font-weight:600}
/* Long words: hyphenated in the language of the page where the browser can, broken only when nothing else fits. */
.room .n span:first-child,.here h2{min-width:0;overflow-wrap:break-word;hyphens:auto}
.room .n span+span{flex:none;font-weight:400}
.sq{display:flex;flex-wrap:wrap;gap:4px;margin-top:8px}
.sq i,.legend i{flex:none;width:14px;height:14px;border-radius:4px;background:var(--soft-strong)}
i.problem{background:var(--problem)}i.notice{background:var(--notice)}i.know{background:var(--secondary-text-color)}
i.unknown{background:none;border:2px dashed var(--secondary-text-color)}
i.hatch{background:var(--hatch);outline:1px solid var(--divider-color)}
.here{grid-column:1/-1;min-width:0;padding:16px;border-radius:8px;background:var(--soft)}
.gap{display:grid;gap:16px}:host(.narrow) .gap{gap:12px}
/* setup */
.row>.line{flex-basis:100%}
.field{display:grid;gap:4px;padding:8px 0}
.field>span{font-weight:600}
.field input,.field select,.time{width:100%;min-height:44px;padding:0 12px;border:1px solid var(--field-line);border-radius:8px;background:var(--card-background-color)}
.time{width:auto}
.field [aria-invalid=true]{border:2px solid var(--problem)}
.error{display:flex;align-items:center;gap:8px;font-size:13px}
.check{display:flex;align-items:center;gap:12px;min-height:44px}
.check input{flex:none;width:24px;height:24px;margin:0}
.pick{max-height:280px;overflow:auto;padding:0 12px;border:1px solid var(--field-line);border-radius:8px;background:var(--card-background-color)}
.way-back{display:flex;align-items:center;gap:12px;min-height:44px}
.way-back h1{flex:1;min-width:0}
.way-back .icon{flex:none;border-radius:50%;background:var(--soft)}
/* Settings, unchanged from design.css (the shared design) */
.setting{flex-wrap:wrap}
.row.setting>.t{flex:1 1 150px}
.setting:has(>.control>.switch:only-child){flex-wrap:nowrap}
.setting>.control{margin-left:auto;max-width:100%;display:flex;align-items:center;gap:var(--s2)}
.stepper{display:inline-flex;align-items:center;gap:var(--s1)}
.stepper .value{min-width:64px;text-align:center;font-weight:600}
.select{position:relative;display:inline-flex;align-items:center;max-width:100%;border-radius:99px;background:var(--soft)}
.select select{appearance:none;font:inherit;color:inherit;min-height:var(--tap);max-width:100%;padding:0 40px 0 16px;border:0;border-radius:99px;background:none}
.select option{background:var(--card-background-color)}
.select .symbol{position:absolute;right:12px;pointer-events:none}
.row.pale>:not(.btn,.acts){opacity:.6}
/* A round letter for a person (.person of design.css); --person is set per person. */
.person{flex:none;display:grid;place-items:center;width:32px;height:32px;border-radius:50%;color:#fff;font-size:15px;font-weight:600;background:var(--person)}
.always{flex:none;color:var(--secondary-text-color)}
/* Wizard, unchanged from design.css (the shared design) */
.steps{display:flex;margin:0;padding:0;list-style:none}
.steps li{flex:1;min-width:0;position:relative}
.steps li+li::before{content:"";position:absolute;top:21px;right:calc(50% + 20px);left:calc(-50% + 20px);height:2px;background:var(--soft-strong)}
.steps li:is(.done,.left-out,[aria-current="step"])::before{background:var(--accent-text)}
.steps li>*{display:grid;justify-items:center;align-content:start;gap:2px;width:100%;min-height:var(--tap);padding:6px 2px 0;text-align:center;font-size:13px;line-height:1.3;color:var(--secondary-text-color);overflow-wrap:anywhere;border:0;background:none}
.steps button{cursor:pointer}
.steps i{display:grid;place-items:center;width:32px;height:32px;border-radius:50%;background:var(--soft);font-style:normal;font-size:15px;font-weight:600;font-variant-numeric:tabular-nums}
.steps .done i{background:var(--ok-soft);color:var(--primary-text-color)}
.steps .left-out i{background:none;border:2px dashed var(--secondary-text-color)}
.steps [aria-current="step"]>*{color:inherit;font-weight:600}
.steps [aria-current="step"] i{background:var(--accent);color:var(--on-accent)}
:host(.narrow) .steps b{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.steps b{font-weight:inherit}
.ways{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:var(--s2) var(--s3)}
`;

/** The menu button is there when narrow or the sidebar is always hidden, never in kiosk mode. */
export function showsMenu(hass, narrow) {
  if (hass?.kioskMode) return false;
  return Boolean(narrow) || hass?.dockedSidebar === 'always_hidden';
}

/** The address the page is at, from the route Home Assistant gives it. */
function pathOf(route) {
  if (route && typeof route.prefix === 'string') return `${route.prefix}${route.path ?? ''}`;
  return window.location.pathname;
}

class DeadParrotPanel extends HTMLElement {
  constructor() {
    super();
    this._hass = null;
    this._narrow = false;
    this._route = null;
    this._connected = false;
    this._sub = null;
    this._drawn = null;
    this._replaced = null;
    // The address of the settings tab that was left for somebody who only reads.
    this._kicked = null;
    this._slow = false;
    this._slowTimer = null;
    // Set once the kept position was given back to a new element.
    this._placed = false;
    // Set when state.js changed: the body is drawn anew with the same content.
    this._dirty = false;
    // Content that came while a select was open, drawn when it is closed.
    this._held = null;
    this._unlisten = null;
    this._nav = null;
    this._drawing = false;
    this._pressing = false;
    this._onScroll = () => kept.keepScroll(this._scroll.scrollTop);
    const root = this.attachShadow({ mode: 'open' });
    const style = document.createElement('style');
    style.textContent = STYLE;
    this._header = document.createElement('header');
    this._main = el('main', { attrs: { id: 'tab' } });
    this._scroll = el('div', { cls: 'scroll' }, this._header, this._main);
    this._scroll.addEventListener('scroll', this._onScroll, { passive: true });
    root.append(style, this._scroll);
    root.addEventListener('focusin', (event) => {
      kept.keepFocus(event.composedPath()[0]?.closest?.('[data-keep]')?.getAttribute('data-keep'));
    });
    root.addEventListener('focusout', (event) => {
      // A control that is drawn anew loses the focus without the user moving it.
      if (this._drawing) return;
      const moved = event.relatedTarget !== null || event.composedPath()[0]?.isConnected;
      if (moved && !root.contains(event.relatedTarget)) {
        if (event.relatedTarget !== null) kept.keepFocus(null);
        else {
          // Chromium also sends it, without a target, while Home Assistant removes the
          // whole element (the number in the sidebar changed): after that turn it is gone.
          queueMicrotask(() => {
            if (this.isConnected && !this._drawing && !root.activeElement) kept.keepFocus(null);
          });
        }
      }
      // Into another field of a form, or onto something that is being pressed (its
      // `click` comes after this): nothing is drawn yet.
      const next = event.relatedTarget;
      if (next?.tagName === 'SELECT' || next?.hasAttribute?.('data-hold') || this._pressing) return;
      this._flush();
    });
    // `focusout` comes between `mousedown` and `click`: drawing anew there would
    // remove the button before the click reaches it.
    root.addEventListener('mousedown', () => {
      this._pressing = true;
    });
    const released = () => {
      if (!this._pressing) return;
      this._pressing = false;
      this._flush();
    };
    // After the handler of the click, which bubbles to here last.
    root.addEventListener('click', released);
    // The press ended somewhere else: no click will come.
    this._onUp = () => setTimeout(released, 0);
    // A choice is made: the select is closed, what was held can be drawn.
    root.addEventListener('change', (event) => {
      if (event.target?.tagName === 'SELECT') this._flush();
    });
  }

  /** A select is open, or a field of a form is being filled in (`data-hold`): drawing anew would take it away. */
  _selectHasFocus() {
    const active = this.shadowRoot.activeElement;
    return this._main.contains(active) && (active?.tagName === 'SELECT' || active?.hasAttribute('data-hold'));
  }

  /** Draw the content held while a select was open. */
  _flush() {
    const held = this._held;
    if (!held) return;
    this._held = null;
    // The focus has not left yet at `focusout`: the next turn is after it.
    // A field of a form that has it now (a pressed checkbox) keeps holding.
    Promise.resolve().then(() => {
      if (this._selectHasFocus()) this._held = held;
      else held(true);
    });
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  get hass() {
    return this._hass;
  }

  set narrow(narrow) {
    this._narrow = Boolean(narrow);
    this._update();
  }

  get narrow() {
    return this._narrow;
  }

  set route(route) {
    this._route = route;
    this._update();
  }

  get route() {
    return this._route;
  }

  // Home Assistant sets it; nothing in it is used yet.
  set panel(panel) {
    this._panel = panel;
  }

  get panel() {
    return this._panel;
  }

  connectedCallback() {
    this._connected = true;
    document.addEventListener('mouseup', this._onUp);
    kept.attach();
    this._unlisten?.();
    this._unlisten = kept.listen(() => {
      this._dirty = true;
      this._update();
    });
    this._update();
  }

  disconnectedCallback() {
    this._connected = false;
    document.removeEventListener('mouseup', this._onUp);
    this._unlisten?.();
    this._unlisten = null;
    this._unsubscribe();
    kept.detach();
  }

  _update() {
    const hass = this._hass;
    const path = pathOf(this._route);
    let tab = tabFor(path);
    // Without or with an unknown path (or an unknown second part): the tab's
    // own address, in the browser too.
    if (knownPath(path)) {
      // A known address: the next unknown path is replaced again, also the same one.
      this._replaced = null;
    } else if (this._connected && path.startsWith(BASE) && this._replaced !== path) {
      this._replaced = path;
      navigate(tab.path, { replace: true });
    }
    const admin = Boolean(hass?.user?.is_admin);
    // Somebody who is no administrator only reads: no settings tab, its address leads to the first tab.
    const away = Boolean(hass) && !admin && Boolean(tab.adminOnly) && tabsFor(false).length > 0;
    if (away) {
      tab = tabsFor(false)[0];
      if (this._connected && this._kicked !== path) {
        this._kicked = path;
        navigate(tab.path, { replace: true });
      }
    }
    const lang = languageOf(hass);
    // Only a false `connected` is a lost connection; without it nothing is known.
    if (hass?.connected === false && kept.lostAt() === null) kept.keepLostAt(Date.now());
    // Everybody subscribes and the server decides who may see what.
    if (this._connected && hass) this._subscribe(tab.key, lang);
    else this._unsubscribe();
    this._draw(tab, lang, admin, !away && knownPath(path) ? partOfPath(path) : null);
  }

  _subscribe(key, lang) {
    if (this._sub && this._sub.key === key && this._sub.lang === lang) return;
    this._unsubscribe();
    const sub = { key, lang, error: null, denied: false, unsub: null };
    this._sub = sub;
    if (kept.contentOf(key) === null) this._startSlow();
    const onContent = (content, force = false) => {
      if (this._sub !== sub) return;
      // The server has dropped this reader. The frontend library ignores an error
      // on a subscription that has answered, so it says so as content. Nothing of
      // what was read stays, and asking again tells why.
      if (content?.state === 'revoked') {
        kept.forgetContents();
        this._held = null;
        this._again();
        return;
      }
      // Drawing anew would close a select the user has open: the content waits
      // until the choice is made or the select loses the focus.
      if (!force && this._selectHasFocus()) {
        this._held = (now) => onContent(content, now);
        return;
      }
      kept.keepContent(key, content);
      sub.error = null;
      // The first content after the connection is back ends the old data.
      if (this._hass?.connected !== false) kept.keepLostAt(null);
      this._stopSlow();
      this._update();
    };
    try {
      sub.unsub = Promise.resolve(
        this._hass.connection.subscribeMessage(onContent, { type: SUBSCRIBE, tab: key, language: lang }),
      );
    } catch (error) {
      sub.unsub = Promise.reject(error);
    }
    sub.unsub.catch((error) => {
      if (this._sub !== sub) return;
      sub.error = reasonOf(error);
      // The server does not share the page with this user.
      sub.denied = error?.code === 'unauthorized';
      this._stopSlow();
      this._update();
    });
  }

  _unsubscribe() {
    this._stopSlow();
    const sub = this._sub;
    if (!sub) return;
    this._sub = null;
    sub.unsub.then((unsub) => unsub()).catch(() => {});
  }

  /** Try again: subscribe once more. */
  _again() {
    this._unsubscribe();
    this._update();
  }

  _startSlow() {
    this._stopSlow();
    this._slowTimer = setTimeout(() => {
      this._slowTimer = null;
      this._slow = true;
      this._update();
    }, SHAPES_AFTER);
  }

  _stopSlow() {
    clearTimeout(this._slowTimer);
    this._slowTimer = null;
    this._slow = false;
  }

  _draw(tab, lang, admin, part) {
    const hass = this._hass;
    const tabs = tabsFor(admin);
    const denied = this._sub?.denied === true;
    // Without a second tab there is no bar, and none for whom the page is not shared with.
    const bar = Boolean(hass) && !denied && tabs.length > 1;
    const needs = bar ? (kept.needsYou() ?? 0) : 0;
    const dark = Boolean(hass?.themes?.darkMode);
    const menu = showsMenu(hass, this._narrow);
    // What was there stays until the new content comes, in a new element too.
    const content = hass && !denied ? kept.contentOf(tab.key) : null;
    const error = this._sub?.error ?? null;
    const lostAt = kept.lostAt();
    const state = {
      tab: tab.key,
      part,
      bar: bar ? tabs.map((found) => found.key).join() : null,
      needs,
      lang,
      admin,
      denied,
      dark,
      narrow: this._narrow,
      menu,
      content,
      known: Boolean(hass),
      error,
      lostAt,
      slow: this._slow,
    };
    const drawn = this._drawn;
    const dirty = this._dirty;
    this._dirty = false;
    // What was done on a tab lasts until the tab is left.
    const moved = drawn && (drawn.tab !== state.tab || drawn.part !== state.part);
    if (drawn && drawn.tab !== state.tab) kept.leave();
    if (moved) {
      // A new tab or part starts at the top.
      kept.keepScroll(0);
      this._scroll.scrollTop = 0;
    }
    if (!dirty && drawn && Object.keys(state).every((k) => drawn[k] === state[k])) {
      this._giveBack(content !== null);
      return;
    }
    this._drawn = state;
    // `hyphens:auto` needs the language of the text.
    this.lang = lang;
    this.classList.toggle('dark', dark);
    this.classList.toggle('narrow', this._narrow);
    // Chromium sends `focusout` while it removes the focused element, when it is
    // still connected and `relatedTarget` is null: that is not the user leaving.
    this._drawing = true;
    try {
      if (!drawn || drawn.lang !== lang || drawn.menu !== menu) this._drawHead(lang, menu);
      // The bar sits in the head or after the content, so it follows both.
      this._drawBar(bar ? tabs : null, tab, lang, needs);
      // Dark mode, width, the menu button and the bar change only the head and the style.
      const outside = ['dark', 'narrow', 'menu', 'bar', 'needs'];
      if (dirty || !drawn || Object.keys(state).some((k) => !outside.includes(k) && drawn[k] !== state[k])) {
        this._main.replaceChildren(...this._body(tab, state));
      }
    } finally {
      this._drawing = false;
    }
    this._giveBack(content !== null);
  }

  /** Focus and position as they were, also in a new element. */
  _giveBack(hasContent) {
    if (!this.isConnected) return;
    const key = kept.focus();
    const root = this.shadowRoot;
    if (key && !root.activeElement) {
      const found = [...root.querySelectorAll('[data-keep]')].find((node) => node.getAttribute('data-keep') === key);
      found?.focus({ preventScroll: true });
    }
    if (!this._placed && hasContent) {
      this._placed = true;
      const top = kept.scroll();
      if (top > 0) this._scroll.scrollTo({ top, behavior: 'instant' });
    }
  }

  /** The tab bar: in the head when wide, after the content when narrow; none with one tab. */
  _drawBar(tabs, tab, lang, needs) {
    const root = this.shadowRoot;
    const focused = this._nav?.contains(root.activeElement) ? root.activeElement.getAttribute('data-keep') : null;
    this._nav?.remove();
    this._nav = null;
    this._main.removeAttribute('role');
    this._main.removeAttribute('aria-labelledby');
    if (!tabs) return;
    this._nav = tabBar({
      tabs,
      active: tab,
      lang,
      count: needs,
      narrow: this._narrow,
      label: TITLE,
      onGo: (found) => navigate(found.path),
    });
    this._main.setAttribute('role', 'tabpanel');
    this._main.setAttribute('aria-labelledby', `tab-${tab.key}`);
    if (this._narrow) this._scroll.append(this._nav);
    else this._header.append(this._nav);
    if (focused) {
      [...this._nav.querySelectorAll('[data-keep]')]
        .find((node) => node.getAttribute('data-keep') === focused)
        ?.focus({ preventScroll: true });
    }
  }

  _drawHead(lang, menu) {
    const button = menu
      ? el(
          'button',
          {
            cls: 'btn icon',
            attrs: { type: 'button', 'aria-label': labels(lang).menu, title: labels(lang).menu, 'data-keep': 'menu' },
          },
          symbol(SYMBOLS.menu, 24),
        )
      : null;
    button?.addEventListener('click', () => {
      button.dispatchEvent(new CustomEvent('hass-toggle-menu', { bubbles: true, composed: true, detail: {} }));
    });
    this._header.replaceChildren(...[button, el('div', { cls: 'name' }, logo(34), text('h2', TITLE))].filter(Boolean));
  }

  _body(tab, { lang, admin, denied, content, known, error, lostAt, slow, part }) {
    if (!known) return [];
    if (denied) return [el('div', { cls: 'empty' }, logo(72), text('p', labels(lang).notShared))];
    const again = () => this._again();
    if (content === null) {
      if (error !== null) return [failed(lang, error, again)];
      return slow ? [loadingShapes(lang)] : [];
    }
    // Every tab gets the same content while the integration is not loaded.
    if (content.state === 'not_loaded') {
      return [emptyTab(content.title, content.subtitle, labels(lang).openIntegration, admin ? internal(content.link) : null)];
    }
    const stale = lostAt === null ? null : staleNotice(lang, lostAt, this._hass);
    // Somebody who only reads has no settings tab, and no page of Home Assistant is linked for them.
    const settings = admin ? (available().find((found) => found.key === 'settings')?.path ?? null) : null;
    const first = available().find((found) => found.key === 'overview');
    const today = first ? { path: first.path, name: first.name[lang] ?? first.name.en } : null;
    const drawn = tab.render(content, lang, { stale, settings, today, part, reader: !admin, hass: () => this._hass });
    return [
      error === null ? null : failedLine(lang, error, again),
      // A tab without a status field has the words of old data above its content.
      stale && !drawn.querySelector('.status') ? staleBox(stale) : null,
      drawn,
    ].filter(Boolean);
  }
}

if (!customElements.get(PANEL_TAG)) customElements.define(PANEL_TAG, DeadParrotPanel);
