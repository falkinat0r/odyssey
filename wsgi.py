"""Einstiegspunkt für Gunicorn (Produktion/Docker) und lokalen Dev-Start.

Produktion:  gunicorn wsgi:app
Dev:         py wsgi.py   (oder: flask --app wsgi run)
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=app.config.get("PORT", 8080))
