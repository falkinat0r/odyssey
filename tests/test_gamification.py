"""Gamification-Tests: XP-Tabelle (Grenzwerte), Level-Formel und die sechs
Erfolge mit ihren Schwellenwerten – incl. Idempotenz der Freischaltung.
"""
from __future__ import annotations

import json

import pytest

from app import gamification, store
from app.timeutil import UTC, utc_now

from conftest import seed_quest_rows


# ---------------------------------------------------------------------------
# XP-Tabelle (Grenzen inklusiv)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "minuten,erwartet",
    [
        (1, 10), (15, 10),        # ≤ 15 min → 10 XP
        (16, 20), (60, 20),       # 16–60 → 20 XP
        (61, 30), (120, 30),      # 61–120 → 30 XP
        (121, 40), (240, 40),     # Abenteuer → 40 XP
        (241, 50), (720, 50),    # Tagesausflug → 50 XP
        (721, 50),                # defensiv (wird nie angeboten)
    ],
)
def test_xp_tabelle(minuten: int, erwartet: int):
    assert gamification.xp_for_minutes(minuten) == erwartet


# ---------------------------------------------------------------------------
# Level-Formel: Level = 1 + floor(Gesamt-XP / 100), Rest mod 100
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "total,level,rest",
    [
        (0, 1, 0),
        (99, 1, 99),
        (100, 2, 0),
        (101, 2, 1),
        (250, 3, 50),
        (999, 10, 99),
        (1000, 11, 0),
    ],
)
def test_level_formel(total: int, level: int, rest: int):
    info = gamification.level_info(total)
    assert info["level"] == level
    assert info["xp_in_level"] == rest
    assert info["xp_total"] == total


# ---------------------------------------------------------------------------
# Erfolge: Schwellen aus der Historie (Snapshots), Idempotenz
# ---------------------------------------------------------------------------

def insert_done_run(conn, run_id: str, quest_id: str, thema: str, ort: str,
                    zeit: str, minuten: int, now) -> None:
    snapshot = {
        "id": quest_id, "titel": "T", "auftrag": "A", "thema": thema,
        "minuten": minuten, "euro": 0, "ort": ort, "zeit": zeit,
    }
    now_iso = now.isoformat(timespec="seconds")
    with conn:
        # Sitzungs-FK erfüllen (runs.session_id -> sessions.id)
        conn.execute(
            "INSERT OR IGNORE INTO sessions(id, created_at, last_draw_at) VALUES (?, ?, ?)",
            ("s-test", now_iso, now_iso),
        )
        conn.execute(
            "INSERT OR IGNORE INTO runs(id, quest_id, session_id, ordinal, snapshot, status, created_at, ended_at, xp) "
            "VALUES (?, ?, 's-test', 1, ?, 'done', ?, ?, 10)",
            (run_id, quest_id, json.dumps(snapshot, ensure_ascii=False), now_iso, now_iso),
        )


def test_keine_erfolge_ohne_questen(db_conn):
    now = utc_now()
    assert gamification.check_achievements(db_conn, "x", now) == []


def test_erster_abschluss_schaltet_losgezogen(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r1", "sq001", "Test", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r1", now)
    assert newly == ["losgezogen"]
    # Erneuter Aufruf: nichts neues (Idempotenz)
    assert gamification.check_achievements(db_conn, "r1", now) == []


def test_fuenf_verschiedene_ids(db_conn):
    now = utc_now()
    ids = [row["id"] for row in seed_quest_rows()[:5]]  # katalog-agnostisch
    for i, quest_id in enumerate(ids):
        insert_done_run(db_conn, f"r{i}", quest_id, "T", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r4", now)
    assert "fuenf_auf_einen_streich" in newly
    # Dieselbe Quest fünfmal zählt nicht:
    newly2 = gamification.check_achievements(db_conn, "r4", now)
    assert newly2 == []


def test_fuenf_gleiche_ids_genuengen_nicht(db_conn):
    now = utc_now()
    for i in range(5):
        insert_done_run(db_conn, f"r{i}", "sq001", "T", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r4", now)
    assert "fuenf_auf_einen_streich" not in newly


def test_frische_luft_drei_draussen(db_conn):
    now = utc_now()
    for i in range(2):
        insert_done_run(db_conn, f"r{i}", f"sq{i + 1:03d}", "T", "draussen", "egal", 30, now)
    assert "frische_luft" not in gamification.check_achievements(db_conn, "r1", now)
    insert_done_run(db_conn, "r2", "sq003", "T", "draussen", "egal", 30, now)
    assert "frische_luft" in gamification.check_achievements(db_conn, "r2", now)


def test_querbeet_vier_themen(db_conn):
    now = utc_now()
    ids = [row["id"] for row in seed_quest_rows()[:4]]  # katalog-agnostisch
    themen = ["A", "B", "C"]
    for i, thema in enumerate(themen):
        insert_done_run(db_conn, f"r{i}", ids[i], thema, "drinnen", "egal", 30, now)
    assert "querbeet" not in gamification.check_achievements(db_conn, "r2", now)
    insert_done_run(db_conn, "r3", ids[3], "D", "drinnen", "egal", 30, now)
    assert "querbeet" in gamification.check_achievements(db_conn, "r3", now)


def test_goldene_stunde_sunrise_oder_sunset(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r1", "sq001", "T", "draussen", "tag", 30, now)
    assert "goldene_stunde" not in gamification.check_achievements(db_conn, "r1", now)
    insert_done_run(db_conn, "r2", "sq002", "T", "draussen", "sunrise", 30, now)
    assert "goldene_stunde" in gamification.check_achievements(db_conn, "r2", now)


def test_tagesreise_ueber_240_minuten(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r1", "sq001", "T", "draussen", "tag", 240, now)
    assert "tagesreise" not in gamification.check_achievements(db_conn, "r1", now)
    insert_done_run(db_conn, "r2", "sq002", "T", "draussen", "tag", 241, now)
    assert "tagesreise" in gamification.check_achievements(db_conn, "r2", now)


def test_achievements_tabelle_ist_vollstaendig():
    codes = [a["code"] for a in gamification.ACHIEVEMENTS]
    assert codes == [
        "losgezogen",
        "fuenf_auf_einen_streich",
        "frische_luft",
        "querbeet",
        "goldene_stunde",
        "tagesreise",
    ]
    assert gamification.achievement_details("unbekannt") is None


def test_unlock_idempotent_auf_db_ebene(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r1", "sq001", "Test", "drinnen", "egal", 30, now)
    assert store.unlock_achievement(db_conn, "losgezogen", "r1", now) is True
    assert store.unlock_achievement(db_conn, "losgezogen", "r1", now) is False
    rows = db_conn.execute("SELECT COUNT(*) AS n FROM achievements WHERE code = 'losgezogen'").fetchone()
    assert rows["n"] == 1