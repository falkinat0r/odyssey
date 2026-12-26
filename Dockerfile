# ODYSSEY – Produktion-Image (Ziel: Ubuntu-Homelab, unprivilegierter Betrieb)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/odyssey

# Abhängigkeiten zuerst (Cache-Effizienz bei Code-Änderungen)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# App-Code, Einstiegspunkt und Seed-Katalog
COPY app ./app
COPY wsgi.py quests.csv ./

# Unprivilegierter Benutzer; Datenverzeichnis gehört ihm
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin odyssey \
    && mkdir -p /data \
    && chown odyssey:odyssey /data

USER odyssey

# Container-interner Port; Bindung erfolgt in compose.yaml nur auf 127.0.0.1
ENV ODYSSEY_DB=/data/odyssey.db \
    PORT=8080
EXPOSE 8080

# Healthcheck über den eigenen Endpunkt (kein curl im Slim-Image nötig)
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,sys; r=urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4); sys.exit(0 if r.status==200 else 1)"

# Gunicorn: wenige Worker genügen für Single-User; SQLite(WAL) serialisiert
# Writer über busy_timeout. Threads glätten kurze Wartezeiten.
CMD ["gunicorn", "--bind", "0.0.0.0:8080", \
     "--workers", "2", "--threads", "4", \
     "--timeout", "30", "--graceful-timeout", "15", \
     "--access-logfile", "-", "--error-logfile", "-", \
     "wsgi:app"]