# Schlaftagebuch für Home Assistant

Ein gemeinsames Schlaftagebuch für ein oder mehrere Kinder. Alle Benutzer von Home Assistant sehen und führen
dasselbe Tagebuch, auch ohne Administratorrechte. Änderungen erscheinen sofort auf allen Geräten.

<p>
  <img src="docs/images/schlaeft.png" width="24%" alt="Laufender Schlaf mit den Tasten Aufgewacht und Kurz wach">
  <img src="docs/images/kurz-wach.png" width="24%" alt="Kurze Wachphase mit der Taste Schläft wieder">
  <img src="docs/images/heute-abendempfehlung.png" width="24%" alt="Empfehlung für den Abend direkt nach dem Mittagsschlaf">
  <img src="docs/images/auswertung-lang.png" width="24%" alt="Auswertung mit Schlafzeiten und Schlaf pro Tag">
</p>

Die Bilder zeigen erfundene Beispieldaten.

## Funktionen

- **Start und Stopp** mit einer großen Taste, auf Wunsch rückwirkend („vor 5, 10, 15 oder 30 Min.“). Versehentlich gestoppt? „Schläft doch noch“ setzt den Schlaf fort.
- **Kurz wach:** Eine Taste hält kurze Wachphasen während eines Schläfchens oder der Nacht fest, ohne den Schlaf zu
  beenden. Wachphasen lassen sich auch nachtragen, ändern und löschen und zählen nicht als Schlafzeit.
- **Wecker für den Tagschlaf:** Nach der gewählten Zeit, zum Beispiel einer Stunde, kommt eine Nachricht aufs Handy.
- **Stopp vergessen?** Läuft ein Schlaf ungewöhnlich lange, fragt eine Nachricht nach.
- **Mehrere Kinder** mit je eigenem Tagebuch, eigenen Nachtzeiten und eigener Empfehlung. Umschalten oben im Panel.
- **Nachtragen, ändern und löschen** mit Datum, Uhrzeiten, Art und Notiz. Überschneidungen, Zeiten in der
  Zukunft und Einträge über 24 Stunden werden abgelehnt.
- **Nacht- und Tagschlaf** werden anhand der eingestellten Nachtzeiten unterschieden (mindestens die Hälfte des
  Schlafs in der Nachtzeit = Nachtschlaf) und lassen sich pro Eintrag festlegen.
- **Schlafempfehlung** für das nächste Schläfchen und die Nacht, gelernt aus dem eigenen Tagebuch.
- **CSV-Export** für einen frei wählbaren Zeitraum.
- **Verlauf und Auswertung** über 7, 14, 30 und 90 Tage.
- **Wer** gestartet, beendet oder nachgetragen hat, steht am Eintrag.

## Installation

1. **Einstellungen → Marketplace → Über Link hinzufügen** und `https://github.com/evilgrin09/ha-sleep-diary` eintragen.
2. „Schlaftagebuch“ installieren und Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → Schlaftagebuch**, dann Name, Geburtsdatum (optional)
   und Nachtzeiten eintragen. Für jedes weitere Kind diesen Schritt wiederholen.

Danach steht „Schlaftagebuch“ bei allen Benutzern in der Seitenleiste.

## So entsteht die Schlafempfehlung

Die Empfehlung lernt aus dem eigenen Tagebuch, und zwar aus den letzten 14 Tagen. Ein Tag zählt, wenn die Nacht davor
und die Nacht danach erfasst sind. Ab fünf solchen Tagen gelten nur noch die eigenen Daten.

1. **Schläfchen oder Nacht?** Gab es an mehr als der Hälfte der Tage nach gleich vielen Schläfchen wie heute noch ein
   weiteres, wird ein Schläfchen empfohlen, sonst der Abendschlaf. Weniger als eine Stunde vor der üblichen Bettzeit
   wird kein Schläfchen mehr empfohlen.
2. **Schläfchen:** Aufwachzeit plus übliche Wachzeit vor genau diesem Schläfchen (erstes, zweites, …).
3. **Abendschlaf:** Ausgangspunkt ist die übliche Einschlafzeit. Endet das letzte Schläfchen früher oder später als
   sonst, verschiebt sich der Abend. Wie stark, zeigt das Tagebuch: Schläft das Kind unabhängig vom Mittagsschlaf
   immer zur gleichen Zeit ein, bleibt die Empfehlung fast stehen; verschiebt sich der Abend sonst mit, wandert sie mit.
   Solange die Tage dazu wenig aussagen, wird die halbe Verschiebung angenommen. Mehr als 90 Minuten sind es nie.

Gleich nach dem Mittagsschlaf steht die Abendzeit auf der Startseite, morgens schon als Vorschau. Angezeigt werden
mittlere Werte und die Spanne, in der die mittlere Hälfte der Tage lag. Einzelne Ausreißer zählen kaum.

Gelernt wird, wann das Kind **tatsächlich** einschläft, nicht, wann es am besten einschlafen sollte.

### Richtwerte für die ersten Tage

Nur bis fünf Tage erfasst sind und nur mit Geburtsdatum. Wachzeiten nach Alter laut
[Mobil Krankenkasse](https://mobil-krankenkasse.de/Familienwelt/Elternalltag/schlaf-und-wachzeiten-bei-babys.html),
die sie als Erfahrungswerte bezeichnet:

| Alter | Wachzeit |
| --- | --- |
| 0 – 3 Monate | 1 – 2 Std. (empfohlen wird eine Pause nach etwa 1 Std.) |
| 4 – 5 Monate | 1:30 – 2:30 Std. |
| 6 – 7 Monate | 2 – 3 Std. |
| 8 – 10 Monate | 3 – 4 Std. |
| 11 – 13 Monate | 4 – 6 Std. |

### Hinweis zum Mittagsschlaf bei Kleinkindern

Von 1 bis 5 Jahren zeigt die Startseite während des Tagschlafs, bis wann er möglichst enden sollte: nach höchstens
zwei Stunden und vier Stunden vor dem Nachtschlaf. Grundlage:
[Schlarb et al., Somnologie 2024](https://doi.org/10.1007/s11818-024-00461-8).

Alles ist eine grobe Orientierung und kein medizinischer Rat. Müdigkeitszeichen des Kindes gehen vor. Bei anhaltenden
Schlafproblemen hilft die Kinderarztpraxis, das Tagebuch lässt sich dafür als CSV exportieren.

Keine Empfehlung gibt es, während das Kind schläft, nachts wach ist oder seit über 16 Stunden nichts erfasst wurde.

## Nachrichten aufs Handy

In den Einstellungen des Kindes (**Geräte & Dienste → Schlaftagebuch → Konfigurieren**) unter „Nachrichten an“ ein oder
mehrere Handys auswählen. Ohne Auswahl werden keine Nachrichten verschickt.

| Nachricht | Wann | Tasten in der Companion App |
| --- | --- | --- |
| Wecker | nach der gewählten Zeit ab dem Einschlafen, nur beim Tagschlaf | Gerade aufgewacht · In 15 Min. erinnern |
| Stopp vergessen? | Tagschlaf nach 3, Nachtschlaf nach 13 Stunden (einstellbar, 0 = nie) | Schläft noch · Gerade aufgewacht · Früher aufgewacht |
| Aufgestanden? | nach einer Stunde „Kurz wach“ | Ist aufgestanden · Schläft wieder · Früher aufgewacht |

- Der Wecker wird auf der Startseite gestellt, während das Kind schläft. In den Einstellungen lässt er sich auch für jeden
  Tagschlaf automatisch stellen. Ist das Kind gerade „kurz wach“, wartet er.
- Nach einem vergessenen Stopp wird höchstens dreimal gefragt, jeweils nach einer Stunde.
- Sobald jemand antwortet oder den Schlaf beendet, verschwindet die Nachricht auf allen Handys.
- Die Nachrichten sind als zeitkritisch markiert, damit sie auf dem iPhone auch in einem Fokus ankommen können, wenn
  das dort erlaubt ist.

## CSV-Export

Unter **Verlauf → Als CSV exportieren**. Die Datei ist UTF-8-kodiert und mit Semikolon getrennt, passend für
Tabellenkalkulationen mit deutschen Einstellungen. Die Spalten folgen dem Importformat der Integration
[Schlummer](https://github.com/saschaspeidel/ha-schlummer).

## Entitäten

Beispiel für ein Kind namens Mia:

| Entität | Bedeutung |
| --- | --- |
| `switch.mia_schlaf` | an = schläft; startet und beendet den Schlaf |
| `switch.mia_kurz_wach` | an = kurz wach; nur während eines Schlafs verfügbar |
| `sensor.mia_schlaf_heute` | Nachtschlaf seit dem Vorabend plus Tagschlaf |
| `sensor.mia_tagschlaf_heute` | Tagschlaf ohne die Nacht |
| `sensor.mia_letzte_nacht` | Schlaf der Nacht, die heute endet |
| `sensor.mia_schlafchen_heute` | Anzahl der Schläfchen |
| `sensor.mia_nachster_schlaf` | empfohlener Zeitpunkt; Attribute `kind`, `earliest`, `latest`, `basis` |
| `sensor.mia_abendschlaf` | empfohlene Abendzeit; Attribute `earliest`, `latest`, `shift`, `basis` |
| `sensor.mia_schlaft_oder_wach_seit` | Zeitpunkt des letzten Einschlafens oder Aufwachens |

### Karte für ein Dashboard

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: switch.mia_schlaf
    name: Mia schläft
    color: indigo
    tap_action:
      action: toggle
    icon_tap_action:
      action: toggle
  - type: tile
    entity: sensor.mia_schlaf_heute
    name: Schlaf heute
    tap_action:
      action: navigate
      navigation_path: /schlaftagebuch
```

### Automation: Nachricht 15 Minuten vor dem nächsten Schlaf

```yaml
alias: Schlaftagebuch – bald müde
mode: single
triggers:
  - trigger: time
    at:
      entity_id: sensor.mia_nachster_schlaf
      offset: "-00:15:00"
conditions: []
actions:
  - action: notify.mobile_app_dein_handy
    data:
      title: Mia wird bald müde
      message: "Nächster Schlaf gegen {{ states('sensor.mia_nachster_schlaf') | as_datetime | as_local | as_timestamp | timestamp_custom('%H:%M') }} Uhr"
```

### Automation: Abendempfehlung direkt nach dem Mittagsschlaf

```yaml
alias: Schlaftagebuch – Abendempfehlung nach dem Mittagsschlaf
mode: single
triggers:
  - trigger: state
    entity_id: switch.mia_schlaf
    from: "on"
    to: "off"
conditions:
  - condition: time
    after: "11:00:00"
    before: "18:00:00"
actions:
  - delay: "00:00:05"
  - condition: template
    value_template: "{{ has_value('sensor.mia_abendschlaf') }}"
  - action: notify.mobile_app_dein_handy
    data:
      title: Mia ist wach
      message: "Abendschlaf heute gegen {{ states('sensor.mia_abendschlaf') | as_datetime | as_local | as_timestamp | timestamp_custom('%H:%M') }} Uhr"
```

### Aktion `sleep_diary.add_entry`

```yaml
action: sleep_diary.add_entry
data:
  start: "2026-12-30 12:30:00"
  end: "2026-12-30 14:00:00"
  note: im Kinderwagen
```

`kind` (`night` oder `nap`) ist optional. Bei mehreren Kindern gehört zusätzlich `child` dazu, in der Oberfläche als
Auswahl „Kind“.

## Gut zu wissen

- Ein Tag beginnt mit dem Nachtschlaf am Vorabend: Die Tagessumme ist die Nacht davor plus der Tagschlaf. Schläft das
  Kind abends wieder ein, zählt das schon für den nächsten Tag. „Schlaf heute“ wechselt um Mitternacht auf den neuen Tag.
- Zeiten werden auf die Minute gespeichert. Wer in derselben Minute startet und stoppt, erzeugt keinen Eintrag.
- „Ist aufgestanden“ während einer Wachphase beendet den Schlaf rückwirkend zu dem Zeitpunkt, an dem das Kind
  aufgewacht ist.
- Die Daten liegen lokal in `/config/.storage/sleep_diary.entries.<name>` und sind in Backups enthalten. Sie bleiben
  erhalten, wenn ein Kind entfernt wird, und sind wieder da, wenn es mit demselben Namen neu angelegt wird.
- Jeder Benutzer kann alle Einträge ändern und löschen.
- Die Bedienoberfläche ist deutsch.

## Entwicklung

```sh
pip install -r requirements_test.txt
pytest
```
