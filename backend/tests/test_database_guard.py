"""
Schutz der Datenbank vor Ausfällen (database_guard, TV-14).

Kontrakt: Eine fehlende, leere, fremde oder beschädigte Datenbank wird nie benutzt und nie durch eine neue ersetzt; ein
Zurückspielen lässt bei jedem Fehler den bisherigen Stand stehen.
"""
import asyncio
import sqlite3

import pytest

from app import config, database_guard
from app.database import Database
from app.database_guard import DatabaseUnavailable


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    return tmp_path


async def _anlegen(pfad, videos=0):
    datenbank = Database(db_path=pfad, allow_create=True)
    await datenbank.connect()
    for n in range(videos):
        await datenbank.execute("INSERT INTO videos (id, title, status) VALUES (?, ?, 'ready')", (f"v{n}", f"Video {n}"))
    await datenbank.disconnect()


async def _videos(pfad):
    datenbank = Database(db_path=pfad)
    await datenbank.connect()
    try:
        return await datenbank.fetch_val("SELECT COUNT(*) FROM videos")
    finally:
        await datenbank.disconnect()


async def test_fehlende_datenbank_entsteht_nirgends_neu(ablage):
    pfad = ablage / "tubevault.db"
    await _anlegen(pfad)
    pfad.unlink()
    with pytest.raises(DatabaseUnavailable, match="fehlt"):
        await Database(db_path=pfad).connect()
    with pytest.raises(sqlite3.OperationalError):
        sqlite3.connect(database_guard.uri(pfad), uri=True).execute("SELECT 1 FROM videos")
    assert not pfad.exists()


@pytest.mark.parametrize("inhalt, grund", [(b"", "leer"), (b"kein SQLite" * 500, "nicht lesen")])
async def test_leere_und_beschaedigte_datei_bleiben_unberuehrt(ablage, inhalt, grund):
    pfad = ablage / "tubevault.db"
    pfad.write_bytes(inhalt)
    with pytest.raises(DatabaseUnavailable, match=grund):
        await Database(db_path=pfad).connect()
    assert pfad.read_bytes() == inhalt


async def test_marke_ueberschreibt_nie_eine_beschaedigte_datenbank(ablage):
    pfad = ablage / "tubevault.db"
    pfad.write_bytes(b"kein SQLite" * 500)
    (ablage / database_guard.NEU_EINRICHTEN_MARKE).touch()
    with pytest.raises(DatabaseUnavailable):
        await Database(db_path=pfad).connect()


async def test_fremde_sqlite_datei_ist_keine_datenbank(ablage):
    pfad = ablage / "tubevault.db"
    with sqlite3.connect(pfad) as fremd:
        fremd.execute("CREATE TABLE irgendwas (a)")
    with pytest.raises(DatabaseUnavailable, match="keine Datenbank von TubeVault"):
        await Database(db_path=pfad).connect()


async def test_andere_datenbank_am_selben_ort_wird_abgelehnt(ablage):
    """Die Platte ist weg, darunter liegt eine alte, leere TubeVault-Datenbank."""
    pfad, richtig = ablage / "tubevault.db", ablage / "richtig.db"
    await _anlegen(pfad, videos=4)
    pfad.rename(richtig)
    alt = ablage / "alt"
    alt.mkdir()
    await _anlegen(alt / "tubevault.db")
    merke = database_guard.memory_path()
    merke.unlink()
    richtig.rename(pfad)
    assert await _videos(pfad) == 4              # merkt sich die richtige
    pfad.rename(richtig)
    (alt / "tubevault.db").rename(pfad)
    with pytest.raises(DatabaseUnavailable, match="andere Datenbank"):
        await Database(db_path=pfad).connect()
    pfad.unlink()
    richtig.rename(pfad)
    assert await _videos(pfad) == 4


async def test_aeltere_sicherung_ohne_kennung_gilt_wenn_sie_aehnlich_gross_ist(ablage):
    pfad = ablage / "tubevault.db"
    await _anlegen(pfad, videos=4)
    assert await _videos(pfad) == 4
    with sqlite3.connect(pfad) as c:
        c.execute("PRAGMA application_id = 0")
        c.execute("DELETE FROM videos WHERE id = 'v0'")
    assert await _videos(pfad) == 3
    with sqlite3.connect(pfad) as c:
        c.execute("PRAGMA application_id = 0")
        c.execute("DELETE FROM videos")
    with pytest.raises(DatabaseUnavailable, match="0 statt 3 Videos"):
        await Database(db_path=pfad).connect()


async def test_tausch_laesst_bei_fehlern_den_bisherigen_stand(ablage, monkeypatch):
    pfad, gut, kaputt = ablage / "tubevault.db", ablage / "gut.db", ablage / "kaputt.db"
    await _anlegen(pfad, videos=2)
    await _anlegen(gut, videos=1)
    kaputt.write_bytes(gut.read_bytes()[:5000])
    with pytest.raises(DatabaseUnavailable, match="nicht brauchbar"):
        database_guard.replace(pfad, kaputt)
    assert await _videos(pfad) == 2

    def voll(*_):
        raise OSError("Platte voll")
    with monkeypatch.context() as m:
        m.setattr(database_guard.shutil, "copyfile", voll)
        with pytest.raises(OSError):
            database_guard.replace(pfad, gut)
    assert await _videos(pfad) == 2

    database_guard.replace(pfad, gut)
    assert await _videos(pfad) == 1
    assert not list(ablage.glob(".tubevault.db.neu*"))


async def test_ausfall_im_betrieb_haelt_an_ein_aussetzer_nicht(ablage, monkeypatch):
    pfad = ablage / "tubevault.db"
    pfad.write_bytes(b"x")
    halt = asyncio.Event()
    monkeypatch.setattr(database_guard, "WATCH_S", 0.02)
    monkeypatch.setattr(database_guard, "_stop", halt.set)
    waechter = asyncio.create_task(database_guard.watch(pfad))
    database_guard.health.error = "disk I/O error"
    await asyncio.sleep(0.2)
    assert not halt.is_set()
    pfad.unlink()
    await asyncio.wait_for(halt.wait(), 5)
    await waechter
    assert not pfad.exists()


async def test_zurueckspielen_ohne_laufendes_tubevault(ablage, monkeypatch, capsys):
    from app import zurueckspielen
    pfad, ordner = ablage / "db" / "tubevault.db", ablage / "backups"
    ordner.mkdir()
    pfad.parent.mkdir()
    monkeypatch.setattr(config, "DB_PATH", pfad)
    monkeypatch.setattr(config, "BACKUP_DIR", ordner)
    await _anlegen(ordner / "gut.db", videos=3)
    (ordner / "kaputt.db").write_bytes(b"x" * 5000)
    pfad.write_bytes(b"kaputt" * 900)
    vorher = pfad.read_bytes()

    assert zurueckspielen.main(["kaputt.db"]) == 1
    assert pfad.read_bytes() == vorher
    assert zurueckspielen.main(["gut.db"]) == 0
    assert await _videos(pfad) == 3
    assert next(pfad.parent.glob("tubevault-vorher-*.db")).read_bytes() == vorher
