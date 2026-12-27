"""Gamification: Erfahrungspunkte, Level und Erfolge (Pflichtenheft L9, V0.2 ausgebaut).

XP-Regeln (unverändert laut Pflichtenheft):
- Bis 15 Minuten: 10 XP, 16–60: 20 XP, 61–120: 30 XP,
  Abenteuer (121–240): 40 XP, Tagesausflug (241–720): 50 XP.
- Gezählt wird nur started → done, anhand des Snapshots (historisch stabil).
- Level = 1 + ganzzahliger Anteil von Gesamt-XP / 100; Rest modulo 100 als
  Fortschritt. Keine Bonuspunkte.
- Die Buchung erfolgt im selben Datenbank-Commit wie der Abschluss, mit
  run_id als Primärschlüssel (doppelte Vergabe ist damit unmöglich).

V0.2-Ausbau (freigegebene Abweichung vom „sechs Erfolge“- Wortlaut):
- Ränge: Die Level-Formel bleibt rein numerisch (100 XP pro Level); jeder
  Level-Bereich trägt jedoch einen Odyssey-Rang als Etikett (siehe RANKS).
- Stufen: Fünf Erfolg-Familien haben Bronze/Silber/Gold. Die Bestands-Codes
  bleiben als Bronze-Stufe erhalten – keine Migration, Idempotenz bleibt.
- Neue Familien: Ausdauer (Abschlüsse insgesamt) und Themenspezialist
  (verschiedene Quests je Thema).
- Geheimnisse: Fünf versteckte Erfolge, die erst bei Freischaltung ihren
  Namen zeigen; zuvor erscheinen sie als „???“ mit vagem Hinweis.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from . import store

# XP-Tabelle (Grenzen inklusiv, abgeleitet von den Snapshot-Minuten)
XP_TIERS: tuple[tuple[int, int], ...] = (
    (15, 10),
    (60, 20),
    (120, 30),
    (240, 40),
    (720, 50),
)
XP_DAYTRIP_FALLBACK = 50  # > 720 wird nie angeboten; defensiv Tagesausflug


def xp_for_minutes(minuten: int) -> int:
    for ceiling, xp in XP_TIERS:
        if minuten <= ceiling:
            return xp
    return XP_DAYTRIP_FALLBACK


# ---------------------------------------------------------------------------
# Ränge (V0.2): rein numerisches Level (100 XP pro Level), aber mit Etikett.
# Untergrenze inklusive; der letzte Eintrag gilt bis unendlich.
# ---------------------------------------------------------------------------

RANKS: tuple[tuple[int, str], ...] = (
    (1, "Aufbruch"),
    (5, "Wanderer"),
    (10, "Pfadfinder"),
    (20, "Entdecker"),
    (40, "Wegmeister"),
    (70, "Legendär"),
)


def rank_for_level(level: int) -> str:
    """Rang-Name für ein Level (Untergrenze inklusiv); Standard: erster Rang."""
    name = RANKS[0][1]
    for unter_grenze, kandidant in RANKS:
        if level >= unter_grenze:
            name = kandidant
    return name


def level_info(total_xp: int) -> dict:
    """Level = 1 + floor(Gesamt-XP / 100); Fortschritt = Rest modulo 100.

    Seit V0.2 trägt das Ergebnis zusätzlich den Rang-Name (``rank``).
    """
    level = 1 + total_xp // 100
    return {
        "level": level,
        "rank": rank_for_level(level),
        "xp_total": total_xp,
        "xp_in_level": total_xp % 100,
        "xp_next_level": (total_xp // 100 + 1) * 100,
    }


# ---------------------------------------------------------------------------
# Erfolg-Register (V0.2: 27 Einträge – Familien mit Stufen + Geheimnisse)
# ---------------------------------------------------------------------------

STUFEN_LABELS: dict[str, str] = {"bronze": "Bronze", "silber": "Silber", "gold": "Gold"}


def _ach(
    code: str,
    familie: str | None,
    familie_label: str | None,
    stufe: str | None,
    name: str,
    beschreibung: str,
    metrik: str | None,
    schwellenwert: int | None,
    geheim: bool = False,
    hinweis: str | None = None,
) -> dict:
    """Ein Eintrag im Erfolg-Register.

    Nicht-Geheimnisse zählen eine Metrik aus der Historie (Schwelle inkl.);
    Geheimnisse sind Bool-Prüfungen (``code`` im Bool-Dictionary von
    ``_historie``) und tragen einen vagen Hinweis für die gesperrte Anzeige.
    """
    return {
        "code": code,
        "familie": familie,
        "familie_label": familie_label,
        "stufe": stufe,
        "stufe_label": STUFEN_LABELS.get(stufe) if stufe else None,
        "name": name,
        "beschreibung": beschreibung,
        "metrik": metrik,
        "schwellenwert": schwellenwert,
        "geheim": geheim,
        "hinweis": hinweis,
    }


# Reihenfolge = Anzeigereihenfolge und Prüfreihenfolge (bestimmt auch die
# Reihenfolge neu freigeschalteter Erfolge in der Abschluss-Bestätigung).
ACHIEVEMENTS: tuple[dict, ...] = (
    # Einzelfall ohne Stufe (bestand).
    _ach("losgezogen", "losgezogen", "Losgezogen", None, "Losgezogen",
         "Erste Quest abgeschlossen.", "abschluesse", 1),
    # Stufen-Familien: Bronze behält den Bestands-Code (keine Migration),
    # Silber/Gold kommen dazu.
    _ach("fuenf_auf_einen_streich", "fuenf", "Fünf auf einen Streich", "bronze",
         "Fünf auf einen Streich", "Fünf verschiedene Quests abgeschlossen.",
         "verschiedene_ids", 5),
    _ach("fuenf_auf_einen_streich_silber", "fuenf", "Fünf auf einen Streich", "silber",
         "Fünf auf einen Streich", "Fünfzehn verschiedene Quests abgeschlossen.",
         "verschiedene_ids", 15),
    _ach("fuenf_auf_einen_streich_gold", "fuenf", "Fünf auf einen Streich", "gold",
         "Fünf auf einen Streich", "Dreißig verschiedene Quests abgeschlossen.",
         "verschiedene_ids", 30),
    _ach("frische_luft", "frische_luft", "Frische Luft", "bronze", "Frische Luft",
         "Drei Quests draußen abgeschlossen.", "draussen_abschluesse", 3),
    _ach("frische_luft_silber", "frische_luft", "Frische Luft", "silber", "Frische Luft",
         "Zehn Quests draußen abgeschlossen.", "draussen_abschluesse", 10),
    _ach("frische_luft_gold", "frische_luft", "Frische Luft", "gold", "Frische Luft",
         "Fünfundzwanzig Quests draußen abgeschlossen.", "draussen_abschluesse", 25),
    _ach("querbeet", "querbeet", "Querbeet", "bronze", "Querbeet",
         "Vier verschiedene Themen abgeschlossen.", "verschiedene_themen", 4),
    _ach("querbeet_silber", "querbeet", "Querbeet", "silber", "Querbeet",
         "Sieben verschiedene Themen abgeschlossen.", "verschiedene_themen", 7),
    _ach("querbeet_gold", "querbeet", "Querbeet", "gold", "Querbeet",
         "Zehn verschiedene Themen abgeschlossen.", "verschiedene_themen", 10),
    _ach("goldene_stunde", "goldene_stunde", "Goldene Stunde", "bronze", "Goldene Stunde",
         "Eine Sonnenaufgangs- oder Sonnenuntergangs-Karte abgeschlossen.",
         "sonnen_abschluesse", 1),
    _ach("goldene_stunde_silber", "goldene_stunde", "Goldene Stunde", "silber",
         "Goldene Stunde", "Fünf Sonnenaufgangs- oder Sonnenuntergangs-Karten abgeschlossen.",
         "sonnen_abschluesse", 5),
    _ach("goldene_stunde_gold", "goldene_stunde", "Goldene Stunde", "gold",
         "Goldene Stunde", "Zehn Sonnenaufgangs- oder Sonnenuntergangs-Karten abgeschlossen.",
         "sonnen_abschluesse", 10),
    _ach("tagesreise", "tagesreise", "Tagesreise", "bronze", "Tagesreise",
         "Erste Tagesausflug-Karte abgeschlossen.", "tagesausflug_abschluesse", 1),
    _ach("tagesreise_silber", "tagesreise", "Tagesreise", "silber", "Tagesreise",
         "Fünf Tagesausflüge abgeschlossen.", "tagesausflug_abschluesse", 5),
    _ach("tagesreise_gold", "tagesreise", "Tagesreise", "gold", "Tagesreise",
         "Zehn Tagesausflüge abgeschlossen.", "tagesausflug_abschluesse", 10),
    # Neue Familien (V0.2).
    _ach("ausdauer_bronze", "ausdauer", "Ausdauer", "bronze", "Ausdauer",
         "Zehn Quests abgeschlossen.", "abschluesse", 10),
    _ach("ausdauer_silber", "ausdauer", "Ausdauer", "silber", "Ausdauer",
         "Fünfundzwanzig Quests abgeschlossen.", "abschluesse", 25),
    _ach("ausdauer_gold", "ausdauer", "Ausdauer", "gold", "Ausdauer",
         "Fünfzig Quests abgeschlossen.", "abschluesse", 50),
    _ach("themenspezialist_bronze", "themenspezialist", "Themenspezialist", "bronze",
         "Themenspezialist", "Fünf verschiedene Quests aus einem Thema abgeschlossen.",
         "themenspezialist", 5),
    _ach("themenspezialist_silber", "themenspezialist", "Themenspezialist", "silber",
         "Themenspezialist", "Zehn verschiedene Quests aus einem Thema abgeschlossen.",
         "themenspezialist", 10),
    _ach("themenspezialist_gold", "themenspezialist", "Themenspezialist", "gold",
         "Themenspezialist", "Fünfzehn verschiedene Quests aus einem Thema abgeschlossen.",
         "themenspezialist", 15),
    # Geheimnisse: erst bei Freischaltung sichtbar; sonst „???“ + Hinweis.
    _ach("null_kosten", None, None, None, "Null-Kosten",
         "Eine Quest mit 0-€-Budget abgeschlossen.", None, None,
         geheim=True, hinweis="Nicht jedes Abenteuer kostet Geld."),
    _ach("legendensucher", None, None, None, "Legendensucher",
         "Eine Quest aus dem Thema „Legendary“ abgeschlossen.", None, None,
         geheim=True, hinweis="Ein Thema hält, was es verspricht."),
    _ach("regenritter", None, None, None, "Regenritter",
         "Eine Outdoor-Quest trotz mindestens 60 % Regenrisiko abgeschlossen.",
         None, None, geheim=True, hinweis="Manche Helden lachen im Regen."),
    _ach("nachteule", None, None, None, "Nachteule",
         "Eine Abend-Quest abgeschlossen.", None, None,
         geheim=True, hinweis="Manche Ideen kommen erst nach Sonnenuntergang."),
    _ach("doppelgaenger", None, None, None, "Doppelgänger",
         "Dieselbe Quest zweimal abgeschlossen.", None, None,
         geheim=True, hinweis="Irgendwann lohnt sich der Blick zurück."),
)

ACHIEVEMENT_BY_CODE = {achievement["code"]: achievement for achievement in ACHIEVEMENTS}


def display_name(code: str) -> str | None:
    """Anzeigename inkl. Stufe, z. B. „Fünf auf einen Streich · Silber“."""
    achievement = ACHIEVEMENT_BY_CODE.get(code)
    if achievement is None:
        return None
    if achievement["stufe_label"]:
        return f"{achievement['name']} · {achievement['stufe_label']}"
    return achievement["name"]


def achievement_details(code: str) -> dict | None:
    return ACHIEVEMENT_BY_CODE.get(code)


# ---------------------------------------------------------------------------
# Historie -> Metriken (Snapshots, nicht Katalog; eine Pass über alle done)
# ---------------------------------------------------------------------------

def _historie(conn: sqlite3.Connection) -> dict:
    """Alle Zählwerte für Erfolge aus abgeschlossenen Runs berechnen.

    Liefert ``{"werte": {metrik: int}, "booleans": {code: bool}}``.
    Regenritter wertet das eingefrorene ``context.max_precip`` des Runs aus
    (nur Ziehungen ab V0.2 tragen dieses Feld; Alt-Runs lösen nie aus).
    """
    rows = conn.execute(
        "SELECT snapshot, context FROM runs WHERE status = 'done'"
    ).fetchall()
    paare: list[tuple[dict, dict]] = []
    for row in rows:
        snapshot = json.loads(row["snapshot"])
        context = json.loads(row["context"]) if row["context"] else {}
        paare.append((snapshot, context))

    ids_pro_thema: dict[str, set] = {}
    quest_zaehlungen: dict[str, int] = {}
    for snapshot, _ in paare:
        ids_pro_thema.setdefault(snapshot["thema"], set()).add(snapshot["id"])
        quest_zaehlungen[snapshot["id"]] = quest_zaehlungen.get(snapshot["id"], 0) + 1

    werte = {
        "abschluesse": len(paare),
        "verschiedene_ids": len({snapshot["id"] for snapshot, _ in paare}),
        "draussen_abschluesse": sum(
            1 for snapshot, _ in paare if snapshot["ort"] == "draussen"
        ),
        "verschiedene_themen": len(ids_pro_thema),
        "sonnen_abschluesse": sum(
            1 for snapshot, _ in paare if snapshot["zeit"] in ("sunrise", "sunset")
        ),
        "tagesausflug_abschluesse": sum(
            1 for snapshot, _ in paare if snapshot["minuten"] > 240
        ),
        "themenspezialist": max(
            (len(ids) for ids in ids_pro_thema.values()), default=0
        ),
    }
    booleans = {
        "null_kosten": any(int(snapshot["euro"]) == 0 for snapshot, _ in paare),
        "legendensucher": any(
            snapshot["thema"] == "Legendary" for snapshot, _ in paare
        ),
        "regenritter": any(
            snapshot["ort"] == "draussen" and (context.get("max_precip") or 0) >= 60
            for snapshot, context in paare
        ),
        "nachteule": any(snapshot["zeit"] == "abend" for snapshot, _ in paare),
        "doppelgaenger": any(n >= 2 for n in quest_zaehlungen.values()),
    }
    return {"werte": werte, "booleans": booleans}


def _erfuellt(conn: sqlite3.Connection) -> dict[str, bool]:
    """Schwellen-/Bool-Prüfung je Erfolg-Code aus der Historie."""
    historie = _historie(conn)
    werte = historie["werte"]
    booleans = historie["booleans"]
    result: dict[str, bool] = {}
    for achievement in ACHIEVEMENTS:
        if achievement["geheim"]:
            result[achievement["code"]] = booleans.get(achievement["code"], False)
        else:
            result[achievement["code"]] = (
                werte.get(achievement["metrik"], 0) >= achievement["schwellenwert"]
            )
    return result


def check_achievements(conn: sqlite3.Connection, run_id: str, now: datetime) -> list[str]:
    """Schaltet Erfolge frei und gibt die neu freigeschalteten Codes zurück.

    Muss im selben Commit wie der Abschluss aufgerufen werden.
    """
    erfuellt = _erfuellt(conn)
    already = set(store.unlocked_achievements(conn))
    newly: list[str] = []
    for achievement in ACHIEVEMENTS:
        code = achievement["code"]
        if erfuellt[code] and code not in already:
            if store.unlock_achievement(conn, code, run_id, now):
                newly.append(code)
    return newly


def achievement_overview(conn: sqlite3.Connection) -> dict:
    """Gruppierter Gesamtstatus für die Fortschrittsseite (V0.2).

    Familien (mit Stufen) in Register-Reihenfolge, Geheimnisse separat.
    Jeder Eintrag trägt ``unlocked``, ``unlocked_at`` (UTC-ISO), ``aktuell``
    und ``schwellenwert`` (nur zählende Erfolge) für die dezente
    Fortschrittsanzeige gesperrter Stufen.
    """
    historie = _historie(conn)
    werte = historie["werte"]
    unlocked = store.unlocked_achievements(conn)
    familien: dict[str, dict] = {}
    geheimnisse: list[dict] = []
    for achievement in ACHIEVEMENTS:
        unlocked_at = unlocked.get(achievement["code"])
        eintrag: dict = {
            "code": achievement["code"],
            "name": display_name(achievement["code"]),
            "beschreibung": achievement["beschreibung"],
            "stufe_label": achievement["stufe_label"],
            "geheim": achievement["geheim"],
            "hinweis": achievement["hinweis"],
            "unlocked": unlocked_at is not None,
            "unlocked_at": unlocked_at,
            "aktuell": werte.get(achievement["metrik"]) if achievement["metrik"] else None,
            "schwellenwert": achievement["schwellenwert"],
        }
        if achievement["geheim"]:
            geheimnisse.append(eintrag)
        else:
            gruppe = familien.setdefault(
                achievement["familie"],
                {"label": achievement["familie_label"], "einschlaege": []},
            )
            gruppe["einschlaege"].append(eintrag)
    return {
        "familien": list(familien.values()),
        "geheimnisse": geheimnisse,
        "freigeschaltet": len(unlocked),
        "gesamt": len(ACHIEVEMENTS),
    }