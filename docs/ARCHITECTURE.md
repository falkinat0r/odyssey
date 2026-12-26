# Architektur

## Überblick

ODYSSEY ist eine bewusst kleine, selbst gehostete Flask-App mit SQLite.
Schichten (von innen nach außen):

```
engine.py  (pure Auswahllogik, keine IO)
   ↑
gamification.py / weather.py / csvio.py  (Fachlogik, DB-nah aber testbar)
   ↑
store.py  (Datenzugriffsschicht: Abfragen + Transaktionen)
   ↑
views.py  (HTTP: Routen, CSRF, Idempotenz, State-Rendering)
   ↑
__init__.py / config.py / db.py  (App-Factory, Konfiguration, Schema)
```

Regeln (siehe auch `AGENTS.md`):

- Die Engine ist **pur**: `select_quest(...)` erhält `now`, `rng`,
  `filters`, `decisions`, `weather`, `exclude_ids` injiziert – keine Uhrzeit-
  oder Zufalls-Globale, kein IO. Alle Zeit-/Zufalls-Tests sind dadurch
  deterministisch.
- **Kein Netzwerk im Ziehungspfad.** Wetter wird vom separaten CLI-Worker
  (`flask weather-worker`) in den SQLite-Cache geschrieben; die App liest
  beim Ziehen ausschließlich den Cache. Ohne Cache/Wetter bleibt die App
  voll nutzbar („Wetter nicht verfügbar").
- **Runs sind Snapshots.** Jeder Run speichert eine unveränderliche
  JSON-Kopie der Quest plus eingefrorenen `context` (Wetterzeile,
  Sonnenereignis, Hinweise). Katalogänderungen und Wetterwechsel ersetzen
  eine bestehende Karte nie automatisch.

## Datenmodell (SQLite, `app/db.py`)

| Tabelle | Zweck |
| --- | --- |
| `meta` | Schema-/Katalogversion, `seeded`-Flag, Init-Marker |
| `quests` | Katalog (id, titel, auftrag, thema, minuten, euro, ort, zeit, aktiv, hidden) |
| `sessions` | Pilot-Sitzungen (created/last_draw, `first_start_ordinal`) |
| `runs` | Karten mit `snapshot`+`context`, Status, ordinal, xp |
| `settings` | Filter (mode, max_minutes, budget, ort) |
| `xp_ledger` | XP-Buchung, **run_id als Primärschlüssel** (doppelte Vergabe unmöglich) |
| `achievements` | Freigeschaltete Erfolge (code, run_id, unlocked_at) |
| `weather_cache` | Letzter gültiger Wetterstand je Referenzort (atomarer Ersatz) |
| `processed_actions` | Verarbeitete `action_id`s → Idempotenz/Replay |
| `import_previews` | Serverseitige CSV-Vorschauen (Token bindet an Datei + Katalogversion) |

Harte Garantien über Indizes:

- `idx_runs_one_open_per_session`: maximal eine offene Karte
  (`offered`/`started`) je Sitzung.
- `idx_runs_one_open_global`: maximal eine offene Karte **insgesamt**
  (Single-User-App) – schützt auch parallele Erst-Ziehungen, die sonst
  simultane Sitzungen erzeugen könnten.

Alle Zeitstempel: **UTC (ISO-8601, awareness)**; Anzeige und Tageszeit-
Fenster in **Europe/Berlin** (`app/timeutil.py`).

## Zustandsmaschine (Runs)

```
            ┌─────────────┐
   draw ───▶│   offered   │──────────┐
            └──────┬──────┘          │ hide (Quest wird hidden)
           start  │  ▲               ▼
            ┌────▼──┴──┐        ┌────────┐
            │ started  │        │ hidden │
            └──┬───┬───┘        └────────┘
        done   │   │ abort
            ┌──▼─┐ ┌▼──────┐   (skip bei Neuziehen: offered → skipped)
            │done│ │aborted│
            └──┬─┘ └────┬──┘
               ▼         ▼
            (Verlauf, nur started→done gibt XP)
```

- Übergänge laufen atomar: `UPDATE … WHERE id = ? AND status = ?`
  (`store._transition`), Conflict → HTTP 409.
- `done` bucht XP + prüft Erfolge + resettet Modus/Zeit **in einer
  Transaktion**.
- `skipped`/`aborted`/`done` erzeugen Sperrfristen (24 h/24 h/30 Tage),
  die die Engine bei der nächsten Ziehung berücksichtigt (Grenzwert: dann
  wieder zulässig).

## HTTP-Oberfläche (Auszug, `app/views.py`)

- `GET /` (SSR), `GET /state` (JSON für JS-Layer)
- `POST /draw`, `POST /runs/<id>/start|done|abort|hide`, `POST /unhide/<quest>`
- `POST /settings` (Filter-Autosave), `GET /history`, `GET /progress`,
  `GET /manage`, `POST /manage/quest/<id>/hidden|aktiv`
- `GET /export.csv`, `POST /import/preview`, `POST /import/confirm`
- `GET /healthz` (Container-Healthcheck)

Jeder POST verlangt `csrf_token` (Header oder Feld) **und** `action_id`
(^[a-z0-9_-]{1,128}$). Verarbeitete Aktions-IDs werden in
`processed_actions` gespeichert; ein Replay liefert die ursprünglich
gespeicherte Antwort.
Antworten: JSON für Fetch (`X-Requested-With: fetch`/JSON-Accept),
sonst Redirect auf `/` (No-JS-Fallback mit Flash-Nachricht in der Session).

## Wetter- und Sonnenregeln (Kurzfassung)

- Abruf: `GET api.open-meteo.com/v1/forecast` ( hourly temperature_2m +
  precipitation_probability, daily sunrise/sunset, 2 Tage, unixtime,
  Europe/Berlin), Timeout 5 s, Worker alle 30 min.
- Validierung: vollständige Zeitreihen, plausible Wertebereiche
  (−60…60 °C, 0…100 %, Sonnenaufgang vor Sonnenuntergang), min. 24 Stunden-
  punkte. Fehlertoleranz: letzter gültiger Stand bleibt erhalten.
- Frische: Anzeige/Gewichtung ≤ 2 h; Sonnenzeiten ≤ 24 h (gleicher Ort,
  gültig für lokales Datum). Sonst neutral/ausgeschlossen + Erklärung im
  leeren Pool.
- Gewichtung: draußen-Karte mit ≥ 60 % maximalem Niederschlagsrisiko über
  die gesamte geplante Dauer → Gewicht 0.5 innerhalb ihres Themas.
- Sonnenkarten: nur wenn Ereignis in 30–60 min (inklusiv) **und** ≤ Dauer;
  Pausen-Override umgeht sie nie.

## Frontend

Server-gerendertes Jinja2 (`app/templates/`) + ein dünnes
`static/app.js` (~150 Zeilen): Fetch-Submit mit Reload nach bestätigter
Transaktion, Toast „Nicht gespeichert · Erneut versuchen" mit Retry über
**dieselbe** Aktions-ID, Filter-Autosave in Reihenfolge (Queue), bei
unklarem Ausgang Reload des Serverstands. Ohne JavaScript sind alle
Aktionen normale Formulare.

## Bewusste Vereinfachungen (V0.1)

- Single-User: keine Konten, keine Rollen, keine Sessions über Gerätewechsel
  hinaus (Cookie-Session + DB-Sitzungslogik für die Pilotquote).
- Gunicorn nur unter Linux/Docker; lokal Flask-Dev-Server.
- Kein Service-Worker/Offline-Cache (keine Offline-Zusage).
- Jahresansicht (Optional aus Lastenheft) bleibt im Backlog.