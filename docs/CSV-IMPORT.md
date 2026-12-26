# CSV-Import/Export — der Vertrag

Verbindlich für Seed (`quests.csv`), Export (`/export.csv`) und Import
(`/settings` → Katalog → CSV-Import; `/manage` leitet dorthin um).
Implementierung: `app/csvio.py` (echter
`csv`-Parser, keine Handarbeit).

## Format

- **Kodierung:** UTF-8, optional mit BOM.
- **Trennzeichen:** Semikolon; Doppelquotes nach CSV-Konvention
  (`""` = ein echtes Anführungszeichen; Felder mit `;`, Anführungszeichen
  oder Zeilenumbrüchen werden in Anführungszeichen gesetzt).
- **Kopfzeile (exakt, Reihenfolge zählt):**

  ```
  id;titel;auftrag;thema;minuten;euro;ort;zeit;aktiv
  ```

- **Zeilenenden:** `\n` (Export) bzw. `\r\n`/`\n` (Import, Parser beides).

## Feldregeln

| Feld | Regel |
| --- | --- |
| `id` | Pflicht, `^[a-z][a-z0-9_-]{2,39}$` (klein, 3–40 Zeichen), eindeutig in der Datei |
| `titel` | Pflicht, 1–70 Zeichen, getrimmt |
| `auftrag` | Pflicht, 1–400 Zeichen, getrimmt |
| `thema` | Pflicht, 1–30 Zeichen, getrimmt |
| `minuten` | Ganze Zahl 1–1440 |
| `euro` | Ganze Zahl 0–999 |
| `ort` | `drinnen` oder `draussen` |
| `zeit` | `tag`, `abend`, `egal`, `sunrise`, `sunset` |
| `aktiv` | `1` oder `0` |

Zusätzliche Schutzregeln für alle Textfelder:

- keine Steuerzeichen/Zeilenumbrüche,
- kein führender Formelzeichen-Buchstabe `=`, `+`, `-`, `@`
  (Schutz vor CSV-Injection in Tabellenprogrammen).

## Dateigrenzen

- max. **1 MiB** (1.048.576 Bytes),
- max. **1000 Datenzeilen** (ohne Kopfzeile; Leerzeilen zählen nicht).

## Fehlerverhalten: Alles oder nichts

Jeder einzige Fehler (bekannte Feldfehler, Duplikate, Kopfzeilen-Abweichung,
Kodierung, Größe, Zeilenanzahl) **blockiert den gesamten Import**. Die
Vorschau zeigt alle Fehler mit Zeilennummer und Feldname; es wird nichts
geschrieben – auch nicht die gültigen Zeilen.

## Sonderfall > 720 Minuten

Quests mit mehr als 720 Minuten sind gültig, werden aber **nie angeboten**
(über dem Tagesausflug-Modus). In der Vorschau stehen sie unter „außerhalb
des Angebots"; der Import gespeichert sie normal („Altimport").

## Vorschau → Bestätigung (zweistufig, serverseitig)

1. `POST /import/preview` (multipart): Datei wird geparst, gegen den
   aktuellen Katalog verglichen (neu / geändert mit Feld-Diff / unverändert /
   Fehler) und **serverseitig** unter einem Token gespeichert
   (SHA-256 der Datei + Katalogversion).
2. `POST /import/confirm` (Token): transaktionales Upsert. Bei
   Katalogänderung seit der Vorschau, Fehlerinhalt oder unbekanntem Token
   → Import verweigert (neue Vorschau nötig). Token ist **einmalig**.

Upsert-Regeln:

- Neue IDs → INSERT (hidden = 0).
- Bekannte IDs mit geänderten Feldern → UPDATE (nur Inhaltsfelder).
- Unveränderte Zeilen → nichts tun.
- **Nicht enthaltene IDs bleiben erhalten** (kein Löschen durch Import).
- **`hidden` bleibt Nutzerzustand** und wird vom Import nie geändert;
  der Export enthält bewusst keine hidden-Spalte.
- Offene Karten behalten ihren Snapshot (runs werden nie angefasst).
- Bei jeder erfolgreichen Katalogänderung steigt die `catalog_version`.

## Export

`GET /export.csv` liefert **alle** Katalogzeilen (inkl. hidden und
inaktiv), ohne Verlaufsdaten, ohne hidden-Spalte, Kopfzeile wie oben,
UTF-8 ohne BOM. Der Rückexport in dieselbe oder eine andere Instanz
ergibt „36 unverändert" (Round-Trip-Stabilität, getestet).

## Seed

Beim allerersten Start wird `quests.csv` (100 Quests, Kuratie 12/2026)
eingespiert (`seeded`-Meta-Flag). Ist die Seed-Datei ungültig, bricht die
App **laut** ab (kein teilhafter Seed, keine Platzhalter).