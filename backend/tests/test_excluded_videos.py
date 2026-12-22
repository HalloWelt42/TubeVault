"""Ausgeschlossene Videos: Liste mit Titel und Grund, Filter, Freigeben."""
import pytest

from app.routers import ignored_videos
from app.services import channel_coverage, deleted_videos, excluded_videos, loadable

BASE = "/api/ignored-videos"


@pytest.fixture
async def client(async_client_factory):
    c = await async_client_factory(ignored_videos.router)
    yield c
    await c.aclose()


@pytest.fixture
async def excluded(test_db):
    await test_db.execute(
        "INSERT INTO subscriptions (channel_id, channel_name) VALUES ('UCa', 'Kanal A')")
    for vid, channel, title in (("mitglied", "UCa", "Nur Mitglieder"), ("frei", "UCa", "Frei"),
                                ("hand", "UCa", "Von Hand")):
        await test_db.execute(
            "INSERT INTO rss_entries (video_id, channel_id, title, duration) VALUES (?, ?, ?, 60)",
            (vid, channel, title))
    await deleted_videos.remember({"id": "weg", "channel_id": "UCb", "channel_name": "Kanal B",
                                   "title": "Gelöscht", "duration": 90, "notes": "gut"})
    for vid, channel, reason, when in (
            ("mitglied", "UCa", "members-only · Join this channel", "2026-01-03 10:00:00"),
            ("hand", "UCa", "Von Hand ausgeschlossen", "2026-01-02 10:00:00"),
            ("alt", None, "ERROR: [youtube] alt: This video is unavailable", "2026-01-01 10:00:00"),
            ("leer", None, None, "2025-01-01 10:00:00")):
        await test_db.execute(
            "INSERT INTO ignored_videos (video_id, channel_id, reason, created_at) VALUES (?, ?, ?, ?)",
            (vid, channel, reason, when))
    return test_db


async def test_liste_nennt_titel_kanal_und_grund(client, excluded):
    page = (await client.get(f"{BASE}/page")).json()
    assert page["total"] == 5
    assert [(v["id"], v["title"], v["channel_name"], v["kind"]) for v in page["videos"]] == [
        ("weg", "Gelöscht", "Kanal B", "deleted"),
        ("mitglied", "Nur Mitglieder", "Kanal A", "members"),
        ("hand", "Von Hand", "Kanal A", "manual"),
        ("alt", None, None, "unavailable"),
        ("leer", None, None, "other"),
    ]


async def test_seiten_ueberspringen_nichts(client, excluded):
    seen = []
    for offset in (0, 2, 4):
        page = (await client.get(f"{BASE}/page", params={"offset": offset, "limit": 2})).json()
        seen += [v["id"] for v in page["videos"]]
    assert seen == (await client.get(f"{BASE}/ids")).json() and len(set(seen)) == 5


async def test_filter_nach_grund_und_kanal(client, excluded):
    async def ids(**params):
        listed = [v["id"] for v in (await client.get(f"{BASE}/page", params=params)).json()["videos"]]
        assert listed == (await client.get(f"{BASE}/ids", params=params)).json()
        return listed

    assert await ids(kind="members") == ["mitglied"]
    assert await ids(channel_id="UCa") == ["mitglied", "hand"]
    assert await ids(kind="deleted", channel_id="UCa") == []
    assert (await client.get(f"{BASE}/page", params={"kind": "quatsch"})).status_code == 422


async def test_zahlen_richten_sich_nach_dem_anderen_filter(client, excluded):
    offer = (await client.get(f"{BASE}/filters", params={"kind": "members", "channel_id": "UCa"})).json()
    assert {k["kind"]: k["videos"] for k in offer["kinds"]} == {"members": 1, "manual": 1}
    assert [(c["channel_name"], c["videos"]) for c in offer["channels"]] == [("Kanal A", 1)]


async def test_freigeben_macht_wieder_ladbar(client, excluded):
    assert not await loadable.is_loadable("mitglied")
    result = await client.post(f"{BASE}/release", json={"video_ids": ["mitglied", "mitglied", "gibtsnicht"]})
    assert result.json() == {"released": 1}
    assert await loadable.is_loadable("mitglied")
    assert (await client.get(f"{BASE}/page")).json()["total"] == 4
    # Freigeben reiht nichts ein
    assert await excluded.fetch_val("SELECT COUNT(*) FROM jobs") == 0


async def test_angaben_geloeschter_videos_bleiben(client, excluded):
    await client.post(f"{BASE}/release", json={"video_ids": ["weg"]})
    assert await excluded.fetch_val("SELECT COUNT(*) FROM deleted_videos WHERE video_id = 'weg'") == 1


async def test_grenzen(client, excluded):
    assert (await client.post(f"{BASE}/release", json={"video_ids": []})).status_code == 422
    too_many = [str(n) for n in range(ignored_videos.MAX_RELEASE_PER_CALL + 1)]
    assert (await client.post(f"{BASE}/release", json={"video_ids": too_many})).status_code == 422
    assert await excluded_videos.release([]) == 0


async def test_von_hand_ausgeschlossen_zaehlt_nicht_als_luecke(excluded):
    wanted = await excluded.fetch_all(
        f"SELECT r.video_id FROM rss_entries r WHERE r.channel_id = 'UCa' AND {channel_coverage.wanted_sql()}")
    assert [r["video_id"] for r in wanted] == ["frei"]
