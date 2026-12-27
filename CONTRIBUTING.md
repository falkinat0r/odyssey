# Contributing

Kurz und praktisch: ODYSSEY ist ein privates Single-User-Projekt mit
bewusst kleinem, kuratiertem Umfang. Quest-Ideen, Quest-Packs und Bug-Reports
sind willkommen; Code-PRs lieber nach kurzer Abstimmung – Umfangsdisziplin
ist hier ein Feature.

## Quest-Ideen & Quest-Packs (der CSV-Weg)

Der sauberste Weg, Inhalte beizutragen: **CSV**. Der Katalog ist vollständig
kuratierbar (Import/Export unter *Einstellungen → Katalog*).

1. **Idee:** GitHub-Issue mit dem Template „Quest-Idee" – oder direkt die
   fertige CSV-Zeile.
2. **Quest-Pack:** eigene CSV-Datei nach Vertrag
   ([docs/CSV-IMPORT.md](docs/CSV-IMPORT.md)):
   - Kopfzeile exakt `id;titel;auftrag;thema;minuten;euro;ort;zeit;aktiv`
   - Semikolon-getrennt, UTF-8 (BOM optional), echte `csv`-Parser-Regeln
     (Quoting für Felder mit `;`/Anführungszeichen)
   - `id`: 3–40 Zeichen, klein, eindeutig (`^[a-z][a-z0-9_-]{2,39}$`)
   - `minuten` 1–1440 (Werte > 720 werden nie angeboten), `euro` 0–999,
     `ort` `drinnen`|`draussen`, `zeit` `tag`|`abend`|`egal`|`sunrise`|`sunset`,
     `aktiv` `1`|`0`
   - Textfelder: keine Steuerzeichen/Zeilenumbrüche, kein führender Buchstabe
     `=`, `+`, `-`, `@` (Schutz vor CSV-Injection)
3. **Prüfen:** Import-Vorschau zeigt alle Fehler mit Zeilennummer; Import ist
   alles-oder-nichts und löscht nie Bestandszeilen.

Hinweis: Der Seed-Katalog (`quests.csv`, 100 Quests) ist bewusst kuratiert
und glocal (Alb-Region rund um Mössingen/Öschingen). Themen-Packs (Saison,
Anlass, Date-Ideen) sind als **eigene CSV-Profile** willkommen – nicht als
Ersetzung des Seeds.

## Code

Vor einem PR:

- `python -m pytest tests\ -q` – alle Tests müssen grün (aktuell 187).
- Neue Regeln bekommen Tests mit kleinen Fixtures (siehe `tests/conftest.py`:
  `empty_catalog`, `insert_quest`, `csrf_from_page`, `post_json`);
  zeitabhängige Logik über injizierte `now`/`rng` testen – nie von der
  echten Uhrzeit abhängen lassen.
- Architektur-Regeln ([AGENTS.md](AGENTS.md)) einhalten: Engine ist pur
  (kein IO, Zeit/Zufall injiziert), kein Netzwerk im Ziehungspfad (Wetter nur
  aus dem SQLite-Cache), Runs sind Snapshots, Idempotenz (`csrf_token` +
  `action_id`) bleibt, eine offene Karte pro Sitzung (partielle Unique-Indexes).
- UI: deutschsprachig, Mobile-First (max. 560 px), keine funktionslosen
  Buttons/Platzhalter, jeder Fehlerzustand (leer, Konflikt, Netzwerkfehler)
  braucht eine sichtbare deutsche Erklärung. Touch-Ziele ≥ 48 px,
  Textkontrast ≥ 4,5:1.
- Stil: Typannotierungen, deutsche Docstrings/Kommentare, frozen Dataclasses
  für Werte (`QuestRow`, `Filters`, `EngineResult`), keine gemischte
  Schreibweise.
- Commit-Meldungen: deutsch, klein, logische Schritte (Stil der Historie).

## Betrieb & Deployment

Fragen zu Docker/LXC/Tailscale bitte erst in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) und
[docs/TESTING.md](docs/TESTING.md) schauen. Bekannte Grenzen (z. B. Docker
nicht in der Entwicklungsumgebung prüfbar) sind dort gekennzeichnet –
Prüfschritte für den echten Homelab stehen dort exakt.