// Fixed labels of the page. Sentences about devices come from Python
// (texts.py); the names of the tabs are in tabs.js. German (Swiss spelling)
// for any `de`, English for all others (ADR-0014 section 10).

const LABELS = Object.freeze({
  de: Object.freeze({
    menu: 'Menü',
    adminOnly: 'Diese Seite ist nur für Administratoren.',
    openDevices: 'Geräte & Dienste öffnen',
    openIntegration: 'Dead Parrot in Home Assistant öffnen',
    loading: 'Wird geladen',
    noConnection: (time) => `Keine Verbindung seit ${time}`,
    fromThen: 'Was du siehst, ist von dann.',
    cannotLoad: 'Diese Seite lässt sich nicht laden',
    tryAgain: 'Nochmals versuchen',
  }),
  en: Object.freeze({
    menu: 'Menu',
    adminOnly: 'This page is for administrators only.',
    openDevices: 'Open Devices & services',
    openIntegration: 'Open Dead Parrot in Home Assistant',
    loading: 'Loading',
    noConnection: (time) => `No connection since ${time}`,
    fromThen: 'What you see is from then.',
    cannotLoad: 'This page cannot be loaded',
    tryAgain: 'Try again',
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
