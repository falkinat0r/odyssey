# Changelog

Alle nennenswerten Änderungen dieses Projekts. Format orientiert sich an
[Keep a Changelog](https://keepachangelog.com/de/1.1.0/); Versionsschema:
bis V0.1abnahme `V0.x`, danach semantisch.

## [Unveröffentlicht]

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