# Deployment (Ziel: Ubuntu-Homelab auf Proxmox PVE)

Zielbild: Ein privater Dienst, erreichbar **nur** über Tailscale
(Gerät im Tailnet oder `tailscale serve`), ohne öffentliche Erreichbarkeit,
ohne Änderungen an echter Homelab-Infrastruktur durch Agenten – alle
Schritte werden **vom Betreiber** ausgeführt.

## Variante A: Docker Compose (empfohlen)

Voraussetzungen auf dem PVE-Host (oder einer VM/dem LXC): Docker Engine +
Compose-Plugin, Ubuntu 22.04/24.04.

### 1. Code hinstellen

```bash
# z. B. per git pull aus dem Repo (kein Push durch Agenten erfolgt)
cd /opt/odyssey
```

### 2. Konfiguration

```bash
cp .env.example .env
nano .env
```

Mindestens prüfen:

- `ALLOWED_HOSTS`: die Hosts eintragen, die tatsächlich verwendet werden,
  z. B. `localhost,127.0.0.1,odyssey.falk-pve.ts.net` (der Eintrag
  `.ts.net` matcht alle Tailscale-Subdomains).
- `WEATHER_ENABLED` + `WEATHER_LAT`/`WEATHER_LON`: leer lassen bzw. auf
  `false`, wenn ohne Wetter betrieben werden soll (voll funktionsfähig,
  keine externen Anfragen).

### 3. Start

```bash
docker compose up -d --build
docker compose ps          # web + weather-worker, beide "running"/"healthy"
curl -s http://127.0.0.1:8080/healthz
# -> {"quests":36,"status":"ok"}
```

Der Web-Dienst bindet **nur an 127.0.0.1:8080** – er ist im LAN nicht
erreichbar. Der Wetter-Worker holt beim Start und alle 30 Minuten; ohne
Konfiguration bleibt er im Ruhezustand (keine externen Anfragen).

### 4. Privater Zugriff über Tailscale

Auf dem Host:

```bash
tailscale serve --bg 8080        # HTTPS-Endpunkt im Tailnet
```

Danach auf dem Handy `https://<host>.<tailnet>.ts.net/` öffnen. Das
Webmanifest macht die App zum Installieren auf dem Startbildschirm tauglich
(PWA-Basics).

### 5. Update

```bash
cd /opt/odyssey
git pull                                  # oder neue Release-Kopie
docker compose build web weather-worker
docker compose up -d                       # wird neu erzeugt; Datenvolume bleibt
curl -s http://127.0.0.1:8080/healthz
```

Das Schema wird beim Start idempotent migriert
(`CREATE … IF NOT EXISTS`); bestehende Daten bleiben erhalten.

### 6. Backup / Restore / Rollback

Einziger Zustand ist die SQLite-Datei im Volume `odyssey-data`:

```bash
# Backup (sauberster Weg: App angehalten; mit WAL-Checkpoint gelingt auch
# eine Kopie im laufenden Betrieb):
docker compose exec web python -c "import sqlite3; sqlite3.connect('/data/odyssey.db').execute('PRAGMA wal_checkpoint(TRUNCATE)')"
docker run --rm -v odyssey_odyssey-data:/data -v $(pwd):/backup alpine \
  cp /data/odyssey.db /backup/odyssey-$(date +%F).db

# Restore in leeres Volume:
docker run --rm -v odyssey_odyssey-data:/data -v $(pwd):/backup alpine \
  cp /backup/odyssey-2026-01-01.db /data/odyssey.db
docker compose restart

# Rollback (Image): alten Commit/Tag auschecken, neu bauen, up -d.
```

Verifizierung nach einem Restore: `/history` und `/progress` müssen dieselben
Einträge wie vor dem Backup zeigen (durch automatisierten Test abgedeckt:
Backup-Datei → leeres Volume → identischer Zustand).

### 7. Logs / Fehlersuche

```bash
docker compose logs -f web
docker compose logs -f weather-worker
```

- `500` beim Start: meist eine falsche `.env` (z. B. `ODYSSEY_DB` zeigt auf
  einen nicht beschreibbaren Pfad) – `docker compose logs web` prüfen.
- Wetter bleibt alt: `docker compose logs weather-worker`; ohne
  Netzwerk-Egress zu api.open-meteo.com bleibt der letzte gültige Stand
  erhalten (die App bleibt nutzbar).

## Variante B: LXC-Container (ohne Docker)

Wenn ein nackter Proxmox-LXC statt Docker bevorzugt wird:

1. **CT anlegen** (Debian 12/Ubuntu 24.04, unprivileged, 1–2 GB RAM,
   8 GB Disk; **Nesting dafür nicht nötig**).
2. Im CT: Python 3.12+, `python3 -m venv /opt/odyssey/.venv`,
   `pip install -r requirements.txt` (Gunicorn zieht mit).
3. Systemd-Unit `/etc/systemd/system/odyssey.service`:

   ```ini
   [Unit]
   Description=ODYSSEY Sidequest-Generator
   After=network-online.target

   [Service]
   User=odyssey
   Group=odyssey
   WorkingDirectory=/opt/odyssey
   Environment=ODYSSEY_DB=/var/lib/odyssey/odyssey.db
   EnvironmentFile=/etc/odyssey/odyssey.env
   ExecStart=/opt/odyssey/.venv/bin/gunicorn --bind 127.0.0.1:8080 \
     --workers 2 --threads 4 --timeout 30 wsgi:app
   Restart=on-failure

   [Install]
   WantedBy=multi-user.target
   ```

4. Wetter-Worker als Timer/Service analog (`ExecStart=… flask --app wsgi
   weather-worker`) oder als zweiten Gunicorn-Prozess entfallen lassen und
   stattdessen einen Cron-Job alle 30 Minuten `flask --app wsgi
   weather-fetch` laufen lassen.
5. Reverse-Proxy (Caddy/nginx) oder `tailscale serve` auf 127.0.0.1:8080.
6. Backup: `sqlite3 /var/lib/odyssey/odyssey.db ".backup …"` (bzw.
   WAL-Checkpoint + Dateikopie) in ein zweites Verzeichnis/Volume.

## Was ein Agent hier nicht tut

- Kein `docker compose up` auf echtem Homelab, keine PVE-API-Aufrufe,
  kein Tailscale-Konfig-Wechsel, kein Push – all das braucht die explizite
  Freigabe des Betreibers.