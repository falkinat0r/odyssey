"""V0.2-Gamification in der Oberfläche: Ränge im Chip/Hero, gruppierende
Erfolgs-Übersicht mit Geheimnissen, Kennzahlen-Block und Bestätigungs-Labels.

Reine unit-nahe Rendering-Tests plus ein Integrationstest für das
Einfrieren des Regenrisikos im Run-Kontext (Erfolg „Regenritter“).
"""
from __future__ import annotations

import re

from app import store, views
from app.engine import EngineResult, QuestRow
from app.timeutil import utc_now

from conftest import csrf_from_page, insert_quest, make_config, post_json


# ---------------------------------------------------------------------------
# Helfer
# ---------------------------------------------------------------------------

def _quest_row(quest_id: str, ort: str = "draussen") -> QuestRow:
    return QuestRow(
        id=quest_id, titel="T", auftrag="A", thema="T",
        minuten=30, euro=0, ort=ort, zeit="tag",
    )


def _gestarteten_run_anlegen(db_conn, quest_id: str) -> str:
    """Quest in der DB anlegen (falls fehlend), Offerter+Start als Run."""
    if store.get_quest(db_conn, quest_id) is None:
        insert_quest(db_conn, quest_id=quest_id, euro=0)
    now = utc_now()
    quest = store.get_quest(db_conn, quest_id)
    session = store.get_or_create_session(db_conn, now)
    with db_conn:
        run = store.create_run(db_conn, quest, session["id"], now)
        store.start_run(db_conn, run["id"], now)
    return run["id"]


# ---------------------------------------------------------------------------
# Kontext-Einfrieren: Regenrisiko strukturiert für „Regenritter“ (V0.2)
# ---------------------------------------------------------------------------

def test_build_context_friert_max_precip_nur_beim_draussen(tmp_path):
    cfg = make_config(tmp_path)
    quest_draussen = _quest_row("q1", ort="draussen")
    quest_drinnen = _quest_row("q2", ort="drinnen")

    context = views._build_context(EngineResult(max_precip=60), cfg, quest_draussen)
    assert context["max_precip"] == 60

    context = views._build_context(EngineResult(max_precip=60), cfg, quest_drinnen)
    assert "max_precip" not in context

    # Ohne Wetterdaten (None) kein Feld – Alt-Runs lösen „Regenritter“ nie aus.
    context = views._build_context(EngineResult(), cfg, quest_draussen)
    assert "max_precip" not in context


# ---------------------------------------------------------------------------
# Startseite und Fehlerseite: Chip mit Rang, auch ohne progress-Kontext
# ---------------------------------------------------------------------------

def test_chip_zeigt_rang_auf_startseite(client):
    csrf_from_page(client)
    html = client.get("/").get_data(as_text=True)
    assert "Level 1 · Aufbruch" in html
    assert "level-chip" in html


def test_fehlerseite_rendert_ohne_progress_kontext(client):
    """error.html erbt base.html OHNE progress – der Chip darf nicht kippen."""
    response = client.get("/gibts-es-nicht")
    assert response.status_code == 404
    assert "Level 1" in response.get_data(as_text=True)


# ---------------------------------------------------------------------------
# /progress: Hero mit Rang, Kennzahlen, Familien, Geheimnisse
# ---------------------------------------------------------------------------

def test_progress_seite_struktur_leer(client):
    response = client.get("/progress")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # Hero mit Rang (Level-Formel unverändert):
    assert "Level 1 · Aufbruch" in html
    assert "0/27 Erfolge" in html
    # Kennzahlen-Block:
    assert "Kennzahlen" in html
    assert "Geschätzte Questzeit" in html
    assert "0 min" in html
    # Familien-Gruppierung (acht Familien, „Losgezogen“ ohne Header):
    assert "Fünf auf einen Streich" in html
    assert "Ausdauer" in html
    assert "Themenspezialist" in html
    assert "family-title" in html
    # Geheimnisse-Sektion mit „???" + vagem Hinweis:
    assert "Geheimnisse" in html
    assert "???" in html
    assert "Nicht jedes Abenteuer kostet Geld." in html
    # Gesperrte Stufen zeigen dezenten Fortschritt (aktuell/Schwelle):
    assert "0/5" in html


def test_progress_nach_abschluss(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    done = post_json(client, f"/runs/{run_id}/done", token)
    assert done.status_code == 200

    html = client.get("/progress").get_data(as_text=True)
    # Zählstand abhängig von der gezogenen Quest (0-€-Quest → zusätzlich
    # „Null-Kosten“): mindestens Losgezogen muss freigeschaltet sein.
    match = re.search(r"(\d+)/27 Erfolge", html)
    assert match and int(match.group(1)) >= 1
    assert "achievement--unlocked" in html
    assert "Losgezogen" in html
    assert "Abgeschlossen</span><span class=\"stats-wert\">1</span>" in html
    stats = store.progress_stats(db_conn)
    assert stats["done"] == 1
    assert stats["quote_prozent"] == 100
    assert stats["minuten"] >= 1


def test_progress_kennzahlen_werte_und_reihenfolge(client, db_conn):
    """progress_stats: Summen, Themen sortiert, Quote – aus den Snapshots."""
    from test_gamification import catalog_ids, insert_done_run

    now = utc_now()
    ids = catalog_ids(4)
    insert_done_run(db_conn, "r0", ids[0], "Natur", "draussen", "tag", 90, now)
    insert_done_run(db_conn, "r1", ids[1], "Natur", "drinnen", "tag", 30, now)
    insert_done_run(db_conn, "r2", ids[2], "Genuss", "drinnen", "abend", 120, now)
    # Ein Abbruch (zählt in die Quote, nicht in die Minuten):
    with db_conn:
        session = store.get_or_create_session(db_conn, now)
        quest = store.get_quest(db_conn, ids[3])
        run = store.create_run(db_conn, quest, session["id"], now)
        store.start_run(db_conn, run["id"], now)
        store.abort_run(db_conn, run["id"], now)

    stats = store.progress_stats(db_conn)
    assert stats["done"] == 3
    assert stats["aborted"] == 1
    assert stats["minuten"] == 240  # 90 + 30 + 120 aus den Snapshots
    assert stats["draussen"] == 1
    assert stats["drinnen"] == 2
    assert stats["quote_prozent"] == 75  # 3 von 4 Entscheidungen
    assert stats["themen"][0] == {"thema": "Natur", "n": 2}  # sortiert nach n
    assert stats["erster"] is not None and stats["letzter"] is not None


def test_progress_leer_ohne_quote_zeile(client):
    """Leere Historie: keine Quote (0/0), keine Division-by-Zero."""
    html = client.get("/progress").get_data(as_text=True)
    assert "Abschlüsse ohne Abbruch" not in html


# ---------------------------------------------------------------------------
# Bestätigung: Stufen-Name und Geheimnis-Label
# ---------------------------------------------------------------------------

def test_bestaeftigung_null_kosten_geheimnis_label(client, db_conn):
    token = csrf_from_page(client)
    run_id = _gestarteten_run_anlegen(db_conn, "uity01")
    done = post_json(client, f"/runs/{run_id}/done", token)
    assert done.status_code == 200
    achievements = done.get_json()["confirmation"]["achievements"]
    codes = {a["code"]: a for a in achievements}
    assert "losgezogen" in codes
    assert codes["null_kosten"]["geheim"] is True
    assert codes["null_kosten"]["name"] == "Null-Kosten"
    # HTML-Label auf der Startseite (Bestätigung bleibt reload-sicher):
    html = client.get("/").get_data(as_text=True)
    assert "Geheimnis enthüllt" in html
    assert "Null-Kosten" in html


def test_bestaeftigung_stufen_name_mit_stufe(client, db_conn):
    """Vier verschiedene Quests (15 €) vorbereiten; die fünfte per API
    abschließen -> Bronze-Erfolg erscheint mit Stufen-Name."""
    from test_gamification import catalog_ids, insert_done_run

    now = utc_now()
    ids = catalog_ids(5)
    for i in range(4):
        insert_done_run(db_conn, f"best-{i}", ids[i], "T", "drinnen", "tag", 30, now)

    token = csrf_from_page(client)
    run_id = _gestarteten_run_anlegen(db_conn, ids[4])
    done = post_json(client, f"/runs/{run_id}/done", token)
    assert done.status_code == 200
    achievements = done.get_json()["confirmation"]["achievements"]
    codes = {a["code"]: a for a in achievements}
    assert "fuenf_auf_einen_streich" in codes
    assert codes["fuenf_auf_einen_streich"]["name"] == "Fünf auf einen Streich · Bronze"
    assert codes["fuenf_auf_einen_streich"]["geheim"] is False