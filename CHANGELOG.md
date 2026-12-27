# Changelog

Alle nennenswerten Änderungen dieses Projekts. Format orientiert sich an
[Keep a Changelog](https://keepachangelog.com/de/1.1.0/); Versionsschema:
bis V0.1abnahme `V0.x`, danach semantisch.

## [Unveröffentlicht] – v0.2 (Katalog-Kuratie und Gamification-Ausbau)

### Hinzugefügt

- **Gamification-Ausbau (freigegeben):** Aus den sechs initialen Erfolgen
  werden **27 Erfolge** – fünf Familien mit **Stufen** (Bronze/Silber/Gold;
  die Bestands-Codes bleiben als Bronze-Stufe erhalten, keine Migration),
  zwei neue Familien (**Ausdauer** 10/25/50 Abschlüsse,
  **Themenspezialist** 5/10/15 verschiedene Quests je Thema) und **fünf
  Geheimnisse** (Null-Kosten, Legendensucher, Regenritter, Nachteule,
  Doppelgänger), die gesperrt als „???" mit vagem Hinweis erscheinen.
- **Ränge:** Das Level bleibt rein numerisch (Formel laut Pflichtenheft
  unverändert: `1 + floor(Gesamt-XP/100)`), trägt aber je Level-Bereich
  ein Etikett: Aufbruch (1–4), Wanderer (5–9), Pfadfinder (10–19),
  Entdecker (20–39), Wegmeister (40–69), Legendär (ab 70). Sichtbar im
  Level-Chip („Level N · Rang“), im `/progress`-Hero und in der
  Abschluss-Bestätigung.
- **`/progress` ausgebaut:** Kennzahlen-Block (Abgeschlossen/Abgebrochen/
  Übersprungen/Ausgeblendet, Abschlüsse ohne Abbruch in %, geschätzte
  Questzeit, draußen/drinnen, erste/letzte Quest, Themen) – rein lesende
  Aggregation über die Snapshots (`store.progress_stats`, json_extract).
  Erfolge nach Familie gruppiert; gesperrte Stufen zeigen dezent den
  Zählstand („7/15“). Geheimnisse in eigener Sektion.
- **Bestätigung:** Stufen-Name („Fünf auf einen Streich · Bronze“) und
  eigenes Label „Geheimnis enthüllt“ für Geheimnisse; Level-Zeile mit Rang.
- **Regenritter-Datenbasis:** `_build_context` friert das Regenrisiko
  strukturiert (`context.max_precip`) beim Ziehen ein. Alt-Runs tragen das
  Feld nicht und lösen den Erfolg bewusst nie aus (keine Nachtragung).
- **Version:** `app.__version__ = "0.2.0"`.

### Geändert

- **`quests.csv` erweitert und kuratiert: 36 → 123 → 100 Quests.** Der
  Betreiber hat den Katalog zunächst um 87 `ody27_*`-Zeilen auf 123
  Quests erweitert, anschließend die 23 inaktiven Alt-Queste (`aktiv=0`)
  aus dem ursprünglichen 36er-Katalog entfernt. Endbestand: 87
  `ody27_*`-Zeilen + 13 aktive `sq`-Quests – alle 100 aktiv. Verteilung:
  63 kurz / 24 Abenteuer / 13 Tagesausflüge; Themen u. a. Natur,
  Roadtrip, Auszeit, Legendary. Die Datei besteht die
  CSV-Vertrags-Validierung (`fatal is None`, keine Fehler) und den
  Export-Round-Trip.
- **Tests katalog-agnostisch gemacht:** Seed-/Export-/Verteilungs-
  Assertions leiten die Expected-Zahlen aus `quests.csv` ab
  (`conftest.seed_quest_rows()`) statt 36/37 hart zu kodieren –
  Invariante bleibt „DB-Seed == CSV". Umbenannt:
  `test_seed_36_quests` → `test_seed_entspricht_csv_katalog`,
  `test_seed_verteilt_30_3_3` → `test_seed_verteilt_wie_csv`,
  `test_erste_karte_aus_36_seed_karten` → `test_erste_karte_aus_seed_katalog`.
- **Folgeregeln katalog-agnostisch nachgezogen:** Fünf CSV-/Gamification-
  Tests nutzten noch fixe IDs (`sq004`–`sq007`), die die Kuratie 12/2026
  entfernt hatte. Sie leiten ihre IDs jetzt aus `seed_quest_rows()` ab –
  die Suite bleibt damit auch bei künftigem Katalog-Umbau grün.
- **Betriebs-Hinweis:** Bestandsinstallationen werden **nicht** automatisch
  neu geseeet (das `seeded`-Flag verhindert das). Den 100-Quest-Katalog
  einspielen über CSV-Import (`/settings` → Katalog) oder frische
  Installation. Der Import löscht nie Bestandszeilen: die 23 entfernten
  Alt-Queste bleiben auf Bestandsinstallationen als inaktive Zeilen
  bestehen und werden deshalb nie angeboten.
- **Doku nachgezogen:** `02-Pflichtenheft.md` (Abschnitt „Fortschritt"
  jetzt mit Rängen, Stufen und Geheimnissen; Abnahme 8 prüft alle Erfolge)
  und `01-Lastenheft.md` (L9) auf V0.2 gehoben.
- **Sicherheit-Härtung (Code-Scanning-Autofix, PR #1):** Host-Allowlist
  (`ALLOWED_HOSTS`) wieder eingeführt – Requests mit unerlaubtem Hostnamen
  bekommen 403; Default `localhost,127.0.0.1,::1`, für Tailscale-/LAN-
  Zugriff den eigenen Hostnamen in `.env` setzen. Zusätzlich: Upload-Limit
  (`MAX_CONTENT_LENGTH`, 413 bei Überschreitung), Sicherheits-Header
  (`X-Frame-Options: DENY`, CSP `frame-ancestors 'none'`) und härtere
  Dateirechte im LXC-Installer (App-Verzeichnis root:eigen, Venv
  schreibgeschützt). Die 0.1.0-Notiz „Host-Allowlist entfernt" ist damit
  überholt.
- **`compose.yaml`:** `ALLOWED_HOSTS` wird jetzt auch an den Container
  weitergereicht – ohne diese Zeile wäre die `.env`-Variable im Docker-
  Pfad wirkungslos geblieben (Tailscale-Hostname sonst → 403).

### Abweichung vom Pflichtenheft (freigegeben)

- **„Sechs Erfolge" (L9) werden durch 27 Erfolge ersetzt** – Stufen-Familien
  (Bronze/Silber/Gold), zwei neue Familien und fünf Geheimnisse. XP-Werte,
  Level-Formel und „keine Bonuspunkte" bleiben unverändert laut
  Pflichtenheft; keine Ranglisten, keine täglichen Verpflichtungen.
  Freigabe des Betreibers: 2026-12-27 (Rückfrage-Runde zu Umfang, Stufen,
  Geheimnissen, Grenzen und Doku).

### QA & Tests

- Suite: **232 pytest-Tests** (V0.2: +45 gegenüber V0.1.1), alle grün.
  Neu: `test_gamification.py` auf 61 Tests erweitert (Stufen knapp
  unter/an der Schwelle, Geheimnisse, Register-Konsistenz, Ränge an
  Grenzen, Übersicht), `test_fortschritt_ui.py` (9) für Rendering,
  Kennzahlen und Bestätigungs-Labels sowie drei Smoke-Tests der
  Sicherheit-Härtung (fremder Host → 403, Frame-Embedding verhindert,
  über-großer Upload → 413).
- Browser-QA (360-px-Chip, Dark-Kontrast der neuen Klassen): **extern
  ausstehend** – lokal ohne Node/Docker nicht prüfbar; der Chip wurde
  konservativ skaliert (XP-Teil ab ≤ 540 px ausgeblendet). Prüfschritte
  in `docs/TESTING.md`.

## [0.1.1] – 2026-12-26

UI/UX-Verfeinerung auf Basis eines Browser-QA-Durchlaufs (Playwright,
5 Viewports). Kein Datenverlust: Quest-Historien, XP, Erfolge und der
CSV-Vertrag bleiben unverändert; alte Filter werden migrationstreu
übernommen (Meta-Flag `settings_version=2`).

### Behoben

- **Leere Fehler-Toasts:** Fehlermeldungen wurden teils ohne Text
  gerendert; Toast-Leiste hat jetzt `[hidden]`-Support und aussagekräftige
  deutsche Meldungen für jeden Fehlerzustand.
- **Empty-State überlebte keinen Reload:** Der Hinweis „keine passende
  Quest" ging beim Neuladen verloren; jetzt persistenter
  Session-Slot (`pending_empty`) mit Reload-Sicherheit.
- **Bestätigung nach Quest-Abschluss ging beim Reload verloren:**
  ebenfalls persistenter Slot (`pending_confirmation`),abbrechbar über
  neuen Endpoint `POST /dismiss-confirmation`.
- **Filter-Formular ohne Submit-Button** (und damit ohne JS nicht
  nutzbar): expliziter „Anwenden"-Button in allen Formularen.
- **Ziehung trotz fehlgeschlagenem Speichern der Filter:** Filter-
  Änderungen laufen jetzt über eine Queue; die Ziehung wartet auf
  offene Änderungen und bietet nach Netzwerkfehlern einen Wieder-
  holungsplan mit derselben `action_id` an (Idempotenz schützt doppelt).
- **Browser-Accept-Header `*/*;q=0.8` wurde als JSON-Client fehl-
  klassifiziert:** `_wants_json` prüft jetzt nur explizite JSON-Akzept-
  zepte; Formular-POSTs bleiben Formulare.
- **PWA-Icons waren leere weiße Quadrate:** `make_icons.py` skalierte
  Farben doppelt (×255 twice); korrigiert und pixelgeprüft (Nadel-
  Motiv, dunkelgrün auf warmweiß).
- **Dark-Mode-Kontrast:** Primary-Textfarben (aktiver Nav-Item, Chips,
  XP-Balken, Fokus-Ringe, Retry-Button) lieferten dunkel nur ~2,1–2,6:1
  (< 4,5:1). Neuer Token `--primary-text` (hell = `#245443` wie
  bisher, dunkel = `#6bab92`); schlechtester gemessener Kontrast nach
  dem Fix 6,10:1 (Playwright-Messung, beide Farbschemata).

### Hinzugefügt

- **App-Shell:** Kopfzeile mit Marke (Nadel-Motiv) + Level-Chip, fixe
  Boden-Navigation (Entdecken · Verlauf · Erfolge · Einstellungen) mit
  `aria-current`; `/manage` leitet auf `/settings` um (Katalog-
  verwaltung + CSV-Import/Export dorthin ziehen).
- **Design-System** (`style.css`): Token-Palette (warmweiß `#FAF9F6`,
  Surface `#FFFFFF`, Primary `#245443`, Primary-Dark `#173D30`,
  Anthrazit `#202522`, Sekundärtext `#68716B`, Linie `#E3E7E2`,
  Akzent `#C39A57` nur für Icons/Grafik – Kontrast auf Text < 4,5:1),
  Dark Mode via `prefers-color-scheme`, dezentes Höhenlinien-Muster,
  Karten/Meta-Chips/Buttons ≥ 48 px Touch-Ziele.
- **Neues Filtermodell:** kumulative Zeitobergrenze (Presets 30/60/120/
  240/720, Default 120) statt strikter Modi; optional „Nur diese
  Größenordnung" (`exclusive`) reproduziert die alten Bänder exakt.
  Legacy-`mode`-Werte werden weiterhin akzeptiert und übersetzt.
- **Live-Trefferzahl:** neuer lesender Endpoint `POST /filter-count`
  (teilt `_candidate_pool`/`count_available` mit der Engine – eine
  Source of Truth, keine Ziehungspfad-Nebenwirkungen); Chip auf der
  Startseite + Zähler im Filter-Sheet aktualisieren sich nach jeder
  Filteränderung.
- **Startseite neu:** Wetter-Kontextleiste (nur bei frischem Cache:
  Ort, Temperatur, Regenrisiko 6 h, Sonnenauf/-untergang – keine
  erfundenen Werte), Hero-Aktion, Chip-Zeile mit aktiven Filtern,
  Filter als Bottom-Sheet (`details`/`summary`, ohne JS funktions-
  fähig, ESC schließt).
- **Quest-Karte:** Themen-Icon (9 Theme-Zuordnungen), Meta-Chips
  (Zeit/Budget/Ort/Thema + Sonnenereignis), gestartete Karte zeigt
  Startzeit + laufende Zeitspanne (servergerendert, per JS alle 30 s
  nachgetaktet).
- **Bestätigungsansicht:** Level-Fortschrittsbalken nach XP.
- **Leerer Pool:** einmalige Lockerungs-Angebote (relax) als
  Einzelfeld-Parameter auf `/draw` – sie weiten NUR genau diese eine
  Ziehung, gespeicherte Filter bleiben unangetastet (L7); Cooldown-
  Lockerung bleibt beim bestehenden „Trotzdem ziehen".
- **Version:** `app.__version__ = "0.1.1"`, sichtbar im Footer.

### Geändert

- Startseite rendert statt Karten-Stapel eine klare Hero-Ansicht;
  die Kartenaktionen bleiben identisch (Starten/Abschließen/Abbrechen/
  Neu ziehen/Dauerhaft ausblenden).
- `/filter-count` ist bewusst schreibschutz: nur Count, keine
  Zustandsänderung, keine Historienebenwirkungen.
- Footer-Navigation entfernt (durch Boden-Navigation ersetzt);
  zugehörige CSS-Regeln gelöscht.
- README-Features-Abschnitt auf V0.1.1 gehoben; Testzahl 153 → 187.

### Abweichung vom Pflichtenheft (freigegeben)

- **Kumulative Zeitobergrenze ersetzt strikte Zeit-Modi** (L7): bei
  4 Stunden passen auch 30-Minuten-Quests; „Nur diese Größenordnung"
  stellt das alte Verhalten her. Begründung + Migrationspfad in
  `docs/PROGRESS.md` (Abschnitt V0.1.1).

### QA & Tests

- Playwright-Browser-QA über 5 Viewports (360×800, 390×844, 412×915,
  768×1024, 1440×900): kein horizontales Scrollen, keine über-
  deckenden Elemente (Okklusionsprüfung `elementFromPoint`),
  Touch-Ziele ≥ 48 px, Textkontrast ≥ 4,5:1 in beiden Farbschemata
  (gerechnet aus Computed Styles), leere Toasts behoben, No-JS-
  Formulare funktionsfähig. Zusätzlich: Live-Zählung == Engine-Zählung
  (`/filter-count` vs. `/state`, drei Filterkombinationen), Race-Bedingung
  (4 parallele Draws → höchstens eine offene Karte), Netzwerk-
  Unterbrechung (`/filter-count` abgebrochen → kein leerer Toast,
  Seite bleibt funktionsfähig), Empty-State überlebt Reload.
  Vorher-/Nachher-Screenshots liegen außerhalb des Repos (Temp-
  Verzeichnis, siehe `docs/PROGRESS.md`).
- Suite: **187 pytest-Tests** (V0.1.1: +34 gegenüber V0.1), alle grün.
  Neue Tests: Filtermodell/Migration, Live-Zählung, Wetterstrip nur
  mit frischem Cache, Empty-Relax-Optionen, Started-Ansicht.

## [0.1.0] – V0.1 (Iterationen 0–6)

### Hinzugefügt (V0.1, Iterationen 0–6)

- **Foundation:** App-Factory, Konfiguration aus Umgebung/`.env`
  (keine fest codierten Geheimnisse; `SECRET_KEY` wird sonst erzeugt und im
  Datenverzeichnis persistiert), SQLite-Schema mit Seed aus `quests.csv`
  (36 Quests), zentrale Fehlerbehandlung.
- **Engine:** pure Auswahllogik mit injizierbarer Zeit- und Zufallsquelle –
  Zeit-Modi (Kurz/Abenteuer/Tagesausflug), Tageszeit-Fenster (Europe/Berlin),
  Budget-/Ortsfilter, Sperrfristen (30 Tage/24 h), Themen-Balance,
  Wettergewichtung (Regen ≥ 60 % → Gewicht 0.5), Sonnenregeln
  (Ereignis in 30–60 min, passend zur Dauer), Tageslicht-Prüfung für
  Outdoor-Tag-Karten, Diagnosen für den leeren Pool.
- **Web-App:** Startseite mit einer Hauptaktion und eingeklappten Filtern,
  Karte (Titel/Auftrag ohne Aufklappen, Metazeile, max. eine Wetterzeile),
  Start/Abschließen/Abbrechen/Neu ziehen/Dauerhaft ausblenden (+Wieder-Einblenden),
  Bestätigung mit XP/Erfolg, Verlauf, Fortschritt (Level, XP-Balken, sechs
  Erfolge), Verwaltung (Katalogliste, CSV-Import mit Vorschau/Bestätigung,
  Export, Pilot-Sitzungsstatistik).
- **Zustandsmaschine & Robustheit:** CSRF-Pflicht, `action_id`-Idempotenz
  (Replay), atomare Zustandsübergänge, partielles Unique-Index gegen
  Doppelbuchung (pro Sitzung **und** global), Sitzungsregeln (30-Minuten-Regel,
  offener Karte hält Sitzung, erste Start-Kartennummer je Sitzung).
- **Wetter:** Open-Meteo-Worker (CLI, alle 30 min, Timeout 5 s),
  Payload-Validierung, atomarer SQLite-Cache pro Referenzort, Frische-Regeln
  (2 h Anzeige/Gewichtung, 24 h Sonnenzeiten), Attribution/Links (CC BY 4.0).
  Ohne Konfiguration oder bei `WEATHER_ENABLED=false`: keine externen Anfragen.
- **Gamification:** XP-Tabelle aus dem Snapshot, Level-Formel
  (`1 + floor(Gesamt-XP/100)`), sechs Erfolge mit Schwellen aus der Historie,
  Buchung mit `run_id` als Primärschlüssel im selben Commit wie `done`.
- **CSV-Vertrag:** Parse/Validierung/Vorschau/transaktionales Upsert/Export/
  Seed; echte `csv`-Parser, Semikolon, UTF-8 mit optionaler BOM, exakte
  Kopfzeile, ID-Muster, Textlimits, Formelzeichen-Schutz, Duplikat- und
  Größenlimits, > 720 min als „außerhalb des Angebots", Export ohne
  hidden-Spalte, Rückimport erhält hidden.
- **UI/Gestaltung:** Mobile-First, maximal 560 px, warmweiß/Anthrazit/
  Dunkelgrün, Systemschrift, Webmanifest + PNG-Icons (reiner-Python-Generator),
  Homescreen-tauglich; dünnes JavaScript-Layer (Fetch-Submit, Toasts,
  Filter-Autosave) – ohne JS voll funktionsfähig.
- **Betrieb:** Dockerfile (unprivilegiert, Healthcheck), `compose.yaml`
  (web + weather-worker, Volume `/data`, Bindung nur 127.0.0.1:8080,
  **konfigurationsfrei startbar**: Defaults per Interpolation, `.env`
  optional), `.env.example` ohne Geheimnisse, `deploy/` mit LXC-Installation
  (`install-lxc.sh`, systemd-Units `odyssey-web`/`odyssey-weather` + Timer).
- **Tests:** 153 pytest-Tests (Engine-Reproduzierbarkeit, Abnahmeptest-
  Fixtures, API/Idempotenz/Parallelität, CSV-Vertrag, Wetter-Fixtures,
  Gamification-Schwellen, Persistenz/Restore).
- **Dokumentation:** README (Start, privater Zugriff, Annahmen), AGENTS.md,
  CHANGELOG.md, docs/{ARCHITECTURE,DEPLOYMENT,TESTING,CSV-IMPORT,BACKLOG,
  PROGRESS}.md.

### Geändert

- `store.create_run`/`quest_snapshot` akzeptieren DB-Zeilen und
  Engine-`QuestRow` (Schnittstelle vereinheitlicht).
- Wetter-Worker endet ohne Konfiguration nicht mehr, sondern bleibt im
  Ruhezustand (keine Restart-Schleife im Compose-Dienst).
- `compose.yaml`: Bind-Adresse per `ODYSSEY_BIND_IP` konfigurierbar
  (Default 127.0.0.1); Host-Port per `ODYSSEY_HOST_PORT`. Damit ist
  LAN-Zugriff ohne Hand-Editing der compose-Datei möglich (pull-sicher).
- **Host-Allowlist (`ALLOWED_HOSTS`) entfernt** – auf explizite Anweisung
  des Betreibers: die App bedient jeden Host-Header (privater
  Single-User-Dienst im LAN/Tailnet). Damit entfällt der DNS-Rebinding-
  Schutz; bewusste Abweichung vom Pflichtenheft (dort steht
  „Host-Allowlist"). `ALLOWED_HOSTS` in `.env` wirkt nicht mehr.
- `flask weather-fetch`: Exit-Code 0 bei „nicht konfiguriert" (gültiger
  Ruhezustand, damit der systemd-Timer nicht als fehlgeschlagen gilt);
  Exit-Code 1 nur bei wirklich fehlgeschlagenem Abruf.
- Live-Verifikation des Open-Meteo-Abrufs gegen die echte API bestanden
  (Cache mit 48 Stundenpunkten + Sonnenauf/-untergang gefüllt).

### Nicht durchgeführt / bekannte Grenzen

- Docker-Build und Container-Lauf lokal **nicht geprüft** (Docker fehlt in
  der Entwicklungsumgebung); Prüfschritte in `docs/DEPLOYMENT.md`.
- Browser-Breitenprüfungen (360/412 px) und Mobilgerät-/Tailscale-Prüfung
  lokal **nicht durchgeführt** (kein Browser-Automatisierungstool verfügbar);
  exakte Prüfschritte in `docs/TESTING.md`.