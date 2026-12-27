# Progress — Iterationsstand

Legende: ✔ fertig + getestet · ◐ fertig, Prüfung extern ausstehend · ✗ offen

## Iteration 0 — Unterlagen und Umgebung

- ✔ 01–04-Header + quests.csv analysiert (36 Quests: 30 kurz, 3 Abenteuer,
  3 Tagesausflüge).
- ✔ Umgebung geprüft: Python 3.14.4, pytest 9.2.0, Flask 3.1.3, SQLite
  3.50.4, Git 2.52. **Docker und Node fehlen lokal** (→ Kennzeichnung in
  Bericht/TESTING).

## Iteration 1 — Foundation und vertikaler Durchstich

- ✔ App-Factory, Konfiguration (Umgebung/.env, kein festes Geheimnis),
  Fehler-Handler. (Host-Allowlist später auf Betreiber-Wunsch entfernt.)
- ✔ SQLite-Schema (10 Tabellen) + Seed (nur bei Erstinitialisierung,
  `seeded`-Flag); Seed-Verteilung 30/3/3 getestet.
- ✔ Engine als pure Funktion (injizierbare Zeit/Zufallsquelle).
- ✔ Startseite → Ziehen → Karte → Start → Abschluss (vertikaler Durchstich).
- ✔ Smoke-Tests (5) grün.

## Iteration 2 — Zustände, Filter, Persistenz, Wetter, Gamification

- ✔ Zustandsmaschine (offered/started/done/aborted/skipped/hidden) mit
  atomaren Übergängen; Konflikte → 409.
- ✔ Idempotenz (`processed_actions`, Replay), CSRF, `action_id`-Validierung.
- ✔ Parallele Draws: partielles Unique-Index pro Sitzung **und** global
  (2. Index als Reaktion auf den Race-Test – siehe CHANGELOG).
- ✔ Sitzungsregeln: 30-Minuten-Regel, offener Karte hält Sitzung,
  `first_start_ordinal` (Pilotquote), Sitzungsstatistik in /manage.
- ✔ Filter (Modus/Minuten/Budget/Ort) mit Autosave (POST /settings) und
  Reset nach Abschluss; Filterwechsel bei aktivem Angebot getestet.
- ✔ Wetter-Worker (CLI), Payload-Validierung, atomarer Cache, Frische-
 regeln (2 h/24 h), Sonnenfenster (30–60 min + Dauer), Regen-Gewichtung,
  Tageslicht-Prüfung, „Wetter nicht verfügbar"/„Tageslicht selbst prüfen".
- ✔ Gamification: XP aus Snapshot, Level-Formel, sechs Erfolge, Buchung
  mit run_id-PK im done-Commit.
- ✔ Verlauf/Fortschritt/Verwaltung (SSR), Bestätigung mit XP/Erfolg.
- ✔ Gestaltung: Tokens, 560 px, Textbuttons, keine modalen Belohnungen;
  Webmanifest + Icons (reiner-Python-Generator `tools/make_icons.py`).
- ✔ Tests: Engine 38, API 26, Gamification 28, Persistenz 7 (parametrisiert
  gezählt) → grün.

## Iteration 3 — CSV-Vertrag

- ✔ Parse/Validierung/Vorschau/Upsert/Export/Seed nach Vertrag
  (docs/CSV-IMPORT.md); echter csv-Parser; BOM; Quoting; Duplikat- und
  Größenlimits; > 720 min als Altimport; hidden/Round-Trip-Tests.
- ✔ Zweistufiger Import (Token, einmalig, Katalogversion-Bindung).
- ✔ 27 CSV-Tests grün; Mitlieferung `quests.csv` selbst als Test.

## Iteration 4 — Betrieb und Deployment

- ✔ Dockerfile (unprivilegiert, Healthcheck, Gunicorn), compose.yaml
  (web + weather-worker, Volume, 127.0.0.1-Bindung), .dockerignore.
- ✔ **Konfigurationsfreier Docker-Start:** compose.yaml ohne `env_file`
  (das jeden Start ohne `.env` abgebrochen hätte); alle Werte als
  Interpolations-Defaults – `.env` optional. Ohne Konfiguration: nur
  Loopback, Wetter aus, Schlüssel wird im Volume erzeugt.
- ✔ **LXC-Installpfad:** `deploy/install-lxc.sh` (idempotent: Benutzer,
  Verzeichnisse, Venv, systemd-Units, Timer) + `deploy/odyssey-web.service`,
  `odyssey-weather.service`, `odyssey-weather.timer`, `odyssey.env`.
- ✔ `flask weather-fetch`: Exit 0 bei „nicht konfiguriert" (Timer wird nicht
  „failed"); Exit 1 nur bei echtem Abruffehler.
- ✔ **Live-Verifikation Open-Meteo:** echter API-Abruf bestanden
  (48 Stundenpunkte + Sonnenauf/-untergang im Cache, Exit 0).
- ✔ .env.example ohne Geheimnisse; README (Start, privater Zugriff,
  Update, Backup, Restore, Rollback – via docs/DEPLOYMENT.md).
- ◐ Docker-Build/Container-Lauf: **lokal nicht prüfbar** (Docker fehlt) –
  Prüfschritte in docs/DEPLOYMENT.md Variante A.
- ◐ LXC-Installation auf echtem PVE: **vom Betreiber auszuführen** –
  mit einem Befehl startklar via `deploy/install-lxc.sh`
  (docs/DEPLOYMENT.md Variante B).

## Iteration 5 — Abnahme und Doku

- ✔ Abnahmeprüfungen 1–5, 7–10 automatisiert abgedeckt (docs/TESTING.md).
- ✔ E2E-Smoke gegen echten Dev-Server (JSON- **und** No-JS-Pfad).
- ✔ README, AGENTS.md, CHANGELOG.md, docs/{ARCHITECTURE,DEPLOYMENT,
  TESTING,CSV-IMPORT,BACKLOG,PROGRESS}.md.
- ◐ Abnahme 6 (Breiten 360/412 px) und Mobilgerät-/Tailscale-Prüfung:
  **manuell nach Deployment** (Anleitung in docs/TESTING.md).

## V0.1.1 — UI/UX-Verfeinerung (Branch `feature/v0.1.1-ui-ux-refinement`)

Ausgangspunkt: Browser-QA-Durchlauf mit Playwright (Chromium) über die
bestehende V0.1-Oberfläche bei 5 Viewports (360×800, 390×844, 412×915,
768×1024, 1440×900). Befunde als P0–P4 in Commits umgesetzt:

- ✔ **P0 – Bugfixes:** persistente Session-Slots für Empty-State und
  Bestätigung (reload-sicher), Toast `[hidden]`, Submit-Buttons in allen
  Formularen, Ziehung wartet auf offene Filter-Änderungen (+ Retry-Plan),
  Accept-Header-Klassifizierung korrigiert (`_wants_json`).
- ✔ **P1 – Filtermodell:** kumulative Zeitobergrenze (Presets
  30/60/120/240/720, Default 120), optionales `exclusive` („Nur diese
  Größenordnung") reproduziert alte Modi exakt; Migration über
  `settings_version=2` (Bestandsfilter bleiben erhalten); Engine
  `_candidate_pool`/`count_available` als gemeinsame Source of Truth.
- ✔ **P2 – Design-System + Branding:** Token-Palette, Dark Mode,
  Höhenlinien-Muster, Boden-Navigation, Nadel-Logo/Icons (BUG-008:
  doppelte ×255-Skalierung in `make_icons.py` behoben), `/settings`
  statt `/manage`.
- ✔ **P3 – Startseite neu:** Wetter-Kontextleiste (nur echter Cache),
  Hero, Live-Chips (`POST /filter-count`), Filter-Bottom-Sheet
  (details/summary, No-JS-fähig), Themen-Icons + Meta-Chips auf Karten,
  gestartete Karte mit Startzeit/vergangener Zeit, Level-Balken in der
  Bestätigung, einmalige Lockerungs-Angebote im Empty-State.
- ✔ **P4 – Feinschliff:** tote footer-nav-CSS entfernt; Verlauf/Erfolge/
  Einstellungen/Fehlerseite mit neuer Shell verifiziert.
- ✔ **Live-Zählung** als lesender Endpoint ohne Ziehungspfad-
  Nebenwirkungen (keine Historien-/Draw-Seiteneffekte).
- ✔ Suite 153 → **187 Tests** (+34), alle grün; Browser-Verifikation
  (Playwright) je Commit-Stufe bestanden, inkl. No-JS-Pfad, 404-Seite,
  Touch-Ziele ≥ 48 px, kein horizontales Scrollen bei 360 px.
- ✔ Vorher-/Nachher-Screenshots (9 + 14 PNG) außerhalb des Repos in
  `%TEMP%\opencode\odyssey-shots\before\` bzw. `…\odyssey-shots\after\`
  (bewusst nicht im Repo – keine Binär-Dateien im Versionsverlauf).

### Abweichung vom Pflichtenheft (freigegeben)

- L7 „Zeit-Modi": strikte Bänder (Kurz/Abenteuer/Tagesausflug) werden
  durch eine kumulative Obergrenze mit optionalem Größenordnungs-
  Exclusive ersetzt. Begründung: bei „bis 4 h" passen auch kurze
  Quests (bisherige Hürde), Empty-Pools sinken; `exclusive=1` hält das
  alte Verhalten bereit. Die Migration überführt Bestandsfilter treu
  (Meta-Flag `settings_version`).

## V0.2 — Gamification-Ausbau (Branch `feature/gamification-ausbau`)

Auftrag des Betreibers (2026-12-27, nach Rückfrage-Runde): Komplettpaket
– mehr Erfolge, Level-Titel, Statistiken – bei **haltenen XP-Werten und
Level-Formel aus dem Pflichtenheft**, Stufen-System, mehrere Erfolge,
versteckte Erfolge, Grenzen ohne Ranglisten/Verpflichtungen. Freigabe für
die Pflichtenheft-Abweichung („sechs Erfolge" → 27) und die Doku
(Pflichtenheft + CHANGELOG) erteilt.

- ✔ `gamification.py`: Register auf 27 Erfolge erweitert – Bestands-Codes
  bleiben als Bronze-Stufe (keine Migration, Idempotenz/unveränderte
  Buchung mit `run_id`-PK), fünf Familien mit Stufen, zwei neue Familien
  (Ausdauer, Themenspezialist), fünf Geheimnisse; `rank_for_level` +
  `level_info(...)["rank"]` (Formel unverändert); `achievement_overview`
  für die gruppierende Anzeige; Historie-Auswertung in einer Pass über
  alle `done`-Snapshots (inkl. eingefrorenem `context.max_precip`).
- ✔ XP-Regeln unverändert laut Pflichtenheft (Abnahme 8 bleibt grün).
- ✔ UI: Level-Chip „Level N · Rang" (responsiv: XP-Teil ab ≤ 540 px
  ausgeblendet, 360-px-Gate), `/progress`-Hero mit Rang + Erfolge-Zähler,
  Kennzahlen-Block (`store.progress_stats` über `json_extract`,
  katalogänderungsfest), Familien-Gruppierung mit dezenter
  Stufen-Fortschrittsanzeige, Geheimnisse-Sektion („???" + Hinweis),
  Bestätigung mit Stufen-Name und „Geheimnis enthüllt".
- ✔ `_build_context` friert `max_precip` strukturiert ein (Regenritter);
  Alt-Runs lösen den Erfolg bewusst nie aus.
- ✔ Tests: 187 → **229** (+42): `test_gamification.py` 28 → 61, neu
  `test_fortschritt_ui.py` (9); Bestands-Tests dollen die 0-€-Quest ab,
  damit „Null-Kosten" nicht ungewollt mitzündet. Alle grün.
- ✔ Doku: `02-Pflichtenheft.md` (Fortschritt V0.2, Gestaltung, Abnahme 8),
  `01-Lastenheft.md` (L9), CHANGELOG (Hinzugefügt/Abweichung/QA),
  README, AGENTS/CONTRIBUTING/TESTING (Testzahl), ARCHITECTURE;
  `__version__ = "0.2.0"`.
- ◐ Browser-QA des Chips (360 px ohne horizontales Scrollen, Dark-Kontrast
  der neuen Klassen): lokal nicht prüfbar (kein Node/Docker) – Chip
  konservativ skaliert; Prüfschritte in docs/TESTING.md.

## Offene Punkte (bewusst)

- Docker-/Browser-/Geräte-Prüfungen (extern, nicht in dieser Umgebung
  möglich) – gekennzeichnet, nicht als bestanden geführt.
- Push zu Remote und Echt-Homelab-Deployment: erst nach expliziter Freigabe.