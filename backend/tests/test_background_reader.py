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


async def test_verstreute_zeilen_liest_die_suche_gleichzeitig(test_db):
    """fetch_scattered liefert jede Zeile genau einmal, bei vielen Kennungen auf alle Verbindungen verteilt (TV-7)."""
    await test_db.conn.executemany("INSERT INTO videos (id, title, status) VALUES (?, 'x', ?)",
                                   [(f"v{i:04}", "ready" if i % 2 else "error") for i in range(1001)])
    await test_db.commit()
    sql = "SELECT id FROM videos WHERE status = ? AND id IN (SELECT value FROM json_each(?))"
    for anzahl in (0, 1, 7, 200, 201, 1001):
        ids = [f"v{i:04}" for i in reversed(range(anzahl))]
        zeilen = await test_db.search.fetch_scattered(sql, ids, ("ready",))
        assert sorted(z["id"] for z in zeilen) == [f"v{i:04}" for i in range(anzahl) if i % 2]


async def test_getrennte_suche_laesst_keinen_helfer_offen(test_db):
    await test_db.disconnect()
    assert all(helfer._connection is None for helfer in test_db.search._helpers)
    await test_db.connect()
    assert all([await helfer.fetch_val("SELECT 1") for helfer in test_db.search._helpers])


@pytest.mark.parametrize("schreiben", ["ueber_execute", "ueber_conn"])
async def test_sperre_von_aussen_hinterlaesst_keine_alte_sicht(test_db, schreiben):
    """Schreibt ein anderes Programm in die Datenbank, scheitert höchstens dieses eine Schreiben. Danach sieht TubeVault
    den neuen Stand und schreibt weiter, ohne Neustart (HELF-288)."""
    await test_db.conn.execute("PRAGMA busy_timeout=50")
    neu = "INSERT INTO videos (id, title, status) VALUES (?, 'x', 'ready')"
    aussen = sqlite3.connect(test_db.db_path, isolation_level=None)
    try:
        aussen.execute("BEGIN IMMEDIATE")
        aussen.execute(neu, ("aussen",))
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            await (test_db.execute if schreiben == "ueber_execute" else test_db.conn.execute)(neu, ("verloren",))
        assert await test_db.fetch_val("SELECT COUNT(*) FROM videos") == 0
        aussen.execute("COMMIT")
        assert await test_db.fetch_val("SELECT id FROM videos") == "aussen"
        await test_db.execute(neu, ("danach",))
        assert aussen.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 2
    finally:
        aussen.close()


async def test_fehler_ohne_sperre_verwirft_nichts(test_db):
    """Ein doppelter Schlüssel ist keine Sperre: bereits Geschriebenes derselben Transaktion bleibt."""
    neu = "INSERT INTO videos (id, title, status) VALUES (?, 'x', 'ready')"
    await test_db.conn.execute(neu, ("eins",))
    with pytest.raises(sqlite3.IntegrityError):
        await test_db.conn.execute(neu, ("eins",))
    await test_db.commit()
    assert await test_db.background.fetch_val("SELECT COUNT(*) FROM videos") == 1
