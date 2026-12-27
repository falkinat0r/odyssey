# Sidequest 2027 · Pflichtenheft V0.1

## Betrieb und Oberfläche
L1–L3. Eine Flask-Anwendung mit Jinja, CSS, wenig JavaScript, Gunicorn und SQLite auf lokalem persistentem Volume /data. Docker Compose auf Ubuntu-VM. Nur Loopback-Port 8080, privater HTTPS-Reverse-Proxy über Tailscale Serve auf dem Host für das Handy. Nur eigener Nutzer im Tailnet zugelassen. Kein öffentlicher Port. Deployment separat prüfen. Webmanifest, eigene Icons und Startbildschirm-Link, Onlinebetrieb. Keine externen Fonts oder Tracker. Bei Verbindungsverlust ehrliche Fehlermeldung mit Wiederholen.
Bei 360 px Breite einspaltig, Schaltflächen mindestens 48 px hoch, sichtbarer Fokus, Kontrast mindestens 4,5 zu 1 für Text. Start mit großem Knopf und eingeklappten Filtern. Bei bestehender Karte diese zuerst zeigen. Verlauf und Verwaltung sekundär. Ausblenden mit Undo. Laufende Karte nur abschließen oder abbrechen.

## Auswahl und Zustand
L2–L4. Standard solo, Zeit bis 120 Minuten und Budget unbegrenzt, Ort egal. Optionale ganzzahlige Obergrenzen inklusive Gleichheit. Europe/Berlin, tag 06–17 Uhr, abend 17–23 Uhr, sonst nur egal und passende Sonnenfenster. Grenzen jeweils links inklusive. Zeitpunkt des Ziehens zählt. Filter für nächste Ziehung sichtbar speichern. Nur aktive, sichtbare Treffer. Erledigt 30 Tage sperren, übersprungen oder abgebrochen 24 Stunden. Keine automatische Lockerung. Bei leerem Pool aktive Filter und nächste relevante Freigabe zeigen. Filter zurücksetzen oder explizit für eine Ziehung Pausen ignorieren. Aktuelle Karte dabei ausschließen. Erfolgloses Neuziehen lässt sie bestehen.
Gleichverteilt erst ein verfügbares Thema, dann eine Karte darin ziehen, damit große Themen nicht dominieren. Keine KI im Anfragepfad. Neue Sitzung beim Ziehen nach 30 Minuten ohne Ziehung, außer bei offener Karte. Sitzung endet mit Start oder Ausblenden ohne Folgeziehung nach 30 Minuten. Für Pilotquote je Sitzung Kartennummer beim ersten Start speichern.

SQLite: quests mit CSV-Feldern und hidden, runs mit UUID, quest_id, session_id, ordinal, unveränderlicher Kartenkopie, Status, Zeitstempeln in UTC, settings für Filter. Status offered → started → done/aborted oder offered → skipped/hidden. Maximal eine offene Karte per partiellem Unique Index. Neuziehen ersetzt Angebot atomar. POST mit CSRF, Zustandsprüfung und eindeutiger Aktions-ID gegen Doppeltipps. GET /, /history, /manage, /export.csv. POST /draw, /runs/<id>/<action>, /unhide/<id>, /import/preview und /import/confirm. Server validiert alle Eingaben, HTML escapen, Host-Allowlist, Geheimnis aus Umgebung.

## CSV-Vertrag
L5–L6. UTF-8 mit optionaler BOM, Semikolon, Doppelquote nach CSV-Konvention. Exakte Kopfzeile wie quests.csv. Alle Felder Pflicht. id erfüllt [a-z][a-z0-9_-]{2,39}, titel 1–70, auftrag 1–400, thema 1–30 Zeichen. Texte trimmen, keine Steuerzeichen oder führenden Formelzeichen = + - @. minuten 1–1440, euro 0–999 als ganze Zahlen. ort drinnen oder draussen. zeit tag, abend, egal, sunrise oder sunset. aktiv 1 oder 0. Maximal 1 MiB und 1000 Zeilen je Import.
Vorschau mit neu, geändert samt Feldvergleich, unverändert und Fehlern mit Zeile und Feld. Doppelte Datei-IDs oder ein Fehler blockieren alles. Bestätigen bindet an geprüfte Datei und Katalogversion, bei Konflikt neue Vorschau. Transaktionales Upsert per ID, fehlende IDs bleiben, hidden bleibt, offene Karten behalten Snapshot. Export aller Katalogzeilen ohne Verlauf und hidden. Seed nur bei Erstinitialisierung. Für vollständige Sicherung SQLite-Backup inklusive Verlauf verwenden.

## Abnahme vor Freigabe
1. Leere Installation zeigt nach einem Tipp eine der 36 Karten. Handy über WLAN und Mobilfunk mit privatem Zugang prüfen.
2. Fixture nur sq001 und sq022. Um 16:59 nur sq022, um 17:00 beide. Bei 90 Minuten und 6 € draußen abends sq001, bei 89 Minuten oder 5 € kein Treffer.
3. Neuziehen mit nur einer Karte lässt Angebot stehen. Skip nach exakt 24 Stunden, Abschluss nach exakt 30 Tagen wieder zulässig. Hidden bleibt auch mit Pausen-Override gesperrt.
4. Doppeltipp und parallele Requests erzeugen höchstens eine offene Karte. Start, Neustart des Containers und Abschluss erhalten Zustand und Verlauf.
5. Seed erneut importieren ergibt 36 unverändert. Eine geänderte ID-Zeile aktualisiert nur deren Inhalt. Fehler in letzter Zeile verhindert auch gültige Änderungen. BOM, Umlaute, zitierte Semikolons, Duplikat, Formeltext, veraltete Vorschau und Export-Rückimport testen.
6. 360 und 412 px ohne horizontales Scrollen. Kein Modell oder Internet für lokale Auswahl nötig. Backup in leeres Volume wiederherstellen und Verlauf vergleichen.

## L7–L11 · Umsetzung in V0.1

### Auswahl und Autosave
Dauer aus minuten ableiten. Kurz 1–120, Abenteuer 121–240, Tagesausflug 241–720. Exakt ein Modus, optional weitere Zeitobergrenze innerhalb des Modus. Über 720 Minuten nur für Altimporte speichern und bei Vorschau als außerhalb des Angebots kennzeichnen. Standard Kurz. Nach Abschluss oder Abbruch Modus und Zeit zurücksetzen. Filteränderungen betreffen nur die nächste Karte. Angebot und gestartete Karte nie automatisch durch einen Wetterwechsel ersetzen.
Alle Filteränderungen direkt per POST /settings in Reihenfolge sichern. Ziehung wartet auf offene Änderungen. Nach bestätigter Transaktion aus Serverstand rendern, auch beim Wiederöffnen. Netzwerkfehler mit „Nicht gespeichert · Erneut versuchen“ zeigen. Dieselbe Aktions-ID wiederverwenden, bei unklarem Ausgang Serverstand neu laden. Keine Offline-Zusage.

### Fortschritt (V0.2 ausgebaut)
Bis 15 Minuten 10 XP, 16–60 Minuten 20 XP, 61–120 Minuten 30 XP, Abenteuer 40 XP, Tagesausflug 50 XP. Nur started → done zählt, auch bei späterer gültiger Wiederholung. XP anhand des Snapshots. Im selben Datenbank-Commit wie done eine Buchung mit run_id als Primärschlüssel schreiben, dann Erfolge mit eindeutigem Code, run_id und UTC-Zeitpunkt freischalten. Level = 1 + ganzzahliger Anteil von Gesamt-XP / 100. Rest modulo 100 als Fortschritt. Keine Bonuspunkte. Jeder Level-Bereich trägt zusätzlich ein Rang-Etikett (die Formel bleibt unverändert): Level 1–4 „Aufbruch“, 5–9 „Wanderer“, 10–19 „Pfadfinder“, 20–39 „Entdecker“, 40–69 „Wegmeister“, ab 70 „Legendär“.

Erfolge als Familien mit Stufen (Bronze/Silber/Gold); Bestands-Codes bleiben als Bronze-Stufe erhalten (keine Migration). Geheimnisse zeigen sich erst bei Freischaltung – gesperrt erscheinen sie als „???" mit vagem Hinweis:
- Losgezogen — erster Abschluss (ohne Stufen)
- Fünf auf einen Streich — 5/15/30 verschiedene abgeschlossene Quest-IDs
- Frische Luft — 3/10/25 Abschlüsse draußen
- Querbeet — 4/7/10 verschiedene abgeschlossene Themen
- Goldene Stunde — 1/5/10 erledigte sunrise- oder sunset-Karten
- Tagesreise — 1/5/10 erledigte Tagesausflüge
- Ausdauer — 10/25/50 Abschlüsse insgesamt
- Themenspezialist — 5/10/15 verschiedene Quests aus demselben Thema
- Geheimnisse: Null-Kosten (Quest mit 0-€-Budget), Legendensucher (Quest aus dem Thema „Legendary“), Regenritter (draußen trotz mindestens 60 % Regenrisiko, aus dem eingefrorenen Kontext – Alt-Runs lösen ihn nie aus), Nachteule (Abend-Quest), Doppelgänger (dieselbe Quest zweimal).

/progress zusätzlich: Kennzahlen-Block (Abgeschlossen/Abgebrochen/Übersprungen/Ausgeblendet, Abschlüsse ohne Abbruch, geschätzte Questzeit, draußen/drinnen, erste/letzte Quest, Themen) und dezente Fortschrittsanzeige gesperrter Stufen (z. B. „7/15“). Keine Ranglisten, keine täglichen Verpflichtungen, kein Druck.

### Gestaltung
Warmweiß #FAF9F6, Anthrazit #202522, Akzent Dunkelgrün #245443. Systemschrift, großzügige Abstände, maximal 560 px Inhaltsbreite. Auf Start nur Wortmarke, dezenter Link „Level 2 · Pfadfinder · 30/100 XP“ als dynamisches Beispiel (V0.2: Rang im Chip; schmale Screens zeigen „Level N · Rang“ ohne XP-Teil), Hauptknopf und eingeklappte Filter. Karte mit Titel, Auftrag, kompakter Metazeile und höchstens einer Wetterzeile. Sekundäraktionen als Textbuttons. Nach Abschluss kurze Bestätigung mit XP und ggf. Erfolg. Details unter /progress. Keine Konfetti-Effekte, Kartenstapel, Soundeffekte oder modalen Belohnungen.

### Wetter und Sonne
Serverseitig Open-Meteo anbinden. Konfigurierbare Beispielwerte LAT=48.41, LON=9.06 als grobe Region Mössingen, keine genaue Nutzerposition. Ohne Konfiguration oder bei WEATHER_ENABLED=false keine externen Anfragen. Bei Einrichtung auf Übermittlung der Koordinaten hinweisen. Auf Karten Referenzort benennen. Quellenlink „Wetterdaten von Open-Meteo“ auf https://open-meteo.com/ und CC BY 4.0 mit Link, eigene Verdichtung kennzeichnen. Dokumentation https://open-meteo.com/en/docs und Konditionen https://open-meteo.com/en/pricing

GET https://api.open-meteo.com/v1/forecast?latitude=48.41&longitude=9.06&hourly=temperature_2m,precipitation_probability&daily=sunrise,sunset&timezone=Europe%2FBerlin&forecast_days=2&timeformat=unixtime

Per separatem Flask-CLI-Worker im Compose-Verbund beim Start und alle 30 Minuten abrufen. Timeout 5 Sekunden, JSON auf vollständige Zeitreihen und plausible Werte prüfen. Letzten gültigen Stand atomar in SQLite ersetzen, je Referenzort getrennt. Keine API-Aufrufe beim Ziehen. Stundenintervalle über Unixzeit mit Europe/Berlin zur Anzeige behandeln. Für draußen Starttemperatur und höchste stündliche Niederschlagswahrscheinlichkeit während der gesamten geplanten Dauer anzeigen. Bei mindestens 60 % Gewicht der betroffenen Karte innerhalb ihres Themas halbieren. Andere Gewichte 1. Keine Wettergarantie. Bei fehlender Abdeckung oder Daten älter als zwei Stunden neutral gewichten und „Wetter nicht verfügbar“ zeigen.
Für sunrise und sunset unabhängig von festen Tageszeiten Ereignis am lokalen Datum prüfen. Nur anbieten, wenn es in 30 bis 60 Minuten einschließlich liegt und in die Dauer passt. Uhrzeit zeigen. Nur gültige Daten für den Ort und Tag bis 24 Stunden Cachealter nutzen. Sonst Spezialkarten auslassen und im leeren Pool erklären. Der Pausen-Override ändert diese Regeln nicht. Für normale tag-Karten draußen bei verfügbaren Sonnenzeiten zusätzlich prüfen, dass Start und geplantes Ende im Tageslicht liegen. Bei fehlenden Daten feste Zeitfenster und Hinweis „Tageslicht selbst prüfen“. Keine Berechnung der tatsächlichen Sichtbarkeit hinter dem Albtrauf.

### Weitere Pflichtprüfungen
7. Zeitgrenzen 120/121, 240/241, 720/721 und Rücksetzung prüfen. Mit aktivem Angebot Filter ändern, neu laden und beide Zustände prüfen.
8. Abschluss mit 90 bisherigen XP und 10 XP Zuwachs ergibt Level 2 und 0/100. Doppelklick, Timeout nach Commit und Retry buchen nur einmal. Alle Erfolge (Stufen und Geheimnisse) jeweils knapp unter und an der Schwelle testen. Abbruch ergibt null XP.
9. API mit Fixtures simulieren. Sonnenabstand 29/30/60/61 Minuten, Sommerzeitwechsel, Regen 59/60 %, verspätete Rückkehr, fremder Standort, deaktivierter Worker, Timeout, beschädigtes JSON und abgelaufener Cache. Ziehen ohne Netzwerk testen.
10. Fortschritt nach Katalogänderung, Neustart und Restore identisch. 36 Seed-Zeilen, davon 30 kurz, drei Abenteuer und drei Tagesausflüge. Alte 30-Zeilen-Datei bleibt importierbar.
