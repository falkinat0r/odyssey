# AGENTS.md — Leitplanken für Agenten und Coding-Assistenten

Dieses Repository enthält **ODYSSEY**, einen selbst gehosteten persönlichen
Sidequest-Generator (Python/Flask/SQLite). Bevor du etwas änderst: lies
diese Datei, dann `01-Lastenheft.md`, `02-Pflichtenheft.md` und `quests.csv`.

## Verbindliche Quellen

1. `02-Pflichtenheft.md` ist bei Widersprüchen **maßgeblich** (Tech-Spec).
2. `01-Lastenheft.md` definiert die fachlichen Anforderungen (L1–L11).
3. `04-Questgenerator.md` beschreibt die Idee; `quests.csv` ist der
   verbindliche Seed-Katalog (exaktes Format; aktuell 100 Quests seit der
   Kuratie 12/2026).
4. `docs/` enthält die operative Dokumentation (Architektur, Deployment,
   Testing, CSV-Vertrag, Backlog, Progress).

## Nicht ohne ausdrückliche Freigabe tun

- **Push** zu einem Remote (`git push`), öffentliches Deployment,
  Internet-Veröffentlichung.
- Änderungen an **echter Homelab-Infrastruktur** (PVE-Host, Container,
  Netzwerke, Tailscale-Konfiguration) – Deployment-Anleitungen gehören in
  `docs/DEPLOYMENT.md`, ausgeführt wird sie nicht hier.
- **Löschen von Nutzerdaten** (SQLite-Datei, Volume, Backups).
- Hinzufügen kostenpflichtiger Dienste oder externer Abhängigkeiten mit
  Lizenz-/Kostenpflicht.

Lokale **Git-Commits sind erlaubt** und erwünscht (kleine, logische Schritte,
deutsche Commit-Meldungen im Stil der Historie).

## Architektur-Regeln (nicht brechen)

- **Engine ist pur:** `app/engine.py` darf keine IO machen; Zeit und
  Zufallsquelle werden injiziert. Neue Auswahlregeln dorthin, nicht in Views.
- **Kein Netzwerk im Ziehungspfad:** Wetter kommt ausschließlich aus dem
  SQLite-Cache (`app/weather.py` + CLI-Worker). Kein API-Call in `views.py`.
- **Runs sind Snapshot-basiert:** Karten bewahren ihren unveränderlichen
  JSON-Snapshot plus eingefrorenen `context` (Wetterzeile, Sonnenereignis).
  Katalogänderungen oder Wetterwechsel ersetzen bestehende Karten nie.
- **Idempotenz bleibt:** Jeder POST trägt `csrf_token` + `action_id`;
  verarbeitete Aktions-IDs landen in `processed_actions` (Replay).
  Zustandswechsel laufen atomar über SQL-`WHERE`-Bedingungen und
  `with conn:`-Transaktionen.
- **Eine offene Karte:** partial unique indexes
  `idx_runs_one_open_per_session` und `idx_runs_one_open_global` garantieren
  die Single-User-Invariante. Nicht entfernen.
- **Keine Geheimnisse im Repo:** Secrets nur via Umgebung/`.env`
  (Vorlage `.env.example`); `SECRET_KEY` wird sonst zur Laufzeit erzeugt und
  im Datenverzeichnis persistiert.
- **Keine Mock-Daten im Produktivpfad:** Tests nutzen Fixtures/injizierte
  Funktionen; Produktion liest nur echte DB/Cache/CSV-Dateien.
- **Keine funktionslosen Buttons/Platzhalter** und keine unbehandelten
  Fehlerzustände: jeder Zustandszweig (leer, Conflict, Netzwerkfehler)
  braucht eine sichtbare, deutsche Erklärung.

## UI/UX-Regeln

- Mobile-First, Inhaltsbreite maximal 560 px, Systemschrift, warmweiß
  `#FAF9F6`, Anthrazit `#202522`, Dunkelgrün `#245443`.
- Deutschsprachige UI durchgehend; keine Emojis-Konfetti, keine modularen
  Belohnungen, keine Sounds.
- Touch-Ziele ≥ 48 px, Textkontrast ≥ 4,5:1.
- Wenig JavaScript: Server rendert; `static/app.js` ergänzt nur Fetch-Submit,
  Fehler-Toasts und Filter-Autosave. Ohne JS müssen alle Formulare funktionieren.

## Tests

- Suite: `python -m pytest tests\ -q` (aktuell 187 Tests, alle müssen grün).
- Neue Regeln bekommen Tests mit kleinen Fixtures (siehe `tests/conftest.py`:
  `empty_catalog`, `insert_quest`, `csrf_from_page`, `post_json`).
- Zeitabhängige Logik getestet über injizierte `now`/`rng` – nie von der
  echten Uhrzeit abhängen lassen.
- Abnahmeprüfungen 1–10 aus `02-Pflichtenheft.md` sind in den Testmodulen
  verlinkt; Änderungen daran bewusst und testsicher durchführen.

## Stil

- Python: Typannotierungen, deutsche Docstrings/Kommentare,
  frozen Dataclasses für Werte (`QuestRow`, `Filters`, `EngineResult`).
- Deutsche Umlaute in Bezeichnern/Texten sind ok; keine gemischte
  Schreibweise (z. B. „guarantee“ in deutschen Sätzen).
- CSV: echter `csv`-Parser, Semikolon, UTF-8 (BOM optional) – Vertrag in
  `docs/CSV-IMPORT.md`.

## Abschlussmeldungen an den Nutzer

- Ergebnisse **nur** mit echten Befehlsausgaben belegen; keine erfundenen
  Erfolge. Nicht durchführbare Prüfungen (Docker fehlt lokal, kein Handy/Tailnet)
  kennzeichnen und exakte Prüfschritte nachreichen.