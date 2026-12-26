"""Datenhaltung: SQLite-Verbindung, Schema und Initialisierung.

Regeln:
- Alle Zeitstempel werden in UTC (ISO-8601, awareness) gespeichert.
- Schema-Änderungen erhalten bestehende Daten (CREATE IF NOT EXISTS, Versionsmeta).
- Der Seed (quests.csv) läuft nur bei Erstinitialisierung (Meta-Flag ``seeded``).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .timeutil import utc_now_iso

SCHEMA_VERSION = "1"

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS quests (
        id         TEXT PRIMARY KEY,
        titel      TEXT NOT NULL,
        auftrag    TEXT NOT NULL,
        thema      TEXT NOT NULL,
        minuten    INTEGER NOT NULL CHECK (minuten BETWEEN 1 AND 1440),
        euro       INTEGER NOT NULL CHECK (euro BETWEEN 0 AND 999),
        ort        TEXT NOT NULL CHECK (ort IN ('drinnen', 'draussen')),
        zeit       TEXT NOT NULL CHECK (zeit IN ('tag', 'abend', 'egal', 'sunrise', 'sunset')),
        aktiv      INTEGER NOT NULL CHECK (aktiv IN (0, 1)),
        hidden     INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id                 TEXT PRIMARY KEY,
        created_at          TEXT NOT NULL,
        last_draw_at        TEXT NOT NULL,
        first_start_ordinal INTEGER
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS runs (
        id         TEXT PRIMARY KEY,
        quest_id   TEXT NOT NULL REFERENCES quests(id),
        session_id TEXT NOT NULL REFERENCES sessions(id),
        ordinal    INTEGER NOT NULL,
        snapshot   TEXT NOT NULL,
        context    TEXT,
        status     TEXT NOT NULL CHECK (status IN ('offered', 'started', 'done', 'aborted', 'skipped', 'hidden')),
        created_at TEXT NOT NULL,
        started_at TEXT,
        ended_at   TEXT,
        xp         INTEGER
    )
    """,
    # Maximal eine offene Karte (offered/started) je Sitzung – harte DB-Garantie
    # gegen Doppeltipps und parallele Requests.
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_runs_one_open_per_session
        ON runs(session_id) WHERE status IN ('offered', 'started')
    """,
    # Globalhöchstens eine offene Karte (Single-User-App): schützt auch
    # davor, dass parallele Erst-Ziehungen simultane Sitzungen erzeugen.
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_runs_one_open_global
        ON runs(1) WHERE status IN ('offered', 'started')
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_runs_quest_decisions
        ON runs(quest_id, status, ended_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_runs_session_ordinal
        ON runs(session_id, ordinal)
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    # XP-Buchung: run_id als Primärschlüssel macht doppelte Vergabe physisch unmöglich.
    """
    CREATE TABLE IF NOT EXISTS xp_ledger (
        run_id     TEXT PRIMARY KEY REFERENCES runs(id),
        xp         INTEGER NOT NULL,
        awarded_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS achievements (
        code        TEXT PRIMARY KEY,
        run_id      TEXT NOT NULL REFERENCES runs(id),
        unlocked_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS weather_cache (
        location_key TEXT PRIMARY KEY,
        payload      TEXT NOT NULL,
        fetched_at   TEXT NOT NULL
    )
    """,
    # Idempotenz: verarbeitete Aktions-IDs (Schutz vor Doppeltipps/Retries).
    """
    CREATE TABLE IF NOT EXISTS processed_actions (
        action_id  TEXT PRIMARY KEY,
        route      TEXT NOT NULL,
        created_at TEXT NOT NULL,
        response   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS import_previews (
        token           TEXT PRIMARY KEY,
        file_hash       TEXT NOT NULL,
        catalog_version INTEGER NOT NULL,
        payload          TEXT NOT NULL,
        created_at      TEXT NOT NULL
    )
    """,
)

_DEFAULT_SETTINGS: tuple[tuple[str, str], ...] = (
    ("mode", "kurz"),
    ("max_minutes", ""),
    ("budget", ""),
    ("ort", "egal"),
)


def connect(db_path: Path) -> sqlite3.Connection:
    """Öffnet eine Verbindung mit WAL, Foreign Keys und Busy-Timeout."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Legt das Schema idempotent an und setzt Standard-Meta-/Settings-Werte."""
    script = ";\n".join(stmt.strip() for stmt in _SCHEMA_STATEMENTS) + ";"
    conn.executescript(script)
    _set_meta_default(conn, "schema_version", SCHEMA_VERSION)
    _set_meta_default(conn, "catalog_version", "0")
    for key, value in _DEFAULT_SETTINGS:
        conn.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value)
        )
    conn.commit()


def _set_meta_default(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)", (key, value)
    )


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def catalog_version(conn: sqlite3.Connection) -> int:
    return int(get_meta(conn, "catalog_version", "0") or 0)


def bump_catalog_version(conn: sqlite3.Connection) -> int:
    """Erhöht die Katalogversion (bei Inhaltsänderungen) und gibt sie zurück."""
    new_version = catalog_version(conn) + 1
    set_meta(conn, "catalog_version", str(new_version))
    return new_version


def is_seeded(conn: sqlite3.Connection) -> bool:
    return get_meta(conn, "seeded") == "1"


def mark_seeded(conn: sqlite3.Connection) -> None:
    set_meta(conn, "seeded", "1")


def quest_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM quests").fetchone()["n"]


def last_init_marker(conn: sqlite3.Connection) -> str:
    """Hilfsfunktion für Logs/Tests: Zeitstempel der letzten Initialisierung."""
    value = get_meta(conn, "initialized_at")
    if value is None:
        value = utc_now_iso()
        set_meta(conn, "initialized_at", value)
        conn.commit()
    return value
