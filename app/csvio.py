"""CSV-Vertrag (Pflichtenheft „CSV-Vertrag"): Parsen, Validieren, Vorschau,
Upsert, Export und Seed.

Vertrag:
- UTF-8 mit optionaler BOM, Semikolon-Trennung, Doppelquotes nach CSV-
  Konvention (echter csv-Parser, keine Handarbeit).
- Exakte Kopfzeile: id;titel;auftrag;thema;minuten;euro;ort;zeit;aktiv
- Alle Felder Pflicht. id erfüllt [a-z][a-z0-9_-]{2,39}; titel 1–70,
  auftrag 1–400, thema 1–30 Zeichen; Texte werden getrimmt, keine
  Steuerzeichen, keine führenden Formelzeichen = + - @.
- minuten 1–1440, euro 0–999 als ganze Zahlen; ort drinnen/draussen;
  zeit tag/abend/egal/sunrise/sunset; aktiv 1 oder 0.
- Maximal 1 MiB und 1000 Zeilen je Import.
- > 720 Minuten: nur für Altimporte speichern, in der Vorschau als
  „außerhalb des Angebots" kennzeichnen (kein Fehler).
- Doppelte Datei-IDs oder ein beliebiger Fehler blockieren den Import.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
import uuid
from datetime import datetime

from . import db, store
from .timeutil import utc_now_iso

HEADER: tuple[str, ...] = (
    "id",
    "titel",
    "auftrag",
    "thema",
    "minuten",
    "euro",
    "ort",
    "zeit",
    "aktiv",
)
CONTENT_FIELDS: tuple[str, ...] = HEADER[1:]  # alles außer dem Schlüssel id

MAX_FILE_BYTES = 1024 * 1024  # 1 MiB
MAX_ROWS = 1000

ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{2,39}$")
INT_PATTERN = re.compile(r"^\d+$")
FORMULA_PREFIXES = ("=", "+", "-", "@")

ORT_VALUES = ("drinnen", "draussen")
ZEIT_VALUES = ("tag", "abend", "egal", "sunrise", "sunset")
MINUTEN_RANGE = (1, 1440)
EURO_RANGE = (0, 999)
OFFER_MAX_MINUTES = 720  # darüber: Altimport, nie offered

_TEXT_LIMITS = {"titel": 70, "auftrag": 400, "thema": 30}


class ImportError_(Exception):
    """Import verweigert (z. B. ungültige oder abgelaufene Vorschau)."""


def _has_control_chars(text: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in text)


def _error(line: int, field: str, message: str) -> dict:
    return {"zeile": line, "feld": field, "meldung": message}


def validate_row(row: list[str], line: int) -> tuple[dict | None, list[dict]]:
    """Prüft eine(roh)Zeile; liefert (Record, Fehlerliste)."""
    errors: list[dict] = []
    raw = dict(zip(HEADER, row))
    record: dict = {}

    # id
    id_value = raw["id"].strip()
    if not ID_PATTERN.match(id_value):
        errors.append(_error(line, "id", "id muss [a-z][a-z0-9_-]{2,39} erfüllen (klein, 3–40 Zeichen)."))
    record["id"] = id_value

    # Textfelder
    for field, limit in _TEXT_LIMITS.items():
        value = raw[field].strip()
        if not value:
            errors.append(_error(line, field, "Pflichtfeld – darf nicht leer sein."))
        elif _has_control_chars(value):
            errors.append(_error(line, field, "Enthält Steuerzeichen oder Zeilenumbrüche."))
        elif value[0] in FORMULA_PREFIXES:
            errors.append(_error(line, field, "Darf nicht mit = + - @ beginnen (Formelzeichen)."))
        elif len(value) > limit:
            errors.append(_error(line, field, f"Maximal {limit} Zeichen, ist {len(value)}."))
        record[field] = value

    # minuten
    minuten_value = raw["minuten"].strip()
    if not INT_PATTERN.match(minuten_value):
        errors.append(_error(line, "minuten", "Ganze Zahl erwartet (1–1440)."))
    else:
        minuten = int(minuten_value)
        if not MINUTEN_RANGE[0] <= minuten <= MINUTEN_RANGE[1]:
            errors.append(_error(line, "minuten", f"Wertebereich {MINUTEN_RANGE[0]}–{MINUTEN_RANGE[1]}."))
        record["minuten"] = minuten

    # euro
    euro_value = raw["euro"].strip()
    if not INT_PATTERN.match(euro_value):
        errors.append(_error(line, "euro", "Ganze Zahl erwartet (0–999)."))
    else:
        euro = int(euro_value)
        if not EURO_RANGE[0] <= euro <= EURO_RANGE[1]:
            errors.append(_error(line, "euro", f"Wertebereich {EURO_RANGE[0]}–{EURO_RANGE[1]}."))
        record["euro"] = euro

    # Enum-Werte
    if raw["ort"].strip() not in ORT_VALUES:
        errors.append(_error(line, "ort", "Erlaubt sind nur „drinnen“ oder „draussen“."))
    record["ort"] = raw["ort"].strip()

    if raw["zeit"].strip() not in ZEIT_VALUES:
        errors.append(_error(line, "zeit", "Erlaubt sind tag, abend, egal, sunrise, sunset."))
    record["zeit"] = raw["zeit"].strip()

    if raw["aktiv"].strip() not in ("0", "1"):
        errors.append(_error(line, "aktiv", "Erlaubt sind nur 1 oder 0."))
    record["aktiv"] = int(raw["aktiv"].strip()) if raw["aktiv"].strip() in ("0", "1") else raw["aktiv"].strip()

    return (None if errors else record), errors


def parse_and_validate(raw: bytes) -> dict:
    """Parst und validiert eine CSV-Datei vollständig.

    Liefert {"rows": […guiltige Records…], "errors": […], "fatal": str|None}.
    Bei fatalen Fehlern (Größe, Kodierung, Kopfzeile, Zeilenanzahl) ist
    „rows" leer – jeder Fehler blockiert den Import.
    """
    if len(raw) > MAX_FILE_BYTES:
        return {
            "rows": [],
            "errors": [_error(0, "datei", f"Datei zu groß: {len(raw)} Bytes (max. {MAX_FILE_BYTES}).")],
            "fatal": "Datei zu groß",
        }
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]  # optionale BOM entfernen
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {
            "rows": [],
            "errors": [_error(0, "datei", "Datei ist kein gültiges UTF-8.")],
            "fatal": "Kodierung",
        }

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=";", quotechar='"')
    try:
        all_rows = list(reader)
    except csv.Error as exc:
        return {"rows": [], "errors": [_error(0, "datei", f"CSV-Fehler: {exc}")], "fatal": "Parser"}

    if not all_rows or all(len(row) == 0 and not any(row) for row in all_rows):
        return {"rows": [], "errors": [_error(1, "datei", "Datei ist leer.")], "fatal": "Leer"}

    header = all_rows[0]
    if tuple(header) != HEADER:
        return {
            "rows": [],
            "errors": [_error(1, "kopfzeile", f"Kopfzeile weicht ab. Erwartet: {';'.join(HEADER)}")],
            "fatal": "Kopfzeile",
        }

    data_rows = [row for row in all_rows[1:] if row != [] and any(cell.strip() for cell in row)]
    if len(data_rows) > MAX_ROWS:
        return {
            "rows": [],
            "errors": [_error(0, "datei", f"Zu viele Zeilen: {len(data_rows)} (max. {MAX_ROWS}).")],
            "fatal": "Zeilenanzahl",
        }

    rows: list[dict] = []
    errors: list[dict] = []
    seen_ids: set[str] = set()
    for line, row in enumerate(data_rows, start=2):  # Kopfzeile = Zeile 1
        if len(row) != len(HEADER):
            errors.append(_error(line, "aufbau", f"Erwartet {len(HEADER)} Felder, gefunden {len(row)}."))
            continue
        record, row_errors = validate_row(row, line)
        errors.extend(row_errors)
        if record is None:
            continue
        if record["id"] in seen_ids:
            errors.append(_error(line, "id", "Dublette: diese id kommt in der Datei doppelt vor."))
            continue
        seen_ids.add(record["id"])
        rows.append(record)

    return {"rows": rows, "errors": errors, "fatal": None}


def build_preview(conn: sqlite3.Connection, parsed: dict) -> dict:
    """Vorschau gegen den aktuellen Katalog: neu / geändert (Feldvergleich) /
    unverändert / Fehler / außerhalb des Angebots."""
    existing = {row["id"]: row for row in store.fetch_quests(conn)}
    counts = {"neu": 0, "geaendert": 0, "unveraendert": 0, "fehler": len(parsed["errors"])}
    changes: list[dict] = []
    neu_ids: list[str] = []
    outside_offer: list[str] = []

    for record in parsed["rows"]:
        if record["minuten"] > OFFER_MAX_MINUTES:
            outside_offer.append(record["id"])
        quest = existing.get(record["id"])
        if quest is None:
            counts["neu"] += 1
            neu_ids.append(record["id"])
            continue
        diffs: dict[str, dict] = {}
        for field in CONTENT_FIELDS:
            old_value = quest[field]
            new_value = record[field]
            if str(old_value) != str(new_value):
                diffs[field] = {"alt": old_value, "neu": new_value}
        if diffs:
            counts["geaendert"] += 1
            changes.append({"id": record["id"], "aenderungen": diffs})
        else:
            counts["unveraendert"] += 1

    return {
        "counts": counts,
        "errors": parsed["errors"],
        "changes": changes,
        "neu": neu_ids,
        "ausserhalb_angebots": outside_offer,
        "rows": parsed["rows"],
    }


def prepare_import(conn: sqlite3.Connection, raw: bytes) -> dict:
    """Parse + Vorschau + serverseitige Speicherung (Token bindet an Datei)."""
    parsed = parse_and_validate(raw)
    if parsed["fatal"]:
        return {
            "token": None,
            "file_hash": hashlib.sha256(raw).hexdigest(),
            "preview": build_preview(conn, parsed),
            "blocked": True,
            "fatal": parsed["fatal"],
        }
    preview = build_preview(conn, parsed)
    token = uuid.uuid4().hex
    file_hash = hashlib.sha256(raw).hexdigest()
    store.store_preview(conn, token, file_hash, db.catalog_version(conn), preview)
    return {"token": token, "file_hash": file_hash, "preview": preview, "blocked": False, "fatal": None}


def confirm_import(conn: sqlite3.Connection, token: str, now: datetime) -> dict:
    """Transaktionales Upsert per ID.

    - Bindet an geprüfte Datei + Katalogversion; bei Konflikt ImportError_.
    - Fehlende IDs bleiben erhalten, hidden bleibt unberührt, offene Karten
      behalten ihren Snapshot (runs werden nicht angefasst).
    """
    preview_row = store.get_preview(conn, token)
    if preview_row is None:
        raise ImportError_("Vorschau nicht gefunden oder bereits verwendet. Bitte neu erzeugen.")
    if int(preview_row["catalog_version"]) != db.catalog_version(conn):
        raise ImportError_("Katalog wurde seit der Vorschau geändert. Bitte neue Vorschau erstellen.")
    payload = json.loads(preview_row["payload"])
    if payload["counts"]["fehler"] > 0:
        raise ImportError_("Vorschau enthält Fehler – Import blockiert.")

    existing = {row["id"]: row for row in store.fetch_quests(conn)}
    now_iso = now.isoformat(timespec="seconds")
    inserted = updated = unchanged = 0

    with conn:  # eine Transaktion über alle Zeilen
        for record in payload["rows"]:
            quest = existing.get(record["id"])
            if quest is None:
                conn.execute(
                    "INSERT INTO quests(id, titel, auftrag, thema, minuten, euro, ort, zeit, aktiv, hidden, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                    (
                        record["id"], record["titel"], record["auftrag"], record["thema"],
                        record["minuten"], record["euro"], record["ort"], record["zeit"],
                        record["aktiv"], now_iso, now_iso,
                    ),
                )
                inserted += 1
                continue
            diffs = any(
                str(quest[field]) != str(record[field]) for field in CONTENT_FIELDS
            )
            if diffs:
                conn.execute(
                    "UPDATE quests SET titel = ?, auftrag = ?, thema = ?, minuten = ?, euro = ?, "
                    "ort = ?, zeit = ?, aktiv = ?, updated_at = ? WHERE id = ?",
                    (
                        record["titel"], record["auftrag"], record["thema"], record["minuten"],
                        record["euro"], record["ort"], record["zeit"], record["aktiv"],
                        now_iso, record["id"],
                    ),
                )
                updated += 1
            else:
                unchanged += 1
        db.bump_catalog_version(conn)
        store.delete_preview(conn, token)

    return {"importiert": inserted, "aktualisiert": updated, "unveraendert": unchanged}


def export_csv(conn: sqlite3.Connection) -> bytes:
    """Export aller Katalogzeilen (inkl. hidden und inaktiv) ohne Verlauf.

    Die CSV enthält bewusst keine hidden-Spalte: Verborgensein ist
    Nutzerzustand, kein Kataloginhalt. Beim Rückimport bleibt hidden über
    „fehlende IDs bleiben" bzw. die Upsert-Regel erhalten.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", quotechar='"', lineterminator="\n")
    writer.writerow(HEADER)
    for quest in store.fetch_quests(conn):
        writer.writerow([quest[field] for field in HEADER])
    return buffer.getvalue().encode("utf-8")


def seed(conn: sqlite3.Connection, raw: bytes, now: datetime) -> None:
    """Initialimport der mitgelieferten Quests – nur bei Erstinitialisierung.

    Die mitgelieferte Datei muss valide sein; sonst laut abbrechen
    (kein teilhafter Seed, keine Platzhalter).
    """
    parsed = parse_and_validate(raw)
    if parsed["fatal"] or parsed["errors"]:
        first = parsed["errors"][0] if parsed["errors"] else {"meldung": "unbekannt"}
        raise ImportError_(f"Seed-Datei quests.csv ist ungültig: {first['meldung']}")
    now_iso = now.isoformat(timespec="seconds")
    with conn:
        for record in parsed["rows"]:
            conn.execute(
                "INSERT INTO quests(id, titel, auftrag, thema, minuten, euro, ort, zeit, aktiv, hidden, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    record["id"], record["titel"], record["auftrag"], record["thema"],
                    record["minuten"], record["euro"], record["ort"], record["zeit"],
                    record["aktiv"], now_iso, now_iso,
                ),
            )
        db.bump_catalog_version(conn)
        db.mark_seeded(conn)


def seed_if_needed(conn: sqlite3.Connection, seed_path, now: datetime) -> bool:
    """Seed nur bei Erstinitialisierung (Meta-Flag). Gibt True zurück, wenn geseedet wurde."""
    if db.is_seeded(conn):
        return False
    raw = seed_path.read_bytes()
    seed(conn, raw, now)
    return True
