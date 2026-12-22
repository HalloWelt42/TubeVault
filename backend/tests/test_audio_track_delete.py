"""Zusätzliche Tonspur löschen (Knopf am Umschalter der Videoseite)."""
from app.routers import dubbing


async def test_nur_die_gewaehlte_spur_geht(test_db, tmp_path, async_client_factory):
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('v1', 'x', 'ready')")
    dateien = {}
    for sprache in ("de", "fr"):
        dateien[sprache] = tmp_path / f"{sprache}.m4a"
        dateien[sprache].write_bytes(b"ton")
        await test_db.execute("INSERT INTO audio_tracks (video_id, language, label, file_path) VALUES ('v1', ?, ?, ?)",
                              (sprache, sprache, str(dateien[sprache])))
    spur = await test_db.fetch_val("SELECT id FROM audio_tracks WHERE language = 'de'")
    async with await async_client_factory(dubbing.router) as client:
        assert (await client.delete(f"/api/videos/anderes/audio-tracks/{spur}")).status_code == 404
        assert (await client.delete(f"/api/videos/v1/audio-tracks/{spur}")).status_code == 200
        assert [t["language"] for t in (await client.get("/api/videos/v1/audio-tracks")).json()["tracks"]] == ["fr"]
    assert not dateien["de"].exists() and dateien["fr"].exists()
