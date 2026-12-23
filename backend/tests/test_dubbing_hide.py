"""
Ausblenden in der Nachvertonung (TV-16).

Kontrakt:
- Ausblenden ändert nur die Liste: Auftrag und Tonspur bleiben.
- Ausgeblendete zählen in keinem Reiter mit, nur unter "hidden".
- Offene Aufträge lassen sich nicht ausblenden.
- Was neu vertont oder wiederholt wird, ist wieder sichtbar.
"""
from app.services import dubbing
from tests.test_dubbing_seite import _request, client, videos  # noqa: F401


async def _ids(tab):
    return [item.id for item in (await dubbing.list_page(tab)).items]


async def test_hide_one_keeps_request_and_track(client, videos, test_db):
    first, second = [(await _request(test_db, vid, "done")) for vid in ("en1", "en2")]
    await test_db.execute("INSERT INTO audio_tracks (video_id, language, file_path) VALUES ('en1', 'de', '/x.m4a')")
    ids = [row["id"] for row in await test_db.fetch_all("SELECT id FROM dub_requests ORDER BY id")]
    assert (await client.post("/api/dubbing/hide", json={"ids": [ids[0]]})).json() == {"ids": [ids[0]]}
    assert await _ids("all") == [ids[1]] and await _ids("done") == [ids[1]] and await _ids("hidden") == [ids[0]]
    tabs = (await client.get("/api/dubbing/overview")).json()["tabs"]
    assert (tabs["all"], tabs["done"], tabs["hidden"]) == (1, 1, 1)
    assert (await dubbing.get(ids[0])).track_id is not None
    assert (await client.post("/api/dubbing/unhide", json={"ids": [ids[0]]})).json() == {"ids": [ids[0]]}
    assert await _ids("hidden") == [] and len(await _ids("done")) == 2


async def test_hide_all_done_leaves_open_and_failed(client, videos, test_db):
    for vid, status in (("en1", "done"), ("en2", "queued"), ("en3", "error"), ("fr1", "done")):
        await _request(test_db, vid, status)
    hidden = (await client.post("/api/dubbing/hide", json={})).json()["ids"]
    assert len(hidden) == 2 and sorted(await _ids("hidden")) == sorted(hidden)
    assert len(await _ids("all")) == 2
    assert await dubbing.hide() == []                # nichts mehr übrig, das Rückgängig bliebe leer


async def test_open_requests_stay_visible(videos, test_db):
    await _request(test_db, "en1", "queued")
    waiting = await _ids("queued")
    assert await dubbing.hide(waiting) == [] and await _ids("queued") == waiting


async def test_retry_and_revoice_show_again(videos, test_db):
    await _request(test_db, "en1", "error")
    await _request(test_db, "en2", "done")
    failed, done = (await _ids("error"))[0], (await _ids("done"))[0]
    await dubbing.hide([failed, done])
    assert await dubbing.retry(failed) and (await dubbing.revoice(done, "Andere")).queued
    assert sorted(await _ids("queued")) == sorted([failed, done]) and await _ids("hidden") == []
