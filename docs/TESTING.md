# Testing

## Suite ausführen

```powershell
# Windows (diese Entwicklungsumgebung)
.venv\Scripts\python.exe -m pytest tests\ -q
# -> 231 passed

# Linux/macOS
.venv/bin/python -m pytest tests -q
```

Benötigt: Python 3.12+, `pytest` (requirements-dev.txt). Keine Datenbank,
kein Docker, kein Netzwerk – alle Tests laufen gegen temporäre SQLite-Dateien
(`tmp_path`) und injizierte Zeit-/Zufallsquellen.

## Module und Abdeckung

| Modul | Tests | Schwerpunkt |
| --- | --- | --- |
| `test_smoke.py` | 6 | App startet, Schema, Seed == quests.csv (100), Healthcheck, Host-Header ohne Prüfung (Allowlist entfernt) |
| `test_engine.py` | 41 | Reproduzierbarkeit, Abnahmeptest 2 (sq001/sq022-Fixture), Zeitfenster, Modusgrenzen 120/121·240/241·720/721, Budget/Ort inklusiv, Sperrfristen 24 h/30 d (Grenzwert), Themen-Balance, Sonnenabstand 29/30/60/61, Sonnen-Dauer-Passung, Sommerzeitwechsel, Regen 59/60 %, Tageslicht, Leerer-Pool-Diagnosen; V0.1.1: kumulative Obergrenze, `exclusive`-Bänder, `count_available` |
| `test_api.py` | 56 | Abnahmeptest 1 (erste Karte aus dem Seed-Katalog), Zustandsmaschine, Idempotenz (Replay), Doppeltipp, **parallele** Draws (3 Threads → höchstens eine offene Karte), Neustart-Persistenz, CSRF (403), Aktions-IDs (400), Sitzungsregeln (ordinal, 30 min, offener Karte hält Sitzung, erster Start), Filter-Persistenz, Reset nach Abschluss; V0.1.1: `/filter-count` (read-only, Engine-getreu), Migration `settings_version`, Reload-Sicherheit (Empty/Bestätigung), Wetterstrip nur mit frischem Cache, Empty-Relax-Optionen, Started-Ansicht |
| `test_csv.py` | 31 | Kopfzeile exakt/Reihenfolge, BOM, Kodierung, Größe/Zeilenlimits, ID-Muster, Textlimits, Formelzeichen, Enums, Duplikate, Quoting, Vorschau-Zählung, transaktionales Upsert, Token einmalig, Katalogkonflikt, Alles-oder-nichts, > 720 min Altimport, hidden/Round-Trip, Seed |
| `test_weather.py` | 18 | Payload-Validierung (unvollständig, unplausibel, Sonnenzeiten), Abruf mit injizierter `fetch_fn` (Erfolg, Netzwerkfehler, kaputtes JSON, unplausibel, ohne Konfiguration keine Anfragen), Cache-Frische 2 h/24 h, fremder Standort, URL-Parameter |
| `test_gamification.py` | 61 | XP-Tabelle an allen Grenzen (parametrisiert), Level-Formel (parametrisiert), Ränge an allen Grenzen (parametrisiert), Bronze-Erfolge und V0.2-Stufen (Silber/Gold) knapp unter/an der Schwelle, fünf Geheimnisse (inkl. Regenritter nur mit eingefrorenem `max_precip`), Register-Konsistenz (27 Codes, Bestands-Codes erhalten), `achievement_overview`, Idempotenz |
| `test_fortschritt_ui.py` | 9 | V0.2-Rendering: Rang im Chip/Hero, gruppierende Erfolgsseite mit Geheimnisse-Sektion („???" + Hinweis), Kennzahlen-Block (`progress_stats`: Summen/Themen/Quote), Bestätigung mit Stufen-Name und „Geheimnis enthüllt", `_build_context` friert `max_precip` nur draußen ein, Fehlerseite ohne `progress`-Kontext |
| `test_persistenz.py` | 7 | Backup → leeres Volume → identischer Zustand (Abnahme 6), Filterwechsel bei aktivem Angebot (Abnahme 7), 90+10 XP → Level 2 (Abnahme 8), Retry nach Timeout buchen einmal, Fortschritt nach Katalogänderung/Neustart (Abnahme 10), Ziehen ohne Wetter/Netzwerk (Abnahme 9) |

## Abnahmeprüfungen 1–10 (Pflichtenheft) — Stand lokal

1. **Leere Installation → eine der 36 Karten:** automatisiert geprüft
   (`test_erste_karte_aus_seed_katalog` + E2E-Smoke gegen echten
   Dev-Server). Seit der Katalog-Kuratie (12/2026) enthält der Katalog
   100 Quests; der Test prüft „eine der im Seed-Katalog enthaltenen
   Karten" (Zahl aus `quests.csv` abgeleitet).
   *Handy über WLAN/Mobilfunk mit privatem Zugang:* **nicht durchgeführt**
   (kein Mobilgerät/Tailnet hier) – Prüfschritte unten.
2. **Fixture sq001/sq022, 16:59/17:00, Filtergrenzen:** automatisiert
   (`test_abnahme2_*`, deterministisch über injizierte Zeit). ✔
3. **Neuziehen mit einer Karte, Fristen 24 h/30 d, Hidden + Override:**
   automatisiert (`test_neuziehen_*`, `test_skip_und_abbruch_*`,
   `test_done_sperrt_30_tage`, `test_hidden_bleibt_mit_override_gesperrt`). ✔
4. **Doppeltipp/parallele Requests/Neustart:** automatisiert
   (`test_doppeltipp_*`, `test_parallele_draws_*` – 5/5 Läufe stabil,
   `test_neustart_*`). ✔
5. **CSV-Vertrag (Seed erneut, geänderte Zeile, Fehler blockiert alles,
   BOM/Umlaute/Quoting/Duplikat/Formel/veraltete Vorschau/Round-Trip):**
   automatisiert (`test_csv.py`). ✔
6. **360/412 px ohne horizontales Scrollen:** automatisiert mit
   Playwright/Chromium bei 360×800, 390×844, 412×915, 768×1024 und
   1440×900 (kein horizontales Scrollen auf keiner Seite; Vorgehen und
   Skripte in `docs/PROGRESS.md` → V0.1.1).
   *Backup → leeres Volume → Verlauf identisch:*
   automatisiert (`test_backup_wiederherstellung_liefert_identen_zustand`). ✔
7. **Zeitgrenzen + Filterwechsel bei aktivem Angebot:** automatisiert
   (`test_modus_grenzen`, `test_ueber_720_nie_im_angebot`,
   `test_nach_abschluss_*`, `test_filter_aendern_bei_aktivem_angebot_*`). ✔
8. **90+10 XP → Level 2/0 %, Retry buchen einmal, sechs Erfolge an der
   Schwelle, Abbruch null XP:** automatisiert (`test_abschluss_mit_90_*`,
   `test_xp_buchung_genau_einmal_*`, `test_gamification.py`). ✔
9. **API mit Fixtures (Sonnenabstand, Sommerzeit, Regen, verspätete
   Rückkehr, fremder Standort, deaktivierter Worker, Timeout, kaputtes
   JSON, abgelaufener Cache, Ziehen ohne Netzwerk):** automatisiert
   (`test_engine.py`, `test_weather.py`, `test_persistenz.py`). ✔
10. **Fortschritt nach Katalogänderung/Neustart/Restore identisch,
    Seed-Verteilung 30/3/3, alte 30-Zeilen-Datei importierbar:**
    automatisiert (`test_fortschritt_identisch_*`, `test_seed_verteilt_wie_csv`,
    Import beliebiger Zeilenanzahl bis 1000 in `test_csv.py`). Der
    Maßstab wird aus `quests.csv` abgeleitet (aktuell 100 Quests,
    63/24/13) – die Invariante „DB-Seed == CSV" bleibt bestehen. ✔

## Nicht durchführbar in dieser Umgebung (kennzeichnen!)

- **Docker-Build/Container-Lauf:** Docker ist lokal nicht installiert.
  Verifiziert stattdessen: Dockerfile/compose.yaml sind syntaktisch
  konsistent, der Einstiegspunkt (`wsgi:app`) und die CLI-Kommandos laufen
  (`flask --app wsgi weather-fetch` → „Wetter nicht konfiguriert …",
  Exit-Code 1 wie dokumentiert). Exakte Prüfschritte:
  `docs/DEPLOYMENT.md` → Variante A, Schritt 3.
- **Browser-Breiten:** seit V0.1.1 mit Playwright/Chromium abgedeckt
  (360×800, 390×844, 412×915, 768×1024, 1440×900 – siehe Abschnitt
  „Browser-QA V0.1.1"). Der verbleibende manuelle Rest ist nur die
  Prüfung auf einem **echten Mobilgerät** (Touch-Feel, Safe-Area,
  Tastatur-Überlagerung).
- **Mobilgerät + Tailscale:** nach Deployment (docs/DEPLOYMENT.md) auf dem
  Handy öffnen, „Zum Startbildschirm hinzufügen" tippen, App im homescreen
  starten, eine Quest ziehen/starten/abschließen.

## E2E-Smoke (echter Server, durchgeführt)

Zusätzlich zu pytest wurde gegen den laufenden Flask-Dev-Server geprüft
(echte HTTP-Requests, Cookie-Session, CSRF):

- `GET /`, `/history`, `/progress`, `/manage` (leitet auf `/settings` um),
  `/healthz`, `/export.csv`, alle Static-Dateien → 200/302.
- Ziehen → Replay (gleiche Aktions-ID) → Start → Abschluss (+20 XP,
  Erfolg „Losgezogen") → Verlauf enthält die Quest.
- Fehlerfälle: ohne CSRF → 403, ohne `action_id` → 400.
- No-JS-Pfad: Formular-POST → 302 auf `/`, Karte danach sichtbar;
  Filter-Formular → 302.

Skripte (temporär, nicht im Repo): `e2e_smoke.py`, `e2e_nojs.py` –
Kernprüfungen sind als pytest-Tests 1:1 abgebaut und bleiben daher
reproduzierbar.

## Browser-QA V0.1.1 (Playwright/Chromium, durchgeführt)

Für V0.1.1 wurde die Oberfläche mit Playwright (Chromium) gegen den
laufenden Dev-Server geprüft – isolierte Test-DB (echte Nutzerdaten
blieben unberührt), 5 Viewports: 360×800, 390×844, 412×915, 768×1024,
1440×900.

Geprüft und bestanden (Stufen-Verifikation je Commit, Skripte im
temporären Verzeichnis `…\opencode\odyssey-shots\`):

- **P0:** Toasts ohne leeren Balken; Empty-State und Bestätigung
  überleben Reload (Session-Slots); Filter-Formular mit Submit-Button;
  Ziehung blockiert, solange Filter-Änderungen ungesichert sind, mit
  Wiederholungsplan (gleiche `action_id`).
- **P1:** `/filter-count` zählt Engine-getreu und ohne Nebenwirkungen;
  Legacy-`mode` wird übersetzt; `exclusive` reproduziert alte Bänder.
- **P2/C3:** Shell (Marke, Level-Chip, Boden-Navigation mit
  `aria-current`), Icons pixelgeprüft, `/manage` → `/settings`-Redirect.
- **P3/C4:** Live-Zählung aktualisiert sich nach Filterwechsel;
  Filter-Sheet öffnet/schließt (Klick + ESC); Wetterstrip erscheint
  nur bei frischem Cache; Empty-State bietet einmalige Lockerungen an
  (gespeicherte Filter bleiben unverändert); gestartete Karte zeigt
  Startzeit + laufende Zeitspanne.
- **P4/C5:** Verlauf/Erfolge/Einstellungen/Fehlerseite mit neuer Shell;
  Touch-Ziele ≥ 48 px (Nav-Items, Buttons); kein horizontales Scrollen
  bei 360 px auf allen Seiten; No-JS-Formulare (Filter + Ziehen)
  funktionsfähig; 404 mit Shell + Zurück-Link.

Grenzen (kennzeichnen):

- Die Prüfung ist **programmatisch** (Geometrie, Okklusion, Computed
  Styles, DOM/Text). Eine echte visuelle Inspektion durch einen
  Menschen (Pixel-Feinschliff, Font-Rendering) steht aus – diese
  Umgebung kann keine Bildinhalte auswerten.
- Echtes Mobilgerät + Tailscale weiterhin **nicht prüfbar** (kein
  Gerät/Tailnet hier); Prüfschritte: docs/DEPLOYMENT.md +
  „Zum Startbildschirm hinzufügen".