"""Videodatei: wo sie liegt, und was Seite und Player bekommen, wenn sie fehlt."""
import pytest

from app.routers import player
from app.services import video_file


@pytest.fixture
async def videos(test_db, tmp_path):
    da = tmp_path / "video.mp4"
    da.write_bytes(b"0123456789")
    for vid, pfad in (("da", str(da)), ("weg", str(tmp_path / "fehlt.mp4")), ("ohne", None)):
        await test_db.execute("INSERT INTO videos (id, title, status, file_path) VALUES (?, ?, 'ready', ?)", (vid, vid, pfad))
    return da


async def test_pfad_nur_wenn_die_datei_da_ist(videos):
    assert await video_file.path_of("da") == videos
    assert [await video_file.path_of(v) for v in ("weg", "ohne", "unbekannt")] == [None, None, None]


async def test_player_liefert_datei_oder_404(videos, async_client_factory):
    async with await async_client_factory(player.router) as client:
        teil = await client.get("/api/player/da", headers={"Range": "bytes=2-4"})
        assert (teil.status_code, teil.content) == (206, b"234")
        assert [(await client.get(f"/api/player/{v}")).json()["detail"] for v in ("weg", "ohne", "unbekannt")] == [
            "Video-Datei nicht gefunden", "Video-Datei nicht gefunden", "Video nicht gefunden"]
