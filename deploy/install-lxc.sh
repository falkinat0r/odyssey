#!/usr/bin/env bash
# ODYSSEY – Installation in einem Debian/Ubuntu-LXC-Container (oder jeder VM)
# ohne Docker. Einmalig als root ausführen, aus dem Repo-Stamm heraus:
#
#   git clone https://github.com/falkinat0r/odyssey.git /opt/odyssey-src
#   cd /opt/odyssey-src && sudo bash deploy/install-lxc.sh
#
# Idempotent: erneut ausführen ist erlaubt (Konfiguration wird NIE
# überschrieben, Daten bleiben erhalten). Was gemacht wird:
#   1. Systembenutzer "odyssey" anlegen
#   2. Verzeichnisse: /opt/odyssey (Code), /var/lib/odyssey (Daten),
#      /etc/odyssey (Konfiguration)
#   3. Python-3.12+-Venv unter /opt/odyssey/.venv, Abhängigkeiten installieren
#   4. /etc/odyssey/odyssey.env anlegen (falls nicht vorhanden)
#   5. systemd-Units installieren, odyssey-web aktivieren+starten,
#      odyssey-weather.timer aktivieren (alle 30 Minuten)
#   6. Ersten Wetterabruf versuchen (fehlschlagend – App läuft auch ohne)
set -euo pipefail

# --- Pfade (anpassbar über Umgebungsvariablen) ------------------------------
APP_DIR="${ODYSSEY_APP_DIR:-/opt/odyssey}"
DATA_DIR="${ODYSSEY_DATA_DIR:-/var/lib/odyssey}"
CONF_DIR="${ODYSSEY_CONF_DIR:-/etc/odyssey}"
USER_NAME="odyssey"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$(dirname "$SCRIPT_DIR")"   # Repo-Stamm (enthält app/, wsgi.py, …)

log()  { printf '==> %s\n' "$*"; }
fail() { printf 'FEHLER: %s\n' "$*" >&2; exit 1; }

# --- 0. Voraussetzungen ------------------------------------------------------
[ "$(id -u)" -eq 0 ] || fail "bitte als root ausführen (sudo bash deploy/install-lxc.sh)"

PYTHON_BIN=""
for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        version="$("$candidate" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
        major="${version%%.*}"; minor="${version##*.}"
        if [ "$major" -ge 3 ] && { [ "$minor" -ge 12 ] || [ "$major" -gt 3 ]; }; then
            PYTHON_BIN="$candidate"
            break
        fi
        # 3.11 wird akzeptiert (getestet ist 3.12+); nur 3.10 und älter ablehnen.
        if [ "$major" -eq 3 ] && [ "$minor" -ge 11 ]; then
            PYTHON_BIN="$candidate"
            break
        fi
    fi
done
[ -n "$PYTHON_BIN" ] || fail "Python 3.11+ benötigt (gefunden: $(python3 --version 2>/dev/null || echo 'kein python3')). Ubuntu 24.04/Debian 12+ bringen das mit."
log "Python: $PYTHON_BIN ($("$PYTHON_BIN" --version))"

if ! "$PYTHON_BIN" -m venv --help >/dev/null 2>&1; then
    fail "venv-Modul fehlt. Unter Debian/Ubuntu: apt-get install -y python3-venv"
fi

# --- 1. Benutzer und Verzeichnisse -------------------------------------------
if ! id -u "$USER_NAME" >/dev/null 2>&1; then
    log "Benutzer $USER_NAME anlegen"
    useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$USER_NAME"
fi

mkdir -p "$APP_DIR" "$DATA_DIR" "$CONF_DIR"
chown "$USER_NAME:$USER_NAME" "$DATA_DIR"
chmod 750 "$DATA_DIR"

# --- 2. Code nach /opt/odyssey ------------------------------------------------
log "Code kopieren: $SRC_DIR -> $APP_DIR"
for item in app wsgi.py quests.csv requirements.txt; do
    [ -e "$SRC_DIR/$item" ] || fail "$SRC_DIR/$item fehlt – Skript aus dem Repo-Stamm ausführen?"
    cp -a "$SRC_DIR/$item" "$APP_DIR/"
done
chown -R root:root "$APP_DIR"
chmod 755 "$APP_DIR"

# --- 3. Virtuelle Umgebung + Abhängigkeiten ---------------------------------
if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    log "Venv anlegen: $APP_DIR/.venv"
    "$PYTHON_BIN" -m venv "$APP_DIR/.venv"
fi
log "Abhängigkeiten installieren (requirements.txt)"
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"
chown -R root:root "$APP_DIR/.venv"
chmod -R go-w "$APP_DIR/.venv"

# --- 4. Konfiguration --------------------------------------------------------
ENV_FILE="$CONF_DIR/odyssey.env"
if [ ! -f "$ENV_FILE" ]; then
    log "Konfiguration anlegen: $ENV_FILE (vorhandene Werte bitte dort pflegen)"
    install -m 640 -o root -g "$USER_NAME" "$SCRIPT_DIR/odyssey.env" "$ENV_FILE"
else
    log "Konfiguration vorhanden – wird NICHT überschrieben: $ENV_FILE"
fi

# --- 5. systemd-Units ---------------------------------------------------------
log "systemd-Units installieren"
install -m 644 "$SCRIPT_DIR/odyssey-web.service"     /etc/systemd/system/odyssey-web.service
install -m 644 "$SCRIPT_DIR/odyssey-weather.service" /etc/systemd/system/odyssey-weather.service
install -m 644 "$SCRIPT_DIR/odyssey-weather.timer"   /etc/systemd/system/odyssey-weather.timer
systemctl daemon-reload

systemctl enable --now odyssey-web.service
systemctl enable --now odyssey-weather.timer

# --- 6. Erster Wetterabruf (best effort) -------------------------------------
log "Ersten Wetterabruf versuchen (Fehlschlag ist unkritisch) …"
systemctl start odyssey-weather.service || \
    log "Wetterabruf fehlgeschlagen (z. B. nicht konfiguriert) – die App läuft ohne Wetter weiter."

# --- Fertig --------------------------------------------------------------------
log "Installation abgeschlossen."
cat <<EOF

  Prüfen:
    systemctl status odyssey-web odyssey-weather.timer
    curl -s http://127.0.0.1:8080/healthz        # -> {"quests":36,"status":"ok"}
    journalctl -u odyssey-web -f                  # Logs

  Privater Zugriff (auf dem PVE-Host bzw. im Tailnet):
    tailscale serve --bg 8080
    -> https://<ct-name>.<tailnet>.ts.net/  auf dem Handy öffnen

  Konfiguration pflegen:
    sudoedit $ENV_FILE && sudo systemctl restart odyssey-web

  Details: docs/DEPLOYMENT.md (Variante B)
EOF