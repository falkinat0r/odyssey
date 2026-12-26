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

## Offene Punkte (bewusst)

- Docker-/Browser-/Geräte-Prüfungen (extern, nicht in dieser Umgebung
  möglich) – gekennzeichnet, nicht als bestanden geführt.
- Push zu Remote und Echt-Homelab-Deployment: erst nach expliziter Freigabe.