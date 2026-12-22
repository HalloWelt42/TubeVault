"""
Eigene Leseverbindungen für Hintergrundarbeiten und Bedeutungssuche (db.background, db.search, TV-5).

Kontrakt: Eine lange Abfrage dort hält die Hauptverbindung nicht auf, weder beim Lesen noch beim Schreiben, und beide
halten sich nicht gegenseitig auf. Sie lesen nur, sehen Festgeschriebenes und leben mit der Hauptverbindung auf und ab.
"""
import asyncio
import sqlite3
import time

import pytest

from app.services import sicherung

ENDLOS = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"


@pytest.mark.parametrize("belegt, frei", [("background", "search"), ("search", "background")])
async def test_lange_abfrage_haelt_niemanden_sonst_auf(test_db, belegt, frei):
    belegt, frei = getattr(test_db, belegt), getattr(test_db, frei)
    lang = asyncio.create_task(belegt.fetch_val(ENDLOS))               # endet nie von selbst
    await asyncio.sleep(0.1)
    async with asyncio.timeout(5):
        await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('v1', 'x', 'ready')")
        assert await test_db.fetch_val("SELECT COUNT(*) FROM videos") == 1
        assert await frei.fetch_val("SELECT COUNT(*) FROM videos") == 1
    assert not lang.done()
    await belegt.conn.interrupt()
    with pytest.raises(sqlite3.OperationalError):
        await lang


async def test_sieht_festgeschriebenes_und_schreibt_nie(test_db):
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('v1', 'x', 'ready')")
    assert (await test_db.background.fetch_one("SELECT id FROM videos"))["id"] == "v1"
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        await test_db.background.fetch_all("DELETE FROM videos")


async def test_trennen_wartet_nicht_auf_lange_abfrage(test_db):
    lang = asyncio.create_task(test_db.background.fetch_val(ENDLOS))
    await asyncio.sleep(0.1)
    beginn = time.monotonic()
    await test_db.disconnect()
    assert time.monotonic() - beginn < 5
    with pytest.raises(sqlite3.OperationalError):
        await lang
    await test_db.connect()                                            # wie nach dem Zurückspielen
    assert await test_db.background.fetch_val("SELECT 1") == await test_db.search.fetch_val("SELECT 1") == 1


async def test_sicherung_laeuft_neben_dem_schreiben(test_db, tmp_path):
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('v1', 'x', 'ready')")
    await test_db.conn.execute("INSERT INTO videos (id, title, status) VALUES ('offen', 'x', 'ready')")   # nicht fest
    ziel = tmp_path / "kopie's.db"                                     # Name mit Anführungszeichen
    await sicherung.kopieren(ziel)
    await test_db.commit()
    with sqlite3.connect(ziel) as kopie:
        assert [r[0] for r in kopie.execute("SELECT id FROM videos")] == ["v1"]
        assert kopie.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
