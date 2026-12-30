# Dead Parrot: Anleitung

Dead Parrot lernt, was für jedes Funkgerät in Home Assistant normal ist,
und meldet nur echte Veränderungen. Die englische Fassung ist die
[README](../../README.md).

## Installation

1. In HACS unter ⋮ → *Benutzerdefinierte Repositories* die Adresse
   `https://github.com/chriguschneider/hass-dead-parrot` als Typ
   *Integration* hinzufügen.
2. **Dead Parrot** herunterladen und Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → **Integration hinzufügen** →
   *Dead Parrot*.

Von Hand: den Ordner `custom_components/dead_parrot/` nach
`config/custom_components/` kopieren und neu starten.

Es gibt genau einen Eintrag; beim Hinzufügen ist nichts einzugeben.

## Was «üblich» heisst

Der übliche Wert eines Geräts ist der Median seiner täglichen Signalmittel der
letzten 60 Tage, ohne heute. Ein Gerät ist «schwächer als üblich», wenn sein
Mittel der letzten 24 Stunden **und** sein aktueller Wert mindestens 10 dB
darunter liegen (oder das Dreifache seiner üblichen Schwankung, falls das mehr
ist) und das Signal bei -65 dBm oder schwächer ist. Für diese Regel gibt es
keine Einstellung: Jedes Gerät wird mit sich selbst verglichen.

Ein Gerät braucht 7 Tage Verlauf, bevor es beurteilt wird; bis dahin ist es
`learning`. Solange ein Gerät ein Problem hat, bleibt sein üblicher Wert
eingefroren. Ein langer Ausfall wird also nie von selbst zum neuen Normal.

## Welche Geräte überwacht werden

Jedes Gerät mit einem Signalsensor in dBm, über WLAN (das Gerät hat eine
MAC-Verbindung) oder Bluetooth. Handys (`mobile_app`) und Bermuda sind
ausgenommen, weil sie sich bewegen oder eine Distanz messen.

Viele Integrationen liefern ihren Signalsensor **deaktiviert** aus. Um ein
solches Gerät zu überwachen, öffnen Sie dessen Seite in Home Assistant, wählen
die deaktivierte Signal-Entität, öffnen deren Einstellungen und schalten
**Aktiviert** ein. Dead Parrot erkennt sie ohne Neustart. Home Assistant
führt Statistiken erst ab dem Einschalten, ein neu aktivierter Sensor lernt
also zuerst 7 Tage.

### Bluetooth

Bei einem Bluetooth-Gerät wird der Wert hier gemessen und nicht aus seinem
Signalsensor gelesen: Es ist das stärkste Signal, mit dem einer Ihrer
Bluetooth-Empfänger (Adapter und Proxys) das Gerät gerade hört. Seit Home
Assistant 2026.12 zeigt ein batteriebetriebener BTHome-Sensor den Wert des
Empfängers, der die letzte Nachricht zuerst weitergab; das kann 20 bis 50 dB
schwächer sein als beim besten
([ADR-0006](../adr/0006-measure-bluetooth-at-the-strongest-scanner.md)).

- Das Gerät braucht weiterhin einen aktivierten Signalsensor, um überwacht zu
  werden, und dieser Sensor ist die angezeigte `entity`. `usual` und `current`
  sind die gemessenen Werte.
- Dead Parrot führt die Stundenmittel dieser Messung als eigene
  Statistik in der Datenbank von Home Assistant (keine zusätzlichen
  Entitäten). Wird die Integration entfernt, wird sie gelöscht.
- Der alte Verlauf des Signalsensors wird nicht verwendet, jedes
  Bluetooth-Gerät ist nach dem Update also 7 Tage lang `learning`. Ein Vorfall,
  der für ein Bluetooth-Gerät offen war, schliesst sich nach einer Stunde von
  selbst.
- Ohne die Bluetooth-Integration haben Bluetooth-Geräte keinen Wert; WLAN
  funktioniert wie bisher.

## Zustand

Jedes überwachte Gerät erhält auf seiner eigenen Geräteseite einen Sensor
**Zustand** (zum Beispiel *Garden sensor Zustand*); Dead Parrot legt
dafür kein eigenes Gerät an. Sein Zustand beantwortet die Frage *Was passiert,
wenn ich es bis morgen liegen lasse?*

| Zustand | Bedeutung |
|---|---|
| `critical` (Kritisch) | Sofort handeln. Noch keine Prüfung verwendet das. |
| `daily` (Morgen) | Kaputt, kann aber bis morgen warten: Das Gerät ist weg, oder sein Signal ist zusammen mit vielen anderen Geräten schwächer als üblich. |
| `info` (Info) | Gut zu wissen: Das Signal ist schwächer als üblich, oder es ist schwach (-75 dBm oder weniger in den letzten 24 Stunden, auch wenn das üblich ist). |
| `ok` (In Ordnung) | Keine Prüfung fand ein Problem, und mindestens eine konnte es beurteilen. |
| unbekannt | Noch nichts messbar: lernt noch, kein Wert, oder die Integration meldet das Gerät nie als weg (`bthome`). Unbekannt ist nie in Ordnung. |

Der Zustand ist die höchste Stufe der Prüfungen des Geräts. Das Attribut
`checks` listet sie auf (`signal`, `offline`), je mit `answer` (`problem`,
`ok`, `unknown`), `level`, `reason` (`weaker`, `weak`, `gone`), `value` (dBm)
und `since`; es wird nicht in der Datenbank gespeichert. Ein Gerät, das nicht
mehr überwacht wird, verliert den Sensor; ein Sensor, den Sie deaktiviert
haben, bleibt deaktiviert.

«Schwach» ist absichtlich eine feste Grenze: Sie sagt, dass der Empfang dort
dünn ist, nicht, dass sich etwas verändert hat. Daraus wird nie ein Vorfall,
und es löst kein Ereignis aus.

## Entitäten

| Entität | Was sie ist |
|---|---|
| `sensor.dead_parrot_health` | Der höchste Zustand aller überwachten Geräte. Die Attribute `critical`, `daily`, `info`, `ok` und `unknown` zählen die Geräte; jedes Gerät zählt einmal. |
| `sensor.dead_parrot_incidents` | Anzahl offener Vorfälle, die nicht andauernd sind. Das Attribut `incidents` listet sie auf (`id`, `kind`, `radio`, `since`, `ongoing`, `shared`, `devices` mit `device_id`, `name`, `area`, `entity`, `usual`, `current`, `kind`, `since`, `recovered`). `better` listet Geräte, die seit weniger als 14 Tagen deutlich besser verbunden sind als üblich (`device_id`, `name`, `area`, `entity`, `usual`, `current`, `since`), die grösste Verbesserung zuerst; sie zählen nie und lösen kein Ereignis aus. `watched` zählt Geräte: `normal` + `learning` + die in `better` + die mit einem offenen Problem. Die Listen werden nicht in der Datenbank gespeichert. |
| `event.dead_parrot_incident` | Ein Ereignis pro Schritt eines Vorfalls: `opened`, `grown`, `closed`, `accepted`. Der Vorfall hängt als Attribute daran. Für Automationen. |
| `button.dead_parrot_accept_all` | «Das ist jetzt normal» für alle offenen Vorfälle. |

Ein Vorfall, der 14 Tage offen ist, bleibt in der Liste (`ongoing`), zählt aber
nicht mehr.

## Aktionen

| Aktion | Was sie tut |
|---|---|
| `dead_parrot.accept` | «Das ist jetzt normal» für einen Vorfall (`incident_id`) oder ein Gerät (`device_id`). |
| `dead_parrot.get_devices` | Gibt jedes überwachte Gerät zurück, mit `device_id`, Funkart, üblichem Wert, Streuung, aktuellem Wert und Status (`normal`, `better`, `weaker`, `gone`, `learning`). |

## Optionen

Einstellungen → Geräte & Dienste → Dead Parrot → **Konfigurieren**. Beim
Speichern wird die Integration neu geladen; offene Vorfälle bleiben.

| Option | Bedeutung | Standard |
|---|---|---|
| `radios` | Zu überwachende Funkarten: WLAN, Bluetooth. Mindestens eine. | beide |
| `excluded_devices` | Geräte, die ausgelassen werden. | keine |
| `gone_after` | Minuten, die ein Signalsensor nicht verfügbar sein muss, bis das Gerät als weg gilt (1 bis 1440). | 5 |
| `shared_min_devices` | Ab dieser Zahl von Geräten einer Funkart, die innert 24 Stunden schlecht werden, entsteht ein gemeinsamer Vorfall (2 bis 50). | 5 |

## Was tun bei einem Vorfall

1. Schauen Sie sich die Geräte im Vorfall an. Mehrere Geräte gleichzeitig
   deuten meist auf eine gemeinsame Ursache, etwa einen Access Point oder
   einen Bluetooth-Empfänger.
2. **Beheben**: das Gerät verschieben, den Access Point neu starten. Der
   Vorfall schliesst sich von selbst, wenn das Signal eine Stunde lang wieder
   nahe beim Üblichen ist (`closed`).
3. **Akzeptieren**, wenn der neue Wert jetzt so ist, zum Beispiel nach dem
   Verschieben eines Sensors: **Accept all** drücken oder
   `dead_parrot.accept` aufrufen. Das Gerät lernt seinen Wert dann
   7 Tage lang neu (`accepted`).

## Dashboard

Die Integration bringt eine eigene Karte mit, **Dead Parrot**. Sie steht
in der Kartenauswahl; eine Ressource muss man nicht eintragen.

```yaml
type: custom:dead-parrot-card
```

| Schlüssel | Bedeutung | Standard |
|---|---|---|
| `entity` | Der Sensor der Vorfälle. | `sensor.dead_parrot_incidents` |
| `expanded` | Geöffnet starten. | `false` |

Geschlossen ist die Karte eine Zeile: «Funk wie üblich» mit der Zahl der
Geräte, die wie üblich sind und die noch lernen, oder was nicht stimmt und bei
wie vielen Geräten. Rot heisst, ein Gerät ist weg, orange, eines ist
schlechter. Die Karte lässt sich nur öffnen, wenn es etwas zu sehen gibt; ein
Tippen zeigt dann die Geräte, gruppiert danach, wie sich ihre Verbindung
verändert hat:

- **Weg**: kein Empfang mehr.
- **Schlechter**: deutlich schwächer als üblich.
- **Besser**: deutlich besser als üblich. Eine Neuigkeit, kein Problem.
- **Seit langem**: Probleme, die seit 14 Tagen offen sind (`ongoing`),
  eingeklappt.

Die grösste Veränderung steht zuoberst. Die Balken zeigen links den üblichen
und rechts den aktuellen Wert. Mehrere Geräte, die zugleich schlecht wurden,
sind ein Eintrag mit einem Hinweis auf die vermutliche Ursache. Ein Tippen auf
ein Gerät zeigt die genauen Werte, **Das ist jetzt normal** und **Gerät
öffnen**.

[`examples/dashboard.yaml`](../../examples/dashboard.yaml) ist eine
Markdown-Karte (keine eigenen Karten nötig), die offene Vorfälle mit ihren
Geräten, dem üblichen und dem aktuellen Wert auflistet.

## Grenzen

- Es sieht nur Geräte mit einem Signalsensor in Home Assistant, siehe oben.
- Es beobachtet nur. Es verbindet oder startet keine Geräte neu und spricht mit
  keinem Router oder Access Point.
- Nur WLAN und Bluetooth. Zigbee, Z-Wave und Thread werden nicht überwacht.
- Ein Gerät braucht 7 Tage Verlauf, bevor sein Signal beurteilt wird.
- Ein langsamer Rückgang über Monate wird nicht gemeldet: Der übliche Wert
  wandert mit.
- Ein batteriebetriebenes BTHome-Gerät, das verstummt, wird **nicht** als weg
  gemeldet: Seine Sensoren behalten den letzten Wert und werden nie
  `unavailable`
  ([#13](https://github.com/chriguschneider/hass-dead-parrot/issues/13)).
