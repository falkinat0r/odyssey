# ODYSSEY · Sidequest

**Ein Klick → ein durchführbares kleines Adventure.** Die App zieht aus deinem
eigenen Quest-Katalog genau eine Karte, die zu Zeit, Budget und Ort passt –
mit Wetterhinweis, Sperrfristen gegen Wiederholung und einem ruhigen
Fortschrittssystem.

**Glocal only:** Quests finden in deinem eigenen Kiez und Umfeld statt –
keine Cloud, kein Social-Feed, kein Konto, keine KI im Kernpfad. Selbst
gehostet, Single-User, mobil optimiert. Nutzbar für spontane Date-Ideen,
Solo-Ausflüge und Mikro-Abenteuer.

<!--
  ═══ Hero-Screenshot / GIF / UI-Preview ═══
  So fügst du ihn ein:
  1. Datei unter `docs/img/hero.png` (oder `hero.gif`) ablegen.
     Empfohlen: ~1200×600 px, Startseite mit Quest-Karte + Filter-Sheet
     (heller oder dunkler Modus – oder beides als GIF).
  2. Diesen Kommentar und den Platzhalter darunter ersetzen durch:
       ![ODYSSEY-Startseite](docs/img/hero.png)

  Hinweis: QA-Screenshots lagen bisher bewusst außerhalb der
  Versionshistorie (siehe docs/PROGRESS.md). Für ein README-Hero ist ein
  Commit der Bilddatei üblich – dann bewusst entscheiden.
-->
<p align="center"><em>[ Platzhalter: Hero-Screenshot — geplanter Pfad: <code>docs/img/hero.png</code> ]</em></p>

[![Status](https://img.shields.io/badge/Status-v0.1.1-245443?style=flat)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/Tests-187%20gr%C3%BCn-245443?style=flat)](docs/TESTING.md)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat)](requirements.txt)
[![Self-hosted](https://img.shields.io/badge/Self--hosted-Single--User-555555?style=flat)](docs/DEPLOYMENT.md)

*Badge-Hinweis: Alle Angaben sind echte Momentaufnahmen (Stand v0.1.1); der
Test-Zähler ist statisch und passt sich nicht automatisch an. Lizenz-Badge
fehlt bewusst, solange keine `LICENSE`-Datei existiert (siehe Lizenz unten).*

## Key Features

- **Eine Hauptaktion:** „Gib mir eine Sidequest" – danach Karte, Start,
  Abschluss/Abbruch. Filter als Bottom-Sheet mit **Live-Trefferzahl**
  (kumulative Zeitobergrenze, Budget, drinnen/draußen; optional „Nur diese
  Größenordnung").
- **Auswahl-Engine** (pur, ohne IO, mit injizierbarer Zeit- und Zufallsquelle):
  Tageszeit-Fenster (Europe/Berlin), Sperrfristen (erledigt 30 Tage,
  übersprungen/abgebrochen 24 h), Themen-Balance, Wettergewichtung
  (Regenrisiko ≥ 60 % halbiert das Gewicht von Draußen-Karten).
- **Sonnengesteuerte Karten:** Sonnenaufgangs-/Sonnenuntergangs-Quests
  erscheinen nur, wenn das Ereignis in 30–60 Minuten liegt und in die Dauer
  passt.
- **Wetter-Cache, kein Netzwerk im Ziehungspfad:** ein separater Worker holt
  Open-Meteo-Daten alle 30 Minuten nach SQLite; die Ziehung selbst liest nur
  aus dem Cache und funktioniert auch ohne Wetter vollständig.
- **Ruhiger Fortschritt:** XP aus dem Quest-Snapshot, Level nach
  `1 + floor(Gesamt-XP / 100)`, sechs Erfolge. Kein Streak-Druck, kein
  Konfetti.
- **Eigener Katalog:** CSV-Import/Export mit Vorschau, Validierung und
  transaktionalem Upsert (Semikolon, UTF-8/BOM, exakte Kopfzeile). Seed:
  100 kuratierte Quests. Vertrag: [docs/CSV-IMPORT.md](docs/CSV-IMPORT.md).
- **PWA-Grundlagen & Dark Mode:** Webmanifest, homescreen-tauglich,
  `prefers-color-scheme`, Systemschrift, max. 560 px Inhaltsbreite,
  Touch-Ziele ≥ 48 px, Textkontrast ≥ 4,5:1.
- **Ohne JavaScript nutzbar:** alle Aktionen sind Formulare; JS ergänzt nur
  flüssiges Absenden, Live-Zählung und Fehler-Toasts.
- **Lokal-first & Privacy:** keine Konten, kein Tracking, keine externen
  Calls im Ziehungspfad. Einziger optionaler externer Kontakt: der Wetter-
  Worker (Open-Meteo, nur die konfigurierte Referenzregion).

## Quick Start

### Lokal (Entwicklung)

Voraussetzung: Python 3.12+ (getestet mit 3.14). Kein Docker nötig.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python -m pytest tests\ -q     # 187 Tests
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
- Wetter-Worker: eigener Dienst (`flask --app wsgi weather-worker`), ohne
  Koordinaten-Konfiguration im Ruhezustand (keine externen Anfragen)
- Port 8080 auf dem Host belegt? `ODYSSEY_HOST_PORT=8081 docker compose up -d`
- LAN-Zugriff statt nur Host? `ODYSSEY_BIND_IP=0.0.0.0` in `.env` setzen –
  **Achtung:** die App hat kein Login, dann wäre sie im ganzen LAN erreichbar.

Ohne `.env` gelten sichere Standardwerte (Compose-Interpolations-Defaults);
für Wetter-Konfiguration [`.env.example`](.env.example) nach `.env` kopieren.

Alternativ ohne Docker (Proxmox-LXC, Debian/Ubuntu): `sudo bash
deploy/install-lxc.sh` – ein idempotentes Skript für Benutzer, Venv,
systemd-Units und 30-Minuten-Timer.

Vollständige Anleitung inkl. Update, Backup, Restore, Rollback und
Fehlersuche: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Konfiguration

Alle Werte über Umgebungsvariablen oder `.env` (Vorlage:
[`.env.example`](.env.example)). Es gibt **keine fest codierten Geheimnisse**:
Fehlt `SECRET_KEY`, wird ein starker Schlüssel erzeugt und im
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

**Datenschutzhinweis Wetter:** Bei aktiviertem Wetter werden die konfigurierten
Koordinaten an `api.open-meteo.com` übertragen – keine anderen Daten, keine
Nutzerposition (nur die grobe Referenzregion).

## Date-Ideen & Glocal-Quests

Die App hat **keinen Date-Modus** – und soll keinen haben: Der Katalog ist
das Produkt. Date-Ideen sind einfach Quests, und der Katalog ist per CSV
vollständig selbst kuratierbar.

### Date als Quest kuratieren

Jede CSV-Zeile kennt genau die Felder, die für Date-Planung zählen:

| Feld | Für Dates |
| --- | --- |
| `thema` | Freitext, z. B. `Date` – erscheint als Meta-Chip auf der Karte; unbekannte Themen bekommen das Kompass-Icon |
| `minuten` | Dauer: 30 (Mikro-Date), 60–120 (Klassiker), 240+ (ganzer Abend) |
| `euro` | Budget: `0` (gratis – z. B. Sonnenuntergang suchen) bis `30` (Café/Wirtschaft) |
| `ort` | `drinnen` oder `draussen` |
| `zeit` | `tag`, `abend`, `egal`, `sunrise`, `sunset` – Sonnen-Quests erscheinen nur im passenden Fenster |

Beispielzeile (Semikolon, UTF-8; Kopfzeile exakt wie in
[docs/CSV-IMPORT.md](docs/CSV-IMPORT.md)):

```csv
id;titel;auftrag;thema;minuten;euro;ort;zeit;aktiv
date01;Sonnenuntergang mit Decke und Vesper;Pack eine Decke, zwei Getränke und einen kleinen Snack ein. Geh zu einem Aussichtspunkt in deiner Nähe und bleib bis zum Sonnenuntergang.;Date;90;0;draussen;sunset;1
```

Import: **Einstellungen → Katalog → CSV-Import** (zweistufig: Vorschau zeigt
alle Fehler, Bestätigung schreibt transaktional; der Import löscht niemals
Bestandszeilen). Eigene Date-Packs sind damit einfach eine eigene CSV-Datei.

### Filter für den Date-Abend

- **Zeit bis** „2 Std" – kumulative Obergrenze: auch 30-Minuten-Quests passen
  dazu; „Nur diese Größenordnung" schränkt auf ein Band ein.
- **Budget** z. B. `20` € – oder leer lassen (= unbegrenzt).
- **Ort** drinnen/draußen, je nach Wetter und Laune.

### Glocal

Der Seed-Katalog (100 Quests) ist an die Alb-Region rund um Mössingen/
Öschingen verankert (Höhenwege, Aussichtspunkte, Wasserfälle, Wirtschaften).
Das Wetter nutzt nur die **grobe Referenzregion**, die du selbst konfigurierst
(Standard: Mössingen, 48.41/9.06) – nie deine echte Position. Für den eigenen
Kiez: `WEATHER_LAT`/`WEATHER_LON`/`WEATHER_LOCATION_NAME` setzen und den
Katalog per CSV für die eigene Region kuratieren.

## Projektstruktur

```
app/
  __init__.py      App-Factory, Fehler-Handler, CSRF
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
tests/             pytest-Suite (187 Tests)
tools/make_icons.py PNG-Icon-Generator (reines Python)
deploy/           LXC-Installation: systemd-Units, Timer, install-lxc.sh
quests.csv         Seed-Katalog (100 Quests, Kuratie 12/2026)
docs/             Architektur, Deployment, Testing, CSV-Vertrag, Backlog, Progress
```

## Roadmap & Contributing

- **Roadmap:** [docs/BACKLOG.md](docs/BACKLOG.md) – u. a. Jahresansicht,
  Statistik-Seite, Backup-Automatisierung. Bewusst *nicht* geplant: Konten,
  Gruppen-Modus, KI-Quests, öffentliche Veröffentlichung.
- **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md) – Quest-Packs per CSV
  und Code-PRs.
- **Feedback:** [GitHub-Issues](https://github.com/falkinat0r/odyssey/issues)
  – mit Vorlagen für Bug-Reports und Quest-Ideen.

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

## Bewusste Entscheidungen (Auszug)

- **Kumulative Zeitobergrenze statt strikter Modi:** bei 4 Stunden passen
  auch 30-Minuten-Quests; „Nur diese Größenordnung" reproduziert die alten
  Bänder (Kurz 1–120, Abenteuer 121–240, Tagesausflug 241–720) exakt.
  Abweichung vom Pflichtenheft L7 (freigegeben), siehe CHANGELOG.
- **„solo" = Single-User ohne Gruppen-UI:** keine Konten, keine Teilen-
  Funktion.
- **Gunicorn nur unter Linux/Docker;** lokal startet `wsgi.py` den
  Flask-Dev-Server (Produktion: `gunicorn wsgi:app`).
- **Runs sind Snapshots:** unveränderlicher JSON-Snapshot plus eingefrorener
  Kontext – ein späterer Wetterwechsel ersetzt eine bestehende Karte nie.
- **Idempotenz** über `processed_actions` (action_id) + partielles Unique-
  Index gegen Doppeltipp/parallele Requests (pro Sitzung und global).
- **Keine Host-Allowlist** (bewusste Abweichung für privaten LAN-/Tailnet-
  Betrieb, siehe CHANGELOG) und **kein Service-Worker** (keine Offline-Zusage).

## Wetter-Attribution

Wetterdaten von [Open-Meteo](https://open-meteo.com/)
([Dokumentation](https://open-meteo.com/en/docs),
[Konditionen](https://open-meteo.com/en/pricing)), Lizenz CC BY 4.0; eigene
Verdichtung (Starttemperatur, höchstes Regenrisiko über die geplante Dauer)
gekennzeichnet.

## Lizenz

**[TODO]** Noch keine `LICENSE`-Datei im Repo – das Projekt ist aktuell
privat (Single-User-Homelab), alle Rechte beim Betreiber. Entscheidung
offen: Es soll Open Source werden? Dann Lizenz wählen (z. B. MIT) und die
Datei `LICENSE` anlegen. Sonst hier explizit den privaten Status festhalten.

Die Wetterdaten-Attribution (© Open-Meteo, CC BY 4.0) bleibt davon
unabhängig immer erforderlich.