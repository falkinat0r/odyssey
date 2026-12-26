"""Flask-CLI-Kommandos: Wetter-Worker und Einzelabruf.

Der Worker läuft im Compose-Verbund als eigener Prozess und holt beim Start
sowie alle 30 Minuten Wetterdaten (Timeout 5 s). Bei Fehlern bleibt der
letzte gültige Stand erhalten – die App bleibt dadurch dauerhaft nutzbar.
"""
from __future__ import annotations

import sys
import time

import click
from flask import current_app
from flask.cli import with_appcontext

from . import db, weather


@with_appcontext
def _fetch_once(fetch_fn=None) -> tuple[bool, str]:
    cfg = current_app.config["ODYSSEY_CONFIG"]
    conn = db.connect(cfg.db_path)
    try:
        return weather.run_fetch(conn, cfg, fetch_fn=fetch_fn)
    finally:
        conn.close()


@click.command("weather-fetch")
@with_appcontext
def weather_fetch() -> None:
    """Einmaliger Wetterabruf (Timer, manuelles Prüfen, Healthchecks).

    Exit-Code: 0 = Erfolg oder „nichts zu tun" (nicht konfiguriert – ein
    gültiger Ruhezustand, kein Fehler); 1 = Abruf wirklich fehlgeschlagen.
    """
    cfg = current_app.config["ODYSSEY_CONFIG"]
    if not cfg.weather_configured:
        click.echo("Wetter nicht konfiguriert oder deaktiviert – keine externen Anfragen.")
        return
    ok, message = _fetch_once()
    click.echo(message)
    if not ok:
        sys.exit(1)


@click.command("weather-worker")
@with_appcontext
def weather_worker() -> None:
    """Dauerlauf: abrufen beim Start, dann alle 30 Minuten.

    Ohne Konfiguration (oder WEATHER_ENABLED=false) bleibt der Worker im
    Ruhezustand und macht KEINE externen Anfragen – er endet nicht, damit
    der Container-Dienst ohne Restart-Schleife bestehen bleibt.
    """
    cfg = current_app.config["ODYSSEY_CONFIG"]
    if not cfg.weather_configured:
        click.echo(
            "Wetter nicht konfiguriert oder deaktiviert – "
            "Worker im Ruhezustand (keine externen Anfragen)."
        )
        while True:
            try:
                time.sleep(weather.REFRESH_INTERVAL_SECONDS)
            except KeyboardInterrupt:
                click.echo("Wetter-Worker beendet.")
                break
        return
    click.echo(
        f"Wetter-Worker startet für {cfg.weather_location_name} "
        f"({cfg.weather_lat}, {cfg.weather_lon}), Intervall {weather.REFRESH_INTERVAL_SECONDS} s."
    )
    while True:
        ok, message = _fetch_once()
        current_app.logger.info("weather-worker: %s", message)
        try:
            time.sleep(weather.REFRESH_INTERVAL_SECONDS)
        except KeyboardInterrupt:
            click.echo("Wetter-Worker beendet.")
            break


def register_cli(app) -> None:
    app.cli.add_command(weather_fetch)
    app.cli.add_command(weather_worker)
