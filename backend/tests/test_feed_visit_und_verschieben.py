"""
Feed: neu seit dem letzten Besuch, Zeitraum, Verschieben mit Rückweg.

Kontrakt: Der Zähler nennt nur, was seit dem letzten Besuch dazukam und auch
frisch erschienen ist (aufgenommener Altbestand zählt nicht). Beim Öffnen
beginnt er von vorn, die Ansicht "Neu" bleibt für diesen Besuch stehen.
Verschieben trifft genau die gezeigten Einträge und lässt sich zurücknehmen,
ohne früher Ausgeblendetes anzufassen.
"""
from datetime import date, timedelta

import pytest_asyncio

from app.services import feed_list, feed_visit
from app.services.feed_list import FeedFilter


async def _entry(db, vid, age_days=0, status="active", channel="UCx"):
    await db.execute(
        "INSERT INTO rss_entries (video_id, channel_id, title, published, feed_status, dismissed) VALUES (?, ?, ?, ?, ?, ?)",
        (vid, channel, vid, f"{date.today() - timedelta(days=age_days)}T00:00:00+00:00", status, status == "dismissed"))


@pytest_asyncio.fixture
async def feed(test_db):
    for channel in ("UCx", "UCy"):
        await test_db.execute("INSERT INTO subscriptions (channel_id, channel_name) VALUES (?, ?)", (channel, channel))
    await _entry(test_db, "heute")
    await _entry(test_db, "woche", 6)
    await _entry(test_db, "monat", 20, channel="UCy")
    await _entry(test_db, "uralt", 900)
    await _entry(test_db, "frueher_weg", 3, status="dismissed")
    return test_db


async def _ids(**params) -> set[str]:
    return {e["video_id"] for e in (await feed_list.page(FeedFilter(**params), per_page=100))["entries"]}


async def test_zaehler_nur_frisches_und_beginnt_beim_besuch_von_vorn(feed):
    assert await feed_visit.fresh_count() == 2                  # heute, woche; Altbestand zählt nicht
    visit = await feed_visit.begin()
    assert await feed_visit.fresh_count() == 0
    assert await _ids(since_id=visit.since_id) == {"heute", "woche"}

    await _entry(feed, "danach")
    assert await feed_visit.fresh_count() == 1
    again = await feed_visit.begin()                            # derselbe Besuch: "Neu" bleibt und wächst
    assert await _ids(since_id=again.since_id) == {"heute", "woche", "danach"}


async def test_nach_der_pause_beginnt_ein_neuer_besuch(feed):
    await feed_visit.begin()
    await feed.execute("UPDATE feed_visit SET visited_at = datetime('now', '-2 hours')")
    await _entry(feed, "danach")
    assert await _ids(since_id=(await feed_visit.begin()).since_id) == {"danach"}


async def test_geladenes_ist_nicht_neu(feed):
    await feed.execute("INSERT INTO videos (id, title, status) VALUES ('heute', 'h', 'ready')")
    assert await feed_visit.fresh_count() == 1


async def test_zeitraum_gilt_nur_im_reiter_aktiv(feed):
    assert await _ids(days=7) == {"heute", "woche"}
    assert await _ids(days=30) == {"heute", "woche", "monat"}
    assert await _ids() == {"heute", "woche", "monat", "uralt"}
    assert await _ids(feed_tab="dismissed", days=1) == {"frueher_weg"}
    counts = (await feed_list.page(FeedFilter(days=7, channel_ids="UCy")))["tab_counts"]
    assert counts == {"active": 2, "later": 0, "archived": 0, "dismissed": 1}


async def test_verschieben_trifft_nur_gezeigtes_und_geht_zurueck(feed):
    move = await feed_list.move(FeedFilter(days=30, channel_ids="UCx"), "dismissed")
    assert move.count == 2
    assert await _ids() == {"monat", "uralt"}
    assert await _ids(feed_tab="dismissed") == {"heute", "woche", "frueher_weg"}

    assert await feed_list.undo(move.move_id) == 2
    assert await _ids() == {"heute", "woche", "monat", "uralt"}
    assert await _ids(feed_tab="dismissed") == {"frueher_weg"}
    assert await feed.fetch_val("SELECT COUNT(*) FROM rss_entries WHERE dismissed = 1") == 1
    assert await feed_list.undo(move.move_id) == 0              # nur einmal


async def test_rueckweg_laesst_einzeln_weiterbewegtes_liegen(feed):
    move = await feed_list.move(FeedFilter(), "dismissed")
    await feed.execute("UPDATE rss_entries SET feed_status = 'later', dismissed = 0 WHERE video_id = 'heute'")
    assert await feed_list.undo(move.move_id) == 3
    assert await _ids(feed_tab="later") == {"heute"}


async def test_verschieben_laesst_spaeter_angekommenes_liegen(feed):
    newest = (await feed_list.page(FeedFilter()))["newest_id"]
    await _entry(feed, "danach")
    assert (await feed_list.move(FeedFilter(until_id=newest), "dismissed")).count == 4
    assert await _ids() == {"danach"}


async def test_nachladen_verliert_nichts_beim_ausblenden(feed):
    first = await feed_list.page(FeedFilter(), per_page=2)
    assert [e["video_id"] for e in first["entries"]] == ["heute", "woche"] and first["total"] == 4
    await feed.execute("UPDATE rss_entries SET feed_status = 'dismissed' WHERE video_id IN ('heute', 'woche')")
    await _entry(feed, "danach")
    rest = await feed_list.page(FeedFilter(), per_page=2, after=first["next_cursor"])
    assert [e["video_id"] for e in rest["entries"]] == ["monat", "uralt"]
    assert not rest["has_more"] and rest["next_cursor"] is None and "total" not in rest


async def test_schnittstelle(feed, make_test_app):
    from httpx import ASGITransport, AsyncClient
    from app.routers import feed_router
    base = "/api/subscriptions/feed"
    async with AsyncClient(transport=ASGITransport(app=make_test_app(feed_router.router)), base_url="http://t") as client:
        since = (await client.post(f"{base}/visit")).json()["since_id"]
        shown = (await client.get(base, params={"since_id": since})).json()
        assert shown["total"] == 2 and shown["fresh"] == 0
        moved = (await client.post(f"{base}/move", json={"filter": {"since_id": since}, "to": "later"})).json()
        assert moved["count"] == 2
        assert (await client.post(f"{base}/move/{moved['move_id']}/undo")).json() == {"restored": 2}
        assert (await client.post(f"{base}/move", json={"filter": {}, "to": "all"})).status_code == 422
        assert (await client.get(base, params={"after": "kaputt"})).status_code == 400
