"""Ergänzende Abnahmeprüfungen: Persistenz/Restore (Abnahme 6),
Filterwechsel bei aktivem Angebot (Abnahme 7), XP-Schwelle und
Buchungs-Retry (Abnahme 8), Fortschritt nach Katalogänderung/Neustart
(Abnahme 10) und Ziehen ohne Wetter/Netzwerk (Abnahme 9).
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3

import pytest

from app import store
from app.timeutil import utc_now
from conftest import csrf_from_page, insert_quest, make_config, post_json


def _history_titles(html: str) -> list[str]:
    """Quest-Titel aus der Verlaufsseite (OHNE CSRF-Token etc.)."""
    return re.findall(r'class="history-title">([^<]+)<', html)


def _draw_start_done(client, token):
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    done = post_json(client, f"/runs/{run_id}/done", token)
    assert done.status_code == 200
    return done.get_json()


def _runs_snapshot(conn):
    return [
        (row["id"], row["quest_id"], row["status"], row["ordinal"], row["xp"])
        for row in conn.execute("SELECT id, quest_id, status, ordinal, xp FROM runs ORDER BY id")
    ]


def _insert_done_run(conn, run_id: str, quest_id: str, thema: str, ort: str,
                    zeit: str, minuten: int, now, euro: int = 15) -> None:
    # euro-Standard bewusst != 0: der V0.2-Geheim-Erfolg „Null-Kosten" soll
    # in Bestands-Tests (die nur die alte Schwelle prüfen) nicht mitzünden.
    snapshot = {
        "id": quest_id, "titel": "T", "auftrag": "A", "thema": thema,
        "minuten": minuten, "euro": euro, "ort": ort, "zeit": zeit,
    }
    now_iso = now.isoformat(timespec="seconds")
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO sessions(id, created_at, last_draw_at) VALUES (?, ?, ?)",
            ("s-test", now_iso, now_iso),
        )
        conn.execute(
            "INSERT INTO runs(id, quest_id, session_id, ordinal, snapshot, status, created_at, ended_at, xp) "
            "VALUES (?, ?, 's-test', 1, ?, 'done', ?, ?, 10)",
            (run_id, quest_id, json.dumps(snapshot, ensure_ascii=False), now_iso, now_iso),
        )


# ---------------------------------------------------------------------------
# Abnahme 6: Backup-Datei in leeres Volume zurückspielen -> Zustand identisch
# ---------------------------------------------------------------------------

def test_backup_wiederherstellung_liefert_identen_zustand(client, db_conn, config):
    token = csrf_from_page(client)
    _draw_start_done(client, token)
    xp_vor = store.total_xp(db_conn)
    assert xp_vor > 0
    runs_vor = _runs_snapshot(db_conn)
    history_vor = _history_titles(client.get("/history").get_data(as_text=True))
    assert history_vor, "Verlauf sollte nach dem Abschluss einen Eintrag enthalten."

    # WAL nach truncaten, damit die Kopie ein konsistenter Stand ist
    db_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # Backup: SQLite-Datei in ein leeres Verzeichnis kopieren
    backup_dir = config.db_path.parent / "backup"
    backup_dir.mkdir(exist_ok=True)
    shutil.copy2(config.db_path, backup_dir / config.db_path.name)

    # Wiederherstellung in „leeres Volume": neue App-Instanz auf der Kopie
    from app import create_app

    cfg_wieder = make_config(
        backup_dir, db_path=backup_dir / config.db_path.name,
        secret_key=config.secret_key,
    )
    app_wieder = create_app(cfg_wieder)
    client_wieder = app_wieder.test_client()

    conn_wieder = sqlite3.connect(backup_dir / config.db_path.name)
    conn_wieder.row_factory = sqlite3.Row
    try:
        assert _runs_snapshot(conn_wieder) == runs_vor
        assert store.total_xp(conn_wieder) == xp_vor
    finally:
        conn_wieder.close()
    assert _history_titles(client_wieder.get("/history").get_data(as_text=True)) == history_vor


# ---------------------------------------------------------------------------
# Abnahme 7: Mit aktivem Angebot Filter ändern -> nur die nächste Karte
# ---------------------------------------------------------------------------

def test_filter_aendern_bei_aktivem_angebot_aendert_nur_die_naechste_karte(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="kurz", minuten=30)
    insert_quest(db_conn, quest_id="lang", minuten=150)
    token = csrf_from_page(client)

    # Angebot mit Standard (Kurz)
    first = post_json(client, "/draw", token).get_json()
    assert first["run"]["quest"]["id"] == "kurz"

    # Filter ändern (Abenteuer) – das bestehende Angebot bleibt bestehen
    settings = post_json(client, "/settings", token, mode="abenteuer")
    assert settings.status_code == 200
    state = client.get("/state").get_json()
    assert state["view"] == "offered"
    assert state["run"]["id"] == first["run"]["id"]
    assert state["run"]["quest"]["id"] == "kurz"  # Snapshot unverändert

    # Neuziehen nutzt den neuen Modus (altes Angebot wird übersprungen)
    again = post_json(client, "/draw", token).get_json()
    assert again["run"]["quest"]["id"] == "lang"


# ---------------------------------------------------------------------------
# Abnahme 8: 90 XP + 10 XP Zuwachs -> Level 2 bei 0/100
# ---------------------------------------------------------------------------

def test_abschluss_mit_90_bisherigen_xp_ergibt_level_2_null_prozent():
    from app import gamification

    # 90 XP + 10 XP (Abschluss einer ≤15-Minuten-Quest) = 100 XP
    info = gamification.level_info(90 + gamification.xp_for_minutes(10))
    assert info["level"] == 2
    assert info["xp_in_level"] == 0
    assert info["xp_total"] == 100


def test_xp_buchung_genau_einmal_bei_retry_nach_timeout(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    action_id = "retry-nach-timeout-1"
    headers = {"X-CSRF-Token": token, "X-Requested-With": "fetch"}
    body = {"csrf_token": token, "action_id": action_id}

    first = client.post(f"/runs/{run_id}/done", json=body, headers=headers)
    assert first.status_code == 200
    # „Timeout nach Commit": Client erhält keine Antwort und wiederholt mit
    # derselben Aktions-ID -> Replay aus dem Speicher, keine doppelte Buchung.
    replay = client.post(f"/runs/{run_id}/done", json=body, headers=headers)
    assert replay.status_code == 200
    assert replay.get_json()["confirmation"]["xp"] == first.get_json()["confirmation"]["xp"]
    ledger = db_conn.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"]
    assert ledger == 1


# ---------------------------------------------------------------------------
# Abnahme 8: knapp unter der Schwelle (4 verschiedene IDs -> kein Erfolg)
# ---------------------------------------------------------------------------

def test_vier_verschiedene_ids_ohne_erfolg(empty_catalog, db_conn):
    from app import gamification

    now = utc_now()
    for i in range(4):
        insert_quest(db_conn, quest_id=f"sq{i + 1:03d}", minuten=30)
        _insert_done_run(db_conn, f"r{i}", f"sq{i + 1:03d}", "T", "drinnen", "egal", 30, now)
    newly = gamification.check_achievements(db_conn, "r3", now)
    assert "fuenf_auf_einen_streich" not in newly
    assert newly == ["losgezogen"]  # erster Abschluss ist bereits schwellen-überschritten


# ---------------------------------------------------------------------------
# Abnahme 10: Fortschritt nach Katalogänderung und Neustart identisch
# ---------------------------------------------------------------------------

def test_fortschritt_identisch_nach_katalogaenderung_und_neustart(app, config, client, db_conn):
    from app import create_app, gamification

    token = csrf_from_page(client)
    _draw_start_done(client, token)
    xp_vor = store.total_xp(db_conn)
    level_vor = gamification.level_info(xp_vor)

    # Katalog ändern (erste Quest ausblenden und deaktivieren)
    quest_id = db_conn.execute("SELECT id FROM quests ORDER BY id LIMIT 1").fetchone()["id"]
    with db_conn:  # explizit committen: sonst hält die Testverbindung ein Schreib-Lock
        store.set_quest_hidden(db_conn, quest_id, True)
        store.set_quest_aktiv(db_conn, quest_id, False)

    # Neustart auf dieselbe DB
    restarted = create_app(config)
    client_restarted = restarted.test_client()

    conn = sqlite3.connect(config.db_path)
    conn.row_factory = sqlite3.Row
    try:
        xp_nach = store.total_xp(conn)
    finally:
        conn.close()
    assert xp_nach == xp_vor
    assert gamification.level_info(xp_nach) == level_vor
    # Und die App bleibt nutzbar:
    assert client_restarted.get("/state").get_json()["view"] == "idle"


# ---------------------------------------------------------------------------
# Abnahme 9: Ziehen ohne Wetterkonfiguration und ohne Cache (kein Abruf)
# ---------------------------------------------------------------------------

def test_ziehen_ohne_wetterkonfiguration_und_ohne_cache(client, db_conn):
    # weather_enabled=False (konftest-Default): build_weather_data -> None.
    # Der Ziehungspfad funktioniert trotzdem und macht keinen Netzwerkcall
    # (wäre hier als Fehler oder Cache-Eintrag sichtbar).
    token = csrf_from_page(client)
    offered_seen = False
    for _ in range(5):
        draw = post_json(client, "/draw", token).get_json()
        if draw["view"] == "offered":
            offered_seen = True
            post_json(client, f"/runs/{draw['run']['id']}/abort", token)
        else:
            break
    assert offered_seen, "Ziehung lieferte keine Karte – Tageszeit-Fenster?"
    rows = db_conn.execute("SELECT COUNT(*) AS n FROM weather_cache").fetchone()["n"]
    assert rows == 0  # kein Abruf, kein Cache