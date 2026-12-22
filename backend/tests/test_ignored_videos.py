"""
Ignored-Videos Router Tests.

Sichert ab:
- POST Endpoint
- Channel-ID Auto-Ableitung aus rss_entries/videos wenn nicht übergeben
"""
import pytest

from app.routers import ignored_videos


@pytest.fixture
async def client(async_client_factory):
    c = await async_client_factory(ignored_videos.router)
    yield c
    await c.aclose()


# ─────────────────────── POST ───────────────────────

async def test_ignore_basic(client):
    r = await client.post(
        "/api/ignored-videos",
        json={"video_id": "vid1", "channel_id": "UCabc", "reason": "Test"},
    )
    assert r.status_code == 200
    assert r.json() == {"video_id": "vid1", "ignored": True}


async def test_ignore_derives_channel_id_from_videos_table(client, test_db):
    """Wenn channel_id nicht übergeben, wird sie aus videos/rss_entries abgeleitet."""
    await test_db.execute(
        "INSERT INTO videos (id, title, channel_id) VALUES (?, ?, ?)",
        ("vid-derived", "Test", "UC-auto"),
    )
    r = await client.post(
        "/api/ignored-videos",
        json={"video_id": "vid-derived"},  # ohne channel_id
    )
    assert r.status_code == 200
    # Channel_id wurde abgeleitet
    rows = await test_db.fetch_all("SELECT * FROM ignored_videos")
    assert rows[0]["channel_id"] == "UC-auto"


async def test_ignore_missing_video_id_rejected(client):
    r = await client.post("/api/ignored-videos", json={})
    assert r.status_code == 422


async def test_ignore_empty_video_id_rejected(client):
    r = await client.post("/api/ignored-videos", json={"video_id": ""})
    assert r.status_code == 400


async def test_ignore_idempotent(client, test_db):
    """INSERT OR REPLACE → zweites POST überschreibt reason."""
    await client.post("/api/ignored-videos", json={"video_id": "vid1", "reason": "a"})
    await client.post("/api/ignored-videos", json={"video_id": "vid1", "reason": "b"})
    rows = await test_db.fetch_all("SELECT reason FROM ignored_videos")
    assert [row["reason"] for row in rows] == ["b"]
