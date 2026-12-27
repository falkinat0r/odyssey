"""Datenzugriffsschicht: Abfragen und Transaktionen für Runs, Sitzungen,
Einstellungen, Aktionen, Import-Vorschauen und den Wetter-Cache.

Diese Kapselung hält die Views dünn und macht Datenbankzugriffe testbar.
Geschäftsregeln (Auswahl, XP, Sperrfristen) liegen in engine.py/gamification.py.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from . import db
from .timeutil import SESSION_IDLE, parse_utc, utc_now_iso

VALID_MODES = ("kurz", "abenteuer", "tagesausflug")
VALID_ORTS = ("egal", "drinnen", "draussen")

# V0.1.1 – Filtermodell: kumulative Zeitobergrenze statt strikter Modi.
# Einmalige Migration alter Datenbanken (Meta-Flag ``settings_version``).
SETTINGS_VERSION = 2
MODE_CEILINGS = {"kurz": 120, "abenteuer": 240, "tagesausflug": 720}
DEFAULT_CEILING = 120  # Pflichtenheft-L7-Standard: „Zeit bis 120 Minuten"

SNAPSHOT_FIELDS = ("id", "titel", "auftrag", "thema", "minuten", "euro", "ort", "zeit")


# ---------------------------------------------------------------------------
# Quests (Katalog)
# ---------------------------------------------------------------------------

def fetch_quests(conn: sqlite3.Connection, only_active: bool = False) -> list[sqlite3.Row]:
    sql = "SELECT * FROM quests"
    if only_active:
        sql += " WHERE aktiv = 1 AND hidden = 0"
    sql += " ORDER BY id"
    return conn.execute(sql).fetchall()


def get_quest(conn: sqlite3.Connection, quest_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM quests WHERE id = ?", (quest_id,)).fetchone()


def set_quest_hidden(conn: sqlite3.Connection, quest_id: str, hidden: bool) -> bool:
    """Ausblenden ist Nutzerzustand, kein Kataloginhalt -> keine Versionsänderung."""
    cur = conn.execute(
        "UPDATE quests SET hidden = ?, updated_at = ? WHERE id = ?",
        (1 if hidden else 0, utc_now_iso(), quest_id),
    )
    return cur.rowcount > 0


def set_quest_aktiv(conn: sqlite3.Connection, quest_id: str, aktiv: bool) -> bool:
    """Aktiv-Schalter ändert Kataloginhalt -> Catalog-Version erhöhen."""
    cur = conn.execute(
        "UPDATE quests SET aktiv = ?, updated_at = ? WHERE id = ?",
        (1 if aktiv else 0, utc_now_iso(), quest_id),
    )
    if cur.rowcount:
        db.bump_catalog_version(conn)
    return cur.rowcount > 0


def quest_snapshot(quest) -> dict:
    """Unveränderliche Kartenkopie (Snapshot) für einen Run.

    Akzeptiert DB-Zeilen (sqlite3.Row) und Engine-Objekte (QuestRow mit to_dict).
    """
    if hasattr(quest, "to_dict"):
        data = quest.to_dict()
    else:
        data = quest
    return {field: data[field] for field in SNAPSHOT_FIELDS}


# ---------------------------------------------------------------------------
# Sitzungen
# ---------------------------------------------------------------------------

def get_latest_session(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM sessions ORDER BY last_draw_at DESC, created_at DESC LIMIT 1"
    ).fetchone()


def create_session(conn: sqlite3.Connection, now: datetime) -> sqlite3.Row:
    session_id = uuid.uuid4().hex
    now_iso = now.isoformat(timespec="seconds")
    conn.execute(
        "INSERT INTO sessions(id, created_at, last_draw_at) VALUES (?, ?, ?)",
        (session_id, now_iso, now_iso),
    )
    return conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()


def has_open_run(conn: sqlite3.Connection, session_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM runs WHERE session_id = ? AND status IN ('offered', 'started') LIMIT 1",
        (session_id,),
    ).fetchone()
    return row is not None


def get_or_create_session(conn: sqlite3.Connection, now: datetime) -> sqlite3.Row:
    """Sitzungsregel (Pflichtenheft):

    - Neue Sitzung beim Ziehen nach 30 Minuten ohne Ziehung,
    - außer bei offener Karte (offered/started) -> Sitzung bleibt erhalten.
    """
    session = get_latest_session(conn)
    if session is None:
        return create_session(conn, now)
    if has_open_run(conn, session["id"]):
        return session
    last_draw = parse_utc(session["last_draw_at"])
    if now - last_draw < SESSION_IDLE:
        return session
    return create_session(conn, now)


def touch_session(conn: sqlite3.Connection, session_id: str, now: datetime) -> None:
    conn.execute(
        "UPDATE sessions SET last_draw_at = ? WHERE id = ?",
        (now.isoformat(timespec="seconds"), session_id),
    )


def record_first_start(conn: sqlite3.Connection, session_id: str, ordinal: int) -> None:
    """Kartennummer des ersten Starts je Sitzung (Pilotquote)."""
    conn.execute(
        "UPDATE sessions SET first_start_ordinal = ? "
        "WHERE id = ? AND first_start_ordinal IS NULL",
        (ordinal, session_id),
    )


def session_stats(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT s.id, s.created_at, s.last_draw_at, s.first_start_ordinal,
               (SELECT COUNT(*) FROM runs r WHERE r.session_id = s.id) AS draws
        FROM sessions s
        ORDER BY s.created_at DESC
        LIMIT 50
        """
    ).fetchall()


# ---------------------------------------------------------------------------
# Runs (Karten)
# ---------------------------------------------------------------------------

def next_ordinal(conn: sqlite3.Connection, session_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(ordinal), 0) + 1 AS n FROM runs WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return int(row["n"])


def create_run(
    conn: sqlite3.Connection,
    quest,
    session_id: str,
    now: datetime,
    status: str = "offered",
    context: dict | None = None,
) -> sqlite3.Row:
    """Legt einen Run mit unveränderlichem Snapshot (und Kontext) an.

    ``context`` hält die zum Ziehungzeitpunkt eingefrorenen Anzeigedaten
    (Wetterzeile, Sonnenereignis, Hinweise) – ein Wetterwechsel späterer
    Abrufe ändert eine bestehende Karte nie automatisch.
    """
    run_id = uuid.uuid4().hex
    ordinal = next_ordinal(conn, session_id)
    snapshot = quest_snapshot(quest)
    conn.execute(
        """
        INSERT INTO runs(id, quest_id, session_id, ordinal, snapshot, context, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            snapshot["id"],
            session_id,
            ordinal,
            json.dumps(snapshot, ensure_ascii=False),
            json.dumps(context, ensure_ascii=False) if context is not None else None,
            status,
            now.isoformat(timespec="seconds"),
        ),
    )
    touch_session(conn, session_id, now)
    return get_run(conn, run_id)


def get_run(conn: sqlite3.Connection, run_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()


def get_open_run(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Die aktuell offene Karte (offered oder started), falls vorhanden."""
    return conn.execute(
        "SELECT * FROM runs WHERE status IN ('offered', 'started') "
        "ORDER BY created_at DESC LIMIT 1"
    ).fetchone()


def _transition(conn: sqlite3.Connection, run_id: str, from_status: str, to_status: str, now: datetime, extra: dict | None = None) -> bool:
    """Zustandsprüfung über WHERE-Bedingung: Übergänge sind atomar."""
    sets = ["status = ?", "ended_at = ?"]
    values: list = [to_status, now.isoformat(timespec="seconds")]
    if to_status == "started":
        sets = ["status = ?", "started_at = ?"]
        values = [to_status, now.isoformat(timespec="seconds")]
    if extra:
        for key, value in extra.items():
            sets.append(f"{key} = ?")
            values.append(value)
    values.extend([run_id, from_status])
    cur = conn.execute(
        f"UPDATE runs SET {', '.join(sets)} WHERE id = ? AND status = ?", values
    )
    return cur.rowcount > 0


def start_run(conn: sqlite3.Connection, run_id: str, now: datetime) -> bool:
    return _transition(conn, run_id, "offered", "started", now)


def done_run(conn: sqlite3.Connection, run_id: str, now: datetime, xp: int) -> bool:
    return _transition(conn, run_id, "started", "done", now, extra={"xp": xp})


def abort_run(conn: sqlite3.Connection, run_id: str, now: datetime) -> bool:
    return _transition(conn, run_id, "started", "aborted", now)


def skip_run(conn: sqlite3.Connection, run_id: str, now: datetime) -> bool:
    return _transition(conn, run_id, "offered", "skipped", now)


def hide_run(conn: sqlite3.Connection, run_id: str, now: datetime) -> bool:
    return _transition(conn, run_id, "offered", "hidden", now)


def decisions_latest(conn: sqlite3.Connection) -> dict[str, tuple[str, datetime]]:
    """Letzte Entscheidung (done/skipped/aborted) je Quest als (status, Zeit UTC)."""
    rows = conn.execute(
        "SELECT quest_id, status, ended_at FROM runs "
        "WHERE status IN ('done', 'skipped', 'aborted') AND ended_at IS NOT NULL"
    ).fetchall()
    latest: dict[str, tuple[str, datetime]] = {}
    for row in rows:
        key = row["quest_id"]
        decided = parse_utc(row["ended_at"])
        if key not in latest or decided > latest[key][1]:
            latest[key] = (row["status"], decided)
    return latest


def history_runs(conn: sqlite3.Connection, limit: int = 200) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM runs WHERE status IN ('done', 'aborted') "
        "ORDER BY COALESCE(ended_at, created_at) DESC LIMIT ?",
        (limit,),
    ).fetchall()


def all_runs_summary(conn: sqlite3.Connection) -> dict:
    """Zählungen für Fortschritts-/Verwaltungsansichten."""
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM runs GROUP BY status"
    ).fetchall()
    return {row["status"]: row["n"] for row in rows}


def progress_stats(conn: sqlite3.Connection) -> dict:
    """Kennzahlen für den Fortschritts-Block (V0.2) – rein lesend.

    Questdaten (Zeit, Thema, Ort) liegen in den unveränderlichen Snapshots;
    die Auswertung läuft über json_extract (SQLite-JSON1) pro abgeschlossenem
    Run – der Katalog kann sich ändern, ohne die Historie zu verfälschen.
    """
    totals = conn.execute(
        """
        SELECT COUNT(*) AS done,
               COALESCE(SUM(CAST(json_extract(snapshot, '$.minuten') AS INTEGER)), 0) AS minuten,
               COALESCE(SUM(CASE WHEN json_extract(snapshot, '$.ort') = 'draussen' THEN 1 ELSE 0 END), 0) AS draussen,
               MIN(ended_at) AS erster,
               MAX(ended_at) AS letzter
        FROM runs WHERE status = 'done'
        """
    ).fetchone()
    themen_rows = conn.execute(
        """
        SELECT json_extract(snapshot, '$.thema') AS thema, COUNT(*) AS n
        FROM runs WHERE status = 'done'
        GROUP BY thema
        ORDER BY n DESC, thema ASC
        """
    ).fetchall()
    counts = all_runs_summary(conn)
    done = counts.get("done", 0)
    aborted = counts.get("aborted", 0)
    quote_prozent = None
    if done + aborted > 0:
        quote_prozent = round(100 * done / (done + aborted))
    return {
        "done": done,
        "aborted": aborted,
        "skipped": counts.get("skipped", 0),
        "hidden": counts.get("hidden", 0),
        "minuten": int(totals["minuten"]),
        "draussen": int(totals["draussen"]),
        "drinnen": done - int(totals["draussen"]),
        "erster": totals["erster"],
        "letzter": totals["letzter"],
        "themen": [{"thema": row["thema"], "n": row["n"]} for row in themen_rows],
        "quote_prozent": quote_prozent,
    }


# ---------------------------------------------------------------------------
# XP-Buchung (nur über gamification aufgerufen, hier die reine DB-Operation)
# ---------------------------------------------------------------------------

def book_xp(conn: sqlite3.Connection, run_id: str, xp: int, now: datetime) -> bool:
    """Bucht XP mit run_id als Primärschlüssel; False, falls bereits gebucht."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO xp_ledger(run_id, xp, awarded_at) VALUES (?, ?, ?)",
        (run_id, xp, now.isoformat(timespec="seconds")),
    )
    return cur.rowcount > 0


def total_xp(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(SUM(xp), 0) AS s FROM xp_ledger").fetchone()
    return int(row["s"])


def unlocked_achievements(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT code, unlocked_at FROM achievements").fetchall()
    return {row["code"]: row["unlocked_at"] for row in rows}


def unlock_achievement(conn: sqlite3.Connection, code: str, run_id: str, now: datetime) -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO achievements(code, run_id, unlocked_at) VALUES (?, ?, ?)",
        (code, run_id, now.isoformat(timespec="seconds")),
    )
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Einstellungen (Filter)
# ---------------------------------------------------------------------------

def get_settings(conn: sqlite3.Connection) -> dict:
    """Aktuelle Filter – immer im neuen Modell (V0.1.1).

    Löst bei altem Bestand einmalig die Migration aus (idempotent).
    ``max_minutes`` ist die kumulative Obergrenze (Standard 120),
    ``exclusive`` die optionale Größenausschluss-Regel („Nur diese
    Größenordnung"), ``mode`` describes nur bei ``exclusive`` das Band.
    """
    migrate_settings(conn)
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    raw = {row["key"]: row["value"] for row in rows}

    def optional_int(key: str) -> int | None:
        value = raw.get(key, "")
        return int(value) if value not in ("", None) else None

    ceiling = optional_int("max_minutes")
    return {
        "mode": raw.get("mode", "kurz"),
        "max_minutes": DEFAULT_CEILING if ceiling is None else ceiling,
        "budget": optional_int("budget"),
        "ort": raw.get("ort", "egal"),
        "exclusive": raw.get("exclusive", "0") in ("1", "true"),
    }


def migrate_settings(conn: sqlite3.Connection) -> bool:
    """Einmalig: altes Zeit-Modell (V0.1) -> kumulative Obergrenzen (V0.1.1).

    Verhaltenstreue Abbildung –gespeicherte Filter behalten ihr bisheriges
    Suchverhalten:
    - ``kurz``         -> Obergrenze (alt max_minutes oder 120), exclusive=0
      (1–120 ist unter kumulativer und Band-Semantik identisch),
    - ``abenteuer``    -> Obergrenze (alt max_minutes oder 240), exclusive=1,
    - ``tagesausflug`` -> Obergrenze (alt max_minutes oder 720), exclusive=1.
    """
    if db.get_meta(conn, "settings_version") == str(SETTINGS_VERSION):
        return False
    rows = {
        row["key"]: row["value"]
        for row in conn.execute("SELECT key, value FROM settings").fetchall()
    }
    mode = rows.get("mode", "kurz")
    if mode not in VALID_MODES:
        mode = "kurz"
    raw_max = (rows.get("max_minutes") or "").strip()
    ceiling = int(raw_max) if raw_max.isdigit() else MODE_CEILINGS[mode]
    exclusive = "1" if mode in ("abenteuer", "tagesausflug") else "0"
    with conn:
        for key, value in (
            ("mode", mode),
            ("max_minutes", str(ceiling)),
            ("exclusive", exclusive),
        ):
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        db.set_meta(conn, "settings_version", str(SETTINGS_VERSION))
    return True


def normalize_filter_fields(fields: dict) -> dict:
    """Validiert und normalisiert Filterfelder (rein, ohne zu speichern).

    Akzeptiert das neue Modell (``max_minutes``, ``budget``, ``ort``,
    ``exclusive``) sowie Legacy-``mode``-POSTs alter Tabs/Clients: ``mode``
    wird migrationstreu in Obergrenze + exclusive übersetzt. Leerer String
    := nicht gesetzt. Raises ValueError bei ungültigen Werten.
    """
    allowed = {"mode", "max_minutes", "budget", "ort", "exclusive"}
    normalized: dict[str, str] = {}
    for key, value in fields.items():
        if key not in allowed:
            raise ValueError(f"Unbekannte Einstellung: {key}")
        if key == "ort":
            if value not in VALID_ORTS:
                raise ValueError("Ungültiger Ort.")
            normalized[key] = value
        elif key == "exclusive":
            text = str(value).strip().lower()
            if text in ("", "0", "false", "off", "nein"):
                normalized[key] = "0"
            elif text in ("1", "true", "on", "ja"):
                normalized[key] = "1"
            else:
                raise ValueError("Ungültiger Wert für exclusive.")
        elif key == "mode":
            if value not in VALID_MODES:
                raise ValueError("Ungültiger Zeit-Modus.")
            normalized[key] = value
        elif key in ("max_minutes", "budget"):
            if value in ("", None):
                normalized[key] = ""
            else:
                try:
                    number = int(value)
                except (TypeError, ValueError):
                    raise ValueError(f"Ungültiger Wert für {key} (ganzzahlig).") from None
                upper = 720 if key == "max_minutes" else 999
                if not (0 <= number <= upper):
                    raise ValueError(f"Ungültiger Wert für {key} (0–{upper}).")
                normalized[key] = str(number)

    # Legacy-Modus -> kumulative Obergrenze + Größenausschluss (verhaltenstreu).
    # Ein explizites ``exclusive`` (neues UI) schlägt immer die Übersetzung.
    if "mode" in normalized and "exclusive" not in normalized:
        mode = normalized["mode"]
        if normalized.get("max_minutes", "") == "":
            normalized["max_minutes"] = str(MODE_CEILINGS[mode])
        normalized["exclusive"] = "1" if mode in ("abenteuer", "tagesausflug") else "0"
    return normalized


def update_settings(conn: sqlite3.Connection, fields: dict) -> dict:
    """Validiert und speichert Filteränderungen; leerer String := nicht gesetzt.

    Erst vollständige Validierung, dann Schreiben – bei einem ungültigen Wert
    wird nichts geschrieben (Alles-oder-nichts pro Anfrage).
    """
    normalized = normalize_filter_fields(fields)
    if not normalized:
        raise ValueError("Keine Filteränderung übergeben.")

    with conn:
        for key, value in normalized.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
    return get_settings(conn)


def reset_mode_time(conn: sqlite3.Connection) -> None:
    """Nach Abschluss/Abbruch: Zeitfilter auf den Standard zurücksetzen
    (kumulative Obergrenze 120 Minuten, ohne Größenausschluss).

    Budget und Ort bleiben erhalten (Pflichtenheft L7).
    """
    conn.execute("UPDATE settings SET value = 'kurz' WHERE key = 'mode'")
    conn.execute(
        "UPDATE settings SET value = ? WHERE key = 'max_minutes'",
        (str(DEFAULT_CEILING),),
    )
    conn.execute("UPDATE settings SET value = '0' WHERE key = 'exclusive'")


# ---------------------------------------------------------------------------
# Idempotenz: verarbeitete Aktions-IDs
# ---------------------------------------------------------------------------

def get_action(conn: sqlite3.Connection, action_id: str) -> dict | None:
    row = conn.execute(
        "SELECT response FROM processed_actions WHERE action_id = ?", (action_id,)
    ).fetchone()
    if row is None:
        return None
    return json.loads(row["response"])


def store_action(conn: sqlite3.Connection, action_id: str, route: str, response: dict, now: datetime) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO processed_actions(action_id, route, created_at, response) "
        "VALUES (?, ?, ?, ?)",
        (action_id, route, now.isoformat(timespec="seconds"), json.dumps(response, ensure_ascii=False)),
    )
    # Altbestand aufräumen (einfaches, begrenztes Wachstum).
    cutoff = (now - timedelta(days=7)).isoformat(timespec="seconds")
    conn.execute("DELETE FROM processed_actions WHERE created_at < ?", (cutoff,))


# ---------------------------------------------------------------------------
# Import-Vorschauen
# ---------------------------------------------------------------------------

def store_preview(conn: sqlite3.Connection, token: str, file_hash: str, catalog_version: int, payload: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO import_previews(token, file_hash, catalog_version, payload, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (token, file_hash, catalog_version, json.dumps(payload, ensure_ascii=False), utc_now_iso()),
    )


def get_preview(conn: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM import_previews WHERE token = ?", (token,)).fetchone()


def delete_preview(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM import_previews WHERE token = ?", (token,))


# ---------------------------------------------------------------------------
# Wetter-Cache (pro Referenzort, atomarer Ersatz)
# ---------------------------------------------------------------------------

def get_weather_cache(conn: sqlite3.Connection, location_key: str) -> tuple[dict, datetime] | None:
    row = conn.execute(
        "SELECT payload, fetched_at FROM weather_cache WHERE location_key = ?",
        (location_key,),
    ).fetchone()
    if row is None:
        return None
    return json.loads(row["payload"]), parse_utc(row["fetched_at"])


def replace_weather_cache(conn: sqlite3.Connection, location_key: str, payload: dict, fetched_at: datetime) -> None:
    """Atomarer Ersatz des letzten gültigen Stands (eine Transaktion)."""
    with conn:
        conn.execute(
            "INSERT INTO weather_cache(location_key, payload, fetched_at) VALUES (?, ?, ?) "
            "ON CONFLICT(location_key) DO UPDATE SET payload = excluded.payload, fetched_at = excluded.fetched_at",
            (location_key, json.dumps(payload, ensure_ascii=False), fetched_at.isoformat(timespec="seconds")),
        )
