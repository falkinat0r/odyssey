# ODYSSEY · Sidequest

**Ein Klick → ein durchführbares kleines Adventure.** Die App zieht aus
deinem eigenen Quest-Katalog genau eine Karte, die zu Zeit, Budget und Ort
passt – mit Wetterhinweis, Sperrfristen gegen Wiederholung und einem
ruhigen Fortschrittssystem.

**local only:** Quests finden in deinem eigenen Umfeld statt –
keine Cloud, kein Social-Feed, kein Konto, keine KI im Kernpfad. Selbst
gehostet, Single-User, mobil optimiert. Nutzbar für spontane Ideen,
Solo-Ausflüge und Mikro-Abenteuer.

[![Version](https://img.shields.io/badge/Version-v0.2.0-245443?style=flat)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat)](requirements.txt)
[![Self-hosted](https://img.shields.io/badge/Self--hosted-Single--User-555555?style=flat)](docs/DEPLOYMENT.md)

## Features

- **Eine Hauptaktion:** „Gib mir eine Sidequest“ – danach Karte, Start,
  Abschluss/Abbruch. Filter als Bottom-Sheet mit **Live-Trefferzahl**
  (kumulative Zeitobergrenze, Budget, drinnen/draußen; optional „Nur diese
  Größenordnung“).
- **Auswahl-Engine mit Regeln:** Tageszeit-Fenster (Europe/Berlin),
  Sperrfristen (erledigt 30 Tage, übersprungen/abgebrochen 24 h),
  Themen-Balance, Wettergewichtung (Regenrisiko ≥ 60 % halbiert
  Draußen-Karten). Sonnenaufgangs-/Sonnenuntergangs-Quests erscheinen nur
  im passenden Zeitfenster.
- **Wetter-Cache, kein Netzwerk im Ziehungspfad:** ein separater Worker
  holt Open-Meteo-Daten alle 30 Minuten nach SQLite; die Ziehung selbst
  liest nur aus dem Cache und funktioniert auch ohne Wetter vollständig.
- **Ruhiger Fortschritt:** XP, Level mit Rang-Etikett („Aufbruch“ bis
  „Legendär“), 27 Erfolge als Stufen-Familien (Bronze/Silber/Gold) plus
  fünf Geheimnisse, Kennzahlen-Block auf `/progress`. Kein Streak-Druck,
  kein Konfetti.
- **Eigener Katalog:** CSV-Import/Export mit Vorschau und Validierung.
  Seed: 100 kuratierte Quests (Beispiel: Alb-Region rund um Mössingen –
  per CSV für den eigenen Kiez tauschbar). Vertrag:
  [docs/CSV-IMPORT.md](docs/CSV-IMPORT.md).
- **Ruhige UI:** server-gerendert, ohne JavaScript nutzbar; PWA-Grundlagen,
  Dark Mode, Mobile-First (max. 560 px, Touch-Ziele ≥ 48 px, Kontrast
  ≥ 4,5:1).

## Quick Start

### Lokal (Entwicklung)

Voraussetzung: Python 3.12+ (getestet mit 3.14). Kein Docker nötig.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python -m pytest tests\ -q
.venv\Scripts\python wsgi.py                 # http://127.0.0.1:8080
```

Unter Linux/macOS analog: `python3 -m venv .venv && .venv/bin/pip install …`
und `.venv/bin/python wsgi.py`.

Ohne `.env` und ohne Wetter-Konfiguration startet die App direkt – der
Wetter-Worker bleibt dann im Ruhezustand, die App ist voll nutzbar.

### Docker / Homelab

```bash
git clone https://github.com/falkinat0r/odyssey.git && cd odyssey
docker compose up -d --build
```

- Web-App: `http://127.0.0.1:8080` (nur Loopback – Zugriff via Tailscale,
  z. B. `tailscale serve --bg 8080`)
- Daten: benanntes Volume `odyssey-data` unter `/data` (SQLite, WAL)
- Port 8080 auf dem Host belegt? `ODYSSEY_HOST_PORT=8081 docker compose up -d`
- LAN-Zugriff statt nur Host? `ODYSSEY_BIND_IP=0.0.0.0` in `.env` setzen –
  **Achtung:** die App hat kein Login, dann wäre sie im ganzen LAN erreichbar.

Ohne `.env` gelten sichere Standardwerte (Compose-Interpolations-Defaults);
für Wetter-Konfiguration [`.env.example`](.env.example) nach `.env` kopieren.

Alternativ ohne Docker (Proxmox-LXC, Debian/Ubuntu): `sudo bash
deploy/install-lxc.sh` – ein idempotentes Skript für Benutzer, Venv,
systemd-Units und 30-Minuten-Timer. Vollständige Anleitung inkl. Update,
Backup, Restore, Rollback und Fehlersuche:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Konfiguration

Alle Werte über Umgebungsvariablen oder `.env` (Vorlage:
[`.env.example`](.env.example)). **Keine fest codierten Geheimnisse:**
fehlt `SECRET_KEY`, wird ein starker Schlüssel erzeugt und im
Datenverzeichnis persistiert (`.secret_key`, 0600).

| Variable | Standard | Bedeutung |
| --- | --- | --- |
| `SECRET_KEY` | *(erzeugt)* | Flask-Session-Schlüssel |
| `ODYSSEY_DB` | `data/odyssey.db` | SQLite-Datei (Container: `/data/odyssey.db`) |
| `WEATHER_ENABLED` | `true` | Wetter komplett abschaltbar |
| `WEATHER_LAT` / `WEATHER_LON` | *(leer)* | Grobe Referenzregion; ohne Werte keine Anfragen |
| `WEATHER_LOCATION_NAME` | Mössingen | Anzeigename des Referenzorts |
| `PORT` | `8080` | Interner Port (Dev-Server und Gunicorn) |
| `ODYSSEY_HOST_PORT` | `8080` | Host-Seite des Docker-Port-Mappings |
| `ODYSSEY_BIND_IP` | `127.0.0.1` | Docker-Bind-Adresse (Vorsicht bei `0.0.0.0`) |

**Datenschutzhinweis Wetter:** Bei aktiviertem Wetter werden die
konfigurierten Koordinaten an `api.open-meteo.com` übertragen – keine
anderen Daten, keine Nutzerposition (nur die grobe Referenzregion).
**Datenschutzhinweis Wetter:** Bei aktiviertem Wetter werden die konfigurierten
Koordinaten an `api.open-meteo.com` übertragen – keine anderen Daten, keine
Nutzerposition (nur die grobe Referenzregion).

## Date-Ideen & local-Quests

Die App hat **keinen Date-Modus** – und soll keinen haben: Der Katalog ist
das Produkt. Date-Ideen sind einfach Quests, und der Katalog ist per CSV
vollständig selbst kuratierbar.

## Dates als Quests

Dates sind einfach Quests: Die CSV-Zeile bekommt das Thema `Date`, dazu
Budget (`euro`) und Zeitfenster (`zeit`). Der Filter – Zeitobergrenze,
Budget, drinnen/draußen – zieht sie dann wie alles andere heraus.

```csv
id;titel;auftrag;thema;minuten;euro;ort;zeit;aktiv
date01;Sonnenuntergang mit Decke und Vesper;Pack eine Decke, zwei Getränke und einen kleinen Snack ein. Geh zu einem Aussichtspunkt in deiner Nähe und bleib bis zum Sonnenuntergang.;Date;90;0;draussen;sunset;1
```

Import über **Einstellungen → Katalog → CSV-Import**: die Vorschau zeigt
alle Fehler, danach schreibt die Bestätigung transaktional (der Import
löscht niemals Bestandszeilen). Eigene Date-Packs sind damit einfach eine
eigene CSV-Datei – Vertrag: [docs/CSV-IMPORT.md](docs/CSV-IMPORT.md).
Import: **Einstellungen → Katalog → CSV-Import** (zweistufig: Vorschau zeigt
alle Fehler, Bestätigung schreibt transaktional; der Import löscht niemals
Bestandszeilen). Eigene Date-Packs sind damit einfach eine eigene CSV-Datei.

### Filter für den Date-Abend

- **Zeit bis** „2 Std" – kumulative Obergrenze: auch 30-Minuten-Quests passen
  dazu; „Nur diese Größenordnung" schränkt auf ein Band ein.
- **Budget** z. B. `20` € – oder leer lassen (= unbegrenzt).
- **Ort** drinnen/draußen, je nach Wetter und Laune.

### local

Der Seed-Katalog (100 Quests) ist an die Alb-Region rund um Mössingen/
Öschingen verankert (Höhenwege, Aussichtspunkte, Wasserfälle, Wirtschaften).
Das Wetter nutzt nur die **grobe Referenzregion**, die du selbst konfigurierst
(Standard: Mössingen, 48.41/9.06) – nie deine echte Position. Für den eigenen
Kiez: `WEATHER_LAT`/`WEATHER_LON`/`WEATHER_LOCATION_NAME` setzen und den
Katalog per CSV für die eigene Region kuratieren.

## Projektstruktur

```
app/          Flask-App: Engine, Store, Views, Gamification, Wetter, CSV, Templates, Static
tests/        pytest-Suite
tools/        Icon-Generator (reines Python)
deploy/       LXC-Installation: systemd-Units, Timer, install-lxc.sh
docs/         Architektur, Deployment, Testing, CSV-Vertrag, Backlog, Progress
quests.csv    Seed-Katalog (100 Quests, Kuratie 12/2026)
wsgi.py       Einstieg: Dev-Server und Gunicorn
```

## Roadmap & Feedback

- **Roadmap:** [docs/BACKLOG.md](docs/BACKLOG.md) – u. a. Jahresansicht,
  Statistik-Seite, Backup-Automatisierung. Bewusst *nicht* geplant:
  Konten, Gruppen-Modus, KI-Quests, öffentliche Veröffentlichung.
- **Feedback:** [GitHub-Issues](https://github.com/falkinat0r/odyssey/issues)
  (Vorlagen für Bug-Reports und Quest-Ideen); Quest-Packs per CSV, siehe
  [CONTRIBUTING.md](CONTRIBUTING.md).

## Dokumentation

| Datei | Inhalt |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Schichten, Datenmodell, Zustandsmaschine, bewusste Vereinfachungen |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker-Compose und LXC-Deployment auf PVE |
| [docs/TESTING.md](docs/TESTING.md) | Test-Suite, Abnahmeprüfungen, was lokal nicht prüfbar ist |
| [docs/CSV-IMPORT.md](docs/CSV-IMPORT.md) | Der CSV-Vertrag im Detail |
| [docs/BACKLOG.md](docs/BACKLOG.md) | Geplante Iterationen ab V0.2 |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Iterationsstand und offene Punkte |
| [AGENTS.md](AGENTS.md) | Leitplanken für Agenten/Coding-Assistenten |
| [CHANGELOG.md](CHANGELOG.md) | Chronologische Änderungen |

## Lizenz & Attribution

**Alle Rechte vorbehalten** – privates Homelab-Projekt (Single-User),
aktuell kein Open-Source-Release.

Die Wetterdaten-Attribution (© Open-Meteo, CC BY 4.0) bleibt davon
unabhängig immer erforderlich.
