"""Wetterintegration: Open-Meteo abrufen, prüfen, cachen.

Wichtig: Der Ziehungspfad macht KEINE API-Aufrufe – gezeichnet wird
ausschließlich aus dem SQLite-Cache (Pflichtenheft „Wetter und Sonne").
Der Abruf läuft als separater Flask-CLI-Worker (``flask weather-worker``)
beim Start und alle 30 Minuten.

Reihenfolge der Frische-Regeln:
- Wetteranzeige/Gewichtung: Daten dürfen höchstens 2 Stunden alt sein,
  sonst neutral gewichten und „Wetter nicht verfügbar" zeigen.
- Sonnenzeiten: höchstens 24 Stunden alt, gleicher Ort, gültig für das
  lokale Datum – sonst Sonnenkarten auslassen und im leeren Pool erklären.

Quellen und Konditionen:
- Dokumentation: https://open-meteo.com/en/docs
- Konditionen:   https://open-meteo.com/en/pricing
- Attribution:   „Wetterdaten von Open-Meteo", CC BY 4.0, eigene
  Verdichtung gekennzeichnet (Siehe templates und README).
"""
from __future__ import annotations

import json
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import db, store
from .engine import SUN_CACHE_TTL, WEATHER_FRESH, WeatherData
from .timeutil import BERLIN, UTC, utc_now

API_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE_LINK = "https://open-meteo.com/"
DOCS_LINK = "https://open-meteo.com/en/docs"
PRICING_LINK = "https://open-meteo.com/en/pricing"
ATTRIBUTION = "Wetterdaten von Open-Meteo"
LICENSE_LABEL = "CC BY 4.0"

FETCH_TIMEOUT_SECONDS = 5
REFRESH_INTERVAL_SECONDS = 30 * 60  # alle 30 Minuten

# Plausibilitätsgrenzen
TEMP_MIN, TEMP_MAX = -60.0, 60.0
PRECIP_MIN, PRECIP_MAX = 0, 100
MIN_HOURLY_POINTS = 24


def location_key(lat: float, lon: float) -> str:
    return f"{lat:.4f},{lon:.4f}"


def build_url(lat: float, lon: float) -> str:
    params = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "hourly": "temperature_2m,precipitation_probability",
            "daily": "sunrise,sunset",
            "timezone": "Europe/Berlin",
            "forecast_days": 2,
            "timeformat": "unixtime",
        }
    )
    return f"{API_URL}?{params}"


def _default_fetch(url: str, timeout: float) -> str:
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
        return response.read().decode("utf-8")


def validate_payload(data: dict) -> dict | None:
    """Vollständige Zeitreihen und plausible Werte prüfen; None bei Fehler.

    Normalisiert auf: {"hourly": [[unix, temp|None, precip|None], …],
                      "daily": [[unix, sunrise_unix, sunset_unix], …]}
    """
    try:
        hourly = data["hourly"]
        daily = data["daily"]
        times = [int(t) for t in hourly["time"]]
        temps = hourly["temperature_2m"]
        precips = hourly["precipitation_probability"]
        if len(times) != len(temps) or len(times) != len(precips):
            return None
        if len(times) < MIN_HOURLY_POINTS:
            return None
        normalized_hourly: list[list] = []
        for timestamp, temp, precip in zip(times, temps, precips):
            if temp is not None:
                temp_f = float(temp)
                if not TEMP_MIN <= temp_f <= TEMP_MAX:
                    return None
                temp = temp_f
            if precip is not None:
                precip_f = float(precip)
                if not PRECIP_MIN <= precip_f <= PRECIP_MAX:
                    return None
                precip = int(round(precip_f))
            normalized_hourly.append([timestamp, temp, precip])

        day_times = [int(t) for t in daily["time"]]
        sunrises = daily["sunrise"]
        sunsets = daily["sunset"]
        if len(day_times) != len(sunrises) or len(day_times) != len(sunsets):
            return None
        if not day_times:
            return None
        normalized_daily: list[list[int]] = []
        for timestamp, sunrise, sunset in zip(day_times, sunrises, sunsets):
            if sunrise is None or sunset is None:
                return None
            sunrise_i, sunset_i = int(sunrise), int(sunset)
            if sunrise_i <= 0 or sunset_i <= 0 or sunrise_i >= sunset_i:
                return None
            normalized_daily.append([timestamp, sunrise_i, sunset_i])

        return {"hourly": normalized_hourly, "daily": normalized_daily}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def run_fetch(conn: sqlite3.Connection, cfg, fetch_fn=None) -> tuple[bool, str]:
    """Einmaliger Abruf: laden, prüfen, Cache atomar ersetzen.

    ``fetch_fn(url, timeout) -> str`` ist injizierbar (Tests nutzen Fixtures,
    keine Mocks im Produktivpfad).
    """
    if not cfg.weather_configured:
        return False, "Wetter nicht konfiguriert – keine externen Anfragen."
    fetch_fn = fetch_fn or _default_fetch
    key = location_key(cfg.weather_lat, cfg.weather_lon)
    url = build_url(cfg.weather_lat, cfg.weather_lon)
    try:
        raw = fetch_fn(url, FETCH_TIMEOUT_SECONDS)
    except Exception as exc:  # Netzwerk, Timeout, DNS …
        return False, f"Wetterabruf fehlgeschlagen: {exc.__class__.__name__}"
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False, "Wetterantwort ist kein gültiges JSON."
    if not isinstance(data, dict):
        return False, "Wetterantwort ist kein gültiges JSON-Objekt."
    normalized = validate_payload(data)
    if normalized is None:
        return False, "Wetterantwort unvollständig oder unplausible Werte."
    store.replace_weather_cache(conn, key, normalized, utc_now())
    return True, "Wetter aktualisiert."


def build_weather_data(conn: sqlite3.Connection, cfg) -> WeatherData | None:
    """Cache → WeatherData für die Engine (ohne jeden API-Call).

    None, wenn nicht konfiguriert oder kein (passender) Cache existiert –
    „fremder Standort" (anderer location_key) wird bewusst ignoriert.
    """
    if not cfg.weather_configured:
        return None
    cached = store.get_weather_cache(conn, location_key(cfg.weather_lat, cfg.weather_lon))
    if cached is None:
        return None
    payload, fetched_at = cached
    now = utc_now()
    fresh = (now - fetched_at) <= WEATHER_FRESH
    sun_fresh = (now - fetched_at) <= SUN_CACHE_TTL

    hourly: tuple[tuple[datetime, float | None, int | None], ...] = tuple(
        (datetime.fromtimestamp(int(point[0]), UTC), point[1], point[2])
        for point in payload["hourly"]
    )

    today = now.astimezone(BERLIN).date()
    tomorrow = today + timedelta(days=1)
    sunrise_today = sunset_today = sunrise_tomorrow = sunset_tomorrow = None
    for day_unix, sunrise_unix, sunset_unix in payload["daily"]:
        local_date = datetime.fromtimestamp(int(day_unix), BERLIN).date()
        sunrise_dt = datetime.fromtimestamp(int(sunrise_unix), UTC)
        sunset_dt = datetime.fromtimestamp(int(sunset_unix), UTC)
        if local_date == today:
            sunrise_today, sunset_today = sunrise_dt, sunset_dt
        elif local_date == tomorrow:
            sunrise_tomorrow, sunset_tomorrow = sunrise_dt, sunset_dt

    sun_available = sun_fresh and sunrise_today is not None and sunset_today is not None
    return WeatherData(
        fresh=fresh,
        hourly=hourly,
        sunrise_today=sunrise_today,
        sunset_today=sunset_today,
        sunrise_tomorrow=sunrise_tomorrow,
        sunset_tomorrow=sunset_tomorrow,
        sun_available=sun_available,
    )
