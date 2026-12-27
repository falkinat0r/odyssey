"""Views (Darstellungsschicht): Routen, CSRF, Idempotenz und State-Rendering.

Alle POST-Endpunkte tragen:
- ein CSRF-Token (Header ``X-CSRF-Token`` oder Formularfeld),
- eine eindeutige ``action_id`` (Wiederverwendung bei Retries -> Idempotenz),
- eine Zustandsprüfung (Statusübergänge atomar über SQL-Bedingungen).

Antworten: Für Fetch-Aufrufe JSON (State), für Formulare (No-JS-Fallback)
Redirect auf die Startseite – der Serverstand ist immer maßgeblich.
"""
from __future__ import annotations

import json
import random
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from . import csvio, db as dbmod, engine, gamification, store, weather
from .config import Config
from .timeutil import BERLIN, fmt_datetime_local, utc_now

bp = Blueprint("odyssey", __name__)

_MODE_LABELS = {
    "kurz": "Kurz (bis 2 h)",
    "abenteuer": "Abenteuer (bis 4 h)",
    "tagesausflug": "Tagesausflug (bis 12 h)",
}


# ---------------------------------------------------------------------------
# Infrastruktur-Helfer
# ---------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    if "db" not in g:
        cfg: Config = current_app.config["ODYSSEY_CONFIG"]
        g.db = dbmod.connect(cfg.db_path)
    return g.db


def get_config() -> Config:
    return current_app.config["ODYSSEY_CONFIG"]


def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def filters_label(filters: dict) -> str:
    """Deutsche Kurzbeschreibung der aktiven Filter (Neues-Modell ab V0.1.1)."""
    parts: list[str] = []
    if filters.get("exclusive"):
        parts.append(
            "nur " + _MODE_LABELS.get(filters.get("mode", "kurz"), "Kurz").lower()
        )
    if filters.get("max_minutes"):
        parts.append(f"bis {filters['max_minutes']} Min")
    if filters.get("budget") is not None:
        parts.append(f"bis {filters['budget']} €")
    if filters.get("ort") == "drinnen":
        parts.append("drinnen")
    elif filters.get("ort") == "draussen":
        parts.append("draußen")
    return ", ".join(parts) if parts else "keine Filter"


def _format_dauer(minuten: int) -> str:
    """Deutsche Dauer-Anzeige für den Kennzahlen-Block, z. B. „9 h 30 min“."""
    stunden, rest = divmod(minuten, 60)
    if stunden and rest:
        return f"{stunden} h {rest} min"
    if stunden:
        return f"{stunden} h"
    return f"{rest} min"


def _request_payload() -> dict:
    """JSON-Body oder Formulardaten als Dict (für POST-Handler)."""
    if request.is_json:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400, description="Ungültiger JSON-Body.")
        return data
    return request.form.to_dict()


def _require_csrf() -> None:
    token = request.headers.get("X-CSRF-Token")
    if not token:
        payload = _request_payload() if (request.form or request.is_json) else {}
        token = payload.get("csrf_token")
    if not token or token != session.get("csrf_token"):
        abort(403, description="CSRF-Token fehlt oder ist ungültig.")


def _require_action_id() -> str:
    payload = _request_payload()
    action_id = str(payload.get("action_id") or "").strip()
    if not action_id or len(action_id) > 128 or not all(c.isalnum() or c in "-_" for c in action_id):
        abort(400, description="action_id fehlt oder ist ungültig.")
    return action_id


def _wants_json() -> bool:
    """Nur echte JSON-Abrufe als solche erkennen.

    BUG-007: Ein browserübliches Accept (``text/html, …, */*;q=0.8``) würde
    über den Wildcard sonst JEDES Formular-POST als JSON klassifizieren –
    der No-JS-Pfad hätte dann rohes JSON statt Redirect+Flash erhalten.
    Maßgeblich ist daher der explizite Vorrang von application/json
    gegenüber text/html (Fetch-Clients senden beides explizit).
    """
    if request.headers.get("X-Requested-With") == "fetch":
        return True
    if request.is_json:
        return True
    accept = request.accept_mimetypes
    return accept["application/json"] > accept["text/html"] and accept["application/json"] > 0


def _stash_pending(payload: dict) -> None:
    """Zwischenzustände für den nächsten Seitenaufruf sichern.

    Gilt für BEIDE Antwortpfade (JSON und Formular/Redirect): sonstgingen
    Empty-State und Abschlussbestätigung beim anschließenden Reload verloren
    (der Reload ist ein normales GET, die Session trägt den Zustand).
    - ``pending_empty``/``pending_confirmation`` bleiben bis zur nächsten
      Nutzeraktion bestehen (Reload-sicher),
    - ``pending_message``/``pending_undo_hide`` sind einmalig.
    """
    if payload.get("confirmation"):
        session["pending_confirmation"] = payload["confirmation"]
    if payload.get("empty_pool") and not payload.get("run"):
        # Nur ohne offene Karte: mit offener Karte bleibt die Erklärung
        # vorübergehend (empty-hint unter der Karte).
        session["pending_empty"] = payload["empty_pool"]
    if payload.get("message"):
        session["pending_message"] = payload["message"]
    if payload.get("undo_hide"):
        session["pending_undo_hide"] = payload["undo_hide"]


def _respond(payload: dict, status: int = 200):
    """JSON für Fetch, Redirect für Formulare (No-JS-Pfad)."""
    _stash_pending(payload)
    if _wants_json():
        return jsonify(payload), status
    return redirect(url_for("odyssey.index"))


class _Conflict(Exception):
    """Interner Signalisierungsfehler für abgelaufene Zustandsübergänge."""


# ---------------------------------------------------------------------------
# State-Aufbau (eine Wahrheit für SSR, /state und POST-Antworten)
# ---------------------------------------------------------------------------

def _run_view(run: sqlite3.Row) -> dict:
    snapshot = json.loads(run["snapshot"])
    context = json.loads(run["context"]) if run["context"] else {}
    quest = dict(snapshot)
    quest["ort_label"] = "Draußen" if snapshot["ort"] == "draussen" else "Drinnen"
    quest["euro_label"] = "kostenlos" if int(snapshot["euro"]) == 0 else f"ca. {snapshot['euro']} €"
    started_label = fmt_datetime_local(run["started_at"]) if run["started_at"] else None
    elapsed_minutes = None
    if run["started_at"]:
        started = datetime.fromisoformat(run["started_at"])
        elapsed_minutes = max(0, int((utc_now() - started).total_seconds() // 60))
    return {
        "id": run["id"],
        "status": run["status"],
        "ordinal": run["ordinal"],
        "quest": quest,
        "weather_line": context.get("weather_line"),
        "sun_event_label": context.get("sun_event_label"),
        "daylight_note": bool(context.get("daylight_note")),
        "created_at": run["created_at"],
        "started_at": run["started_at"],
        "started_label": started_label,
        "elapsed_minutes": elapsed_minutes,
    }


# Einmalige „Lockererungen“ für den leeren Pool (V0.1.1): gelöst NUR für
# diese eine Ziehung, niemals dauerhaft gespeichert (Pflichtenheft: Filter
# werden nie ohne explizite Nutzeraktion gelockert).
RELAX_LABELS = {
    "zeit": "Länger ziehen: bis 720 Minuten erlauben",
    "budget": "Ohne Budgetgrenze ziehen",
    "drinnen": "Nur Drinnen-Karten ziehen",
    "draussen": "Nur Draußen-Karten ziehen",
}
RELAX_KEYS = frozenset(RELAX_LABELS) | {"pausen"}


def _relax_options(filters: dict, blocked: set[str]) -> list[dict]:
    """Welche einmaligen Lockerungen ergeben aktuell einen Sinn?

    Nur Optionen, die die aktiven Filter wirklich erweitern; nach einer
    erfolglosen Lockerung fehlen die bereits probierten von selbst aus.
    Die Cooldown-Lockerung bleibt dem bestehenden „Trotzdem ziehen“-Pfad
    (ignore_cooldowns) vorbehalten – kein doppelter Button.
    """
    options: list[dict] = []
    if not filters.get("exclusive") and (filters.get("max_minutes") or 0) < 720:
        options.append({"key": "zeit", "label": RELAX_LABELS["zeit"]})
    if filters.get("budget") is not None:
        options.append({"key": "budget", "label": RELAX_LABELS["budget"]})
    if filters.get("ort") != "drinnen":
        options.append({"key": "drinnen", "label": RELAX_LABELS["drinnen"]})
    if filters.get("ort") != "draussen":
        options.append({"key": "draussen", "label": RELAX_LABELS["draussen"]})
    return options


def _build_empty_pool(result: engine.EngineResult, filters: dict) -> dict:
    blocked = set(result.blocked_by)
    parts: list[str] = []
    if "cooldown" in blocked:
        parts.append("Mindestens eine passende Quest ist noch gesperrt.")
    if "filter" in blocked:
        parts.append("Keine Quest passt zu Zeit, Budget oder Ort.")
    if "sun" in blocked:
        parts.append("Sonnenaufgangs- und Sonnenuntergangs-Karten gibt es nur kurz vor ihrem Ereignis – gerade passt keins.")
    if "daylight" in blocked:
        parts.append("Aktuell keine Outdoor-Tageskarte im Tageslicht.")
    if "zeit" in blocked:
        parts.append("Für die aktuelle Tageszeit passt keine Quest ins Angebot.")
    if not parts:
        parts.append("Keine passende Quest gefunden.")
    return {
        "message": " ".join(parts),
        "next_free": fmt_datetime_local(result.next_free.isoformat()) if result.next_free else None,
        "ignore_allowed": "cooldown" in blocked,
        "special_excluded": result.special_excluded,
        "relax_options": _relax_options(filters, blocked),
    }


def build_state(conn: sqlite3.Connection, consume_flash: bool = False) -> dict:
    open_run = store.get_open_run(conn)
    filters = store.get_settings(conn)
    progress = gamification.level_info(store.total_xp(conn))
    # Live-Trefferzahl mit DENSELBEN Filtern wie die Ziehung (eine Quelle:
    # engine.count_available). Rein lesend, keine Nebeneffekte.
    available_count = engine.count_available(
        _active_quests(conn),
        now=utc_now(),
        filters=engine.Filters(**filters),
        decisions=_decisions(conn),
        weather=weather.build_weather_data(conn, get_config()),
    )
    state: dict = {
        "view": "idle",
        "run": None,
        "filters": filters,
        "progress": progress,
        "available_count": available_count,
        "empty_pool": None,
        "confirmation": None,
        "message": None,
        "undo_hide": None,
    }
    if open_run is not None:
        state["view"] = "started" if open_run["status"] == "started" else "offered"
        state["run"] = _run_view(open_run)

    # Session-Slots: once-queries for messages/re-display, persistent
    # until action for empty state and completion confirmation. With an open
    # card, the card takes precedence (persistent views only when idle).
    consume = consume_flash
    confirmation = session.get("pending_confirmation")
    empty_pool = session.get("pending_empty")
    if consume:
        message = session.pop("pending_message", None)
        undo_hide = session.pop("pending_undo_hide", None)
    else:
        message = session.get("pending_message")
        undo_hide = session.get("pending_undo_hide")
    if confirmation is not None and open_run is None:
        state["view"] = "confirmed"
        state["confirmation"] = confirmation
    elif empty_pool is not None and open_run is None:
        state["view"] = "empty"
        state["empty_pool"] = empty_pool
    if message:
        state["message"] = message
    if undo_hide:
        state["undo_hide"] = undo_hide
    return state


def _active_quests(conn: sqlite3.Connection) -> list[engine.QuestRow]:
    return [engine.QuestRow.from_db_row(row) for row in store.fetch_quests(conn, only_active=True)]


def _decisions(conn: sqlite3.Connection) -> dict[str, engine.Decision]:
    return {
        quest_id: engine.Decision(status=status, decided_at=at)
        for quest_id, (status, at) in store.decisions_latest(conn).items()
    }


def _build_context(result: engine.EngineResult, cfg: Config, quest: engine.QuestRow) -> dict:
    """Friert die Anzeigedaten der Karte zum Ziehungszeitpunkt ein."""
    context: dict = {"daylight_note": result.daylight_note, "weight": result.weight}
    if quest.ort == "draussen":
        if result.max_precip is not None:
            # Für den Erfolg „Regenritter“ (V0.2): Regenrisiko strukturiert
            # einfrieren – ein späterer Wetterwechsel ändert die Karte nie.
            context["max_precip"] = result.max_precip
        if result.weather_note:
            line = "Wetter nicht verfügbar"
            if result.daylight_note:
                line += " · Tageslicht selbst prüfen"
        else:
            parts: list[str] = []
            if result.start_temp is not None:
                parts.append(f"{result.start_temp:.0f} °C")
            if result.max_precip is not None:
                parts.append(f"Regenrisiko {result.max_precip} %")
            line = f"{cfg.weather_location_name}: " + (" · ".join(parts) if parts else "keine Angabe")
        context["weather_line"] = line
    if result.sun_event is not None:
        kind = "Sonnenaufgang" if quest.zeit == "sunrise" else "Sonnenuntergang"
        context["sun_event_label"] = f"{kind} {result.sun_event.strftime('%H:%M')} Uhr"
    return context


def _weather_context(conn: sqlite3.Connection) -> dict | None:
    """Kontextzeile für die Startseite – ausschließlich echte Cache-Daten.

    None, wenn Wetter nicht konfiguriert oder der Cache nicht frisch ist:
    dann gibt es keine Zeile (keine erfundenen Werte). Angezeigt werden
    nur: Ort, Temperatur am nächsten Stundenpunkt, Regenrisiko (Maximum
    der nächsten 6 Stunden) und Sonnenauf-/untergang heute.
    """
    cfg = get_config()
    data = weather.build_weather_data(conn, cfg)
    if data is None or not data.fresh:
        return None
    now = utc_now()
    context: dict = {"location": cfg.weather_location_name}
    if data.hourly:
        nearest = min(data.hourly, key=lambda point: abs((point[0] - now).total_seconds()))
        if nearest[1] is not None:
            context["temp"] = round(nearest[1])
        upcoming = [
            point
            for point in data.hourly
            if now <= point[0] <= now + timedelta(hours=6)
        ]
        probs = [point[2] for point in upcoming if point[2] is not None]
        if probs:
            context["precip"] = max(probs)
    if data.sun_available:
        if data.sunrise_today is not None:
            context["sunrise"] = data.sunrise_today.astimezone(BERLIN).strftime("%H:%M")
        if data.sunset_today is not None:
            context["sunset"] = data.sunset_today.astimezone(BERLIN).strftime("%H:%M")
    return context


# ---------------------------------------------------------------------------
# Startseite und State
# ---------------------------------------------------------------------------

@bp.get("/")
def index():
    conn = get_db()
    state = build_state(conn, consume_flash=True)
    return render_template(
        "index.html",
        state=state,
        progress=state["progress"],
        weather_context=_weather_context(conn),
        action_id=uuid.uuid4().hex,
        settings_action_id=uuid.uuid4().hex,
    )


@bp.get("/state")
def state_route():
    conn = get_db()
    return jsonify(build_state(conn, consume_flash=False))


@bp.post("/filter-count")
def filter_count():
    """Live-Trefferzahl zu (geändernten) Filtern – rein lesend.

    Nutzt dieselbe Auswahllogik wie ``/draw`` (engine.count_available),
    erzeugt aber keinen Run, keine Historie und keinen Zufallsverbrauch.
    Ohne Filterangaben zählt die Route mit den aktuell gespeicherten
    Filtern; sonst mit den übergebenen Werten (Validierung wie /settings).
    """
    _require_csrf()
    conn = get_db()
    payload_in = _request_payload()
    field_names = ("mode", "max_minutes", "budget", "ort", "exclusive")
    fields = {key: payload_in[key] for key in field_names if key in payload_in}
    try:
        # Validierung ohne Speichern (inkl. Legacy-Mode-Übersetzung).
        normalized = store.normalize_filter_fields(fields)
    except ValueError as exc:
        return jsonify({"error": {"code": "invalid_settings", "message": str(exc)}}), 400
    base = store.get_settings(conn)
    settings = {**base, **normalized}

    def _as_int(value):
        return int(value) if value not in ("", None) else None

    settings["max_minutes"] = _as_int(settings.get("max_minutes"))
    settings["budget"] = _as_int(settings.get("budget"))
    settings["exclusive"] = str(settings.get("exclusive", "0")) in ("1", "true")
    count = engine.count_available(
        _active_quests(conn),
        now=utc_now(),
        filters=engine.Filters(
            mode=settings["mode"],
            max_minutes=settings["max_minutes"],
            budget=settings["budget"],
            ort=settings["ort"],
            exclusive=settings["exclusive"],
        ),
        decisions=_decisions(conn),
        weather=weather.build_weather_data(conn, get_config()),
    )
    return jsonify({"count": count, "filters": settings})


# ---------------------------------------------------------------------------
# Ziehen / Karten-Aktionen
# ---------------------------------------------------------------------------

@bp.post("/draw")
def draw():
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()

    replay = store.get_action(conn, action_id)
    if replay is not None:
        return _respond(replay)

    now = utc_now()
    open_run = store.get_open_run(conn)
    if open_run is not None and open_run["status"] == "started":
        payload = {
            "error": {
                "code": "run_started",
                "message": "Die laufende Quest muss erst abgeschlossen oder abgebrochen werden.",
            }
        }
        return jsonify(payload), 409

    payload_in = _request_payload()
    ignore_cooldowns = bool(payload_in.get("ignore_cooldowns"))
    relax = str(payload_in.get("relax") or "").strip().lower()
    if relax and relax not in RELAX_KEYS:
        abort(400, description="Unbekannter Lockerungs-Parameter.")

    settings = store.get_settings(conn)
    filters_dict = dict(settings)
    if relax:
        # Einmalige Lockerung NUR für diese Ziehung – die gespeicherten
        # Filter bleiben unangetastet (keine stille Dauer-Änderung).
        if relax == "zeit":
            filters_dict["max_minutes"] = 720
            filters_dict["exclusive"] = False
        elif relax == "budget":
            filters_dict["budget"] = None
        elif relax in ("drinnen", "draussen"):
            filters_dict["ort"] = relax
        elif relax == "pausen":
            ignore_cooldowns = True
    filters = engine.Filters(
        mode=filters_dict["mode"],
        max_minutes=filters_dict["max_minutes"],
        budget=filters_dict["budget"],
        ort=filters_dict["ort"],
        exclusive=filters_dict["exclusive"],
    )

    if open_run is not None:
        session_row = conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (open_run["session_id"],)
        ).fetchone()
    else:
        session_row = store.get_or_create_session(conn, now)

    exclude_ids = {open_run["quest_id"]} if open_run is not None else frozenset()
    result = engine.select_quest(
        _active_quests(conn),
        now=now,
        rng=random.Random(),
        filters=filters,
        decisions=_decisions(conn),
        weather=weather.build_weather_data(conn, get_config()),
        exclude_ids=exclude_ids,
        ignore_cooldowns=ignore_cooldowns,
    )

    if result.quest is None:
        empty_pool = _build_empty_pool(result, filters_dict)
        state = build_state(conn)
        if open_run is not None:
            # „Erfolgloses Neuziehen lässt sie bestehen."
            state["message"] = "Keine passende neue Quest gefunden – die aktuelle bleibt bestehen."
            state["empty_pool"] = empty_pool
        else:
            state["view"] = "empty"
            state["empty_pool"] = empty_pool
        with conn:
            store.store_action(conn, action_id, "/draw", state, now)
        return _respond(state)

    context = _build_context(result, get_config(), result.quest)
    try:
        with conn:  # atomar: altes Angebot ersetzen + neues anbieten
            if open_run is not None:
                store.skip_run(conn, open_run["id"], now)
            store.create_run(conn, result.quest, session_row["id"], now, context=context)
            # Erfolgliche Ziehung bestaetigt/verwirft Zwischenzustände.
            session.pop("pending_empty", None)
            session.pop("pending_confirmation", None)
            state = build_state(conn)
            store.store_action(conn, action_id, "/draw", state, now)
    except sqlite3.IntegrityError:
        # Paralleler Request hat bereits eine Karte gezogen – Serverstand liefern.
        payload = build_state(conn)
        payload["message"] = "Es wurde bereits eine Quest gezogen."
        return jsonify(payload), 409
    return _respond(state)


def _run_action(run_id: str, action: str):
    """Gemeinsamer Kern für start/done/abort/hide inkl. Idempotenz.

    Jeder Pfad läuft in EINE Transaction (Zustandswechsel + bei done die
    XP-Buchung und Erfolge + Aktions-Speicherung) – damit Commit und
    Buchung atomar sind und Retries nichts doppelt auslösen.
    """
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()

    replay = store.get_action(conn, action_id)
    if replay is not None:
        return _respond(replay)

    run = store.get_run(conn, run_id)
    if run is None:
        abort(404, description="Quest nicht gefunden.")
    now = utc_now()

    try:
        with conn:
            if action == "start":
                if run["status"] != "offered":
                    raise _Conflict("Diese Quest kann nur im Angebot-Zustand gestartet werden.")
                if not store.start_run(conn, run_id, now):
                    raise _Conflict("Der Zustandswechsel ist nicht mehr möglich.")
                store.record_first_start(conn, run["session_id"], run["ordinal"])
                session.pop("pending_empty", None)
                state = build_state(conn)
                store.store_action(conn, action_id, f"/runs/{run_id}/start", state, now)
                return _respond(state)

            if action == "done":
                if run["status"] != "started":
                    raise _Conflict("Nur eine gestartete Quest kann abgeschlossen werden.")
                snapshot = json.loads(run["snapshot"])
                xp = gamification.xp_for_minutes(int(snapshot["minuten"]))
                if not store.done_run(conn, run_id, now, xp):
                    raise _Conflict("Der Zustandswechsel ist nicht mehr möglich.")
                if not store.book_xp(conn, run_id, xp, now):
                    current_app.logger.warning("XP für Run %s war bereits gebucht.", run_id)
                newly = gamification.check_achievements(conn, run_id, now)
                store.reset_mode_time(conn)
                state = build_state(conn)
                state["view"] = "confirmed"
                state["confirmation"] = {
                    "xp": xp,
                    "achievements": [
                        {
                            "code": code,
                            "name": gamification.display_name(code),
                            "geheim": bool(gamification.achievement_details(code)["geheim"]),
                        }
                        for code in newly
                    ],
                }
                store.store_action(conn, action_id, f"/runs/{run_id}/done", state, now)
                return _respond(state)

            if action == "abort":
                if run["status"] != "started":
                    raise _Conflict("Nur eine gestartete Quest kann abgebrochen werden.")
                if not store.abort_run(conn, run_id, now):
                    raise _Conflict("Der Zustandswechsel ist nicht mehr möglich.")
                store.reset_mode_time(conn)
                session.pop("pending_empty", None)
                state = build_state(conn)
                state["message"] = "Quest abgebrochen – keine XP."
                store.store_action(conn, action_id, f"/runs/{run_id}/abort", state, now)
                return _respond(state)

            if action == "hide":
                if run["status"] != "offered":
                    raise _Conflict("Nur ein Angebot kann ausgeblenden werden.")
                if not store.hide_run(conn, run_id, now):
                    raise _Conflict("Der Zustandswechsel ist nicht mehr möglich.")
                store.set_quest_hidden(conn, run["quest_id"], True)
                session.pop("pending_empty", None)
                state = build_state(conn)
                quest = store.get_quest(conn, run["quest_id"])
                state["message"] = "Quest dauerhaft ausgeblendet."
                state["undo_hide"] = {
                    "quest_id": run["quest_id"],
                    "titel": quest["titel"] if quest else run["quest_id"],
                    "action_id": uuid.uuid4().hex,
                }
                store.store_action(conn, action_id, f"/runs/{run_id}/hide", state, now)
                return _respond(state)

            abort(404, description="Unbekannte Aktion.")
    except _Conflict as exc:
        return jsonify({"error": {"code": "conflict", "message": str(exc)}}), 409


@bp.post("/runs/<run_id>/start")
def start_run(run_id: str):
    return _run_action(run_id, "start")


@bp.post("/runs/<run_id>/done")
def done_run(run_id: str):
    return _run_action(run_id, "done")


@bp.post("/runs/<run_id>/abort")
def abort_run(run_id: str):
    return _run_action(run_id, "abort")


@bp.post("/runs/<run_id>/hide")
def hide_run(run_id: str):
    return _run_action(run_id, "hide")


@bp.post("/unhide/<quest_id>")
def unhide(quest_id: str):
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()

    replay = store.get_action(conn, action_id)
    if replay is not None:
        return _respond(replay)

    quest = store.get_quest(conn, quest_id)
    if quest is None:
        abort(404, description="Quest nicht gefunden.")
    now = utc_now()
    with conn:
        store.set_quest_hidden(conn, quest_id, False)
        session.pop("pending_empty", None)
        state = build_state(conn)
        state["message"] = f"„{quest['titel']}“ wieder eingeblendet."
        store.store_action(conn, action_id, f"/unhide/{quest_id}", state, now)
    return _respond(state)


# ---------------------------------------------------------------------------
# Einstellungen (Filter)
# ---------------------------------------------------------------------------

@bp.post("/settings")
def update_settings():
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()

    replay = store.get_action(conn, action_id)
    if replay is not None:
        return _respond(replay)

    payload_in = _request_payload()
    field_names = ("mode", "max_minutes", "budget", "ort", "exclusive")
    fields = {key: payload_in[key] for key in field_names if key in payload_in}
    if not fields:
        abort(400, description="Keine Filteränderung übergeben.")
    try:
        now = utc_now()
        with conn:
            settings = store.update_settings(conn, fields)
            # Geänderte Filter machen einen alten Empty-State unbrauchbar.
            session.pop("pending_empty", None)
            payload = {"settings": settings, "saved": True}
            store.store_action(conn, action_id, "/settings", payload, now)
    except ValueError as exc:
        return jsonify({"error": {"code": "invalid_settings", "message": str(exc)}}), 400
    return _respond(payload)


@bp.post("/dismiss-confirmation")
def dismiss_confirmation():
    """Bestätigung nach Quest-Abschluss vom Nutzer bestätigen und schließen.

    Die Bestätigung bleibt (reload-sicher) sichtbar, bis sie hier explizit
    verworfen wird oder eine neue Ziehung startet.
    """
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()

    replay = store.get_action(conn, action_id)
    if replay is not None:
        return _respond(replay)

    session.pop("pending_confirmation", None)
    now = utc_now()
    with conn:
        state = build_state(conn)
        store.store_action(conn, action_id, "/dismiss-confirmation", state, now)
    return _respond(state)


# ---------------------------------------------------------------------------
# Verlauf, Fortschritt, Verwaltung, Export
# ---------------------------------------------------------------------------

@bp.get("/history")
def history():
    conn = get_db()
    items = []
    for run in store.history_runs(conn):
        snapshot = json.loads(run["snapshot"])
        items.append(
            {
                "titel": snapshot["titel"],
                "thema": snapshot["thema"],
                "minuten": snapshot["minuten"],
                "status": run["status"],
                "xp": run["xp"],
                "date_label": fmt_datetime_local(run["ended_at"] or run["created_at"]),
            }
        )
    progress = gamification.level_info(store.total_xp(conn))
    return render_template(
        "history.html",
        items=items,
        progress=progress,
    )


@bp.get("/progress")
def progress():
    conn = get_db()
    info = gamification.level_info(store.total_xp(conn))
    overview = gamification.achievement_overview(conn)
    for gruppe in overview["familien"]:
        for eintrag in gruppe["einschlaege"]:
            eintrag["datum"] = (
                fmt_datetime_local(eintrag["unlocked_at"]) if eintrag["unlocked_at"] else None
            )
    for eintrag in overview["geheimnisse"]:
        eintrag["datum"] = (
            fmt_datetime_local(eintrag["unlocked_at"]) if eintrag["unlocked_at"] else None
        )
    stats = store.progress_stats(conn)
    stats["zeit_label"] = _format_dauer(stats["minuten"])
    stats["erster_label"] = fmt_datetime_local(stats["erster"]) if stats["erster"] else None
    stats["letzter_label"] = fmt_datetime_local(stats["letzter"]) if stats["letzter"] else None
    return render_template(
        "progress.html",
        info=info,
        progress=info,
        overview=overview,
        stats=stats,
    )


@bp.get("/settings")
def settings():
    """Einstellungsseite: Filter + Katalog-/CSV-Verwaltung + Sitzungen."""
    conn = get_db()
    return render_template(
        "settings.html",
        **_settings_context(conn),
        **_manage_context(conn),
        preview=None,
        import_result=None,
        import_error=None,
    )


@bp.get("/manage")
def manage():
    """Abwärtskompatibilität: frühere Verwaltungs-URL leitet um."""
    return redirect(url_for("odyssey.settings"))


@bp.post("/manage/quest/<quest_id>/hidden")
def toggle_quest_hidden(quest_id: str):
    return _manage_toggle(quest_id, "hidden")


@bp.post("/manage/quest/<quest_id>/aktiv")
def toggle_quest_aktiv(quest_id: str):
    return _manage_toggle(quest_id, "aktiv")


def _manage_toggle(quest_id: str, field: str):
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()
    replay = store.get_action(conn, action_id)
    if replay is not None:
        if _wants_json():
            return jsonify(replay)
        return redirect(url_for("odyssey.settings"))
    quest = store.get_quest(conn, quest_id)
    if quest is None:
        abort(404, description="Quest nicht gefunden.")
    now = utc_now()
    with conn:
        if field == "hidden":
            store.set_quest_hidden(conn, quest_id, not bool(quest["hidden"]))
        else:
            store.set_quest_aktiv(conn, quest_id, not bool(quest["aktiv"]))
        state = build_state(conn)
        store.store_action(conn, action_id, f"/manage/quest/{quest_id}/{field}", {"toggled": field}, now)
    if _wants_json():
        return jsonify({"toggled": field})
    return redirect(url_for("odyssey.settings"))


# ---------------------------------------------------------------------------
# CSV-Import/Export
# ---------------------------------------------------------------------------

@bp.get("/export.csv")
def export_csv():
    conn = get_db()
    data = csvio.export_csv(conn)
    response = current_app.response_class(data, mimetype="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = "attachment; filename=odyssey-katalog.csv"
    return response


@bp.post("/import/preview")
def import_preview():
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return render_template(
            "settings.html",
            **_settings_context(conn),
            **_manage_context(conn),
            preview=None,
            import_error="Keine Datei ausgewählt.",
        )
    raw = upload.read(csvio.MAX_FILE_BYTES + 1)
    result = csvio.prepare_import(conn, raw)
    conn.commit()
    store.store_action(
        conn, action_id, "/import/preview", {"token": result["token"]}, utc_now()
    )
    conn.commit()
    return render_template(
        "settings.html",
        **_settings_context(conn),
        **_manage_context(conn),
        preview=result,
        import_error=None,
    )


@bp.post("/import/confirm")
def import_confirm():
    _require_csrf()
    action_id = _require_action_id()
    conn = get_db()
    payload_in = _request_payload()
    token = str(payload_in.get("token") or "")
    if not token:
        abort(400, description="Vorschau-Token fehlt.")
    try:
        now = utc_now()
        with conn:
            summary = csvio.confirm_import(conn, token, now)
            store.store_action(conn, action_id, "/import/confirm", {"summary": summary}, now)
    except csvio.ImportError_ as exc:
        return render_template(
            "settings.html",
            **_settings_context(conn),
            **_manage_context(conn),
            preview=None,
            import_error=str(exc),
        )
    return render_template(
        "settings.html",
        **_settings_context(conn),
        **_manage_context(conn),
        preview=None,
        import_result=summary,
        import_error=None,
    )


def _manage_context(conn: sqlite3.Connection) -> dict:
    quests = store.fetch_quests(conn)
    items = [
        {
            "id": quest["id"],
            "titel": quest["titel"],
            "thema": quest["thema"],
            "minuten": quest["minuten"],
            "euro": quest["euro"],
            "ort": quest["ort"],
            "zeit": quest["zeit"],
            "aktiv": bool(quest["aktiv"]),
            "hidden": bool(quest["hidden"]),
            "outside_offer": quest["minuten"] > csvio.OFFER_MAX_MINUTES,
            "action_id": uuid.uuid4().hex,
        }
        for quest in quests
    ]
    sessions = store.session_stats(conn)
    session_items = [
        {
            "id": row["id"][:8],
            "created": fmt_datetime_local(row["created_at"]),
            "draws": row["draws"],
            "first_start_ordinal": row["first_start_ordinal"],
        }
        for row in sessions
    ]
    return {
        "quests": items,
        "sessions": session_items,
        "catalog_version": dbmod.catalog_version(conn),
    }


def _settings_context(conn: sqlite3.Connection) -> dict:
    """Gemeinsamer Kontext für Einstellungsseite und Import-Rückmeldungen."""
    state = build_state(conn)
    return {
        "state": state,
        "progress": state["progress"],
        "filter_count": state["available_count"],
        "action_id": uuid.uuid4().hex,
    }


# ---------------------------------------------------------------------------
# Healthcheck
# ---------------------------------------------------------------------------

@bp.get("/healthz")
def healthz():
    conn = get_db()
    quests = dbmod.quest_count(conn)
    return jsonify({"status": "ok", "quests": quests})
