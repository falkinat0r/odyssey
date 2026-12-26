"""Konfiguration der Anwendung.

Alle Werte stammen aus der Umgebung bzw. einer optionalen ``.env``-Datei im
Projektstamm. Es gibt keine fest codierten Geheimnisse: Fehlt ``SECRET_KEY``,
wird ein starker Schlüssel erzeugt und im Datenverzeichnis persistiert.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Hosts, die ohne explizite Konfiguration erlaubt sind (nur Entwicklung).
_DEV_HOSTS = ("localhost", "127.0.0.1", "[::1]", "test")


def load_dotenv(path: Path | None = None) -> None:
    """Minimale ``.env``-Einbindung ohne externe Abhängigkeit.

    Vorhandene Umgebungsvariablen werden nie überschrieben; Kommentare (#)
    und Leerzeilen werden ignoriert.
    """
    env_path = path if path is not None else BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "ja", "on"}


def _env_float(name: str) -> float | None:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        return float(raw.strip().replace(",", "."))
    except ValueError:
        return None


def _resolve_secret_key(db_path: Path) -> tuple[str, bool]:
    """Liefert (schlüssel, neu_erzeugt).

    Reihenfolge: Umgebung -> persistierte Datei im Datenverzeichnis -> neu
    erzeugen. So bleiben Sessions über Neustarts hinweg stabil, ohne dass je
    ein Geheimnis im Repo landet.
    """
    from_env = os.environ.get("SECRET_KEY", "").strip()
    if from_env:
        return from_env, False
    key_file = db_path.parent / ".secret_key"
    try:
        key_file.parent.mkdir(parents=True, exist_ok=True)
        if key_file.is_file():
            stored = key_file.read_text(encoding="utf-8").strip()
            if stored:
                return stored, False
        generated = secrets.token_hex(32)
        key_file.write_text(generated, encoding="utf-8")
        try:
            key_file.chmod(0o600)
        except OSError:
            pass  # z. B. Windows:chmod nicht verfügbar
        return generated, True
    except OSError:
        # Datenverzeichnis nichtbeschreibbar -> flüchtiger Schlüssel, jeden
        # Fall ein nicht fest codiertes Geheimnis.
        return secrets.token_hex(32), True


@dataclass(frozen=True)
class Config:
    secret_key: str
    secret_key_generated: bool
    db_path: Path
    allowed_hosts: tuple[str, ...]
    weather_enabled: bool
    weather_lat: float | None
    weather_lon: float | None
    weather_location_name: str
    port: int

    @property
    def weather_configured(self) -> bool:
        """Wetter nur aktiv, wenn konfiguriert UND freigeschaltet."""
        return (
            self.weather_enabled
            and self.weather_lat is not None
            and self.weather_lon is not None
        )


def load_config() -> Config:
    load_dotenv()

    db_raw = os.environ.get("ODYSSEY_DB", "").strip()
    db_path = Path(db_raw) if db_raw else BASE_DIR / "data" / "odyssey.db"
    if not db_path.is_absolute():
        db_path = (BASE_DIR / db_path).resolve()

    secret_key, generated = _resolve_secret_key(db_path)

    hosts_raw = os.environ.get("ALLOWED_HOSTS", "").strip()
    if hosts_raw:
        allowed_hosts = tuple(h.strip().lower() for h in hosts_raw.split(",") if h.strip())
    else:
        allowed_hosts = _DEV_HOSTS

    lat = _env_float("WEATHER_LAT")
    lon = _env_float("WEATHER_LON")
    if lat is not None and not -90.0 <= lat <= 90.0:
        lat = None
    if lon is not None and not -180.0 <= lon <= 180.0:
        lon = None

    return Config(
        secret_key=secret_key,
        secret_key_generated=generated,
        db_path=db_path,
        allowed_hosts=allowed_hosts,
        weather_enabled=_env_bool("WEATHER_ENABLED", True),
        weather_lat=lat,
        weather_lon=lon,
        weather_location_name=os.environ.get("WEATHER_LOCATION_NAME", "").strip() or "Mössingen",
        port=int(os.environ.get("PORT", "8080") or 8080),
    )


def host_allowed(host_header: str | None, allowed_hosts: tuple[str, ...]) -> bool:
    """Prüft den Host-Allowlist-Eintrag (ohne Portvergleich, Groß-/Kleinschreibung egal).

    Ein Eintrag mit führendem Punkt (z. B. ``.ts.net``) matcht alle Subdomains.
    """
    if not host_header:
        return False
    host = host_header.strip().lower()
    if host.startswith("[") and "] " in host:  # defensiv, sollte nicht vorkommen
        host = host.split("]")[0] + "]"
    if ":" in host and not host.startswith("["):
        host = host.rsplit(":", 1)[0]
    for entry in allowed_hosts:
        entry = entry.lower()
        if entry.startswith("."):
            if host.endswith(entry) or host == entry[1:]:
                return True
        elif host == entry:
            return True
    return False
