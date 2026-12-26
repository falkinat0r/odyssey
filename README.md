# ODYSSEY · Sidequest

Persönlicher Sidequest-Generator für den Alltag: **ein Klick → eine durchführbare
kleine Adventure.** Aus einem Katalog fester Quests zieht die App genau eine
Karte, die zu Zeit, Budget, Ort und Tageszeit passt – mit Wetterhinweis,
Sperrfristen gegen Wiederholung und einem ruhigen Fortschrittssystem.

Selbst gehostet, mobil optimiert, ohne Konto, ohne Tracking, ohne KI im
Kernpfad. Single-User, Zugriff über Tailscale.

## Features (V0.1)

- **Eine Hauptaktion:** „Gib mir eine Sidequest" – danach Karte, Start,
  Abschluss/Abbruch. Eingeklappte Filter (Zeit-Modus, Minuten, Budget, Ort).
- **Auswahl-Engine** mit Tageszeit-Fenstern (Europe/Berlin), Sperrfristen
  (erledigt 30 Tage, übersprungen/abgebrochen 24 h), Themen-Balance und
  Wettergewichtung (Regen ≥ 60 % halbiert das Gewicht draußen-Karten).
- **Sonnengesteuerte Karten:** Sonnenaufgangs-/Sonnenuntergangs-Quests nur,
  wenn das Ereignis in 30–60 Minuten liegt und in die Dauer passt.
- **Wetter-Cache:** separater Worker holt Open-Meteo-Daten alle 30 Minuten;
  die Ziehung selbst macht **keine** Netzwerk-Calls und funktioniert auch
  ohne Wetter vollständig.
- **Fortschritt:** XP aus dem Quest-Snapshot, Level nach
  `1 + floor(Gesamt-XP / 100)`, sechs Erfolge.
- **CSV-Vertrag:** Export/Import des kompletten Katalogs mit Vorschau,
  Validierung und transaktionalem Upsert (Semikolon, UTF-8/BOM, exakte
  Kopfzeile). Details in [docs/CSV-IMPORT.md](docs/CSV-IMPORT.md).
- **PWA-Grundlagen:** Webmanifest, Icons, Homescreen-tauglich; Systemfontschrift,
  warmweiß/Anthrazit/Dunkelgrün, maximal 560 px Inhaltsbreite.
- **Ohne JavaScript nutzbar:** alle Aktionen sind Formulare; JS ergänzt nur
  flüssiges Absenden und Fehlermeldungen.

## Schnellstart (lokal, Entwicklung)

Voraussetzung: Python 3.12+ (getestet mit 3.14), kein Docker nötig.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python -m pytest tests\ -q     # 153 Tests
.venv\Scripts\python wsgi.py                  # http://127.0.0.1:8080
```

Unter Linux/macOS analog: `python3 -m venv .venv && .venv/bin/pip install …`
und `.venv/bin/python wsgi.py`.

Ohne `.env` und ohne Wetter-Konfiguration startet die App direkt – der
Wetter-Worker ist dann deaktiviert, die App bleibt voll nutzbar.

## Schnellstart (Docker / Homelab)

**Ein Befehl – keine Konfiguration nötig:**

```bash
git clone https://github.com/falkinat0r/odyssey.git && cd odyssey
docker compose up -d --build
```

- Web-App: `http://127.0.0.1:8080` (nur Loopback – Zugriff via Tailscale)
- Daten: benanntes Volume `odyssey-data` unter `/data`
- Wetter-Worker: eigener Dienst (`flask weather-worker`), ohne Konfiguration
  im Ruhezustand (keine externen Anfragen)
- Ohne `.env`: sichere Standardwerte; für Wetter/andere Hosts `.env` aus
  `.env.example` anlegen (Compose liest sie automatisch).
- Port 8080 auf dem Host belegt? `ODYSSEY_HOST_PORT=8081 docker compose
  up -d` (Container intern bleibt 8080; danach `tailscale serve --bg 8081`).
- „Host nicht erlaubt." (400)? Der aufgerufene Host/die IP steht nicht in
  `ALLOWED_HOSTS` – in `.env` ergänzen, dann `docker compose up -d`.
- LAN-Zugriff statt nur Host? `ODYSSEY_BIND_IP=0.0.0.0` in `.env` setzen –
  Achtung: ohne Login dann im ganzen LAN erreichbar (docs/DEPLOYMENT.md).

Alternativ ohne Docker (LXC): `sudo bash deploy/install-lxc.sh` – ein
idempotentes Skript für Benutzer, Venv, systemd-Units und Timer.

Vollständige Anleitung (inkl. Proxmox-LXC-Variante ohne Docker):
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Konfiguration

Alle Werte über Umgebungsvariablen oder `.env` (Vorlage: `.env.example`).
Es gibt **keine fest codierten Geheimnisse**: Fehlt `SECRET_KEY`, wird ein
starker Schlüssel erzeugt und im Datenverzeichnis persistiert.

| Variable | Standard | Bedeutung |
| --- | --- | --- |
| `SECRET_KEY` | *(erzeugt)* | Flask-Session-Schlüssel |
| `ODYSSEY_DB` | `data/odyssey.db` | SQLite-Datei (Container: `/data/odyssey.db`) |
| `ALLOWED_HOSTS` | localhost/127.0.0.1 | Host-Allowlist; `.`-Präfix matcht Subdomains |
| `WEATHER_ENABLED` | `true` | Wetter komplett abschaltbar |
| `WEATHER_LAT` / `WEATHER_LON` | *(leer)* | Grobe Region (z. B. 48.41/9.06); ohne Werte keine Anfragen |
| `WEATHER_LOCATION_NAME` | Mössingen | Anzeigename des Referenzorts |
| `PORT` | `8080` | Interner Port |

**Datenschutzhinweis Wetter:** Bei aktiviertem Wetter werden die konfigurierten
Koordinaten an `api.open-meteo.com` übertragen – keine anderen Daten, keine
Nutzerposition (nur die grobe Referenzregion).

## Annahmen (bewusste Entscheidungen)

- **Drei Zeit-Modi statt vier Questtypen:** Kurz (1–120), Abenteuer
  (121–240), Tagesausflug (241–720) Minuten – abgeleitet aus `minuten`;
  > 720 min wird nie angeboten (nur Altimport).
- **„solo" = Single-User ohne Gruppen-UI:** keine Konten, keine Teilen-
  Funktion; die Pilotquote (`first_start_ordinal` je Sitzung) wird in der
  Verwaltung mitgeführt.
- **Gunicorn nur unter Linux/Docker;** lokal startet `wsgi.py` den
  Flask-Dev-Server (Produktion: `gunicorn wsgi:app`).
- **Wetter-Cache in SQLite, keine API-Calls im Ziehungspfad:** der
  separate CLI-Worker (`flask weather-worker`) alle 30 Minuten; die App
  zieht nur aus dem Cache und bleibt ohne Wetter voll nutzbar.
- **Runs speichern einen unveränderlichen JSON-Snapshot plus eingefrorenen
  `context`** (Wetterzeile, Sonnenereignis): ein Wetterwechsel späterer
  Abrufe ersetzt eine bestehende Karte nie.
- **Idempotenz über `processed_actions` (action_id) + partielles Unique-
  Index** gegen Doppeltipp/parallele Requests (pro Sitzung und global).
- **Session-Logik:** neue Sitzung nach 30 Minuten ohne Ziehung – außer bei
  offener Karte; `first_start_ordinal` je Sitzung für die Pilotquote.
- **Export ohne hidden-Spalte:** Verborgensein ist Nutzerzustand, kein
  Kataloginhalt; Rückimport erhält `hidden`.
- **Kein Service-Worker/Offline-Cache:** es wird keine Offline-Fähigkeit
  zugesagt (Pflichtenheft: „Keine Offline-Zusage").

## Wetter-Attribution

Wetterdaten von [Open-Meteo](https://open-meteo.com/)
([Dokumentation](https://open-meteo.com/en/docs),
[Konditionen](https://open-meteo.com/en/pricing)), Lizenz CC BY 4.0;
eigene Verdichtung (Starttemperatur, höchstes Regenrisiko über die
geplante Dauer) gekennzeichnet.

## Dokumentation

| Datei | Inhalt |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Schichten, Datenmodell, Zustandsmaschine |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker-Compose und LXC-Deployment auf PVE |
| [docs/TESTING.md](docs/TESTING.md) | Test-Suite, Abnahmeprüfungen, was lokal nicht prüfbar ist |
| [docs/CSV-IMPORT.md](docs/CSV-IMPORT.md) | Der CSV-Vertrag im Detail |
| [docs/BACKLOG.md](docs/BACKLOG.md) | Geplante Iterationen ab V0.2 |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Iterationsstand und offene Punkte |
| [AGENTS.md](AGENTS.md) | Leitplanken für Agenten/Coding-Assistenten |
| [CHANGELOG.md](CHANGELOG.md) | Chronologische Änderungen |

## Projektstruktur

```
app/
  __init__.py      App-Factory, Host-Prüfung, Fehler-Handler
  config.py        Konfiguration aus Umgebung/.env
  db.py            Schema, Initialisierung
  store.py         DB-Zugriffsschicht (Runs, Sitzungen, Idempotenz, Cache)
  engine.py        Reine Auswahllogik (injizierbare Zeit/Zufallsquelle)
  gamification.py  XP, Level, Erfolge
  weather.py       Open-Meteo-Abruf, Validierung, Cache
  csvio.py         CSV-Vertrag (Parse/Validierung/Vorschau/Upsert/Export/Seed)
  views.py         Routen, CSRF, State-Rendering
  cli.py           Flask-CLI: weather-fetch, weather-worker
  templates/       Server-gerenderte Seiten (Jinja2)
  static/          style.css, app.js, manifest, Icons
tests/             pytest-Suite (153 Tests)
tools/make_icons.py PNG-Icon-Generator (reines Python)
deploy/           LXC-Installation: systemd-Units, Timer, install-lxc.sh
quests.csv         Seed-Katalog (36 Quests)
```

## Lizenz

Privates Projekt (Single-User-Homelab). Wetterdaten: © Open-Meteo, CC BY 4.0.