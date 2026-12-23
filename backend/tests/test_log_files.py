"""Logdateien mit Obergrenze (log_files, TV-14): nie über der Grenze, Fehler gehen zuletzt."""
import logging

from app.services.log_files import ERRORS, OPERATION, LogFiles


def _melden(dateien, stufe, text):
    dateien.emit(logging.LogRecord("probe", stufe, "", 0, text, None, None))


def test_grenze_haelt_und_fehler_bleiben_am_laengsten(tmp_path):
    dateien = LogFiles(tmp_path, limit=20_000, segment=2_000)
    _melden(dateien, logging.ERROR, "der erste Fehler")
    for n in range(1_000):
        _melden(dateien, logging.INFO, f"normale Meldung {n} " + "x" * 60)
        assert dateien.used() <= 20_000
    assert "der erste Fehler" in dateien.segments(ERRORS)[0].read_text()
    assert "normale Meldung 999" in dateien.segments(OPERATION)[-1].read_text()
    assert "normale Meldung 0 " not in dateien.segments(OPERATION)[0].read_text()


def test_auch_lauter_fehler_bleiben_unter_der_grenze(tmp_path):
    dateien = LogFiles(tmp_path, limit=20_000, segment=2_000)
    for n in range(1_000):
        _melden(dateien, logging.ERROR, f"Fehler {n} " + "x" * 60)
    assert dateien.used() <= 20_000
    assert "Fehler 999" in dateien.segments(ERRORS)[-1].read_text()


def test_kleinere_grenze_wirkt_auf_den_bestand_und_neustart_schreibt_weiter(tmp_path):
    dateien = LogFiles(tmp_path, limit=100_000, segment=2_000)
    for n in range(500):
        _melden(dateien, logging.INFO, f"Meldung {n} " + "x" * 60)
    dateien.limit = 10_000
    dateien.trim()
    assert dateien.used() <= 10_000
    stuecke = len(dateien.segments(OPERATION))
    _melden(LogFiles(tmp_path, limit=10_000, segment=2_000), logging.INFO, "nach dem Neustart")
    assert len(dateien.segments(OPERATION)) <= stuecke + 1


def test_ausgefallene_platte_stoert_nicht(tmp_path):
    (tmp_path / "datei").touch()
    _melden(LogFiles(tmp_path / "datei"), logging.ERROR, "nirgends hin")
