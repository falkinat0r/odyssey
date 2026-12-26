# Deployment (Ziel: Ubuntu-Homelab auf Proxmox PVE)

Zielbild: Ein privater Dienst, erreichbar **nur** über Tailscale
(Gerät im Tailnet oder `tailscale serve`), ohne öffentliche Erreichbarkeit.

Zwei gleichwertige Wege – beide sind auf **einen Befehl** vorbereitet:

- **Variante A: Docker Compose** (empfohlen) – `docker compose up -d --build`,
  ohne jede Konfiguration lauffähig.
- **Variante B: LXC ohne Docker** – `sudo bash deploy/install-lxc.sh`
  (legt Benutzer, Venv, systemd-Units und Timer an).

Alle Schritte werden **vom Betreiber** ausgeführt (siehe Abschnitt am Ende).

## Variante A: Docker Compose (empfohlen)

Voraussetzungen: Docker Engine + Compose-Plugin (Ubuntu 22.04/24.04 oder
LXC mit Docker – dafür im PVE `pct set <CTID> -features nesting=1`).

### 1. Code hinstellen

```bash
git clone https://github.com/falkinat0r/odyssey.git /opt/odyssey
cd /opt/odyssey
```

### 2. Start – ein Befehl, keine Konfiguration nötig

```bash
docker compose up -d --build
docker compose ps            # web + weather-worker, beide "running"/"healthy"
curl -s http://127.0.0.1:8080/healthz
# -> {"quests":36,"status":"ok"}
```

Ohne `.env` gelten sichere Standardwerte (in `compose.yaml` als
Interpolations-Defaults definiert):

- Port-Bindung **nur** `127.0.0.1:8080` (im LAN nicht erreichbar),
- Wetter **ohne** Koordinaten → keine externen Anfragen (App voll nutzbar),
- `SECRET_KEY` wird zur Laufzeit im Daten-Volume erzeugt (`/data/.secret_key`),
- Host-Allowlist enthält `.ts.net` (passt zu `tailscale serve`).

Optionale Anpassung: `.env` im Projektstamm anlegen (Vorlage:
`.env.example`). Docker Compose liest `.env` automatisch und setzt die Werte
per Interpolation in `compose.yaml`. Beispiel für Wetter + eigene Hosts:

```bash
cp .env.example .env
nano .env    # WEATHER_LAT/WEATHER_LON setzen, ALLOWED_HOSTS anpassen
docker compose up -d --build
```

Der Wetter-Worker holt beim Start und alle 30 Minuten; ohne Konfiguration
bleibt er im Ruhezustand (keine externen Anfragen, keine Restart-Schleife).

### 3. Privater Zugriff über Tailscale

Auf dem Host (bzw. im Container-Host, falls Docker dort läuft):

```bash
tailscale serve --bg 8080        # HTTPS-Endpunkt im Tailnet
```

Danach auf dem Handy `https://<host>.<tailnet>.ts.net/` öffnen. Das
Webmanifest macht die App zum Installieren auf dem Startbildschirm tauglich
(PWA-Basics).

### 4. Update

```bash
cd /opt/odyssey
git pull
docker compose build web weather-worker
docker compose up -d            # wird neu erzeugt; Datenvolume bleibt
curl -s http://127.0.0.1:8080/healthz
```

Das Schema wird beim Start idempotent migriert
(`CREATE … IF NOT EXISTS`); bestehende Daten bleiben erhalten.

### 5. Backup / Restore / Rollback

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

### 6. Logs / Fehlersuche

```bash
docker compose logs -f web
docker compose logs -f weather-worker
```

- `400 {"error": "Host nicht erlaubt."}`: der `Host`-Header der Anfrage
  (Host oder IP in der Browser-URL, Port egal) steht nicht in
  `ALLOWED_HOSTS`. Eintrag in `.env` ergänzen, z. B.
  `ALLOWED_HOSTS=localhost,127.0.0.1,.ts.net,192.168.178.50`, dann
  `docker compose up -d` (Container wird mit neuen Variablen neu erzeugt;
  `restart` reicht nicht). Hinweis: Die Prüfung ist ein Host-Header-Gate
  (DNS-Rebinding-Schutz), keine Zugangskontrolle – die App hat kein Login.
- `failed to bind host port 127.0.0.1:8080: address already in use`: auf dem
  Host lauscht schon etwas auf 8080. Finden: `sudo ss -tlnp 'sport = :8080'`.
  Dann entweder den Konflikt-Dienst stoppen oder ODYSSEY auf einen freien
  Port setzen (Container intern bleibt 8080, Healthcheck unberührt):
  `ODYSSEY_HOST_PORT=8081 docker compose up -d` oder in `.env`
  `ODYSSEY_HOST_PORT=8081` eintragen. Danach `tailscale serve --bg 8081`.
- Bind-Adresse ändern (z. B. LAN-Zugriff statt nur Host): in `.env`
  `ODYSSEY_BIND_IP=0.0.0.0` setzen, `docker compose up -d`. **Achtung:**
  ohne Login wäre die App dann im gesamten LAN erreichbar;
  `ALLOWED_HOSTS` ist kein Schutz davor. Empfohlen bleibt 127.0.0.1 +
  `tailscale serve`.
- `500` beim Start: meist eine falsche `.env` (z. B. `ODYSSEY_DB` zeigt auf
  einen nicht beschreibbaren Pfad) – `docker compose logs web` prüfen.
- Wetter bleibt alt: `docker compose logs weather-worker`; ohne
  Netzwerk-Egress zu api.open-meteo.com bleibt der letzte gültige Stand
  erhalten (die App bleibt nutzbar).

## Variante B: LXC-Container (ohne Docker)

Ein nackter Proxmox-LXC (Debian 12/Ubuntu 24.04, unprivileged, 1–2 GB RAM,
8 GB Disk; Nesting dafür nicht nötig). Installation mit **einem** Befehl –
das Skript `deploy/install-lxc.sh` ist idempotent und macht:

1. Systembenutzer `odyssey` anlegen,
2. Verzeichnisse `/opt/odyssey` (Code), `/var/lib/odyssey` (Daten),
   `/etc/odyssey` (Konfiguration),
3. Python-Venv + Abhängigkeiten (Gunicorn zieht mit),
4. `/etc/odyssey/odyssey.env` anlegen (falls nicht vorhanden – wird nie
   überschrieben),
5. systemd-Units installieren (aus `deploy/`):
   - `odyssey-web.service` (Gunicorn, nur 127.0.0.1:8080, gehärtet:
     `ProtectSystem=strict`, `NoNewPrivileges`, `PrivateTmp`),
   - `odyssey-weather.service` + `odyssey-weather.timer` (Einmallauf
     `weather-fetch` alle 30 Minuten; ohne Wetter-Konfiguration Exit 0 =
     gültiger Ruhezustand, kein „failed"-Unit),
6. Ersten Wetterabruf versuchen (best effort).

Ausführung (aus dem Repo-Stamm, als root):

```bash
git clone https://github.com/falkinat0r/odyssey.git /opt/odyssey-src
cd /opt/odyssey-src
sudo bash deploy/install-lxc.sh
```

Danach identisch zu Variante A: `tailscale serve --bg 8080`, Healthcheck
`curl -s http://127.0.0.1:8080/healthz`.

Wetter nachträglich konfigurieren:

```bash
sudoedit /etc/odyssey/odyssey.env   # WEATHER_LAT/WEATHER_LON eintragen
sudo systemctl restart odyssey-web
systemctl start odyssey-weather.service   # erster Abruf sofort
```

Backup: `sqlite3 /var/lib/odyssey/odyssey.db ".backup /pfad/zum/backup.db"`
(bzw. WAL-Checkpoint + Dateikopie) in ein zweites Verzeichnis/Volume.
Das Restore-Verhalten ist durch Tests abgedeckt (identischer Zustand
nach Restore).

## Was ein Agent hier nicht tut

- Kein `docker compose up` auf echtem Homelab, keine PVE-API-Aufrufe,
  kein Tailscale-Konfig-Wechsel – all das braucht die explizite Freigabe
  des Betreibers. Ein Push zum Remote erfolgt nur nach ausdrücklicher
  Freigabe im Gespräch.