"""Engine-Tests: reproduzierbare Zufallsauswahl, Zeit-/Modus-Grenzen,
Sperrfristen, Sonnenregeln und Wettergewichtung.

Zeit und Zufallsquelle werden injiziert – alle Tests sind deterministisch.
Abnahmeptest 2 (sq001/sq022), 3 (Fristgrenzen), 7 (Modusgrenzen) und 9
(Sonnenabstand, Regen) hängen direkt hieran.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

import pytest

from app import engine
from app.timeutil import BERLIN, UTC


def quest(
    quest_id: str,
    minuten: int,
    euro: int = 0,
    ort: str = "drinnen",
    zeit: str = "egal",
    thema: str = "Test",
) -> engine.QuestRow:
    return engine.QuestRow(
        id=quest_id,
        titel=f"Quest {quest_id}",
        auftrag="Erledige etwas Konkretes.",
        thema=thema,
        minuten=minuten,
        euro=euro,
        ort=ort,
        zeit=zeit,
    )


def decision(status: str, decided_at: datetime) -> engine.Decision:
    return engine.Decision(status=status, decided_at=decided_at)


def berlin(year, month, day, hour, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=BERLIN)


def utc_at(year, month, day, hour, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def make_hourly(now_utc: datetime, hours: int = 48, temp: float = 12.0, precip: int = 10):
    """Stündliche Serie ab (null auf die Stunde gerundetem) now_utc."""
    base = now_utc.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    return tuple(
        (base + timedelta(hours=i), temp, precip) for i in range(hours + 2)
    )


def weather_with_precip(now_utc: datetime, precip: int, **kwargs) -> engine.WeatherData:
    return engine.WeatherData(
        fresh=True,
        hourly=make_hourly(now_utc, precip=precip),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# Reproduzierbarkeit
# ---------------------------------------------------------------------------

def test_seeded_rng_ist_reproduzierbar():
    quests = [quest(f"t{i:03d}", minuten=10 + i, thema=f"T{i % 4}") for i in range(20)]
    now = berlin(2026, 6, 15, 10, 0)
    first = engine.select_quest(quests, now=now, rng=random.Random(42), filters=engine.Filters())
    results = {
        engine.select_quest(quests, now=now, rng=random.Random(42), filters=engine.Filters()).quest.id
        for _ in range(20)
    }
    assert results == {first.quest.id}


# ---------------------------------------------------------------------------
# Abnahmeptest 2: Fixture sq001 (abend, 90, 6 €, draußen) / sq022 (egal, 5, 0 €, drinnen)
# ---------------------------------------------------------------------------

SQ001 = quest("sq001", 90, euro=6, ort="draussen", zeit="abend", thema="Alb")
SQ022 = quest("sq022", 5, euro=0, ort="drinnen", zeit="egal", thema="Technik")
FIXTURE = [SQ001, SQ022]


def _picks(quests, now, seeds=60, **filter_kwargs):
    picks = set()
    for seed in range(seeds):
        result = engine.select_quest(
            quests,
            now=now,
            rng=random.Random(seed),
            filters=engine.Filters(**filter_kwargs),
        )
        if result.quest:
            picks.add(result.quest.id)
    return picks


def test_abnahme2_um_1659_nur_sq022():
    picks = _picks(FIXTURE, berlin(2026, 6, 15, 16, 59))
    assert picks == {"sq022"}


def test_abnahme2_um_1700_beide():
    picks = _picks(FIXTURE, berlin(2026, 6, 15, 17, 0))
    assert picks == {"sq001", "sq022"}


def test_abnahme2_filter_90_min_6_euro_draussen_abends():
    now = berlin(2026, 6, 15, 18, 0)  # abend
    result = engine.select_quest(
        FIXTURE,
        now=now,
        rng=random.Random(1),
        filters=engine.Filters(max_minutes=90, budget=6, ort="draussen"),
    )
    assert result.quest is not None and result.quest.id == "sq001"


def test_abnahme2_89_minuten_oder_5_euro_kein_treffer():
    now = berlin(2026, 6, 15, 18, 0)
    for kwargs in ({"max_minutes": 89}, {"budget": 5}):
        result = engine.select_quest(
            FIXTURE,
            now=now,
            rng=random.Random(1),
            filters=engine.Filters(ort="draussen", **kwargs),
        )
        assert result.quest is None, kwargs


# ---------------------------------------------------------------------------
# Tageszeit-Fenster (Grenzen links inklusiv)
# ---------------------------------------------------------------------------

def test_tag_fenster_grenzen():
    tag = quest("tag", 30, zeit="tag")
    abend = quest("abend", 30, zeit="abend")
    assert engine.select_quest([tag], now=berlin(2026, 6, 15, 5, 59), rng=random.Random(0), filters=engine.Filters()).quest is None
    assert engine.select_quest([tag], now=berlin(2026, 6, 15, 6, 0), rng=random.Random(0), filters=engine.Filters()).quest.id == "tag"
    assert engine.select_quest([tag], now=berlin(2026, 6, 15, 16, 59), rng=random.Random(0), filters=engine.Filters()).quest.id == "tag"
    assert engine.select_quest([tag], now=berlin(2026, 6, 15, 17, 0), rng=random.Random(0), filters=engine.Filters()).quest is None
    assert engine.select_quest([abend], now=berlin(2026, 6, 15, 17, 0), rng=random.Random(0), filters=engine.Filters()).quest.id == "abend"
    assert engine.select_quest([abend], now=berlin(2026, 6, 15, 22, 59), rng=random.Random(0), filters=engine.Filters()).quest.id == "abend"
    # Nachts (23:00–06:00): nur „egal" und passende Sonnenfenster
    assert engine.select_quest([abend, tag], now=berlin(2026, 6, 15, 23, 0), rng=random.Random(0), filters=engine.Filters()).quest is None
    egal = quest("egal", 30, zeit="egal")
    assert engine.select_quest([egal], now=berlin(2026, 6, 15, 23, 0), rng=random.Random(0), filters=engine.Filters()).quest.id == "egal"
    assert engine.select_quest([egal], now=berlin(2026, 6, 15, 3, 0), rng=random.Random(0), filters=engine.Filters()).quest.id == "egal"


# ---------------------------------------------------------------------------
# Abnahmeptest 7: Modus-Grenzen 120/121, 240/241, 720/721
# (V0.1.1: strikte Bänder nur noch mit „Nur diese Größenordnung“/exclusive)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "minuten,modus",
    [
        (1, "kurz"), (120, "kurz"),
        (121, "abenteuer"), (240, "abenteuer"),
        (241, "tagesausflug"), (720, "tagesausflug"),
    ],
)
def test_modus_grenzen(minuten: int, modus: str):
    """Exclusive-Modus („Nur diese Größenordnung“) erhält das alte Verhalten."""
    q = quest("t1", minuten)
    result = engine.select_quest(
        [q], now=berlin(2026, 6, 15, 10, 0), rng=random.Random(0),
        filters=engine.Filters(mode=modus, exclusive=True),
    )
    assert result.quest is not None
    # Im Nachbarmodus nicht offered
    other = "abenteuer" if modus == "kurz" else ("kurz" if modus == "abenteuer" else "abenteuer")
    result_other = engine.select_quest(
        [q], now=berlin(2026, 6, 15, 10, 0), rng=random.Random(0),
        filters=engine.Filters(mode=other, exclusive=True),
    )
    assert result_other.quest is None


def test_kumulative_obergrenze_schliesst_kuerzere_quests_ein():
    """V0.1.1-Standard: Bei 240 Minuten passen auch 30-/60-/120-Min-Karten."""
    q30 = quest("t30", 30)
    q60 = quest("t60", 60)
    q120 = quest("t120", 120)
    q240 = quest("t240", 240)
    q241 = quest("t241", 241)
    now = berlin(2026, 6, 15, 10, 0)
    for upper in (30, 60, 120, 240):
        result = engine.select_quest(
            [q30, q60, q120, q240, q241], now=now, rng=random.Random(0),
            filters=engine.Filters(max_minutes=upper),
        )
        assert result.quest is not None
        assert result.quest.minuten <= upper
    # Oberste Grenze: 241 fällt heraus
    result = engine.select_quest(
        [q30, q241], now=now, rng=random.Random(0),
        filters=engine.Filters(max_minutes=240),
    )
    assert result.quest.id == "t30"


def test_exclusive_band_ist_durch_obergrenze_begrenzt():
    """Exclusive + Obergrenze: Band ∩ ≤Obergrenze (Migrations-Semantik)."""
    q130 = quest("t130", 130)
    q250 = quest("t250", 250)
    now = berlin(2026, 6, 15, 10, 0)
    # Abenteuer-Band (121–240) mit Obergrenze 200: 130 passt, 241 nicht
    result = engine.select_quest(
        [q130, q250], now=now, rng=random.Random(0),
        filters=engine.Filters(mode="abenteuer", max_minutes=200, exclusive=True),
    )
    assert result.quest.id == "t130"
    result_empty = engine.select_quest(
        [q250], now=now, rng=random.Random(0),
        filters=engine.Filters(mode="abenteuer", max_minutes=200, exclusive=True),
    )
    assert result_empty.quest is None


def test_count_available_nutzt_dieselbe_logik_wie_select_quest():
    """Zählung und Ziehung teilen sich Stufen 1–7 (eine Wahrheit)."""
    quests = [quest("t30", 30), quest("t60", 60), quest("t240", 240)]
    now = berlin(2026, 6, 15, 10, 0)
    assert engine.count_available(quests, now=now, filters=engine.Filters(max_minutes=120)) == 2
    assert engine.count_available(quests, now=now, filters=engine.Filters(max_minutes=720)) == 3
    assert engine.count_available(
        quests, now=now, filters=engine.Filters(mode="abenteuer", exclusive=True)
    ) == 1
    assert engine.count_available(quests, now=now, filters=engine.Filters(budget=0, ort="drinnen")) == 3
    assert engine.count_available(
        quests, now=now, filters=engine.Filters(max_minutes=720),
        exclude_ids=frozenset({"t30", "t60"}),
    ) == 1


def test_ueber_720_nie_im_angebot():
    q = quest("t1", 721)
    for modus in ("kurz", "abenteuer", "tagesausflug"):
        result = engine.select_quest([q], now=berlin(2026, 6, 15, 10, 0), rng=random.Random(0), filters=engine.Filters(mode=modus))
        assert result.quest is None


def test_weitere_zeitobergrenze_innerhalb_des_modus():
    q30 = quest("t30", 30)
    q90 = quest("t90", 90)
    now = berlin(2026, 6, 15, 10, 0)
    result = engine.select_quest([q30, q90], now=now, rng=random.Random(0), filters=engine.Filters(max_minutes=30))
    assert result.quest.id == "t30"
    # Obergrenze unterhalb des Modus-Bereichs -> leerer Pool
    result_empty = engine.select_quest([q30], now=now, rng=random.Random(0), filters=engine.Filters(max_minutes=0))
    assert result_empty.quest is None


# ---------------------------------------------------------------------------
# Budget und Ort (inkklusive Grenzen)
# ---------------------------------------------------------------------------

def test_budget_inklusiv():
    q = quest("t1", 30, euro=6)
    now = berlin(2026, 6, 15, 10, 0)
    assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(budget=6)).quest is not None
    assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(budget=5)).quest is None
    assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(budget=None)).quest is not None


def test_ort_filter():
    drinnen = quest("innen", 30, ort="drinnen")
    draussen = quest("draussen", 30, ort="draussen")
    now = berlin(2026, 6, 15, 10, 0)
    assert engine.select_quest([drinnen, draussen], now=now, rng=random.Random(0), filters=engine.Filters(ort="drinnen")).quest.id == "innen"
    assert engine.select_quest([drinnen, draussen], now=now, rng=random.Random(0), filters=engine.Filters(ort="draussen")).quest.id == "draussen"
    assert engine.select_quest([drinnen], now=now, rng=random.Random(0), filters=engine.Filters(ort="draussen")).quest is None


# ---------------------------------------------------------------------------
# Abnahmeptest 3: Sperrfristen (30 Tage / 24 h, Grenzwert zulässig)
# ---------------------------------------------------------------------------

def test_done_sperrt_30_tage():
    now = berlin(2026, 6, 15, 10, 0)
    q = quest("t1", 30)
    decisions = {"t1": decision("done", now.astimezone(UTC) - timedelta(days=29))}
    assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(), decisions=decisions).quest is None
    decisions_exact = {"t1": decision("done", now.astimezone(UTC) - timedelta(days=30))}
    assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(), decisions=decisions_exact).quest is not None


def test_skip_und_abbruch_sperrten_24_stunden():
    now = berlin(2026, 6, 15, 10, 0)
    q = quest("t1", 30)
    for status in ("skipped", "aborted"):
        decisions = {"t1": decision(status, now.astimezone(UTC) - timedelta(hours=23))}
        assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(), decisions=decisions).quest is None
        decisions_exact = {"t1": decision(status, now.astimezone(UTC) - timedelta(hours=24))}
        assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(), decisions=decisions_exact).quest is not None


def test_pausen_override_umgeht_nur_fristen():
    now = berlin(2026, 6, 15, 10, 0)
    q = quest("t1", 30)
    decisions = {"t1": decision("done", now.astimezone(UTC) - timedelta(hours=1))}
    assert engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(), decisions=decisions).quest is None
    result = engine.select_quest(
        [q], now=now, rng=random.Random(0), filters=engine.Filters(), decisions=decisions, ignore_cooldowns=True
    )
    assert result.quest is not None


def test_aktuelle_karte_wird_ausgeschlossen():
    now = berlin(2026, 6, 15, 10, 0)
    q1, q2 = quest("t1", 30), quest("t2", 30)
    result = engine.select_quest([q1, q2], now=now, rng=random.Random(0), filters=engine.Filters(), exclude_ids={"t1"})
    assert result.quest.id == "t2"
    # Beide ausgeschlossen -> leer
    result_empty = engine.select_quest([q1, q2], now=now, rng=random.Random(0), filters=engine.Filters(), exclude_ids={"t1", "t2"})
    assert result_empty.quest is None


# ---------------------------------------------------------------------------
# Themen-Balance
# ---------------------------------------------------------------------------

def test_themen_werden_gleichverteilt_gezogen():
    now = berlin(2026, 6, 15, 10, 0)
    # Ein großes und ein kleines Thema – beide müssen ziehen können.
    gross = [quest(f"g{i}", 30, thema="Gross") for i in range(10)]
    klein = [quest("k1", 30, thema="Klein")]
    picks = {"Gross": 0, "Klein": 0}
    for seed in range(200):
        result = engine.select_quest(gross + klein, now=now, rng=random.Random(seed), filters=engine.Filters())
        picks[result.quest.thema] += 1
    assert 70 <= picks["Klein"] <= 130, picks
    assert 70 <= picks["Gross"] <= 130, picks


# ---------------------------------------------------------------------------
# Abnahmeptest 9: Sonnenabstand 29/30/60/61 Minuten (inklusiv 30–60)
# ---------------------------------------------------------------------------

def _sun_quest(zeit: str = "sunrise", minuten: int = 150):
    return quest("sun", minuten, ort="draussen", zeit=zeit, thema="Alb")


def _sun_weather(now_utc: datetime, event_offset_minutes: int, zeit: str = "sunrise") -> engine.WeatherData:
    event = now_utc + timedelta(minutes=event_offset_minutes)
    if zeit == "sunrise":
        return engine.WeatherData(fresh=False, sun_available=True, sunrise_today=event, sunset_today=event + timedelta(hours=12))
    return engine.WeatherData(fresh=False, sun_available=True, sunrise_today=event - timedelta(hours=12), sunset_today=event)


@pytest.mark.parametrize("offset,erwartet", [(29, False), (30, True), (45, True), (60, True), (61, False)])
def test_sonnenabstand_grenzen(offset: int, erwartet: bool):
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    weather = _sun_weather(now_utc, offset)
    result = engine.select_quest(
        [_sun_quest()], now=now, rng=random.Random(0),
        filters=engine.Filters(mode="abenteuer"), weather=weather,
    )
    assert (result.quest is not None) == erwartet


def test_sonnenkarte_muss_in_die_dauer_passen():
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    weather = _sun_weather(now_utc, 45)
    # Kurze Karte (20 Min, Kurz-Modus) mit Ereignis in 45 Min -> passt nicht in die Dauer
    kurz = _sun_quest(minuten=20)
    result = engine.select_quest(
        [kurz], now=now, rng=random.Random(0), filters=engine.Filters(mode="kurz"), weather=weather
    )
    assert result.quest is None
    # Lange Karte (150 Min, Abenteuer-Modus) -> passt
    lang = _sun_quest(minuten=150)
    result_lang = engine.select_quest(
        [lang], now=now, rng=random.Random(0), filters=engine.Filters(mode="abenteuer"), weather=weather
    )
    assert result_lang.quest is not None
    assert result_lang.sun_event is not None


def test_sonnenkarten_ohne_sonendaten_nicht_anbieterbar():
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    weather_ohne = engine.WeatherData(fresh=False, sun_available=False)
    result = engine.select_quest(
        [_sun_quest()], now=now, rng=random.Random(0),
        filters=engine.Filters(mode="abenteuer"), weather=weather_ohne,
    )
    assert result.quest is None
    assert result.special_excluded
    assert "sun" in result.blocked_by


def test_sonnenereignis_morgen_pruefen():
    now_utc = utc_at(2026, 6, 15, 22, 30)  # 00:30 (Berlin, Sommerzeit)
    now = now_utc.astimezone(BERLIN)
    # Sonnenaufgang morgen in 45 Minuten
    weather = engine.WeatherData(
        fresh=False, sun_available=True,
        sunrise_today=now_utc - timedelta(hours=16), sunset_today=now_utc + timedelta(hours=8),
        sunrise_tomorrow=now_utc + timedelta(minutes=45), sunset_tomorrow=now_utc + timedelta(hours=20),
    )
    result = engine.select_quest(
        [_sun_quest()], now=now, rng=random.Random(0),
        filters=engine.Filters(mode="abenteuer"), weather=weather,
    )
    assert result.quest is not None


def test_sonnenzeitwechsel_sommerzeit():
    # 29.03.2026: Um 01:00 UTC springt Berlin von CET (UTC+1) auf CEST (UTC+2).
    now_utc = utc_at(2026, 3, 29, 2, 0)  # = 04:00 CEST, nach dem Übergang
    now = now_utc.astimezone(BERLIN)
    assert now.utcoffset() == timedelta(hours=2)
    weather = _sun_weather(now_utc, 40)  # Ereignis in 40 Min = 02:40 UTC = 04:40 CEST
    result = engine.select_quest(
        [_sun_quest()], now=now, rng=random.Random(0),
        filters=engine.Filters(mode="abenteuer"), weather=weather,
    )
    assert result.quest is not None
    # Anzeige in lokaler Zeit: 04:40 Uhr
    assert result.sun_event.strftime("%H:%M") == "04:40"


# ---------------------------------------------------------------------------
# Tageslicht-Prüfung für Outdoor-Tag-Karten
# ---------------------------------------------------------------------------

def test_tageslicht_start_und_ende():
    now_utc = utc_at(2026, 6, 15, 8, 0)  # 10:00 Berlin
    now = now_utc.astimezone(BERLIN)
    sunrise = now_utc - timedelta(minutes=60)
    sunset_lange = now_utc + timedelta(hours=9)   # Karte (120 Min) endet 12:00 < Sunset
    sunset_kurz = now_utc + timedelta(hours=1)     # Karte endet nach Sonnenuntergang
    tag = quest("tag", 120, ort="draussen", zeit="tag", thema="Alb")

    weather_ok = engine.WeatherData(fresh=False, sun_available=True, sunrise_today=sunrise, sunset_today=sunset_lange)
    assert engine.select_quest([tag], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_ok).quest is not None

    weather_nicht = engine.WeatherData(fresh=False, sun_available=True, sunrise_today=sunrise, sunset_today=sunset_kurz)
    assert engine.select_quest([tag], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_nicht).quest is None

    # Ohne Sonendaten: feste Zeitfenster + Hinweis „Tageslicht selbst prüfen"
    weather_ohne = engine.WeatherData(fresh=False, sun_available=False)
    result = engine.select_quest([tag], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_ohne)
    assert result.quest is not None
    assert result.daylight_note


def test_tageslicht_pruefung_gilt_nicht_fuer_abend_karten():
    now_utc = utc_at(2026, 6, 15, 16, 0)  # 18:00 Berlin (abend)
    now = now_utc.astimezone(BERLIN)
    abend = quest("abend", 60, ort="draussen", zeit="abend", thema="Alb")
    weather = engine.WeatherData(fresh=False, sun_available=True, sunrise_today=now_utc - timedelta(hours=12), sunset_today=now_utc - timedelta(minutes=30))
    # Sonnenuntergang liegt in der Vergangenheit -> Abendkarte bleibt offered
    assert engine.select_quest([abend], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather).quest is not None


# ---------------------------------------------------------------------------
# Wettergewichtung (Abnahmeptest 9: Regen 59/60 %)
# ---------------------------------------------------------------------------

def test_regen_ab_60_halbiert_gewicht():
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    draussen = quest("draussen", 60, ort="draussen", zeit="tag", thema="Alb")

    weather_59 = weather_with_precip(now_utc, precip=59)
    result_59 = engine.select_quest([draussen], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_59)
    assert result_59.weight == 1.0

    weather_60 = weather_with_precip(now_utc, precip=60)
    result_60 = engine.select_quest([draussen], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_60)
    assert result_60.weight == 0.5


def test_gewichtung_nur_fuer_draussen():
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    drinnen = quest("innen", 60, ort="drinnen", zeit="tag", thema="Test")
    weather = weather_with_precip(now_utc, precip=90)
    result = engine.select_quest([drinnen], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather)
    assert result.weight == 1.0


def test_gewichtung_beeinflusst_auswahl_im_thema():
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    regen = quest("regen", 60, ort="draussen", zeit="tag", thema="Alb")
    trocken = quest("trocken", 60, ort="draussen", zeit="tag", thema="Alb")
    # Ein Draw sieht nur EIN Wetter-Objekt: daher je eine Karte mit passendem
    # Wetter zeichnen und die resultierenden Gewichte prüfen.
    weather_regen = engine.WeatherData(fresh=True, hourly=make_hourly(now_utc, precip=80))
    r1 = engine.select_quest([regen], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_regen)
    assert r1.weight == 0.5
    weather_trocken = engine.WeatherData(fresh=True, hourly=make_hourly(now_utc, precip=10))
    r2 = engine.select_quest([trocken], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_trocken)
    assert r2.weight == 1.0


def test_wetter_nicht_verfuegbar_neutral_und_hinweis():
    now_utc = utc_at(2026, 6, 15, 8, 0)
    now = now_utc.astimezone(BERLIN)
    draussen = quest("draussen", 60, ort="draussen", zeit="tag", thema="Alb")
    weather_alt = engine.WeatherData(fresh=False, hourly=make_hourly(now_utc, precip=90))
    result = engine.select_quest([draussen], now=now, rng=random.Random(0), filters=engine.Filters(), weather=weather_alt)
    assert result.quest is not None
    assert result.weight == 1.0
    assert result.weather_note == "Wetter nicht verfügbar"
    assert result.start_temp is None and result.max_precip is None


def test_leerer_pool_diagnose_cooldown_und_freigabe():
    now = berlin(2026, 6, 15, 10, 0)
    q = quest("t1", 30)
    decided = now.astimezone(UTC) - timedelta(hours=2)
    result = engine.select_quest(
        [q], now=now, rng=random.Random(0), filters=engine.Filters(),
        decisions={"t1": decision("skipped", decided)},
    )
    assert result.quest is None
    assert "cooldown" in result.blocked_by
    assert result.next_free == decided + timedelta(hours=24)


def test_leerer_pool_diagnose_filter():
    now = berlin(2026, 6, 15, 10, 0)
    q = quest("t1", 30, euro=5)
    result = engine.select_quest([q], now=now, rng=random.Random(0), filters=engine.Filters(budget=2))
    assert result.quest is None
    assert result.blocked_by == ("filter",)
