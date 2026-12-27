"""API- und Zustandsmaschinen-Tests.

Abdeckung: Abnahmeptest 1 (erste Karte aus dem Seed-Katalog), 3 (Neuziehen
mit einer Karte, Fristen aus der DB-Sicht, Hidden + Override), 4 (Doppeltipp,
parallele Requests, Neustart-Persistenz) sowie CSRF-, Idempotenz- und
Sitzungsregeln (ordinal, 30-Minuten-Regel, erster Start je Sitzung).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta

import pytest

from app import db as dbmod
from app import store, weather
from app.timeutil import BERLIN, UTC, utc_now

from conftest import csrf_from_page, insert_quest, post_json, seed_quest_rows
from test_weather import cfg_weather, make_payload


def _open_run(conn):
    return store.get_open_run(conn)


# ---------------------------------------------------------------------------
# Abnahmeptest 1: Leere Installation → nach einem Tipp eine der Katalog-Karten
# ---------------------------------------------------------------------------

def test_erste_karte_aus_seed_katalog(client, db_conn):
    token = csrf_from_page(client)
    response = post_json(client, "/draw", token)
    assert response.status_code == 200
    data = response.get_json()
    assert data["view"] == "offered"
    assert data["run"] is not None
    assert data["run"]["ordinal"] == 1
    quest_ids = {row["id"] for row in db_conn.execute("SELECT id FROM quests")}
    assert data["run"]["quest"]["id"] in quest_ids
    assert len(quest_ids) == len(seed_quest_rows())


def test_startseite_ohne_karte_nach_draw_state(client):
    response = client.get("/state")
    data = response.get_json()
    assert data["view"] == "idle"
    assert data["run"] is None
    assert data["progress"]["level"] == 1


# ---------------------------------------------------------------------------
# Zustandsmaschine: offer → started → done/aborted; offer → skipped/hidden
# ---------------------------------------------------------------------------

def test_start_uebergeht_nicht_zweimal(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]

    start = post_json(client, f"/runs/{run_id}/start", token)
    assert start.status_code == 200
    assert start.get_json()["view"] == "started"

    second = post_json(client, f"/runs/{run_id}/start", token)
    assert second.status_code == 409


def test_done_bucht_xp_und_achievement_einmal(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    done = post_json(client, f"/runs/{run_id}/done", token)
    assert done.status_code == 200
    data = done.get_json()
    assert data["view"] == "confirmed"
    assert data["confirmation"]["xp"] >= 10
    codes = [a["code"] for a in data["confirmation"]["achievements"]]
    assert "losgezogen" in codes

    # XP-Buchung genau einmal (Primärschlüssel run_id)
    ledger = db_conn.execute("SELECT COUNT(*) AS n FROM xp_ledger WHERE run_id = ?", (run_id,)).fetchone()
    assert ledger["n"] == 1
    achievements = db_conn.execute("SELECT code FROM achievements").fetchall()
    # containment, nicht Gleichheit: die gezogene Quest kann 0-€-Budget haben
    # (V0.2-Geheimnis „Null-Kosten" würde dann zusätzlich auslösen).
    assert "losgezogen" in [row["code"] for row in achievements]

    # Zweiter Aufruf mit NEUER Aktions-ID: 409 (Zustand schon done)
    again = post_json(client, f"/runs/{run_id}/done", token)
    assert again.status_code == 409


def test_done_mit_derselben_aktions_id_idempotent(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    action_id = uuid.uuid4().hex
    first = client.post(
        f"/runs/{run_id}/done",
        json={"csrf_token": token, "action_id": action_id},
        headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"},
    )
    assert first.status_code == 200
    replay = client.post(
        f"/runs/{run_id}/done",
        json={"csrf_token": token, "action_id": action_id},
        headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"},
    )
    assert replay.status_code == 200
    assert replay.get_json()["confirmation"]["xp"] == first.get_json()["confirmation"]["xp"]
    ledger = db_conn.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()
    assert ledger["n"] == 1


def test_abort_ergibt_keine_xp(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    abort = post_json(client, f"/runs/{run_id}/abort", token)
    assert abort.status_code == 200
    data = abort.get_json()
    assert data["view"] == "idle"
    assert "abgebrochen" in data["message"].lower()
    total = db_conn.execute("SELECT COALESCE(SUM(xp), 0) AS s FROM xp_ledger").fetchone()
    assert total["s"] == 0
    ledger = db_conn.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()
    assert ledger["n"] == 0


def test_draw_mit_gestarteter_karte_409(client):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    response = post_json(client, "/draw", token)
    assert response.status_code == 409


def test_hide_macht_quest_ausgeblendet_und_undo_funktioniert(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run = draw["run"]
    quest_id = run["quest"]["id"]
    hide = post_json(client, f"/runs/{run['id']}/hide", token)
    assert hide.status_code == 200
    data = hide.get_json()
    assert data["view"] == "idle"
    assert data["undo_hide"]["quest_id"] == quest_id
    quest = db_conn.execute("SELECT hidden FROM quests WHERE id = ?", (quest_id,)).fetchone()
    assert quest["hidden"] == 1

    unhide = post_json(client, f"/unhide/{quest_id}", token)
    assert unhide.status_code == 200
    quest = db_conn.execute("SELECT hidden FROM quests WHERE id = ?", (quest_id,)).fetchone()
    assert quest["hidden"] == 0


# ---------------------------------------------------------------------------
# Abnahmeptest 3: Neuziehen, Fristen (DB-Sicht), Hidden + Override
# ---------------------------------------------------------------------------

def test_neuziehen_mit_einer_karte_bestaetigt_angebot(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t1", minuten=30)
    token = csrf_from_page(client)
    first = post_json(client, "/draw", token).get_json()
    assert first["view"] == "offered"
    assert first["run"]["quest"]["id"] == "t1"

    again = post_json(client, "/draw", token)
    assert again.status_code == 200
    data = again.get_json()
    # Angebot bleibt bestehen, keine neue Karte
    assert data["view"] == "offered"
    assert data["run"]["id"] == first["run"]["id"]
    assert "bleibt bestehen" in data["message"]


def test_skip_eschreibt_entscheidung_fuer_frist(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t1", minuten=30, thema="A")
    insert_quest(db_conn, quest_id="t2", minuten=30, thema="A")
    token = csrf_from_page(client)
    first = post_json(client, "/draw", token).get_json()
    skipped_id = first["run"]["quest"]["id"]
    other_id = "t2" if skipped_id == "t1" else "t1"

    second = post_json(client, "/draw", token).get_json()
    assert second["view"] == "offered"
    assert second["run"]["quest"]["id"] == other_id

    decisions = store.decisions_latest(db_conn)
    assert decisions[skipped_id][0] == "skipped"
    row = db_conn.execute("SELECT status FROM runs WHERE quest_id = ?", (skipped_id,)).fetchone()
    assert row is not None and row["status"] == "skipped"


def test_hidden_bleibt_mit_override_gesperrt(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t1", minuten=30)
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    quest_id = draw["run"]["quest"]["id"]
    post_json(client, f"/runs/{run_id}/hide", token)

    # Nur noch die (jetzt verborgene) Quest im Katalog → auch mit Override leer
    response = post_json(client, "/draw", token, ignore_cooldowns=1)
    data = response.get_json()
    assert data["view"] == "empty"
    assert data["empty_pool"] is not None


# ---------------------------------------------------------------------------
# Abnahmeptest 4: Doppeltipp, parallele Requests, Neustart
# ---------------------------------------------------------------------------

def test_doppeltipp_mit_gleicher_aktions_id_liefert_replay(client):
    token = csrf_from_page(client)
    action_id = uuid.uuid4().hex
    first = client.post(
        "/draw",
        json={"csrf_token": token, "action_id": action_id},
        headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"},
    )
    second = client.post(
        "/draw",
        json={"csrf_token": token, "action_id": action_id},
        headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.get_json()["run"]["id"] == first.get_json()["run"]["id"]


def test_partial_unique_index_blockiert_zweite_offene_karte(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run = draw["run"]
    session_id = db_conn.execute("SELECT session_id FROM runs WHERE id = ?", (run["id"],)).fetchone()["session_id"]
    now_iso = utc_now().isoformat(timespec="seconds")
    # Zweite offene Karte derselben Sitzung direkt einfügen → muss scheitern
    with pytest.raises(sqlite3.IntegrityError):
        with db_conn:
            db_conn.execute(
                "INSERT INTO runs(id, quest_id, session_id, ordinal, snapshot, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'offered', ?)",
                (
                    uuid.uuid4().hex,
                    run["quest"]["id"],
                    session_id,
                    99,
                    json.dumps({"id": "x"}),
                    now_iso,
                ),
            )
    open_count = db_conn.execute(
        "SELECT COUNT(*) AS n FROM runs WHERE status IN ('offered', 'started')"
    ).fetchone()["n"]
    assert open_count == 1


def test_parallele_draws_erzeugen_hoechstens_eine_offene_karte(app):
    statuses = []
    lock = threading.Lock()

    def worker():
        client = app.test_client()
        try:
            token = csrf_from_page(client)
            response = post_json(client, "/draw", token)
            with lock:
                statuses.append(response.status_code)
        except Exception as exc:  # noqa: BLE001 – Test soll alle Fehler sichtbar machen
            with lock:
                statuses.append(f"error:{exc}")

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert all(status == 200 or status == 409 for status in statuses), statuses
    assert statuses.count(200) >= 1

    conn = dbmod.connect(app.config["ODYSSEY_CONFIG"].db_path)
    open_count = conn.execute(
        "SELECT COUNT(*) AS n FROM runs WHERE status IN ('offered', 'started')"
    ).fetchone()["n"]
    conn.close()
    assert open_count == 1


def test_neustart_erhaelt_zustand_und_verlauf(app, config):
    from app import create_app

    client = app.test_client()
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    titel = draw["run"]["quest"]["titel"]
    post_json(client, f"/runs/{run_id}/start", token)

    # „Container-Neustart": neue App-Instanz auf dieselbe DB
    restarted = create_app(config)
    restarted_client = restarted.test_client()  # EIN Client: Session-Cookie bleibt
    state = restarted_client.get("/state").get_json()
    assert state["view"] == "started"
    assert state["run"]["id"] == run_id

    # Abschluss nach Neustart funktioniert und landet im Verlauf
    token2 = csrf_from_page(restarted_client)
    done = post_json(restarted_client, f"/runs/{run_id}/done", token2)
    assert done.status_code == 200
    history = restarted_client.get("/history").get_data(as_text=True)
    assert titel in history


# ---------------------------------------------------------------------------
# CSRF und Aktions-IDs
# ---------------------------------------------------------------------------

def test_post_ohne_csrf_403(client):
    response = client.post("/draw", json={"action_id": uuid.uuid4().hex}, headers={"X-Requested-With": "fetch"})
    assert response.status_code == 403


def test_post_mit_falschem_csrf_403(client):
    csrf_from_page(client)
    response = client.post(
        "/draw",
        json={"csrf_token": "falsch", "action_id": uuid.uuid4().hex},
        headers={"X-CSRF-Token": "falsch", "X-Requested-With": "fetch"},
    )
    assert response.status_code == 403


def test_post_ohne_action_id_400(client):
    token = csrf_from_page(client)
    response = client.post(
        "/draw",
        json={"csrf_token": token},
        headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"},
    )
    assert response.status_code == 400


def test_action_id_mit_unerlaubten_zeichen_400(client):
    token = csrf_from_page(client)
    response = client.post(
        "/draw",
        json={"csrf_token": token, "action_id": "bad id!"},
        headers={"X-CSRF-Token": token, "X-Requested-With": "fetch"},
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Sitzungen: ordinal, 30-Minuten-Regel, erster Start
# ---------------------------------------------------------------------------

def test_ordinal_waechst_je_neuziehung(client, db_conn):
    token = csrf_from_page(client)
    first = post_json(client, "/draw", token).get_json()
    assert first["run"]["ordinal"] == 1
    second = post_json(client, "/draw", token).get_json()
    assert second["run"]["ordinal"] == 2


def test_neue_sitzung_nach_30_minuten_ohne_ziehung(client, db_conn):
    token = csrf_from_page(client)
    first = post_json(client, "/draw", token).get_json()
    old_session_id = db_conn.execute("SELECT session_id FROM runs WHERE id = ?", (first["run"]["id"],)).fetchone()["session_id"]

    # Letzte Ziehung 31 Minuten in die Vergangenheit legen, keine offene Karte
    old_time = (utc_now() - timedelta(minutes=31)).isoformat(timespec="seconds")
    with db_conn:
        db_conn.execute("UPDATE runs SET status = 'aborted', ended_at = ? WHERE id = ?", (old_time, first["run"]["id"]))
        db_conn.execute("UPDATE sessions SET last_draw_at = ? WHERE id = ?", (old_time, old_session_id))

    second = post_json(client, "/draw", token).get_json()
    new_session_id = db_conn.execute("SELECT session_id FROM runs WHERE id = ?", (second["run"]["id"],)).fetchone()["session_id"]
    assert new_session_id != old_session_id
    assert second["run"]["ordinal"] == 1


def test_offene_karte_bevaeltigt_sitzung_trotz_30_minuten(client, db_conn):
    token = csrf_from_page(client)
    first = post_json(client, "/draw", token).get_json()
    session_id = db_conn.execute("SELECT session_id FROM runs WHERE id = ?", (first["run"]["id"],)).fetchone()["session_id"]
    old_time = (utc_now() - timedelta(minutes=31)).isoformat(timespec="seconds")
    with db_conn:
        db_conn.execute("UPDATE sessions SET last_draw_at = ? WHERE id = ?", (old_time, session_id))

    # Neuziehen bei offenem Angebot: Sitzung bleibt, ordinal wächst
    second = post_json(client, "/draw", token).get_json()
    new_session_id = db_conn.execute("SELECT session_id FROM runs WHERE id = ?", (second["run"]["id"],)).fetchone()["session_id"]
    assert new_session_id == session_id
    assert second["run"]["ordinal"] == 2


def test_erster_start_wird_je_sitzung_gespeichert(client, db_conn):
    token = csrf_from_page(client)
    first = post_json(client, "/draw", token).get_json()
    run_id = first["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    session_id = db_conn.execute("SELECT session_id FROM runs WHERE id = ?", (run_id,)).fetchone()["session_id"]
    row = db_conn.execute("SELECT first_start_ordinal FROM sessions WHERE id = ?", (session_id,)).fetchone()
    assert row["first_start_ordinal"] == 1

    # Zweiter Start in derselben Sitzung überschreibt die Pilot-Kartenummer nicht
    second = post_json(client, "/draw", token)  # 409: laufende Quest
    assert second.status_code == 409


# ---------------------------------------------------------------------------
# V0.1.1 P0: Browser-Formulare (No-JS-Pfad) dürfen nie als JSON gelten
# ---------------------------------------------------------------------------

_BROWSER_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"


def test_browser_formular_post_ist_kein_json_request(client):
    """BUG-007: Ein browserübliches Accept (mit */*-Wildcard) darf ein
    Formular-POST nicht als JSON-Anfrage klassifizieren – der No-JS-Pfad
    muss Redirect (und damit die gerenderte Seite) erhalten."""
    token = csrf_from_page(client)
    response = client.post(
        "/settings",
        data={
            "csrf_token": token,
            "action_id": uuid.uuid4().hex,
            "mode": "kurz",
            "max_minutes": "",
            "budget": "",
            "ort": "drinnen",
        },
        headers={"Accept": _BROWSER_ACCEPT},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")
    # Der Folgetermin muss die HTML-Seite sein, kein JSON
    follow = client.get("/")
    assert follow.status_code == 200
    assert "text/html" in follow.headers["Content-Type"]


def test_replay_eines_formular_posts_bleibt_im_formularpfad(client):
    """Auch ein Replay (derselbe action_id) darf einen Browser-POST nicht
    überraschend in ein JSON-Antwort-Ding verwandeln."""
    token = csrf_from_page(client)
    action_id = uuid.uuid4().hex
    data = {"csrf_token": token, "action_id": action_id, "ort": "egal"}
    headers = {"Accept": _BROWSER_ACCEPT}
    first = client.post("/settings", data=data, headers=headers)
    assert first.status_code == 302
    replay = client.post("/settings", data=data, headers=headers)
    assert replay.status_code == 302


def test_fehlerseite_im_browser_kontext_als_html(client):
    """403 für einen Browser-Formular-POST ohne CSRF: gerenderte Fehlerseite,
    kein JSON-Blob."""
    csrf_from_page(client)
    response = client.post(
        "/draw",
        data={"action_id": uuid.uuid4().hex},
        headers={"Accept": _BROWSER_ACCEPT},
    )
    assert response.status_code == 403
    assert "text/html" in response.headers["Content-Type"]


# ---------------------------------------------------------------------------
# V0.1.1 P0: Zwischenzustände überleben den Reload (Session-Slots)
# ---------------------------------------------------------------------------

def test_empty_zustand_ueberlebt_reload(empty_catalog, client, db_conn):
    """BUG-002: view=empty darf beim anschließenden Neuladen nicht verloren
    gehen – der Server hält den Zustand in der Session, bis der Nutzer
    handelt (erfolgreiche Ziehung, Filteränderung, Kartenaktion)."""
    insert_quest(db_conn, quest_id="t1", minuten=150)  # passt nicht in „Kurz“
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token)
    assert draw.get_json()["view"] == "empty"

    # Reload (normales GET, wie window.location.reload() in app.js)
    html = client.get("/").get_data(as_text=True)
    assert 'data-view="empty"' in html
    # Auch ein zweiter Reload behält den Zustand
    html2 = client.get("/").get_data(as_text=True)
    assert 'data-view="empty"' in html2


def test_filteraenderung_entfernt_empty_zustand(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t1", minuten=150)
    token = csrf_from_page(client)
    post_json(client, "/draw", token)
    assert client.get("/").get_data(as_text=True).find('data-view="empty"') != -1

    post_json(client, "/settings", token, mode="abenteuer")
    html = client.get("/").get_data(as_text=True)
    assert 'data-view="idle"' in html


def test_abschluss_bestaehtigung_ueberlebt_reload_und_wird_bestatigt(client, db_conn):
    """BUG-004: Die XP-Bestätigung muss zuverlässig sichtbar bleiben, bis
    der Nutzer sie bestätigt („Weiter“) oder eine neue Quest zieht."""
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token)
    run_id = draw.get_json()["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    done = post_json(client, f"/runs/{run_id}/done", token)
    assert done.get_json()["view"] == "confirmed"

    html = client.get("/").get_data(as_text=True)
    assert 'data-view="confirmed"' in html
    assert "Quest abgeschlossen" in html
    assert re.search(r"\+\d+ XP", html), "XP-Anzeige in der Bestätigung fehlt."

    dismiss = post_json(client, "/dismiss-confirmation", token)
    assert dismiss.status_code == 200
    assert dismiss.get_json()["view"] == "idle"
    html2 = client.get("/").get_data(as_text=True)
    assert 'data-view="idle"' in html2
    assert "Quest abgeschlossen" not in html2


def test_neue_ziehung_bestaetigt_bestehende_bestatigung(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token)
    run_id = draw.get_json()["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    post_json(client, f"/runs/{run_id}/done", token)
    assert client.get("/").get_data(as_text=True).find('data-view="confirmed"') != -1

    again = post_json(client, "/draw", token)
    assert again.get_json()["view"] == "offered"
    html = client.get("/").get_data(as_text=True)
    assert 'data-view="offered"' in html


def test_abbruch_meldung_ueberlebt_reload(client, db_conn):
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token)
    run_id = draw.get_json()["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    abort = post_json(client, f"/runs/{run_id}/abort", token)
    assert abort.get_json()["view"] == "idle"

    html = client.get("/").get_data(as_text=True)
    assert "Quest abgebrochen" in html
    # Nachricht ist einmalig: nach dem nächsten Laden nicht mehr da
    html2 = client.get("/").get_data(as_text=True)
    assert "Quest abgebrochen" not in html2


def test_dismiss_ohne_csrf_403(client):
    response = client.post(
        "/dismiss-confirmation",
        json={"action_id": uuid.uuid4().hex},
        headers={"X-Requested-With": "fetch"},
    )
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Einstellungen / Filter Persistenz und Rücksetzung
# ---------------------------------------------------------------------------

def test_settings_werden_gespeichert_und_beeinflussen_karte(empty_catalog, client, db_conn):
    # Eigene Fixtures statt Seed: zeitunabhängig (zeit=egal) und deterministisch.
    insert_quest(db_conn, quest_id="kurz", minuten=30)
    insert_quest(db_conn, quest_id="abenteuer", minuten=150, thema="B")
    token = csrf_from_page(client)

    settings = post_json(client, "/settings", token, mode="abenteuer")
    assert settings.status_code == 200
    assert settings.get_json()["settings"]["mode"] == "abenteuer"

    draw = post_json(client, "/draw", token).get_json()
    assert draw["run"]["quest"]["id"] == "abenteuer"


def test_ungueltige_settings_400(client):
    token = csrf_from_page(client)
    response = post_json(client, "/settings", token, mode="smell")
    assert response.status_code == 400


def test_nach_abschluss_werden_modus_und_zeit_zurueckgesetzt(empty_catalog, client, db_conn):
    # Eigene Fixture (zeit=egal) -> unabhängig von der Tageszeit im Testlauf.
    insert_quest(db_conn, quest_id="t1", minuten=150, euro=5)
    token = csrf_from_page(client)
    post_json(client, "/settings", token, mode="abenteuer", max_minutes="200", budget="10")
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    post_json(client, f"/runs/{run_id}/done", token)
    settings = store.get_settings(db_conn)
    # V0.1.1-Reset: kumulative Obergrenze auf Standard 120, kein Größenausschluss
    assert settings["mode"] == "kurz"
    assert settings["max_minutes"] == 120
    assert settings["exclusive"] is False
    # Budget bleibt erhalten (nur Zeit-Filter werden zurückgesetzt)
    assert settings["budget"] == 10


# ---------------------------------------------------------------------------
# V0.1.1 P1: Filtermodell – kumulative Obergrenze + Migration
# ---------------------------------------------------------------------------

def test_migration_altes_filtermodell_ist_verhaltenstreu(empty_catalog, client, db_conn):
    """Alte DB (Modus ohne exclusive) wird verhaltenstreu migriert:
    Abenteuer/Tagesausflug bleiben als Bänder erhalten (exclusive),
    Kurz wird zur kumulativen Obergrenze."""
    token = csrf_from_page(client)  # stellt sicher, dass Schema/Seed existieren
    with db_conn:
        db_conn.execute("DELETE FROM settings")
        for key, value in (
            ("mode", "abenteuer"),
            ("max_minutes", "200"),
            ("budget", "10"),
            ("ort", "drinnen"),
        ):
            db_conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?)", (key, value)
            )
        db_conn.execute("DELETE FROM meta WHERE key = 'settings_version'")

    settings = store.get_settings(db_conn)
    assert settings["mode"] == "abenteuer"
    assert settings["max_minutes"] == 200
    assert settings["exclusive"] is True
    assert settings["budget"] == 10
    assert settings["ort"] == "drinnen"
    # Meta-Flag gesetzt -> Migration ist idempotent
    assert dbmod.get_meta(db_conn, "settings_version") == str(store.SETTINGS_VERSION)
    settings2 = store.get_settings(db_conn)
    assert settings2 == settings


def test_migration_kurz_ohne_alt_wert_ergibt_standard_120(empty_catalog, client, db_conn):
    token = csrf_from_page(client)
    with db_conn:
        db_conn.execute("DELETE FROM settings")
        db_conn.execute("INSERT INTO settings(key, value) VALUES ('mode', 'kurz')")
        db_conn.execute("DELETE FROM meta WHERE key = 'settings_version'")
    settings = store.get_settings(db_conn)
    assert settings["mode"] == "kurz"
    assert settings["max_minutes"] == 120  # Standard laut Pflichtenheft L7
    assert settings["exclusive"] is False


def test_legacy_mode_post_ergaenzt_obergrenze_und_exclusive(empty_catalog, client, db_conn):
    """Ein POST mit altem ``mode``-Feld (ohne max_minutes) verhält sich exakt
    wie das alte strikte Band: Mode + passende Obergrenze + exclusive."""
    token = csrf_from_page(client)
    resp = post_json(client, "/settings", token, mode="abenteuer")
    assert resp.status_code == 200
    settings = resp.get_json()["settings"]
    assert settings["mode"] == "abenteuer"
    assert settings["max_minutes"] == 240
    assert settings["exclusive"] is True


def test_legacy_mode_post_mit_eigener_obergrenze_behaelt_diese(empty_catalog, client, db_conn):
    token = csrf_from_page(client)
    resp = post_json(client, "/settings", token, mode="abenteuer", max_minutes="200")
    settings = resp.get_json()["settings"]
    assert settings["max_minutes"] == 200
    assert settings["exclusive"] is True


# ---------------------------------------------------------------------------
# V0.1.1 P1: /filter-count – Live-Trefferzahl ohne Nebeneffekte
# ---------------------------------------------------------------------------

def test_filter_count_mit_gespeicherten_filtern(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t30", minuten=30)
    insert_quest(db_conn, quest_id="t150", minuten=150, thema="B")
    token = csrf_from_page(client)
    resp = post_json(client, "/filter-count", token)
    assert resp.status_code == 200
    data = resp.get_json()
    # Standard: kumulative Obergrenze 120 -> nur t30 passt
    assert data["count"] == 1
    assert data["filters"]["max_minutes"] == 120


def test_filter_count_mit_uebergebenen_filtern(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t30", minuten=30)
    insert_quest(db_conn, quest_id="t150", minuten=150, thema="B")
    token = csrf_from_page(client)
    assert post_json(client, "/filter-count", token, max_minutes="200").get_json()["count"] == 2
    assert post_json(client, "/filter-count", token, ort="draussen").get_json()["count"] == 0
    # Legacy-Mode: Band 121–240 -> nur t150
    assert post_json(client, "/filter-count", token, mode="abenteuer").get_json()["count"] == 1


def test_filter_count_ohne_csrf_403(empty_catalog, client, db_conn):
    resp = client.post(
        "/filter-count",
        json={"action_id": uuid.uuid4().hex},
        headers={"X-Requested-With": "fetch", "Accept": "application/json"},
    )
    assert resp.status_code == 403


def test_filter_count_mit_ungueltigem_wert_400(empty_catalog, client, db_conn):
    token = csrf_from_page(client)
    resp = post_json(client, "/filter-count", token, max_minutes="abc")
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "invalid_settings"


def test_filter_count_hat_keine_nebeneffekte(empty_catalog, client, db_conn):
    """Zählung erzeugt keinen Run, keine Historie, keinen Zufallsverbrauch."""
    insert_quest(db_conn, quest_id="t30", minuten=30)
    token = csrf_from_page(client)
    for _ in range(3):
        post_json(client, "/filter-count", token)
    assert store.get_open_run(db_conn) is None
    assert store.history_runs(db_conn) == []


# ---------------------------------------------------------------------------
# V0.1.1 P1: /draw relax – einmalige Lockerung im leeren Pool
# ---------------------------------------------------------------------------

def test_draw_relax_zeit_lockert_nur_diese_ziehung(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t150", minuten=150, thema="B")
    token = csrf_from_page(client)
    post_json(client, "/settings", token, max_minutes="30")

    draw = post_json(client, "/draw", token).get_json()
    assert draw["view"] == "empty"
    keys = [opt["key"] for opt in draw["empty_pool"]["relax_options"]]
    assert "zeit" in keys

    relaxed = post_json(client, "/draw", token, relax="zeit").get_json()
    assert relaxed["view"] == "offered"
    assert relaxed["run"]["quest"]["id"] == "t150"
    # Gespeicherte Filter bleiben unangetastet (keine stille Dauer-Änderung)
    settings = store.get_settings(db_conn)
    assert settings["max_minutes"] == 30


def test_draw_relax_budget(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t5", minuten=30, euro=5)
    token = csrf_from_page(client)
    post_json(client, "/settings", token, budget="0")

    draw = post_json(client, "/draw", token).get_json()
    assert draw["view"] == "empty"
    keys = [opt["key"] for opt in draw["empty_pool"]["relax_options"]]
    assert "budget" in keys

    relaxed = post_json(client, "/draw", token, relax="budget").get_json()
    assert relaxed["run"]["quest"]["id"] == "t5"
    assert store.get_settings(db_conn)["budget"] == 0


def test_draw_relax_ort_wechselt_nur_fuer_diese_ziehung(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="innen", minuten=30, ort="drinnen")
    token = csrf_from_page(client)
    post_json(client, "/settings", token, ort="draussen")

    draw = post_json(client, "/draw", token).get_json()
    assert draw["view"] == "empty"
    keys = [opt["key"] for opt in draw["empty_pool"]["relax_options"]]
    assert "drinnen" in keys

    relaxed = post_json(client, "/draw", token, relax="drinnen").get_json()
    assert relaxed["run"]["quest"]["id"] == "innen"
    assert store.get_settings(db_conn)["ort"] == "draussen"


def test_draw_unbekannter_relax_wert_400(empty_catalog, client, db_conn):
    token = csrf_from_page(client)
    resp = post_json(client, "/draw", token, relax="alles")
    assert resp.status_code == 400


def test_state_liefert_live_trefferzahl(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t30", minuten=30)
    insert_quest(db_conn, quest_id="t150", minuten=150, thema="B")
    token = csrf_from_page(client)
    state = client.get("/state").get_json()
    # Standard-Filter (bis 120 Min): nur t30 verfügbar
    assert state["available_count"] == 1
    assert state["filters"]["max_minutes"] == 120


# ---------------------------------------------------------------------------
# V0.1.1: Einstellungsseite, Manage-Redirect, exclusive-Vorrang
# ---------------------------------------------------------------------------

def test_einstellungsseite_zeigt_filter_und_katalog(client):
    csrf_from_page(client)
    response = client.get("/settings")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Einstellungen" in html
    assert "Quests (" in html
    assert "Filter übernehmen" in html


def test_manage_leitet_auf_einstellungen_um(client):
    csrf_from_page(client)
    response = client.get("/manage")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/settings")


def test_explicit_exclusive_schlaegt_legacy_uebersetzung(empty_catalog, client, db_conn):
    """Neues UI sendet mode + exclusive explizit – die Legacy-Übersetzung
    darf dann NICHT überschreiben (Kurz-Band + Obergrenze 240 bleiben)."""
    token = csrf_from_page(client)
    resp = post_json(client, "/settings", token, mode="kurz", exclusive="1", max_minutes="240")
    assert resp.status_code == 200
    settings = resp.get_json()["settings"]
    assert settings["mode"] == "kurz"
    assert settings["exclusive"] is True
    assert settings["max_minutes"] == 240


# ---------------------------------------------------------------------------
# V0.1.1 C4: Startseite – Chips/Sheet, Wetterstrip, Empty-Relax, Started
# ---------------------------------------------------------------------------

@pytest.fixture()
def app_weather(tmp_path):
    """App mit konfiguriertem ( aber leerem) Wetter-Cache."""
    from app import create_app

    return create_app(cfg_weather(tmp_path))


def seed_weather_cache(app, age_minutes: int = 0):
    """Frischen (oder alten) Wetter-Cache direkt in die DB schreiben."""
    from datetime import timedelta

    conn = dbmod.connect(app.config["ODYSSEY_CONFIG"].db_path)
    cfg = app.config["ODYSSEY_CONFIG"]
    fetched_at = utc_now() - timedelta(minutes=age_minutes)
    store.replace_weather_cache(
        conn,
        weather.location_key(cfg.weather_lat, cfg.weather_lon),
        weather.validate_payload(make_payload()),
        fetched_at,
    )
    conn.close()


def test_wetterstrip_nur_mit_frischem_cache(app_weather):
    """Keine erfundenen Wetterdaten: ohne (frischen) Cache keine Zeile."""
    client = app_weather.test_client()
    csrf_from_page(client)
    html = client.get("/").get_data(as_text=True)
    assert "context-strip" not in html

    seed_weather_cache(app_weather, age_minutes=30)  # frisch (< 2 h)
    html = client.get("/").get_data(as_text=True)
    assert "context-strip" in html
    # Ort aus der Konfiguration (cfg_weather -> "Mössingen")
    assert "Mössingen" in html
    # Echte Cache-Werte: 12 °C, Regenrisiko 10 %, Sonne 06:00–20:00
    assert "12 °C" in html
    assert "Regenrisiko (6 Std.) 10 %" in html
    assert "06:00 – 20:00 Uhr" in html

    seed_weather_cache(app_weather, age_minutes=180)  # alt (> 2 h)
    html = client.get("/").get_data(as_text=True)
    assert "context-strip" not in html


def test_startseite_hat_chips_und_filter_sheet(app_weather):
    client = app_weather.test_client()
    csrf_from_page(client)
    html = client.get("/").get_data(as_text=True)
    assert "data-available-count" in html
    assert "data-filter-sheet" in html
    assert "data-open-filters" in html
    # Live-Zählung im Chip stimmt mit der Engine überein
    state = client.get("/state").get_json()
    count = state["available_count"]
    assert f"{count} Quest" in html


def test_empty_state_bietet_einmalige_lockerungen(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t150", minuten=150, thema="B")
    token = csrf_from_page(client)
    post_json(client, "/settings", token, max_minutes="30")
    draw = post_json(client, "/draw", token).get_json()
    assert draw["view"] == "empty"
    keys = [opt["key"] for opt in draw["empty_pool"]["relax_options"]]
    assert "zeit" in keys
    # Gerenderte Seite enthält die Lockerungs-Buttons (relax-Felder)
    client.get("/")  # Empty-State aus dem Session-Slot ziehen
    html = client.get("/").get_data(as_text=True)
    assert 'name="relax" value="zeit"' in html


def test_gestartete_karte_zeigt_startzeit_und_verbrauch(empty_catalog, client, db_conn):
    insert_quest(db_conn, quest_id="t30", minuten=30)
    token = csrf_from_page(client)
    draw = post_json(client, "/draw", token).get_json()
    run_id = draw["run"]["id"]
    post_json(client, f"/runs/{run_id}/start", token)
    state = client.get("/state").get_json()
    assert state["view"] == "started"
    assert state["run"]["started_label"] is not None
    assert state["run"]["elapsed_minutes"] == 0
    html = client.get("/").get_data(as_text=True)
    assert "data-elapsed" in html
    assert "Gestartet:" in html
