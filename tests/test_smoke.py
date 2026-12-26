"""Smoke-Tests der Foundation: App startet, Schema steht, Seed wirkt, Healthcheck OK."""
from __future__ import annotations

from app import db as dbmod


def test_healthz_ok(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "ok"
    assert data["quests"] == 36


def test_seed_36_quests(db_conn):
    assert dbmod.quest_count(db_conn) == 36
    assert dbmod.is_seeded(db_conn)


def test_index_startseite(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Gib mir eine Sidequest" in html
    # Level-Chip in der Kopfzeile (V0.1.1): Level + Fortschritt getrennt
    assert "Level 1" in html
    assert "0/100 XP" in html


def test_seed_verteilt_30_3_3(db_conn):
    """Abnahmeptest 10: 30 kurz, 3 Abenteuer, 3 Tagesausflüge."""
    rows = db_conn.execute("SELECT minuten FROM quests").fetchall()
    kurz = sum(1 for r in rows if 1 <= r["minuten"] <= 120)
    abenteuer = sum(1 for r in rows if 121 <= r["minuten"] <= 240)
    tagesausflug = sum(1 for r in rows if 241 <= r["minuten"] <= 720)
    assert (kurz, abenteuer, tagesausflug) == (30, 3, 3)


def test_jeder_host_header_wird_akzeptiert(app):
    """Die Host-Allowlist wurde auf Betreiber-Wunsch entfernt (privater
    Single-User-Dienst im Tailnet/LAN): Jeder Host-Header wird bedient."""
    response = app.test_client().get("/", headers={"Host": "beliebiger-host.example"})
    assert response.status_code == 200


def test_version_im_footer_sichtbar(client):
    """V0.1.1: Die App-Version steht im Footer (app.__version__)."""
    from app import __version__

    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert f"ODYSSEY {__version__}" in html
