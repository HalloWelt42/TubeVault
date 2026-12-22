"""
In welchen Playlists steht ein Video? (TV-4)

Kontrakt:
- GET /api/playlists/with-video/{id} liefert jede global sichtbare Playlist mit
  dem Video, neueste zuerst, mit der Zahl geladener Videos.
- index ist die Stelle unter den geladenen Videos, genau wie in der Liste von
  GET /api/playlists/{id}, auch bei gleichen Positionen. Ist das Video selbst
  nicht geladen, fehlt sie; die Playlist wird trotzdem genannt.
"""
import pytest

from app.routers import playlists


@pytest.fixture
async def bestand(test_db):
    await test_db.execute("""INSERT INTO videos (id, title, status) VALUES
        ('va', 'A', 'ready'), ('vb', 'B', 'ready'), ('vc', 'C', 'ready'), ('gemerkt', 'M', 'bookmarked')""")
    await test_db.execute("""INSERT INTO playlists (id, name, visibility, created_at) VALUES
        (1, 'Alt', 'global', '2026-01-01'), (2, 'Neu', 'global', '2026-02-01'),
        (3, 'Kanalintern', 'channel', '2026-03-01'), (4, 'Ohne', 'global', '2026-04-01')""")
    await test_db.execute("""INSERT INTO playlist_videos (playlist_id, video_id, position) VALUES
        (1, 'gemerkt', 0), (1, 'va', 1), (1, 'vb', 2),
        (2, 'vc', 0), (2, 'vb', 0), (2, 'va', 0),
        (3, 'vb', 0), (4, 'va', 0)""")


async def test_playlists_mit_stelle(test_db, bestand, async_client_factory):
    async with await async_client_factory(playlists.router) as client:
        found = (await client.get("/api/playlists/with-video/vb")).json()
        assert found == [{"id": 2, "name": "Neu", "video_count": 3, "index": 1},
                         {"id": 1, "name": "Alt", "video_count": 2, "index": 1}]
        for playlist in found:
            videos = (await client.get(f"/api/playlists/{playlist['id']}")).json()["videos"]
            assert videos[playlist["index"]]["id"] == "vb"


async def test_nicht_geladen_oder_unbekannt(test_db, bestand, async_client_factory):
    async with await async_client_factory(playlists.router) as client:
        assert (await client.get("/api/playlists/with-video/gemerkt")).json() == [
            {"id": 1, "name": "Alt", "video_count": 2, "index": None}]
        assert (await client.get("/api/playlists/with-video/gibtsnicht")).json() == []
