"""Wetter-Tests: Payload-Validierung, Abruf mit injizierter fetch_fn
(keine echten API-Calls, keine Mocks im Produktivpfad), Cache-Frische und
Sonnenzeiten-Regeln. Der Ziehungspfad selbst wird in test_engine geprüft.
"""
from __future__ import annotations

import json
from datetime import datetime, time as dtime, timedelta

import pytest

from app import store, weather
from app.config import Config
from app.engine import WeatherData
from app.timeutil import BERLIN, UTC, utc_now

from conftest import make_config


def make_payload(hours: int = 48, temp: float = 12.0, precip: int = 10, days: int = 1):
    """Valide Open-Meteo-Antwort (unixtime); Tageseinträge anchored an
    lokal (Berlin) Mittag – damit die Datumsbindung frische-agnostisch ist."""
    now = utc_now()
    base = int(now.timestamp()) // 3600 * 3600
    hourly = {
        "time": [base + i * 3600 for i in range(hours + 1)],
        "temperature_2m": [temp] * (hours + 1),
        "precipitation_probability": [precip] * (hours + 1),
    }
    today = now.astimezone(BERLIN).date()
    day_times, sunrises, sunsets = [], [], []
    for offset in range(days):
        local_noon = datetime.combine(today + timedelta(days=offset), dtime(12, 0), BERLIN)
        day_times.append(int(local_noon.timestamp()))
        sunrises.append(int((local_noon - timedelta(hours=6)).timestamp()))
        sunsets.append(int((local_noon + timedelta(hours=8)).timestamp()))
    daily = {"time": day_times, "sunrise": sunrises, "sunset": sunsets}
    return {"hourly": hourly, "daily": daily}


def cfg_weather(tmp_path, **overrides) -> Config:
    defaults = dict(
        secret_key="t", secret_key_generated=False, db_path=tmp_path / "w.db",
        weather_enabled=True, weather_lat=48.5,
        weather_lon=8.8, weather_location_name="Mössingen", port=8080,
        allowed_hosts=("localhost", "127.0.0.1", "::1"),
    )
    defaults.update(overrides)
    return Config(**defaults)


# ---------------------------------------------------------------------------
# Payload-Validierung
# ---------------------------------------------------------------------------

def test_payload_gueltig_wird_normalisiert():
    normalized = weather.validate_payload(make_payload())
    assert normalized is not None
    assert len(normalized["hourly"]) == 49
    assert normalized["hourly"][0][1] == 12.0
    assert normalized["daily"][0][1] > 0


def test_payload_unvollständig():
    for broken in ({}, {"hourly": {}}, {"daily": {}},
                   {"hourly": {"time": [1], "temperature_2m": [1]}, "daily": {"time": [], "sunrise": [], "sunset": []}}):
        assert weather.validate_payload(broken) is None


def test_payload_zu_wenig_stuetzpunkte():
    payload = make_payload(hours=10)
    assert weather.validate_payload(payload) is None


def test_payload_unplausible_werte():
    payload = make_payload()
    payload["hourly"]["temperature_2m"][3] = 999.0
    assert weather.validate_payload(payload) is None
    payload = make_payload()
    payload["hourly"]["precipitation_probability"][3] = 101
    assert weather.validate_payload(payload) is None
    payload = make_payload()
    payload["hourly"]["temperature_2m"][3] = None  # None ist erlaubt (Lücke)
    assert weather.validate_payload(payload) is not None


def test_payload_sonnenzeiten_must_sinnvoll():
    payload = make_payload()
    payload["daily"]["sunrise"] = [payload["daily"]["sunset"][0]]  # Aufgang == Untergang
    assert weather.validate_payload(payload) is None
    payload = make_payload()
    payload["daily"]["sunset"] = [0]
    assert weather.validate_payload(payload) is None


def test_payload_len_mismatch():
    payload = make_payload()
    payload["hourly"]["temperature_2m"] = payload["hourly"]["temperature_2m"][:-1]
    assert weather.validate_payload(payload) is None


# ---------------------------------------------------------------------------
# Abruf (run_fetch) mit injizierter fetch_fn
# ---------------------------------------------------------------------------

def test_run_fetch_schreibt_cache_atomar(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)

    def fake_fetch(url, timeout):
        assert "api.open-meteo.com" in url
        assert timeout == weather.FETCH_TIMEOUT_SECONDS
        return json.dumps(make_payload())

    ok, message = weather.run_fetch(conn, cfg, fetch_fn=fake_fetch)
    assert ok and message == "Wetter aktualisiert."
    cached = store.get_weather_cache(conn, weather.location_key(48.5, 8.8))
    assert cached is not None
    conn.close()


def test_run_fetch_netzwerkfehler_laesst_app_nutzen(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)

    def broken_fetch(url, timeout):
        raise TimeoutError("Zeitüberschreitung")

    ok, message = weather.run_fetch(conn, cfg, fetch_fn=broken_fetch)
    assert not ok
    assert "fehlgeschlagen" in message
    # Kein Cache geschrieben, App bleibt nutzbar:
    assert store.get_weather_cache(conn, weather.location_key(48.5, 8.8)) is None
    conn.close()


def test_run_fetch_ungueltiges_json(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    ok, message = weather.run_fetch(conn, cfg, fetch_fn=lambda url, timeout: "kein json {")
    assert not ok and "JSON" in message
    conn.close()


def test_run_fetch_unplausible_antwort_blockiert(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    ok, _ = weather.run_fetch(conn, cfg, fetch_fn=lambda url, timeout: json.dumps({"hourly": {}}))
    assert not ok
    conn.close()


def test_run_fetch_ohne_konfiguration_macht_nichts(tmp_path):
    from app import db as dbmod

    cfg = make_config(tmp_path)  # weather_enabled=False
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    called = []

    def spy(url, timeout):
        called.append(url)
        return "{}"

    ok, message = weather.run_fetch(conn, cfg, fetch_fn=spy)
    assert not ok and called == []  # keine externen Anfragen ohne Konfiguration
    conn.close()


# ---------------------------------------------------------------------------
# Cache → WeatherData (Frische-Regeln)
# ---------------------------------------------------------------------------

def cache_with_age(conn, cfg, age: timedelta):
    payload = weather.validate_payload(make_payload())
    fetched_at = utc_now() - age
    store.replace_weather_cache(conn, weather.location_key(cfg.weather_lat, cfg.weather_lon), payload, fetched_at)


def test_build_weather_data_nicht_konfiguriert(tmp_path):
    from app import db as dbmod

    cfg = make_config(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    assert weather.build_weather_data(conn, cfg) is None
    conn.close()


def test_build_weather_data_ohne_cache(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    assert weather.build_weather_data(conn, cfg) is None
    conn.close()


def test_fremder_standort_wird_ignoriert(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    other = weather.location_key(47.0, 9.0)  # anderer Ort
    store.replace_weather_cache(conn, other, weather.validate_payload(make_payload()), utc_now())
    assert weather.build_weather_data(conn, cfg) is None
    conn.close()


def test_frische_grenze_2_stunden(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)

    cache_with_age(conn, cfg, timedelta(hours=1, minutes=59))
    data = weather.build_weather_data(conn, cfg)
    assert data.fresh is True and data.sun_available is True

    cache_with_age(conn, cfg, timedelta(hours=2, minutes=1))
    data = weather.build_weather_data(conn, cfg)
    assert data.fresh is False  # Anzeige/Gewichtung neutral
    assert data.sun_available is True  # Sonnenzeiten <= 24 h bleiben gültig
    conn.close()


def test_sonnenzeiten_nach_24_stunden_ungueltig(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    cache_with_age(conn, cfg, timedelta(hours=25))
    data = weather.build_weather_data(conn, cfg)
    assert data.fresh is False
    assert data.sun_available is False
    conn.close()


def test_sonnenzeiten_werden_auf_heute_morgen_gebunden(tmp_path):
    from app import db as dbmod

    cfg = cfg_weather(tmp_path)
    conn = dbmod.connect(cfg.db_path)
    dbmod.init_schema(conn)
    # Payload mit zwei Tagen (heute + morgen)
    store.replace_weather_cache(
        conn, weather.location_key(cfg.weather_lat, cfg.weather_lon),
        weather.validate_payload(make_payload(days=2)), utc_now(),
    )
    data = weather.build_weather_data(conn, cfg)
    assert data.sunrise_today is not None and data.sunset_today is not None
    assert data.sunrise_tomorrow is not None and data.sunset_tomorrow is not None
    # Sonnenzeiten sind UTC-aware und geordnet (Aufgang vor Untergang)
    assert data.sunrise_today < data.sunset_today
    conn.close()


def test_build_url_enthält_parameter():
    url = weather.build_url(48.5, 8.8)
    assert url.startswith(weather.API_URL)
    assert "latitude=48.5" in url
    assert "temperature_2m" in url
    assert "sunrise" in url
    assert "forecast_days=2" in url
    assert "timeformat=unixtime" in url