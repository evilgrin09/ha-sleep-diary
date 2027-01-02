# Schlaftagebuch (Home Assistant) – Projektstand

Custom Integration `sleep_diary` mit eigenem Panel: gemeinsames Schlaftagebuch für ein oder mehrere Kinder mit
lernender Schlafempfehlung. Aktuelle Version: **0.5.0**, Mindestversion HA 2026.10 (hacs.json).
Bedienung und Entitäten stehen in der README.

## 1. Architektur (`custom_components/sleep_diary/`)

- `logic.py` – Rechenkern ohne Home Assistant: `Sleep`/`Break`, Nacht oder Tagschlaf (`kind_of`), Tageszuordnung
  (`day_of`), Tages- und Nachtwerte, Durchschnitte.
- `suggest.py` – ohne Home Assistant: `next_sleep` (Schläfchen oder Abendschlaf), `nap_until` (spätestes Ende des
  Mittagsschlafs bei Kleinkindern), Richtwerte nach Alter. Alle Schwellwerte sind Konstanten am Dateianfang.
- `manager.py` – `SleepDiary`, ein Objekt je Kind: laden, speichern, alle Änderungen mit Prüfung, Wecker,
  Antworten auf Nachrichten, Daten für Panel und Sensoren. Fehler als `SleepError` mit Code.
- `reminders.py` – welche Nachricht fällig ist (`due`), Texte, Versand, Zurücknehmen, Tasten der Companion App.
- `websocket.py` – Befehle `sleep_diary/*` für das Panel, jeweils mit `child` (ID des Config-Eintrags).
- `export.py` – CSV-Export. `sensor.py`, `switch.py`, `entity.py` – Entitäten je Kind.
- `__init__.py` – gemeinsame Teile (Panel, Befehle, Aktion `add_entry`), minütlicher Takt je Kind.
- `config_flow.py` – ein Config-Eintrag je Kind, Einstellungen in den Optionen.
- `frontend/sleep-diary-panel.js` – Web Component ohne Build-Schritt. Die Adresse enthält einen Hash der Datei,
  eine neue Version wird also ohne Zutun geladen.

## 2. Datenmodell

- Ein Store je Kind: `sleep_diary.entries.<unique_id>`, **STORAGE_VERSION = 1**, Inhalt `{"entries": [...]}`.
  Die `unique_id` entsteht aus dem ersten Namen des Kindes und bleibt beim Umbenennen gleich.
- **Eintrag**: id, start, end (None = schläft), kind (`night` | `nap` | None = automatisch), note, manual,
  started_by/ended_by/edited_by (Benutzer-IDs), breaks [[start, end]], alarm (Minuten nach dem Einschlafen),
  alarm_done, reminders, remind_at.
- Zeiten in UTC auf die Minute. `sleeps` ist immer nach Beginn sortiert und überschneidungsfrei, deshalb kann nur
  der letzte Eintrag laufen. Wachphasen liegen sortiert innerhalb des Schlafs, nur die letzte darf offen sein.
- Neue Felder brauchen einen Standardwert, damit alte Einträge lesbar bleiben (`Sleep.from_dict`). Ändert sich das
  Format, `STORAGE_VERSION` erhöhen, Migration schreiben und testen.
- Einträge bleiben erhalten, wenn ein Kind entfernt wird.

## 3. Fachliche Entscheidungen (nicht ändern ohne Rücksprache)

- Alle Benutzer führen dasselbe Tagebuch und dürfen alles ändern, auch ohne Adminrechte.
- Ein Tag beginnt mit dem Nachtschlaf am Vorabend, nicht um 0 Uhr. Schläft das Kind abends ein, zählt das für den
  nächsten Tag.
- Nachtschlaf: mindestens die Hälfte liegt in der Nachtzeit (Standard 19–7 Uhr). Pro Eintrag änderbar.
- „Kurz wach“ beendet den Schlaf nicht und zählt nicht als Schlafzeit. Wird während einer Wachphase beendet, gilt ihr
  Beginn als Aufwachzeit.
- Höchstens 24 Stunden je nachgetragenem Schlaf. Das Beenden eines laufenden Schlafs wird nie abgelehnt, weil er zu
  lang ist.
- Empfehlung: letzte 14 Tage; ab 5 vollständigen Tagen (Nacht davor und danach erfasst) nur eigene Daten. Davor
  Richtwerte nach Alter (Mobil Krankenkasse), nur mit Geburtsdatum.
- Abendschlaf: übliche Einschlafzeit, verschoben nach dem Ende des letzten Schläfchens. Wie stark, lernt die
  Integration (Startannahme: halbe Verschiebung), höchstens 90 Minuten.
- Mittagsschlaf von 1 bis 5 Jahren: höchstens 2 Stunden und Ende 4 Stunden vor der Nacht (Schlarb et al. 2024).
- Empfehlungen stützen sich auf deutsche Quellen, die in Code und README genannt sind. Sie sind kein medizinischer Rat.
- Wecker nur beim Tagschlaf automatisch. „Stopp vergessen?“ nach 3 Stunden (Tag) bzw. 13 Stunden (Nacht), einstellbar,
  0 = nie; höchstens dreimal im Abstand von einer Stunde. „Aufgestanden?“ nach einer Stunde „kurz wach“.
- Der Versand wird vor dem Senden gespeichert, damit ein Neustart keine Nachricht wiederholt. Ohne Ziel wird nichts
  als gesendet vermerkt. Nach Antwort oder Ende verschwindet die Nachricht auf allen Handys.

## 4. Arbeitsweise

- Vor jedem Commit grün: `pytest -q`, `node --check` für das Panel, `ruff check` und `ruff format`.
  Danach den Testlauf auf GitHub abwarten.
- Gearbeitet wird direkt auf `main`. Übertragen nach GitHub ist ohne Rückfrage erlaubt.
- Version in `manifest.json` erhöhen, sobald sich Code ändert. README und dieser Versionsverlauf gehören dazu.
- Nicht auf dem produktiven Home Assistant entwickeln oder testen. Ein Update dort nur nach Freigabe installieren;
  vorher Tests, aktuelles Backup, Screenshots (auch in Handygröße) und kurze Änderungsliste. Ein Neustart ist ohne
  Rückfrage erlaubt.
- Das Repository ist öffentlich: keine echten Namen, Geburtsdaten, Schlafzeiten oder Gerätenamen. Bilder und Testdaten
  sind erfunden.

## 5. Versionsverlauf

- 0.4.0 (30.12.2026) Erster Stand im Repository: Start/Stopp, Nachtragen, Wachphasen, mehrere Kinder, lernende
  Empfehlung, Auswertung, CSV-Export.
- 0.4.1 (30.12.2026) Tag beginnt mit dem Nachtschlaf am Vorabend; doppelter Abstand oben entfernt.
- 0.5.0 (02.01.2027) Wecker für den Tagschlaf, Nachfrage bei vergessenem Stopp.
