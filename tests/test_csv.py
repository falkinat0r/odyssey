"""CSV-Vertrag-Tests (Pflichtenheft „CSV-Vertrag"): Parser, Validierung,
Vorschau, Upload/Bestätigung, Export/Round-Trip und Seed.

Jeder einzelne Fehler blockiert den Import (Alles-oder-nichts).
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app import csvio, db as dbmod, store
from app.timeutil import UTC

from conftest import seed_quest_rows

HEADER_LINE = "id;titel;auftrag;thema;minuten;euro;ort;zeit;aktiv"


def csv_bytes(*lines: str, bom: bool = False) -> bytes:
    text = "\n".join((HEADER_LINE, *lines)) + "\n"
    data = text.encode("utf-8")
    return b"\xef\xbb\xbf" + data if bom else data


def valid_line(quest_id: str = "t001", **overrides) -> str:
    fields = {
        "id": quest_id,
        "titel": "Testquest",
        "auftrag": "Erledige etwas Konkretes.",
        "thema": "Test",
        "minuten": "30",
        "euro": "0",
        "ort": "drinnen",
        "zeit": "egal",
        "aktiv": "1",
    }
    fields.update(overrides)
    return ";".join(fields[name] for name in csvio.HEADER)


# ---------------------------------------------------------------------------
# Parse und Validierung
# ---------------------------------------------------------------------------

def test_gueltige_datei_parse_ohne_fehler():
    result = csvio.parse_and_validate(csv_bytes(valid_line(), valid_line("t002")))
    assert result["fatal"] is None
    assert result["errors"] == []
    assert len(result["rows"]) == 2
    assert result["rows"][0]["id"] == "t001"
    assert result["rows"][0]["minuten"] == 30
    assert result["rows"][0]["aktiv"] == 1


def test_bom_wird_akzeptiert():
    result = csvio.parse_and_validate(csv_bytes(valid_line(), bom=True))
    assert result["fatal"] is None
    assert result["rows"][0]["id"] == "t001"


def test_kopfzeile_muss_exakt_passed():
    result = csvio.parse_and_validate(b"id;titel;auftrag;thema;minuten;euro;ort;zeit\na;b;c;d;1;0;drinnen;egal\n")
    assert result["fatal"] == "Kopfzeile"
    assert result["rows"] == []


def test_kopfzeile_reihenfolge_zählt():
    wrong = "titel;id;auftrag;thema;minuten;euro;ort;zeit;aktiv\n"
    result = csvio.parse_and_validate(wrong.encode("utf-8"))
    assert result["fatal"] == "Kopfzeile"


def test_leere_datei():
    result = csvio.parse_and_validate(b"")
    assert result["fatal"] == "Leer"


def test_nicht_utf8():
    result = csvio.parse_and_validate(b"id;titel;\xff\xfe\xfd")
    assert result["fatal"] == "Kodierung"


def test_datei_zu_gross():
    raw = csv_bytes(valid_line()) + b"x" * (csvio.MAX_FILE_BYTES + 10)
    result = csvio.parse_and_validate(raw)
    assert result["fatal"] == "Datei zu groß"


def test_zu_viele_zeilen():
    lines = [valid_line(f"t{i:04d}") for i in range(csvio.MAX_ROWS + 1)]
    result = csvio.parse_and_validate(csv_bytes(*lines))
    assert result["fatal"] == "Zeilenanzahl"


def test_id_muster():
    for bad in ("T001", "1t00", "ab", "t001!", "-t01", "=t01", "t001x y"):
        result = csvio.parse_and_validate(csv_bytes(valid_line(bad)))
        assert result["errors"], bad
        assert any(e["feld"] == "id" for e in result["errors"]), bad
    for good in ("t01", "abc", "t-01_x", "t_0", "a" * 40):
        result = csvio.parse_and_validate(csv_bytes(valid_line(good)))
        assert result["errors"] == [], good


def test_textgrenzen_und_steuerzeichen():
    result = csvio.parse_and_validate(csv_bytes(valid_line(titel="x" * 71)))
    assert any(e["feld"] == "titel" for e in result["errors"])
    result = csvio.parse_and_validate(csv_bytes(valid_line(auftrag="x" * 401)))
    assert any(e["feld"] == "auftrag" for e in result["errors"])
    result = csvio.parse_and_validate(csv_bytes(valid_line(thema="x" * 31)))
    assert any(e["feld"] == "thema" for e in result["errors"])
    # Genau an den Grenzen: gültig
    result = csvio.parse_and_validate(csv_bytes(valid_line(titel="x" * 70, auftrag="x" * 400, thema="x" * 30)))
    assert result["errors"] == []


def test_formelzeichen_blockiert():
    for prefix in ("=", "+", "-", "@"):
        result = csvio.parse_and_validate(csv_bytes(valid_line(titel=f"{prefix}SUM(A1)")))
        assert any(e["feld"] == "titel" for e in result["errors"]), prefix


def test_pflichtfelder_duerfen_nicht_leer_sein():
    result = csvio.parse_and_validate(csv_bytes(valid_line(titel="", auftrag="  ")))
    assert {e["feld"] for e in result["errors"]} >= {"titel", "auftrag"}


def test_minuten_und_euro_grenzen():
    result = csvio.parse_and_validate(csv_bytes(valid_line(minuten="0"), valid_line("t002", minuten="1441")))
    assert len(result["errors"]) == 2
    result = csvio.parse_and_validate(csv_bytes(valid_line(minuten="1"), valid_line("t002", minuten="1440")))
    assert result["errors"] == []
    result = csvio.parse_and_validate(csv_bytes(valid_line(euro="-1")))
    assert result["errors"], "negative Euro abgelehnt"
    result = csvio.parse_and_validate(csv_bytes(valid_line(euro="1000")))
    assert result["errors"]
    result = csvio.parse_and_validate(csv_bytes(valid_line(euro="0"), valid_line("t002", euro="999")))
    assert result["errors"] == []
    result = csvio.parse_and_validate(csv_bytes(valid_line(minuten="3.5")))
    assert result["errors"], "Dezimalzahlen abgelehnt"


def test_enum_werte():
    result = csvio.parse_and_validate(csv_bytes(valid_line(ort="ueben", zeit="nacht", aktiv="ja")))
    assert {e["feld"] for e in result["errors"]} == {"ort", "zeit", "aktiv"}


def test_doppelte_ids_in_datei_blockieren():
    result = csvio.parse_and_validate(csv_bytes(valid_line("t001"), valid_line("t001")))
    assert any("ublette" in e["meldung"] or "Dublette" in e["meldung"] for e in result["errors"])


def test_falsche_feldanzahl():
    result = csvio.parse_and_validate(csv_bytes("t001;zu;wenig"))
    assert any(e["feld"] == "aufbau" for e in result["errors"])


def test_doppelquotes_werden_geparst():
    # CSV-ESC: Doppelquotes werden verdoppelt ("" = ein echtes Anführungszeichen)
    line = 't001;"Quest; mit Semikolon";"Saga, ""heldenhaft""";Test;30;0;drinnen;egal;1'
    result = csvio.parse_and_validate(csv_bytes(line))
    assert result["errors"] == []
    assert result["rows"][0]["titel"] == "Quest; mit Semikolon"
    assert result["rows"][0]["auftrag"] == 'Saga, "heldenhaft"'


# ---------------------------------------------------------------------------
# Vorschau und Bestätigung
# ---------------------------------------------------------------------------

def test_vorschau_zaehlt_neu_geaendert_unveraendert(db_conn):
    # sq002 exakt wie im Seed bauen (für „unverändert"):
    seed_row = db_conn.execute("SELECT * FROM quests WHERE id = 'sq002'").fetchone()
    raw = csv_bytes(
        valid_line("neu01"),
        valid_line("sq001", titel="Neuer Titel"),
        valid_line(
            "sq002",
            titel=seed_row["titel"],
            auftrag=seed_row["auftrag"],
            thema=seed_row["thema"],
            minuten=str(seed_row["minuten"]),
            euro=str(seed_row["euro"]),
            ort=seed_row["ort"],
            zeit=seed_row["zeit"],
            aktiv=str(seed_row["aktiv"]),
        ),
    )
    parsed = csvio.parse_and_validate(raw)
    preview = csvio.build_preview(db_conn, parsed)
    assert preview["counts"]["neu"] == 1
    assert preview["counts"]["geaendert"] == 1
    assert preview["counts"]["unveraendert"] == 1
    assert preview["changes"][0]["id"] == "sq001"
    assert "titel" in preview["changes"][0]["aenderungen"]


def test_bestätigung_upsert_transaktional(db_conn):
    now = datetime.now(UTC).replace(microsecond=0)
    result = csvio.prepare_import(db_conn, csv_bytes(valid_line("neu01"), valid_line("neu02")))
    assert not result["blocked"]
    summary = csvio.confirm_import(db_conn, result["token"], now)
    assert summary == {"importiert": 2, "aktualisiert": 0, "unveraendert": 0}
    assert dbmod.get_meta(db_conn, "seeded")  # Seed bleibt markiert
    quest = store.get_quest(db_conn, "neu01")
    assert quest is not None and quest["titel"] == "Testquest"


def test_bestätigung_ohne_token_blockiert(db_conn):
    with pytest.raises(csvio.ImportError_):
        csvio.confirm_import(db_conn, "gibt-es-nicht", datetime.now(UTC))


def test_vorschau_ist_einmal_verwendbar(db_conn):
    now = datetime.now(UTC).replace(microsecond=0)
    result = csvio.prepare_import(db_conn, csv_bytes(valid_line("neu01")))
    csvio.confirm_import(db_conn, result["token"], now)
    with pytest.raises(csvio.ImportError_):
        csvio.confirm_import(db_conn, result["token"], now)


def test_katalog_aenderung_seit_vorschau_blockiert(db_conn):
    now = datetime.now(UTC).replace(microsecond=0)
    result = csvio.prepare_import(db_conn, csv_bytes(valid_line("neu01")))
    # Katalog ändern (aktiv-Schalter erhöht die Katalogversion)
    store.set_quest_aktiv(db_conn, "sq001", False)
    with pytest.raises(csvio.ImportError_):
        csvio.confirm_import(db_conn, result["token"], now)


def test_import_mit_fehler_blockiert_alle_zeilen(db_conn):
    result = csvio.prepare_import(
        db_conn, csv_bytes(valid_line("gut01"), valid_line("bad01", minuten="0"))
    )
    assert result["preview"]["counts"]["fehler"] == 1
    # Bestätigung wäre trotz gemischter Datei komplett gesperrt:
    now = datetime.now(UTC).replace(microsecond=0)
    with pytest.raises(csvio.ImportError_):
        csvio.confirm_import(db_conn, result["token"], now)
    assert store.get_quest(db_conn, "gut01") is None


def test_fataler_fehler_liefert_token_none(db_conn):
    result = csvio.prepare_import(db_conn, b"falsche;kopfzeile\n")
    assert result["blocked"] and result["token"] is None
    assert result["preview"]["counts"]["fehler"] == 1


def test_ueber_720_minuten_ist_altimport_not_kein_fehler(db_conn):
    result = csvio.prepare_import(db_conn, csv_bytes(valid_line("lang01", minuten="800")))
    assert result["preview"]["counts"]["fehler"] == 0
    assert result["preview"]["ausserhalb_angebots"] == ["lang01"]
    now = datetime.now(UTC).replace(microsecond=0)
    summary = csvio.confirm_import(db_conn, result["token"], now)
    assert summary["importiert"] == 1
    quest = store.get_quest(db_conn, "lang01")
    assert quest["minuten"] == 800  # gespeichert, wird aber nie angeboten


def test_import_laesst_hidden_und_fehlende_ids_unberuehrt(db_conn):
    # IDs aus dem Seed-Katalog ableiten (katalog-agnostisch):
    rows = seed_quest_rows()
    ziel_id, andere_id = rows[0]["id"], rows[1]["id"]
    store.set_quest_hidden(db_conn, ziel_id, True)
    result = csvio.prepare_import(db_conn, csv_bytes(valid_line(ziel_id, titel="Neu")))
    now = datetime.now(UTC).replace(microsecond=0)
    csvio.confirm_import(db_conn, result["token"], now)
    quest = store.get_quest(db_conn, ziel_id)
    assert quest["hidden"] == 1  # hidden bleibt Nutzerzustand
    assert quest["titel"] == "Neu"
    # Nicht enthaltene IDs bleiben erhalten:
    assert store.get_quest(db_conn, andere_id) is not None


# ---------------------------------------------------------------------------
# Export und Round-Trip
# ---------------------------------------------------------------------------

def test_export_enthält_alle_zeilen_ohne_hidden_spalte(db_conn):
    # IDs aus dem Seed-Katalog ableiten (katalog-agnostisch):
    rows = seed_quest_rows()
    verborgen_id, inaktiv_id = rows[0]["id"], rows[1]["id"]
    store.set_quest_hidden(db_conn, verborgen_id, True)
    store.set_quest_aktiv(db_conn, inaktiv_id, False)
    data = csvio.export_csv(db_conn)
    text = data.decode("utf-8")
    lines = text.strip().split("\n")
    assert lines[0] == HEADER_LINE
    assert len(lines) == 1 + len(seed_quest_rows())  # Kopfzeile + Katalogzeilen
    assert "hidden" not in lines[0]
    # Verborgene und inaktive Zeilen sind im Export enthalten:
    assert any(line.startswith(f"{verborgen_id};") for line in lines)
    zeile = [line for line in lines if line.startswith(f"{inaktiv_id};")][0]
    assert zeile.endswith(";0")  # aktiv = 0


def test_export_roundtrip_behaelt_zustand(db_conn):
    verborgen_id = seed_quest_rows()[0]["id"]  # katalog-agnostisch
    store.set_quest_hidden(db_conn, verborgen_id, True)
    before = {row["id"]: dict(row) for row in store.fetch_quests(db_conn)}
    data = csvio.export_csv(db_conn)
    # Rückimport in dieselbe DB: alles unverändert
    result = csvio.prepare_import(db_conn, data)
    assert result["preview"]["counts"]["geaendert"] == 0
    assert result["preview"]["counts"]["unveraendert"] == len(seed_quest_rows())
    now = datetime.now(UTC).replace(microsecond=0)
    summary = csvio.confirm_import(db_conn, result["token"], now)
    assert summary["unveraendert"] == len(seed_quest_rows())
    after = {row["id"]: dict(row) for row in store.fetch_quests(db_conn)}
    assert before == after
    assert store.get_quest(db_conn, verborgen_id)["hidden"] == 1


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------

def test_seed_ungenuelte_datei_wirft_fehler(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_bytes(csv_bytes(valid_line(minuten="0")))
    conn = dbmod.connect(tmp_path / "seed.db")
    dbmod.init_schema(conn)
    from app.timeutil import utc_now

    with pytest.raises(csvio.ImportError_):
        csvio.seed_if_needed(conn, bad, utc_now())
    assert dbmod.quest_count(conn) == 0
    assert not dbmod.is_seeded(conn)
    conn.close()


def test_seed_gültige_datei_markiert_geseedet(tmp_path):
    good = tmp_path / "good.csv"
    good.write_bytes(csv_bytes(valid_line("sq001"), valid_line("sq002")))
    conn = dbmod.connect(tmp_path / "seed.db")
    dbmod.init_schema(conn)
    from app.timeutil import utc_now

    assert csvio.seed_if_needed(conn, good, utc_now()) is True
    assert dbmod.is_seeded(conn)
    assert dbmod.quest_count(conn) == 2
    # Zweiter Aufruf seedet nicht erneut:
    assert csvio.seed_if_needed(conn, good, utc_now()) is False
    conn.close()


def test_mitgelieferte_quests_csv_ist_valide():
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "quests.csv"
    result = csvio.parse_and_validate(path.read_bytes())
    assert result["fatal"] is None
    assert result["errors"] == []
    assert len(result["rows"]) == len(seed_quest_rows())