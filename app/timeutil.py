"""Zeit-Helfer.

Intern wird ausschließlich UTC (aware) gerechnet und gespeichert; die
Anzeige und die Tageszeit-Fenster erfolgen in Europe/Berlin.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
UTC = timezone.utc

# Sperrfristen (Pflichtenheft): erledigt 30 Tage, übersprungen/abgebrochen 24 h.
COOLDOWN_DONE = timedelta(days=30)
COOLDOWN_SKIP = timedelta(hours=24)

# Sitzung: nach 30 Minuten ohne Ziehung beginnt eine neue Sitzung.
SESSION_IDLE = timedelta(minutes=30)


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat(timespec="seconds")


def parse_utc(value: str) -> datetime:
    """Parst einen in UTC gespeicherten Zeitstempel (ISO-8601, awareness-erhalten)."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def to_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC)


def to_local(dt: datetime) -> datetime:
    return dt.astimezone(BERLIN)


def fmt_date_local(dt_utc: str, fmt: str = "%d.%m.%Y") -> str:
    """UTC-Zeitstempel (ISO-String) -> lokal formatiertes Datum."""
    return to_local(parse_utc(dt_utc)).strftime(fmt)


def fmt_datetime_local(dt_utc: str) -> str:
    return to_local(parse_utc(dt_utc)).strftime("%d.%m.%Y %H:%M")


def fmt_time_local(dt_utc: str) -> str:
    return to_local(parse_utc(dt_utc)).strftime("%H:%M")
