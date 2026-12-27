"""Gamification-Tests: XP-Tabelle (Grenzwerte), Level-Formel, Ränge (V0.2),
die Erfolge mit Stufen- und Geheimnis-Schwellen (V0.2) sowie die
Idempotenz der Freischaltung.

Katalog-agnostisch: Quest-IDs werden aus `seed_quest_rows()` abgeleitet
(FK runs.quest_id -> quests.id), nie hart kodiert.
"""
from __future__ import annotations

import json

import pytest

from app import gamification, store
from app.timeutil import UTC, utc_now

from conftest import seed_quest_rows


# ---------------------------------------------------------------------------
# Helpers: abgeschlossene Runs anlegen (Snapshots, wie in Produktion)
# ---------------------------------------------------------------------------

def catalog_ids(anzahl: int) -> list[str]:
    """Echte Katalog-IDs für Runs (FK-Sicherheit), katalog-agnostisch."""
    ids = [row["id"] for row in seed_quest_rows()]
    assert len(ids) >= anzahl, "Test braucht mehr Katalog-IDs als vorhanden."
    return ids[:anzahl]


def insert_done_run(conn, run_id: str, quest_id: str, thema: str, ort: str,
                    zeit: str, minuten: int, now, euro: int = 15,
                    context: dict | None = None) -> None:
    snapshot = {
        "id": quest_id, "titel": "T", "auftrag": "A", "thema": thema,
        "minuten": minuten, "euro": euro, "ort": ort, "zeit": zeit,
    }
    now_iso = now.isoformat(timespec="seconds")
    with conn:
        # Sitzungs-FK erfüllen (runs.session_id -> sessions.id)
        conn.execute(
            "INSERT OR IGNORE INTO sessions(id, created_at, last_draw_at) VALUES (?, ?, ?)",
            ("s-test", now_iso, now_iso),
        )
        conn.execute(
            "INSERT OR IGNORE INTO runs(id, quest_id, session_id, ordinal, snapshot, context, status, created_at, ended_at, xp) "
            "VALUES (?, ?, 's-test', 1, ?, ?, 'done', ?, ?, 10)",
            (
                run_id, quest_id, json.dumps(snapshot, ensure_ascii=False),
                json.dumps(context, ensure_ascii=False) if context is not None else None,
                now_iso, now_iso,
            ),
        )


def insert_runs(conn, quest_ids: list[str], now, start: int = 0, thema: str = "T",
                ort: str = "drinnen", zeit: str = "egal", minuten: int = 30,
                euro: int = 15, context: dict | None = None) -> list[str]:
    """Je Quest-ID einen abgeschlossenen Run anlegen; gibt die run_ids zurück."""
    run_ids = []
    for offset, quest_id in enumerate(quest_ids):
        run_id = f"r{start + offset:03d}"
        insert_done_run(conn, run_id, quest_id, thema, ort, zeit, minuten, now,
                        euro=euro, context=context)
        run_ids.append(run_id)
    return run_ids


# ---------------------------------------------------------------------------
# XP-Tabelle (Grenzen inklusiv) – unverändert laut Pflichtenheft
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
# Ränge (V0.2): Level bleibt numerisch, trägt aber einen Rang-Name
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "level,erwartet",
    [
        (1, "Aufbruch"), (4, "Aufbruch"),           # Grenzen inklusiv
        (5, "Wanderer"), (9, "Wanderer"),
        (10, "Pfadfinder"), (19, "Pfadfinder"),
        (20, "Entdecker"), (39, "Entdecker"),
        (40, "Wegmeister"), (69, "Wegmeister"),
        (70, "Legendär"), (100, "Legendär"),
    ],
)
def test_rang_grenzen(level: int, erwartet: str):
    assert gamification.rank_for_level(level) == erwartet


def test_level_info_traegt_rank():
    info = gamification.level_info(950)  # Level 10
    assert info["rank"] == "Pfadfinder"
    assert gamification.level_info(0)["rank"] == "Aufbruch"


# ---------------------------------------------------------------------------
# Bestands-Erfolge (Bronze-Stufen): Schwellen aus der Historie
# ---------------------------------------------------------------------------

def test_keine_erfolge_ohne_questen(db_conn):
    now = utc_now()
    assert gamification.check_achievements(db_conn, "x", now) == []


def test_erster_abschluss_schaltet_losgezogen(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r1", catalog_ids(1)[0], "Test", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r1", now)
    assert newly == ["losgezogen"]
    # Erneuter Aufruf: nichts neues (Idempotenz)
    assert gamification.check_achievements(db_conn, "r1", now) == []


def test_fuenf_verschiedene_ids(db_conn):
    now = utc_now()
    ids = catalog_ids(5)
    run_ids = insert_runs(db_conn, ids, now)
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "fuenf_auf_einen_streich" in newly
    # Erneuter Aufruf: nichts neues (Idempotenz)
    newly2 = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert newly2 == []


def test_fuenf_gleiche_ids_genuengen_nicht(db_conn):
    now = utc_now()
    quest_id = catalog_ids(1)[0]
    for i in range(5):
        insert_done_run(db_conn, f"r{i}", quest_id, "T", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r4", now)
    assert "fuenf_auf_einen_streich" not in newly


def test_frische_luft_drei_draussen(db_conn):
    now = utc_now()
    ids = catalog_ids(3)
    run_ids = insert_runs(db_conn, ids[:2], now, ort="draussen")
    assert "frische_luft" not in gamification.check_achievements(db_conn, run_ids[-1], now)
    insert_done_run(db_conn, "r2", ids[2], "T", "draussen", "egal", 30, now)
    assert "frische_luft" in gamification.check_achievements(db_conn, "r2", now)


def test_querbeet_vier_themen(db_conn):
    now = utc_now()
    ids = catalog_ids(4)
    themen = ["A", "B", "C"]
    for i, thema in enumerate(themen):
        insert_done_run(db_conn, f"r{i}", ids[i], thema, "drinnen", "egal", 30, now)
    assert "querbeet" not in gamification.check_achievements(db_conn, "r2", now)
    insert_done_run(db_conn, "r3", ids[3], "D", "drinnen", "egal", 30, now)
    assert "querbeet" in gamification.check_achievements(db_conn, "r3", now)


def test_goldene_stunde_sunrise_oder_sunset(db_conn):
    now = utc_now()
    ids = catalog_ids(2)
    insert_done_run(db_conn, "r1", ids[0], "T", "draussen", "tag", 30, now)
    assert "goldene_stunde" not in gamification.check_achievements(db_conn, "r1", now)
    insert_done_run(db_conn, "r2", ids[1], "T", "draussen", "sunrise", 30, now)
    assert "goldene_stunde" in gamification.check_achievements(db_conn, "r2", now)


def test_tagesreise_ueber_240_minuten(db_conn):
    now = utc_now()
    ids = catalog_ids(2)
    insert_done_run(db_conn, "r1", ids[0], "T", "draussen", "tag", 240, now)
    assert "tagesreise" not in gamification.check_achievements(db_conn, "r1", now)
    insert_done_run(db_conn, "r2", ids[1], "T", "draussen", "tag", 241, now)
    assert "tagesreise" in gamification.check_achievements(db_conn, "r2", now)


# ---------------------------------------------------------------------------
# Stufen (V0.2): Silber/Gold – knapp unter und an der Schwelle
# ---------------------------------------------------------------------------

def test_fuenf_stufen_silber_und_gold(db_conn):
    now = utc_now()
    ids = catalog_ids(30)
    run_ids = insert_runs(db_conn, ids[:14], now)
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "fuenf_auf_einen_streich" in newly
    assert "fuenf_auf_einen_streich_silber" not in newly
    run_ids += insert_runs(db_conn, ids[14:15], now, start=14)
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "fuenf_auf_einen_streich_silber" in newly
    assert "fuenf_auf_einen_streich_gold" not in newly
    run_ids += insert_runs(db_conn, ids[15:30], now, start=15)
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "fuenf_auf_einen_streich_gold" in newly


def test_frische_luft_stufen(db_conn):
    now = utc_now()
    ids = catalog_ids(25)
    run_ids = insert_runs(db_conn, ids[:10], now, ort="draussen")
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "frische_luft_silber" in newly  # 10. draußen
    assert "frische_luft_gold" not in newly
    run_ids += insert_runs(db_conn, ids[10:25], now, start=10, ort="draussen")
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "frische_luft_gold" in newly  # 25. draußen


def test_querbeet_stufen(db_conn):
    now = utc_now()
    ids = catalog_ids(10)
    for i, thema in enumerate(["A", "B", "C", "D", "E", "F"]):
        insert_done_run(db_conn, f"r{i}", ids[i], thema, "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r5", now)
    assert "querbeet" in newly and "querbeet_silber" not in newly
    for i, thema in enumerate(["G", "H", "I"], start=6):
        insert_done_run(db_conn, f"r{i}", ids[i], thema, "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r8", now)
    assert "querbeet_silber" in newly and "querbeet_gold" not in newly  # 9 Themen
    insert_done_run(db_conn, "r9", ids[9], "J", "drinnen", "egal", 30, now)
    assert "querbeet_gold" in gamification.check_achievements(db_conn, "r9", now)


def test_goldene_stunde_stufen(db_conn):
    now = utc_now()
    ids = catalog_ids(10)
    run_ids = insert_runs(db_conn, ids[:4], now, zeit="sunrise")
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "goldene_stunde" in newly and "goldene_stunde_silber" not in newly
    insert_done_run(db_conn, "r4", ids[4], "T", "draussen", "sunset", 30, now)
    newly = gamification.check_achievements(db_conn, "r4", now)
    assert "goldene_stunde_silber" in newly and "goldene_stunde_gold" not in newly
    run_ids += insert_runs(db_conn, ids[5:10], now, start=5, zeit="sunrise")
    assert "goldene_stunde_gold" in gamification.check_achievements(db_conn, run_ids[-1], now)


def test_tagesreise_stufen(db_conn):
    now = utc_now()
    ids = catalog_ids(10)
    run_ids = insert_runs(db_conn, ids[:4], now, minuten=300)
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "tagesreise" in newly and "tagesreise_silber" not in newly
    insert_done_run(db_conn, "r4", ids[4], "T", "draussen", "tag", 300, now)
    newly = gamification.check_achievements(db_conn, "r4", now)
    assert "tagesreise_silber" in newly and "tagesreise_gold" not in newly
    run_ids += insert_runs(db_conn, ids[5:10], now, start=5, minuten=300)
    assert "tagesreise_gold" in gamification.check_achievements(db_conn, run_ids[-1], now)


def test_ausdauer_stufen(db_conn):
    now = utc_now()
    ids = catalog_ids(50)
    run_ids = insert_runs(db_conn, ids[:9], now)
    assert "ausdauer_bronze" not in gamification.check_achievements(db_conn, run_ids[-1], now)
    insert_done_run(db_conn, "r9", ids[9], "T", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r9", now)
    assert "ausdauer_bronze" in newly and "ausdauer_silber" not in newly
    run_ids += insert_runs(db_conn, ids[10:25], now, start=10)
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "ausdauer_silber" in newly and "ausdauer_gold" not in newly
    run_ids += insert_runs(db_conn, ids[25:50], now, start=25)
    assert "ausdauer_gold" in gamification.check_achievements(db_conn, run_ids[-1], now)


def test_themenspezialist_stufen(db_conn):
    now = utc_now()
    ids = catalog_ids(15)
    run_ids = insert_runs(db_conn, ids[:4], now, thema="Natur")
    assert "themenspezialist_bronze" not in gamification.check_achievements(db_conn, run_ids[-1], now)
    insert_done_run(db_conn, "r4", ids[4], "Natur", "drinnen", "egal", 30, now)
    assert "themenspezialist_bronze" in gamification.check_achievements(db_conn, "r4", now)
    run_ids += insert_runs(db_conn, ids[5:11], now, start=5, thema="Natur")
    newly = gamification.check_achievements(db_conn, run_ids[-1], now)
    assert "themenspezialist_silber" in newly and "themenspezialist_gold" not in newly
    run_ids += insert_runs(db_conn, ids[11:15], now, start=11, thema="Natur")
    assert "themenspezialist_gold" in gamification.check_achievements(db_conn, run_ids[-1], now)


def test_themenspezialist_zaehlt_nur_ein_thema(db_conn):
    """Vier Quests Thema A + vier Thema B: kein specialists-Erfolg (je 4 < 5)."""
    now = utc_now()
    ids = catalog_ids(8)
    for i in range(4):
        insert_done_run(db_conn, f"r{i}", ids[i], "A", "drinnen", "egal", 30, now)
    for i in range(4, 8):
        insert_done_run(db_conn, f"r{i}", ids[i], "B", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r7", now)
    assert "themenspezialist_bronze" not in newly


# ---------------------------------------------------------------------------
# Geheimnisse (V0.2): Bool-Prüfungen aus Snapshots/eingefrorenem Kontext
# ---------------------------------------------------------------------------

def test_null_kosten(db_conn):
    now = utc_now()
    ids = catalog_ids(2)
    insert_done_run(db_conn, "r0", ids[0], "T", "drinnen", "egal", 30, now, euro=15)
    assert "null_kosten" not in gamification.check_achievements(db_conn, "r0", now)
    insert_done_run(db_conn, "r1", ids[1], "T", "drinnen", "egal", 30, now, euro=0)
    assert "null_kosten" in gamification.check_achievements(db_conn, "r1", now)


def test_legendensucher(db_conn):
    now = utc_now()
    ids = catalog_ids(2)
    insert_done_run(db_conn, "r0", ids[0], "Natur", "drinnen", "egal", 30, now)
    assert "legendensucher" not in gamification.check_achievements(db_conn, "r0", now)
    insert_done_run(db_conn, "r1", ids[1], "Legendary", "drinnen", "egal", 30, now)
    assert "legendensucher" in gamification.check_achievements(db_conn, "r1", now)


def test_regenritter_nur_mit_eingefrorenem_regenrisiko(db_conn):
    now = utc_now()
    ids = catalog_ids(4)
    # Alt-Bestand ohne Kontextdaten löst nie aus:
    insert_done_run(db_conn, "r0", ids[0], "T", "draussen", "tag", 30, now)
    # Drinnen trotz Regenrisiko zählt nicht:
    insert_done_run(db_conn, "r1", ids[1], "T", "drinnen", "tag", 30, now,
                    context={"max_precip": 90})
    assert "regenritter" not in gamification.check_achievements(db_conn, "r1", now)
    # Regenrisiko unter 60 % zählt nicht:
    insert_done_run(db_conn, "r2", ids[2], "T", "draussen", "tag", 30, now,
                    context={"max_precip": 59})
    assert "regenritter" not in gamification.check_achievements(db_conn, "r2", now)
    # Ab 60 % draußen:
    insert_done_run(db_conn, "r3", ids[3], "T", "draussen", "tag", 30, now,
                    context={"max_precip": 60})
    assert "regenritter" in gamification.check_achievements(db_conn, "r3", now)


def test_nachteule(db_conn):
    now = utc_now()
    ids = catalog_ids(2)
    insert_done_run(db_conn, "r0", ids[0], "T", "draussen", "tag", 30, now)
    assert "nachteule" not in gamification.check_achievements(db_conn, "r0", now)
    insert_done_run(db_conn, "r1", ids[1], "T", "draussen", "abend", 30, now)
    assert "nachteule" in gamification.check_achievements(db_conn, "r1", now)


def test_doppelgaenger(db_conn):
    now = utc_now()
    ids = catalog_ids(3)
    run_ids = insert_runs(db_conn, ids[:2], now)
    assert "doppelgaenger" not in gamification.check_achievements(db_conn, run_ids[-1], now)
    insert_done_run(db_conn, "r2", ids[0], "T", "drinnen", "egal", 30, now)  # ids[0] erneut
    assert "doppelgaenger" in gamification.check_achievements(db_conn, "r2", now)


def test_erster_abschluss_mit_null_kosten_reihenfolge(db_conn):
    """Erstabschluss mit 0-€-Quest: Losgezogen + Null-Kosten (Register-Reihenfolge)."""
    now = utc_now()
    insert_done_run(db_conn, "r0", catalog_ids(1)[0], "T", "drinnen", "egal", 30, now, euro=0)
    newly = gamification.check_achievements(db_conn, "r0", now)
    assert newly == ["losgezogen", "null_kosten"]
    assert gamification.check_achievements(db_conn, "r0", now) == []


# ---------------------------------------------------------------------------
# Register-Struktur, Anzeigenamen, Gesamtübersicht
# ---------------------------------------------------------------------------

def test_achievements_register_ist_vollstaendig_und_konsistent():
    codes = [a["code"] for a in gamification.ACHIEVEMENTS]
    assert len(codes) == 27
    assert len(set(codes)) == 27  # eindeutig
    # Bestands-Codes (Bronze-Stufen) bleiben erhalten – keine Migration.
    for bestands_code in (
        "losgezogen", "fuenf_auf_einen_streich", "frische_luft",
        "querbeet", "goldene_stunde", "tagesreise",
    ):
        assert bestands_code in codes
    # Struktur: zählende Erfolge haben Metrik+Schwelle, Geheimnisse einen Hinweis.
    for achievement in gamification.ACHIEVEMENTS:
        if achievement["geheim"]:
            assert achievement["hinweis"]
            assert achievement["metrik"] is None and achievement["schwellenwert"] is None
        else:
            assert achievement["metrik"] and achievement["schwellenwert"] >= 1
            assert achievement["familie"] and achievement["familie_label"]
    assert gamification.achievement_details("unbekannt") is None


@pytest.mark.parametrize(
    "code,erwartet",
    [
        ("fuenf_auf_einen_streich_silber", "Fünf auf einen Streich · Silber"),
        ("losgezogen", "Losgezogen"),
        ("regenritter", "Regenritter"),
        ("themenspezialist_gold", "Themenspezialist · Gold"),
        ("unbekannt", None),
    ],
)
def test_display_name(code: str, erwartet: str | None):
    assert gamification.display_name(code) == erwartet


def test_achievement_overview_struktur(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r0", catalog_ids(1)[0], "T", "drinnen", "egal", 30, now, euro=0)
    overview = gamification.achievement_overview(db_conn)
    assert overview["gesamt"] == 27
    # Noch nichts freigeschaltet (check_achievements lief nicht):
    assert overview["freigeschaltet"] == 0
    labels = [gruppe["label"] for gruppe in overview["familien"]]
    assert labels == [
        "Losgezogen", "Fünf auf einen Streich", "Frische Luft", "Querbeet",
        "Goldene Stunde", "Tagesreise", "Ausdauer", "Themenspezialist",
    ]
    assert len(overview["geheimnisse"]) == 5
    # Zählstand für die dezente Fortschrittsanzeige gesperrter Stufen:
    losgezogen = overview["familien"][0]["einschlaege"][0]
    assert losgezogen["aktuell"] == 1
    assert losgezogen["schwellenwert"] == 1
    assert not losgezogen["unlocked"] and losgezogen["unlocked_at"] is None
    geheimnis = overview["geheimnisse"][0]
    assert geheimnis["geheim"] and geheimnis["hinweis"] and not geheimnis["unlocked"]


def test_unlock_idempotent_auf_db_ebene(db_conn):
    now = utc_now()
    insert_done_run(db_conn, "r1", catalog_ids(1)[0], "Test", "drinnen", "egal", 30, now)
    assert store.unlock_achievement(db_conn, "losgezogen", "r1", now) is True
    assert store.unlock_achievement(db_conn, "losgezogen", "r1", now) is False
    rows = db_conn.execute("SELECT COUNT(*) AS n FROM achievements WHERE code = 'losgezogen'").fetchone()
    assert rows["n"] == 1