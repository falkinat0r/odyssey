"""Smoke-Tests der Foundation: App startet, Schema steht, Seed wirkt, Healthcheck OK."""
from __future__ import annotations

import io

from app import db as dbmod

from conftest import seed_quest_rows


def test_healthz_ok(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "ok"
    assert data["quests"] == len(seed_quest_rows())


def test_seed_entspricht_csv_katalog(db_conn):
    """Abnahmeptest 10 (Seed): Die DB enthält exakt die Zeilen aus quests.csv."""
    assert dbmod.quest_count(db_conn) == len(seed_quest_rows())
    assert dbmod.is_seeded(db_conn)


def test_index_startseite(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Gib mir eine Sidequest" in html
    # Level-Chip in der Kopfzeile (V0.1.1): Level + Fortschritt getrennt
    assert "Level 1" in html
    assert "0/100 XP" in html


def test_seed_verteilt_wie_csv(db_conn):
    """Abnahmeptest 10 (Seed-Verteilung): Die DB-Verteilung entspricht exakt
    der quests.csv (seit Kuratie 12/2026: 100 Quests, 63/24/13 kurz/
    Abenteuer/Tagesausflug). Der Maßstab kommt aus der Katalogdatei – die
    Invariante ist „DB-Seed == CSV", nicht eine festgeschriebene Zahl."""

    def verteilung(minuten_werte):
        mins = [int(m) for m in minuten_werte]
        return (
            sum(1 for m in mins if 1 <= m <= 120),
            sum(1 for m in mins if 121 <= m <= 240),
            sum(1 for m in mins if 241 <= m <= 720),
        )

    rows = db_conn.execute("SELECT minuten FROM quests").fetchall()
    assert verteilung(r["minuten"] for r in rows) == verteilung(
        r["minuten"] for r in seed_quest_rows()
    )


def test_jeder_host_header_wird_akzeptiert(app):
    """Ein konfigurierter Host-Header wird bedient."""
    response = app.test_client().get("/", headers={"Host": "beliebiger-host.example"})
    assert response.status_code == 200


def test_unbekannter_host_header_wird_abgelehnt(app):
    response = app.test_client().get("/", headers={"Host": "unrelated.example"})
    assert response.status_code == 403


def test_frame_embedding_wird_verhindert(client):
    response = client.get("/")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_multipart_ueber_maximale_groesse_wird_abgewiesen(client):
    response = client.post(
        "/import/preview",
        data={"file": (io.BytesIO(b"x" * (1024 * 1024 + 128 * 1024)), "large.csv")},
    )
    assert response.status_code == 413


def test_version_im_footer_sichtbar(client):
    """V0.1.1: Die App-Version steht im Footer (app.__version__)."""
    from app import __version__

    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert f"ODYSSEY {__version__}" in html
