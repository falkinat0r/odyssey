"""Gamification: Erfahrungspunkte, Level und Erfolge (Pflichtenheft L9).

XP-Regeln:
- Bis 15 Minuten: 10 XP, 16–60: 20 XP, 61–120: 30 XP,
  Abenteuer (121–240): 40 XP, Tagesausflug (241–720): 50 XP.
- Gezählt wird nur started → done, anhand des Snapshots (historisch stabil).
- Level = 1 + ganzzahliger Anteil von Gesamt-XP / 100; Rest modulo 100 als
  Fortschritt. Keine Bonuspunkte.
- Die Buchung erfolgt im selben Datenbank-Commit wie der Abschluss, mit
  run_id als Primärschlüssel (doppelte Vergabe ist damit unmöglich).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from . import store

# XP-Tabelle (Grenzen inklusiv, abgeleitet von den Snapshot-Minuten)
XP_TIERS: tuple[tuple[int, int], ...] = (
    (15, 10),
    (60, 20),
    (120, 30),
    (240, 40),
    (720, 50),
)
XP_DAYTRIP_FALLBACK = 50  # > 720 wird nie angeboten; defensiv Tagesausflug


def xp_for_minutes(minuten: int) -> int:
    for ceiling, xp in XP_TIERS:
        if minuten <= ceiling:
            return xp
    return XP_DAYTRIP_FALLBACK


def level_info(total_xp: int) -> dict:
    """Level = 1 + floor(Gesamt-XP / 100); Fortschritt = Rest modulo 100."""
    level = 1 + total_xp // 100
    return {
        "level": level,
        "xp_total": total_xp,
        "xp_in_level": total_xp % 100,
        "xp_next_level": (total_xp // 100 + 1) * 100,
    }


# Die sechs initialen Erfolge (Pflichtenheft L9), in Anzeigereihenfolge.
ACHIEVEMENTS: tuple[dict[str, str], ...] = (
    {
        "code": "losgezogen",
        "name": "Losgezogen",
        "beschreibung": "Erste Quest abgeschlossen.",
    },
    {
        "code": "fuenf_auf_einen_streich",
        "name": "Fünf auf einen Streich",
        "beschreibung": "Fünf verschiedene Quests abgeschlossen.",
    },
    {
        "code": "frische_luft",
        "name": "Frische Luft",
        "beschreibung": "Drei Quests draußen abgeschlossen.",
    },
    {
        "code": "querbeet",
        "name": "Querbeet",
        "beschreibung": "Vier verschiedene Themen abgeschlossen.",
    },
    {
        "code": "goldene_stunde",
        "name": "Goldene Stunde",
        "beschreibung": "Eine Sonnenaufgangs- oder Sonnenuntergangs-Karte abgeschlossen.",
    },
    {
        "code": "tagesreise",
        "name": "Tagesreise",
        "beschreibung": "Erste Tagesausflug-Karte abgeschlossen.",
    },
)

ACHIEVEMENT_BY_CODE = {achievement["code"]: achievement for achievement in ACHIEVEMENTS}


def _thresholds(conn: sqlite3.Connection) -> dict[str, bool]:
    """Alle Schwellenwerte aus der Historie berechnen (Snapshots, nicht Katalog)."""
    rows = conn.execute("SELECT snapshot FROM runs WHERE status = 'done'").fetchall()
    snapshots = [json.loads(row["snapshot"]) for row in rows]
    distinct_ids = {snapshot["id"] for snapshot in snapshots}
    outdoor_done = sum(1 for snapshot in snapshots if snapshot["ort"] == "draussen")
    distinct_themes = {snapshot["thema"] for snapshot in snapshots}
    sun_done = any(snapshot["zeit"] in ("sunrise", "sunset") for snapshot in snapshots)
    daytrip_done = any(snapshot["minuten"] > 240 for snapshot in snapshots)
    return {
        "losgezogen": len(snapshots) >= 1,
        "fuenf_auf_einen_streich": len(distinct_ids) >= 5,
        "frische_luft": outdoor_done >= 3,
        "querbeet": len(distinct_themes) >= 4,
        "goldene_stunde": sun_done,
        "tagesreise": daytrip_done,
    }


def check_achievements(conn: sqlite3.Connection, run_id: str, now: datetime) -> list[str]:
    """Schaltet Erfolge frei und gibt die neu freigeschalteten Codes zurück.

    Muss im selben Commit wie der Abschluss aufgerufen werden.
    """
    thresholds = _thresholds(conn)
    already = set(store.unlocked_achievements(conn))
    newly: list[str] = []
    for achievement in ACHIEVEMENTS:
        code = achievement["code"]
        if thresholds[code] and code not in already:
            if store.unlock_achievement(conn, code, run_id, now):
                newly.append(code)
    return newly


def achievement_details(code: str) -> dict | None:
    return ACHIEVEMENT_BY_CODE.get(code)
