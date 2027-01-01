// Fixed labels of the page. Sentences about devices come from Python
// (texts.py); the names of the tabs are in tabs.js. German (Swiss spelling)
// for any `de`, English for all others (ADR-0014 section 10).

const LABELS = Object.freeze({
  de: Object.freeze({
    menu: 'Menü',
    adminOnly: 'Diese Seite ist nur für Administratoren.',
    openDevices: 'Geräte & Dienste öffnen',
    openIntegration: 'Dead Parrot in Home Assistant öffnen',
  }),
  en: Object.freeze({
    menu: 'Menu',
    adminOnly: 'This page is for administrators only.',
    openDevices: 'Open Devices & services',
    openIntegration: 'Open Dead Parrot in Home Assistant',
  }),
});

/** `de` for any German, `en` for everything else. */
export function language(code) {
  return typeof code === 'string' && /^de(?:[-_]|$)/i.test(code) ? 'de' : 'en';
}

/** The language of the user as Home Assistant has it. */
export const languageOf = (hass) => language(hass?.locale?.language ?? hass?.language);

/** The fixed labels in a language. */
export const labels = (lang) => (lang === 'de' ? LABELS.de : LABELS.en);
