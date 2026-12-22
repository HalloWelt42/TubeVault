"""
Bibliothek und Archiv: Filter nach Sehstand und Dauer (TV-4).

Kontrakt:
- watch_states nimmt einen oder mehrere Stände; die Regel ist die aus
  watch_state (Antippen zählt nicht, ab 95 Prozent gesehen).
- duration_min und duration_max schließen die Grenze ein; ein Video ohne
  bekannte Dauer fällt heraus, sobald eine Grenze gilt.
- Die Schlagwortleiste zählt mit denselben Filtern wie die Liste.
- Ein unbekannter Stand gibt 422 statt einer stillen leeren Liste.
"""
import json

import pytest

# id, Dauer, gemerkte Stelle, archiviert
VIDEOS = [("neu00000001", 600, 0, 0), ("tipp0000001", 600, 4, 0), ("teil0000001", 1200, 300, 0),
          ("ende0000001", 1000, 950, 0), ("ohne0000001", None, 0, 0),
          ("arch0000001", 1201, 0, 1), ("arch0000002", 3600, 1800, 1)]


@pytest.fixture
async def bestand(test_db):
    for id_, duration, position, archived in VIDEOS:
        await test_db.execute(
            "INSERT INTO videos (id, title, status, duration, last_position, is_archived, tags) "
            "VALUES (?, ?, 'ready', ?, ?, ?, ?)", (id_, id_, duration, position, archived, json.dumps(["Holz"])))


@pytest.fixture
async def client(async_client_factory):
    from app.routers import videos
    async with await async_client_factory(videos.router) as c:
        yield c


async def _ids(client, **params):
    antwort = await client.get("/api/videos", params={"is_archived": False, **params})
    assert antwort.status_code == 200
    return {v["id"] for v in antwort.json()["videos"]}


@pytest.mark.parametrize("states, erwartet", [
    ("new", {"neu00000001", "tipp0000001", "ohne0000001"}),
    ("started", {"teil0000001"}),
    ("finished", {"ende0000001"}),
    ("started,finished", {"teil0000001", "ende0000001"}),
])
async def test_sehstand(bestand, client, states, erwartet):
    assert await _ids(client, watch_states=states) == erwartet


async def test_dauer_schliesst_die_grenzen_ein(bestand, client):
    assert await _ids(client, duration_min=1000, duration_max=1200) == {"teil0000001", "ende0000001"}
    assert await _ids(client, duration_max=600) == {"neu00000001", "tipp0000001"}
    assert "ohne0000001" in await _ids(client)


async def test_zusammen_im_archiv_und_mit_schlagwortleiste(bestand, client):
    filter_ = {"watch_states": "new", "duration_min": 1200}
    assert await _ids(client, is_archived=True, **filter_) == {"arch0000001"}
    tags = (await client.get("/api/videos/tags", params={"archived": True, **filter_})).json()
    assert [(t["tag"], t["count"]) for t in tags] == [("Holz", 1)]


@pytest.mark.parametrize("pfad", ["/api/videos", "/api/videos/tags"])
async def test_unbekannter_stand_ist_ein_fehler(bestand, client, pfad):
    assert (await client.get(pfad, params={"watch_states": "new,halb"})).status_code == 422
