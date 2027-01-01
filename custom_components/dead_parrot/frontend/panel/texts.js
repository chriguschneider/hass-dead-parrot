// Fixed labels of the page. Sentences about devices come from Python
// (texts.py); the names of the tabs are in tabs.js. German (Swiss spelling)
// for any `de`, English for all others (ADR-0014 section 10).

const LABELS = Object.freeze({
  de: Object.freeze({
    menu: 'Menü',
    entries: (count) => (count === 1 ? '1 Eintrag' : `${count} Einträge`),
    adminOnly: 'Diese Seite ist nur für Administratoren.',
    openDevices: 'Geräte & Dienste öffnen',
    openIntegration: 'Dead Parrot in Home Assistant öffnen',
    loading: 'Wird geladen',
    noConnection: (time) => `Keine Verbindung seit ${time}`,
    fromThen: 'Was du siehst, ist von dann.',
    cannotLoad: 'Diese Seite lässt sich nicht laden',
    tryAgain: 'Nochmals versuchen',
    needsYou: 'Braucht dich',
    now: 'Jetzt',
    soon: 'Bald',
    know: 'Gut zu wissen',
    view: 'Ansehen',
    saving: 'Speichert',
    saved: 'Gespeichert',
    undo: 'Rückgängig',
    mutedPrefix: 'Stumm: ',
    openThisIntegration: 'Integration in Home Assistant öffnen',
    mutedCount: (count) => (count === 1 ? '1 Problem ist stumm' : `${count} Probleme sind stumm`),
    barsTitle: (total) => `Aussetzer pro Stunde, letzte 24 Stunden: ${total}`,
    barsNone: 'Aussetzer pro Stunde: keine Daten',
    barsLabel: (total, worst, missing) =>
      [
        total === 1 ? '1 Aussetzer in den letzten 24 Stunden' : `${total} Aussetzer in den letzten 24 Stunden`,
        worst > 0 ? `${worst} in der schlechtesten Stunde` : null,
        missing > 0 ? (missing === 1 ? '1 Stunde ohne Daten' : `${missing} Stunden ohne Daten`) : null,
      ]
        .filter(Boolean)
        .join(', '),
    barsLabelNone: 'Keine Daten für die letzten 24 Stunden',
    barsNow: 'jetzt',
    barsNoData: 'keine Daten',
    barsCannotLoad: 'Die Balken lassen sich nicht laden.',
    noHouseTitle: 'Noch nichts zu zeigen',
    noHouseSentence: 'Geräte erscheinen hier, sobald Home Assistant welche hat.',
    noRoomsTitle: 'Noch keine Räume',
    noRoomsSentence: 'Gib deinen Geräten in Home Assistant einen Bereich, dann erscheint hier jeder Raum.',
    openAreas: 'Bereiche öffnen',
    withoutRoom: 'Ohne Raum',
    otherRooms: 'Weitere Räume',
    allFineHere: 'Hier ist alles in Ordnung.',
    moreDevices: (count) => `und ${count} weitere`,
    legendTitle: 'Ein Quadrat ist ein Gerät:',
    legendNow: 'jetzt',
    legendSoon: 'bald',
    legendKnow: 'gut zu wissen',
    legendUnknown: 'nicht beurteilbar',
    legendFine: 'in Ordnung oder stumm',
    notChecked: 'Nicht geprüft',
    andMore: (count) => `und ${count} weitere`,
    others: (count) =>
      count === 1
        ? 'Eine weitere Sache, die Home Assistant ein Gerät nennt, ist nichts zum Überwachen: Telefone, Netzwerkgeräte, Dienste.'
        : `${count} weitere Dinge, die Home Assistant ein Gerät nennt, sind nichts zum Überwachen: Telefone, Netzwerkgeräte, Dienste.`,
  }),
  en: Object.freeze({
    menu: 'Menu',
    entries: (count) => (count === 1 ? '1 entry' : `${count} entries`),
    adminOnly: 'This page is for administrators only.',
    openDevices: 'Open Devices & services',
    openIntegration: 'Open Dead Parrot in Home Assistant',
    loading: 'Loading',
    noConnection: (time) => `No connection since ${time}`,
    fromThen: 'What you see is from then.',
    cannotLoad: 'This page cannot be loaded',
    tryAgain: 'Try again',
    needsYou: 'Needs you',
    now: 'Now',
    soon: 'Soon',
    know: 'Good to know',
    view: 'View',
    saving: 'Saving',
    saved: 'Saved',
    undo: 'Undo',
    mutedPrefix: 'Muted: ',
    openThisIntegration: 'Open the integration in Home Assistant',
    mutedCount: (count) => (count === 1 ? '1 problem is muted' : `${count} problems are muted`),
    barsTitle: (total) => `Dropouts per hour, last 24 hours: ${total}`,
    barsNone: 'Dropouts per hour: no data',
    barsLabel: (total, worst, missing) =>
      [
        total === 1 ? '1 dropout in the last 24 hours' : `${total} dropouts in the last 24 hours`,
        worst > 0 ? `${worst} in the worst hour` : null,
        missing > 0 ? (missing === 1 ? '1 hour without data' : `${missing} hours without data`) : null,
      ]
        .filter(Boolean)
        .join(', '),
    barsLabelNone: 'No data for the last 24 hours',
    barsNow: 'now',
    barsNoData: 'no data',
    barsCannotLoad: 'The bars cannot be loaded.',
    noHouseTitle: 'No house to show yet',
    noHouseSentence: 'Devices show here as soon as Home Assistant has some.',
    noRoomsTitle: 'No rooms yet',
    noRoomsSentence: 'Give your devices an area in Home Assistant, and each room shows here.',
    openAreas: 'Open areas',
    withoutRoom: 'Without a room',
    otherRooms: 'Other rooms',
    allFineHere: 'Everything is fine here.',
    moreDevices: (count) => `and ${count} more`,
    legendTitle: 'One square is one device:',
    legendNow: 'now',
    legendSoon: 'soon',
    legendKnow: 'good to know',
    legendUnknown: 'cannot be judged',
    legendFine: 'fine or muted',
    notChecked: 'Not checked',
    andMore: (count) => `and ${count} more`,
    others: (count) =>
      count === 1
        ? '1 more thing that Home Assistant calls a device is none to watch: phones, network clients, services.'
        : `${count} more things that Home Assistant calls a device are none to watch: phones, network clients, services.`,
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
