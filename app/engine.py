"""Quest-Engine: reine Auswahllogik.

Die Auswahl ist eine pure Funktion – keine IO, keine Globale. Uhrzeit und
Zufallsquelle werden injiziert, damit Tests reproduzierbar bleiben
(Abnahmeptest 2 und 9 hängen direkt hieran).

Regeln (Pflichtenheft „Auswahl und Zustand"):
- Nur aktive, sichtbare (nicht ausgeblendete) Treffer; die aktuelle Karte
  wird ausgeschlossen.
- Genau ein Zeit-Modus: Kurz 1–120, Abenteuer 121–240, Tagesausflug
  241–720 Minuten; > 720 wird nie angeboten. Optional eine weitere
  Obergrenze innerhalb des Modus (inklusiv).
- Budget- und Ortsfilter: ganzzahlige Obergrenzen inklusive Gleichheit.
- Tageszeit-Fenster in Europe/Berlin, Grenzen links inklusiv:
  tag [06:00, 17:00), abend [17:00, 23:00); nachts nur „egal"- und
  passende Sonnenkarten.
- Sperrfristen: erledigt 30 Tage, übersprungen/abgebrochen 24 Stunden;
  am Grenzwert ist die Quest wieder zulässig. Pausen-Override umgeht nur
  die Fristen, nie das Ausblenden und nie die Sonnenregeln.
- Wetter: draußen-Karten mit ≥ 60 % Niederschlagswahrscheinlichkeit
  über die geplante Dauer erhalten im Thema das Gewicht 0.5, andere 1.
- Sonnenauswahl: Gleichverteilt erst ein verfügbares Thema, dann eine
  Karte darin ziehen.
"""
from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from .timeutil import BERLIN, COOLDOWN_DONE, COOLDOWN_SKIP, UTC

# Zeit-Modi (Pflichtenheft L7), Grenzen inklusiv.
MODE_RANGES: dict[str, tuple[int, int]] = {
    "kurz": (1, 120),
    "abenteuer": (121, 240),
    "tagesausflug": (241, 720),
}

# Tageszeit-Fenster, Grenzen links inklusiv.
TAG_START_HOUR = 6
TAG_END_HOUR = 17
ABEND_START_HOUR = 17
ABEND_END_HOUR = 23

WEATHER_FRESH = timedelta(hours=2)   # Wetteranzeige/Gewichtung: max. 2 h alt
SUN_CACHE_TTL = timedelta(hours=24)  # Sonnenzeiten: max. 24 h alt (gleicher Ort/Tag)
SUN_OFFER_MIN_MINUTES = 30           # Sonnenerignis frühestens 30 Minuten entfernt
SUN_OFFER_MAX_MINUTES = 60           # …und spätestens 60 Minuten entfernt
PRECIP_THRESHOLD = 60                # ab hier wird das Gewicht halbiert
PRECIP_WEIGHT = 0.5


@dataclass(frozen=True)
class QuestRow:
    id: str
    titel: str
    auftrag: str
    thema: str
    minuten: int
    euro: int
    ort: str
    zeit: str

    @staticmethod
    def from_db_row(row) -> "QuestRow":
        return QuestRow(
            id=row["id"],
            titel=row["titel"],
            auftrag=row["auftrag"],
            thema=row["thema"],
            minuten=int(row["minuten"]),
            euro=int(row["euro"]),
            ort=row["ort"],
            zeit=row["zeit"],
        )

    def to_dict(self) -> dict:
        """Felddict für Snapshots/Exporte (identische Feldnamen wie die DB)."""
        return {
            "id": self.id,
            "titel": self.titel,
            "auftrag": self.auftrag,
            "thema": self.thema,
            "minuten": self.minuten,
            "euro": self.euro,
            "ort": self.ort,
            "zeit": self.zeit,
        }


@dataclass(frozen=True)
class Filters:
    mode: str = "kurz"
    max_minutes: int | None = None
    budget: int | None = None
    ort: str = "egal"


@dataclass(frozen=True)
class Decision:
    """Letzte Entscheidung über eine Quest (Für Sperrfristen)."""

    status: str  # done | skipped | aborted
    decided_at: datetime  # UTC, awareness


@dataclass(frozen=True)
class WeatherData:
    """Aus dem Cache gelesener Wetterstand (keine API-Calls beim Ziehen!)."""

    fresh: bool  # Daten ≤ 2 h alt und zum konfigurierten Ort gehörig
    hourly: tuple[tuple[datetime, float, int], ...] = ()  # (UTC, °C, Regen %)
    sunrise_today: datetime | None = None   # UTC
    sunset_today: datetime | None = None    # UTC
    sunrise_tomorrow: datetime | None = None
    sunset_tomorrow: datetime | None = None
    sun_available: bool = False  # Sonnenzeiten ≤ 24 h alt, gleicher Ort/Tag


@dataclass(frozen=True)
class EngineResult:
    quest: QuestRow | None = None
    weight: float | None = None
    start_temp: float | None = None
    max_precip: int | None = None
    daylight_note: bool = False      # „Tageslicht selbst prüfen" (keine Sonendaten)
    weather_note: str | None = None  # z. B. „Wetter nicht verfügbar"
    sun_event: datetime | None = None  # lokales Ereignis (Berlin) bei Sonnenkarten
    # Diagnosen für den leeren Pool:
    pre_cooldown_count: int = 0      # Kandidaten vor Sperrfristen-Prüfung
    next_free: datetime | None = None  # frühestes Frist-Ende (UTC), falls Fristen blockieren
    blocked_by: tuple[str, ...] = ()  # filter/sun/daylight/zeit – dominantester Grund
    special_excluded: bool = False   # Sonnenkarten wegen fehlender/alter Daten raus


def day_window(now_local: datetime) -> str:
    """'tag' | 'abend' | 'nacht' – Grenzen links inklusiv."""
    hour = now_local.hour
    if TAG_START_HOUR <= hour < TAG_END_HOUR:
        return "tag"
    if ABEND_START_HOUR <= hour < ABEND_END_HOUR:
        return "abend"
    return "nacht"


def locked_until(decision: Decision) -> datetime:
    period = COOLDOWN_DONE if decision.status == "done" else COOLDOWN_SKIP
    return decision.decided_at + period


def _minutes_until(event: datetime, now_utc: datetime) -> float:
    return (event - now_utc).total_seconds() / 60.0


def _start_temperature(weather: WeatherData | None, now_utc: datetime) -> float | None:
    if weather is None or not weather.fresh or not weather.hourly:
        return None
    points = [point for point in weather.hourly if point[1] is not None]
    if not points:
        return None
    nearest = min(points, key=lambda point: abs((point[0] - now_utc).total_seconds()))
    return nearest[1]


def _max_precip_in_window(weather: WeatherData | None, now_utc: datetime, minuten: int) -> int | None:
    """Höchste stündliche Niederschlagswahrscheinlichkeit über die gesamte Dauer.

    Ein Stundenpunkt repräsentiert [Zeitpunkt, Zeitpunkt+1h); erfasst sind alle
    Punkte, deren Stundenblock die geplante Dauer schneidet.
    """
    if weather is None or not weather.fresh or not weather.hourly:
        return None
    window_start = now_utc
    window_end = now_utc + timedelta(minutes=minuten)
    values = [
        point[2]
        for point in weather.hourly
        if point[2] is not None
        and point[0] <= window_end
        and point[0] + timedelta(hours=1) > window_start
    ]
    return max(values) if values else None


def _sun_event_for(quest: QuestRow, weather: WeatherData | None, now_utc: datetime) -> datetime | None:
    """Liefert das Ereignis (UTC), wenn eine Sonnenkarte jetzt anbietbar ist."""
    if weather is None or not weather.sun_available:
        return None
    candidates = []
    if quest.zeit == "sunrise":
        candidates = [weather.sunrise_today, weather.sunrise_tomorrow]
    elif quest.zeit == "sunset":
        candidates = [weather.sunset_today, weather.sunset_tomorrow]
    else:
        return None
    for event in candidates:
        if event is None:
            continue
        minutes = _minutes_until(event, now_utc)
        if SUN_OFFER_MIN_MINUTES <= minutes <= SUN_OFFER_MAX_MINUTES and minutes <= quest.minuten:
            return event
    return None


def _passes_zeit_window(quest: QuestRow, window: str, weather: WeatherData | None, now_utc: datetime) -> tuple[bool, bool]:
    """(angeboten, sonder_excluded). Sonderkarten werden bei fehlenden
    Sonnenzeiten ausgeschlossen und im leeren Pool erklärt."""
    if quest.zeit == "egal":
        return True, False
    if quest.zeit in ("sunrise", "sunset"):
        event = _sun_event_for(quest, weather, now_utc)
        return event is not None, event is None
    if quest.zeit == "tag":
        return window == "tag", False
    if quest.zeit == "abend":
        return window == "abend", False
    return False, False


def _in_daylight(quest: QuestRow, weather: WeatherData | None, now_utc: datetime, now_local: datetime) -> tuple[bool, bool]:
    """(passed, daylight_note) für tag-Karten draußen.

    Mit verfügbaren Sonnenzeiten: Start und geplantes Ende müssen im
    Tageslicht liegen. Ohne Daten: festes Zeitfenster + Hinweis.
    """
    if quest.ort != "draussen" or quest.zeit != "tag":
        return True, False
    if weather is None or not weather.sun_available or weather.sunrise_today is None or weather.sunset_today is None:
        return True, True
    planned_end = now_utc + timedelta(minutes=quest.minuten)
    inside = weather.sunrise_today <= now_utc and planned_end <= weather.sunset_today
    return inside, False


def select_quest(
    quests: Sequence[QuestRow],
    *,
    now: datetime,
    rng: random.Random,
    filters: Filters,
    decisions: Mapping[str, Decision] | None = None,
    weather: WeatherData | None = None,
    exclude_ids: frozenset[str] = frozenset(),
    ignore_cooldowns: bool = False,
) -> EngineResult:
    """Wählt genau eine Quest aus oder liefert Diagnosen für den leeren Pool."""
    decisions = decisions or {}
    now_utc = now.astimezone(UTC)
    now_local = now.astimezone(BERLIN)
    window = day_window(now_local)
    mode_min, mode_max = MODE_RANGES.get(filters.mode, MODE_RANGES["kurz"])
    upper = mode_max if filters.max_minutes is None else min(mode_max, filters.max_minutes)

    # --- Stufen 1–4: Basis, Dauer, Budget, Ort -------------------------------
    stage_pre_zeit: list[QuestRow] = []
    for quest in quests:
        if quest.id in exclude_ids:
            continue
        if not (mode_min <= quest.minuten <= upper):
            continue
        if filters.budget is not None and quest.euro > filters.budget:
            continue
        if filters.ort != "egal" and quest.ort != filters.ort:
            continue
        stage_pre_zeit.append(quest)

    # --- Stufe 5/6: Tageszeit, Sonnenregeln, Tageslicht ----------------------
    candidates: list[QuestRow] = []
    special_excluded = False
    daylight_note = False
    blocked_by: set[str] = set()
    for quest in stage_pre_zeit:
        zeit_ok, special_out = _passes_zeit_window(quest, window, weather, now_utc)
        if special_out:
            special_excluded = True
            blocked_by.add("sun")
        if not zeit_ok:
            continue
        daylight_ok, note = _in_daylight(quest, weather, now_utc, now_local)
        if note:
            daylight_note = True
        if not daylight_ok:
            blocked_by.add("daylight")
            continue
        candidates.append(quest)

    # --- Stufe 7: Sperrfristen ------------------------------------------------
    pre_cooldown_count = len(candidates)
    next_free: datetime | None = None
    if not ignore_cooldowns:
        available: list[QuestRow] = []
        for quest in candidates:
            decision = decisions.get(quest.id)
            if decision is None:
                available.append(quest)
                continue
            until = locked_until(decision)
            if now_utc < until:
                if next_free is None or until < next_free:
                    next_free = until
                blocked_by.add("cooldown")
            else:
                available.append(quest)
        candidates = available

    # --- Diagnose bei leerem Pool -------------------------------------------
    if not candidates:
        if pre_cooldown_count and next_free is not None:
            blocked = ("cooldown",)
        elif not stage_pre_zeit:
            blocked = ("filter",)
        elif special_excluded and not (blocked_by - {"sun"}):
            blocked = ("sun",)
        elif "daylight" in blocked_by:
            blocked = ("daylight",)
        else:
            blocked = ("zeit",)
        return EngineResult(
            quest=None,
            weather_note="Wetter nicht verfügbar" if (weather is None or not weather.fresh) else None,
            daylight_note=daylight_note,
            pre_cooldown_count=pre_cooldown_count,
            next_free=next_free,
            blocked_by=blocked,
            special_excluded=special_excluded,
        )

    # --- Wettergewichte (nur draußen-Karten) --------------------------------
    weighted: list[tuple[QuestRow, float]] = []
    chosen_weights: dict[str, float] = {}
    for quest in candidates:
        weight = 1.0
        if weather is not None and weather.fresh and quest.ort == "draussen":
            max_precip = _max_precip_in_window(weather, now_utc, quest.minuten)
            if max_precip is not None and max_precip >= PRECIP_THRESHOLD:
                weight = PRECIP_WEIGHT
        weighted.append((quest, weight))
        chosen_weights[quest.id] = weight

    # --- Themen-Balance: erst Thema gleichverteilt, dann Karte darin --------
    themes: dict[str, list[tuple[QuestRow, float]]] = {}
    for quest, weight in weighted:
        themes.setdefault(quest.thema, []).append((quest, weight))

    theme_names = sorted(themes)
    theme = rng.choice(theme_names)
    pool = themes[theme]
    total_weight = sum(weight for _, weight in pool)
    roll = rng.random() * total_weight
    chosen = pool[-1][0]
    cumulative = 0.0
    for quest, weight in pool:
        cumulative += weight
        if roll < cumulative:
            chosen = quest
            break

    weather_available = weather is not None and weather.fresh
    start_temp = _start_temperature(weather, now_utc) if weather_available else None
    max_precip = _max_precip_in_window(weather, now_utc, chosen.minuten) if weather_available else None
    weather_note = None if weather_available else "Wetter nicht verfügbar"
    sun_event = None
    if chosen.zeit in ("sunrise", "sunset"):
        event_utc = _sun_event_for(chosen, weather, now_utc)
        if event_utc is not None:
            sun_event = event_utc.astimezone(BERLIN)

    return EngineResult(
        quest=chosen,
        weight=chosen_weights[chosen.id],
        start_temp=start_temp,
        max_precip=max_precip,
        daylight_note=daylight_note,
        weather_note=weather_note,
        sun_event=sun_event,
        pre_cooldown_count=pre_cooldown_count,
        next_free=next_free,
        blocked_by=(),
        special_excluded=False,
    )
