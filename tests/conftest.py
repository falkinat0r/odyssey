"""Gemeinsame pytest-Fixtures: App mit temporärer DB, Client, Katalog-Helfer.

Die App-Factory seedit den in `quests.csv` mitgelieferten Katalog – Tests,
die einen leeren/kleinen Katalog brauchen, nutzen `empty_catalog` +
`insert_quest`. Erwartbare Seed-Zahlen leiten Tests über `seed_quest_rows()`
aus der Datei ab (katalog-agnostisch, aktuell 100 Quests).
"""
from __future__ import annotations

import csv
import re
import uuid
from pathlib import Path

import pytest

from app import db as dbmod
from app import store
from app.config import Config

SEED_CSV = Path(__file__).resolve().parent.parent / "quests.csv"


def seed_quest_rows() -> list[dict]:
    """Zeilen der mitgelieferten `quests.csv` – Maßstab für Seed-Assertions.

    Invariante: DB-Seed == CSV-Datei. Harte Zahlen im Test würden jede
    Katalogerweiterung (z. B. v0.2: 36 → 123) fälschlich rot melden.
    """
    with SEED_CSV.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def make_config(tmp_path: Path, **overrides) -> Config:
    defaults = dict(
        secret_key="test-secret-key",
        secret_key_generated=False,
        db_path=tmp_path / "odyssey.db",
        weather_enabled=False,
        weather_lat=None,
        weather_lon=None,
        weather_location_name="Mössingen",
        port=8080,
        allowed_hosts=("localhost", "127.0.0.1", "::1", "beliebiger-host.example"),
    )
    defaults.update(overrides)
    return Config(**defaults)


@pytest.fixture()
def config(tmp_path: Path) -> Config:
    return make_config(tmp_path)


@pytest.fixture()
def app(config: Config):
    from app import create_app

    return create_app(config)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def db_conn(config: Config, app):
    """Direktverbindung auf dieselbe DB wie die App (Setup/Assertions).

    hängt an `app`, damit Schema und Seed vorher existieren.
    """
    conn = dbmod.connect(config.db_path)
    yield conn
    conn.close()


@pytest.fixture()
def empty_catalog(app):
    """App mit vollständig geleertem Katalog (für Fixture-Quests wie sq001/sq022)."""
    conn = dbmod.connect(app.config["ODYSSEY_CONFIG"].db_path)
    with conn:
        for table in (
            "achievements",
            "xp_ledger",
            "runs",
            "quests",
            "sessions",
            "import_previews",
            "processed_actions",
            "weather_cache",
        ):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'seeded'")
    conn.close()
    return app


def insert_quest(
    conn,
    quest_id: str = "t001",
    titel: str = "Testquest",
    auftrag: str = "Erledige etwas Konkretes.",
    thema: str = "Test",
    minuten: int = 30,
    euro: int = 0,
    ort: str = "drinnen",
    zeit: str = "egal",
    aktiv: int = 1,
    hidden: int = 0,
) -> None:
    """Legt eine Quest direkt in der DB an (Test-Fixtures)."""
    from app.timeutil import utc_now_iso

    now = utc_now_iso()
    conn.execute(
        "INSERT OR REPLACE INTO quests(id, titel, auftrag, thema, minuten, euro, ort, zeit, aktiv, hidden, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (quest_id, titel, auftrag, thema, minuten, euro, ort, zeit, aktiv, hidden, now, now),
    )
    conn.commit()


def csrf_from_page(client) -> str:
    """Holt den CSRF-Token aus der gerenderten Startseite (setzt die Session)."""
    response = client.get("/")
    assert response.status_code == 200
    match = re.search(r'name="csrf-token" content="([0-9a-f]+)"', response.get_data(as_text=True))
    assert match, "CSRF-Token nicht in der Seite gefunden."
    return match.group(1)


def post_json(client, path: str, token: str, **fields):
    """POST als Fetch-Request mit CSRF und frischer Aktions-ID."""
    body = dict(fields)
    body.setdefault("csrf_token", token)
    body.setdefault("action_id", uuid.uuid4().hex)
    return client.post(
        path,
        json=body,
        headers={
            "X-CSRF-Token": token,
            "X-Requested-With": "fetch",
            "Accept": "application/json",
        },
    )
