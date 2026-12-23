"""Platten vor dem Laden prüfen und Übersicht der Ressourcen (storage_guard, resources, TV-14)."""
from collections import namedtuple

import pytest

from app import config
from app.services import resources, storage_guard

Platz = namedtuple("Platz", "total used free")


@pytest.fixture
def platten(tmp_path, monkeypatch):
    videos = tmp_path / "videos"
    videos.mkdir()
    monkeypatch.setattr(config, "VIDEOS_DIR", videos)
    monkeypatch.setattr(storage_guard, "_last", (0.0, None))
    monkeypatch.setattr(storage_guard, "CACHE_S", -1)
    monkeypatch.setattr(storage_guard.shutil, "disk_usage", lambda _: Platz(100 * 2**30, 0, 100 * 2**30))
    return videos


async def _video(test_db, videos):
    await test_db.execute("INSERT INTO videos (id, title, status, file_path) VALUES ('a', 'A', 'ready', ?)",
                          (str(videos / "a" / "video.mp4"),))


async def test_leerer_ordner_ist_nur_ohne_bestand_in_ordnung(test_db, platten):
    assert await storage_guard.problem() is None
    await _video(test_db, platten)
    assert "nicht eingehängt" in await storage_guard.problem()
    with pytest.raises(storage_guard.StorageUnavailable):
        await storage_guard.require()
    (platten / "a").mkdir()
    assert await storage_guard.problem() is None


async def test_verschwundene_und_volle_platte(test_db, platten, monkeypatch):
    monkeypatch.setattr(storage_guard.shutil, "disk_usage", lambda _: Platz(100, 99, 1))
    assert "fast voll" in await storage_guard.problem()
    platten.rmdir()
    assert "antwortet nicht" in await storage_guard.problem()


async def test_uebersicht_nennt_ausfall_und_nicht_eingerichtetes(test_db, platten, monkeypatch):
    async def nein(_):
        return False
    monkeypatch.setattr(resources, "_reachable", nein)
    await _video(test_db, platten)
    alles = await resources.overview()
    je = {r.id: r for r in alles.storage + alles.services}
    assert je["gross"].state == "fehlt" and je["gross"].free is None
    assert je["ki"].state == je["leitstelle"].state == je["nachvertoner"].state == "aus"
    assert je["token"].state == "fehlt" and je["sicherungen"].state == "warnung"
    assert all(r.purpose and r.without and r.setup for r in je.values())
