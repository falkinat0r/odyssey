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
| `settings` | Filter als Key-Value-Paare (max_minutes, budget, ort, exclusive; `mode` nur Legacy-Eingabe). Migration `settings_version=2` überführt alte Modi treu (Meta-Flag) |
| `xp_ledger` | XP-Buchung, **run_id als Primärschlüssel** (doppelte Vergabe unmöglich) |
| `achievements` | Freigeschaltete Erfolge (code, run_id, unlocked_at). V0.2: 27 Codes – Stufen-Familien (Bronze/Silber/Gold) + Geheimnisse; Bestands-Codes bleiben als Bronze-Stufe erhalten (keine Migration) |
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
  Transaktion**. Das Erfolg-Register (XP-Tabelle, Level-Formel, Ränge,
  Stufen- und Geheimnis-Schwellen) liegt in `gamification.py`; die
  Schwellen werden aus den `done`-Snapshots berechnet (inkl.
  eingefrorenem `context.max_precip` für „Regenritter“ – Alt-Runs lösen
  ihn nie aus).
- `skipped`/`aborted`/`done` erzeugen Sperrfristen (24 h/24 h/30 Tage),
  die die Engine bei der nächsten Ziehung berücksichtigt (Grenzwert: dann
  wieder zulässig).

## HTTP-Oberfläche (Auszug, `app/views.py`)

- `GET /` (SSR), `GET /state` (JSON für JS-Layer)
- `POST /draw` (mit optionalem `relax`-Feld für einmalige Lockerungen im
  Empty-State – wirkt nur auf genau diese Ziehung), `POST /runs/<id>/start|done|abort|hide`,
  `POST /unhide/<quest>`, `POST /dismiss-confirmation`
- `POST /settings` (Filter-Autosave), `POST /filter-count` (rein lesend:
  Trefferzahl für die gewählten Filter, ohne Ziehungs-/Historieneben-
  wirkungen; teilt `_candidate_pool`/`count_available` mit der Engine),
  `GET /history`, `GET /progress`, `GET /settings`
- `GET /manage` → 302 auf `/settings` (Katalogverwaltung + CSV-Import/Export
  liegen jetzt unter Einstellungen), `POST /manage/quest/<id>/hidden|aktiv`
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

## Filtermodell (V0.1.1)

Statt strikter Zeit-Modi (Kurz/Abenteuer/Tagesausflug) gilt eine
**kumulative Zeitobergrenze** („Quests bis X Minuten"; Presets
30/60/120/240/720, Default 120). Das optionale Flag `exclusive`
(„Nur diese Größenordnung") reproduziert die alten Bänder exakt
(Kurz 1–120, Abenteuer 121–240, Tagesausflug 241–720). Legacy-`mode`-POSTs
alter Clients werden in `update_settings` migrationstreu übersetzt
(Obergrenze + `exclusive`); ein explizites `exclusive` im Payload schlägt
die Übersetzung. > 720 min wird nie angeboten (nur Altimport).

## Frontend

Server-gerendertes Jinja2 (`app/templates/`) + ein dünnes
`static/app.js` (~300 Zeilen): Fetch-Submit mit Reload nach bestätigter
Transaktion, Toast „Nicht gespeichert · Erneut versuchen" mit Retry über
**dieselbe** Aktions-ID, Filter-Autosave in Reihenfolge (Queue – die
Ziehung wartet auf offene Änderungen), Live-Trefferzahl per
`POST /filter-count`, Sheet-Steuerung (ESC) und Elapsed-Tick der
gestarteten Karte. Ohne JavaScript sind alle Aktionen normale Formulare
(Filter-Bottom-Sheet als `details`/`summary`).

Shell (V0.1.1, V0.2): Kopfzeile mit Marke + Level-Chip („Level N · Rang“,
schmal ab ≤ 540 px ohne XP-Teil), fixe Boden-Navigation
(Entdecken · Verlauf · Erfolge · Einstellungen) mit `aria-current`;
Design-System in `style.css` (Token-Palette, Dark Mode via
`prefers-color-scheme`, Höhenlinien-Muster, Touch-Ziele ≥ 48 px).

## Bewusste Vereinfachungen (V0.1)

- Single-User: keine Konten, keine Rollen, keine Sessions über Gerätewechsel
  hinaus (Cookie-Session + DB-Sitzungslogik für die Pilotquote); „solo"
  heißt hier ausdrücklich Single-User ohne Gruppen-UI (keine Teilen-
  Funktion).
- Idempotenz über `processed_actions` (jeder POST mit `csrf_token` +
  `action_id`; Replay liefert die gespeicherte Antwort) plus partielles
  Unique-Index gegen Doppeltipp/parallele Requests (pro Sitzung und
  global).
- Gunicorn nur unter Linux/Docker; lokal Flask-Dev-Server.
- Host-Allowlist (`ALLOWED_HOSTS`): Requests mit unerlaubtem Hostnamen
  bekommen 403. Default `localhost,127.0.0.1,::1`; für Tailscale-/LAN-
  Zugriff den eigenen Hostnamen in `.env` setzen (Compose gibt die
  Variable an den Container weiter). Ursprünglich auf Betreiber-Wunsch
  entfernt (CHANGELOG 0.1.0), mit der Code-Scanning-Härtung wieder
  eingeführt.
- Kein Service-Worker/Offline-Cache (keine Offline-Zusage).
- Jahresansicht (Optional aus Lastenheft) bleibt im Backlog.