"""
Bedeutungssuche und hybride Rangfolge.

Der KI-Dienst ist hier eine Attrappe: Sie legt jeden Text auf wenige
Themenachsen (Backen, Elektronik, Astronomie), damit Verwandtschaft ohne
Wortgleichheit prüfbar ist.

Kontrakt:
- Ohne eingeschaltete oder erreichbare KI ist die Suche reine Wortsuche.
- Mit KI kommen inhaltlich verwandte Videos dazu - im eigenen Bereich
  "sinngemaess", nie vor den Worttreffern; was ein Wort trifft, steht dort
  nicht noch einmal.
- Bedeutungstreffer bestehen dieselben Filter (Archiv, Shorts).
- Geänderte und gelöschte Videos ziehen von selbst nach.
"""
import asyncio
import sqlite3

import pytest

from app.services import semantic_index, semantic_items
from app.services.search import engine
from app.services.search.filters import SearchFilters

TOPICS = {
    "backen": ("brot", "teig", "sauerteig", "hefe", "backen", "ofen"),
    "elektronik": ("löten", "lötkolben", "platine", "schaltung", "widerstand"),
    "astronomie": ("mond", "stern", "teleskop", "galaxie", "planet"),
}


def _fake_vector(text: str) -> list[float]:
    low = text.lower()
    vector = [float(sum(low.count(word) for word in words)) for words in TOPICS.values()]
    return vector if any(vector) else [0.01, 0.01, 0.01]


@pytest.fixture
async def ai(test_db, set_setting, monkeypatch):
    calls = {"n": 0, "up": True}

    async def fake_embed(texts, url, model, timeout, purpose="", background=False):
        if not calls["up"]:
            raise ConnectionError("aus")
        calls["n"] += 1
        return [_fake_vector(t) for t in texts]

    monkeypatch.setattr(semantic_index, "embed_texts", fake_embed)
    from app.services import semantic_items
    semantic_items._feed_done.update(model="", upto=0)
    monkeypatch.setattr(semantic_index, "_chunk_cursor", 0)
    monkeypatch.setattr(semantic_index, "_chunk_cursor_for", (0, ""))
    semantic_index.reset_availability()
    semantic_index._matrix = None
    semantic_index._query_cache.clear()
    await set_setting("ai.enabled", "true")
    await set_setting("ai.url", "http://ki.test/v1")
    # die Attrappe kennt nur grobe Themenachsen: mildere Schwelle für "ausgewogen"
    monkeypatch.setitem(semantic_index.PRECISIONS, "ausgewogen",
                        semantic_index.Precision("Ausgewogen", 0.25, 2.5, 80))
    yield calls
    semantic_index.reset_availability()
    semantic_index._matrix = None


async def _add(db, vid, title, archived=0, video_type="video"):
    await db.execute(
        "INSERT INTO videos (id, title, status, is_archived, video_type) VALUES (?, ?, 'ready', ?, ?)",
        (vid, title, archived, video_type))


async def _index():
    cfg = await semantic_index.config()
    while await semantic_index.index_batch(*cfg):
        pass


async def _search(query, **filters):
    """(Worttreffer, sinngemäß Verwandtes, Übersicht)."""
    overview = await engine.overview(query, SearchFilters(**filters), limit=20)
    words = [item.id for item in overview.sections["videos"].items] if overview.sections else []
    meaning = [item.id for item in overview.sections["sinngemaess"].items] if overview.sections else []
    return words, meaning, overview


async def test_ohne_ki_reine_wortsuche(test_db):
    await _add(test_db, "v1", "Sauerteig ansetzen")
    words, meaning, overview = await _search("Sauerteig")
    assert words == ["v1"] and meaning == [] and overview.semantic is False
    assert (await _search("Brot backen"))[:2] == ([], [])


async def test_verwandtes_ohne_wortgleichheit(test_db, ai):
    await _add(test_db, "teig", "Sauerteig ansetzen")
    await _add(test_db, "loet", "Platine löten für Anfänger")
    await _index()

    words, meaning, overview = await _search("Brot backen")
    assert overview.semantic is True
    assert (words, meaning) == ([], ["teig"]), "Thema passt, kein Wort gleich - das Lötvideo bleibt draussen"


async def test_worttreffer_vor_sinngemaessem(test_db, ai):
    await _add(test_db, "nurwort", "Brot")                       # Worttreffer, auch Thema
    await _add(test_db, "nursinn", "Hefe und Ofen")              # nur Thema
    await _add(test_db, "fremd", "Brot und Spiele im alten Rom") # Worttreffer
    await _index()
    words, meaning, _ = await _search("Brot")
    assert set(words) == {"nurwort", "fremd"}
    assert meaning == ["nursinn"], "was ein Wort trifft, steht nicht noch einmal unter sinngemäß"


async def test_filter_gelten_auch_fuer_bedeutungstreffer(test_db, ai, set_setting):
    await _add(test_db, "arch", "Hefe im Ofen", archived=1)
    await _add(test_db, "lib", "Teig kneten", archived=0)
    await _add(test_db, "kurz", "Ofen in 30 Sekunden", video_type="short")
    await _index()
    assert set((await _search("Brot backen", location="bibliothek"))[1]) == {"lib", "kurz"}
    await set_setting("shorts.exclude", "true")
    assert set((await _search("Brot backen"))[1]) == {"arch", "lib"}


async def test_ki_faellt_aus_suche_laeuft_weiter(test_db, ai):
    await _add(test_db, "teig", "Sauerteig ansetzen")
    await _index()
    ai["up"] = False
    semantic_index.reset_availability()
    semantic_index._query_cache.clear()
    words, meaning, overview = await _search("Sauerteig")
    assert words == ["teig"] and meaning == [] and overview.semantic is False


async def test_aenderung_und_loeschen_ziehen_nach(test_db, ai):
    await _add(test_db, "v1", "Sauerteig ansetzen")
    await _index()
    assert await semantic_index.pending() == 0

    await test_db.execute("UPDATE videos SET title = 'Teleskop für den Mond' WHERE id = 'v1'")
    assert await semantic_index.pending() == 1
    await _index()
    assert (await _search("Stern und Planet"))[1] == ["v1"]
    assert (await _search("Brot backen"))[1] == []

    await test_db.execute("DELETE FROM videos WHERE id = 'v1'")
    assert await test_db.fetch_val("SELECT COUNT(*) FROM video_embeddings") == 0


async def test_unveraenderter_text_wird_nicht_neu_gerechnet(test_db, ai):
    await _add(test_db, "v1", "Sauerteig ansetzen")
    await _index()
    before = ai["n"]
    await test_db.execute("UPDATE videos SET status = 'ready' WHERE id = 'v1'")   # merkt vor, Text gleich
    await _index()
    assert ai["n"] == before


async def test_genauigkeit_ist_je_suche_waehlbar(test_db, ai, set_setting):
    """Wunsch 15.10.2026: Genauigkeit selbst einstellen, mit Standard. "aus"
    sucht nur nach Wörtern; die Stufe kommt sonst aus den Einstellungen."""
    await _add(test_db, "teig", "Sauerteig ansetzen")
    await _index()
    words, meaning, overview = await _search("Brot backen")
    assert overview.semantic and meaning == ["teig"]
    words, meaning, overview = await _search("Brot backen", precision="aus")
    assert not overview.semantic and meaning == []
    await set_setting("ai.precision", "sehr_genau")
    assert (await semantic_index.precision()).label == "Sehr genau"
    assert (await semantic_index.precision("weit")).label == "Weit"


async def test_bedeutung_findet_kanaele_playlists_feed_und_liedtexte(ai, test_db, monkeypatch):
    """Kanalbeschreibungen, Playlists, noch nicht geladene Feed-Einträge und
    Liedtexte haben eigene Vektoren (semantic_items) und kommen in die Suche."""
    from app.services import lyrics_service, semantic_items
    semantic_items._codes.clear()
    await test_db.execute(
        "INSERT INTO subscriptions (channel_id, channel_name, channel_description) VALUES "
        "('UCback', 'Backstube', 'Rund um Brot und Hefe'), ('UCtech', 'Werkbank', 'Löten und Platinen')")
    await test_db.execute("INSERT INTO playlists (name, description) VALUES ('Sterne schauen', 'Abends draussen')")
    await test_db.execute(
        "INSERT INTO rss_entries (video_id, channel_id, title, description) VALUES "
        "('feedbrot001', 'UCback', 'Brot ohne Kneten', 'Teig über Nacht'), ('feedgeladen', 'UCback', 'Ofenbrot', 'Brot')")
    await _add(test_db, "feedgeladen", "Ofenbrot")
    await test_db.execute("INSERT INTO videos (id, title, status, has_lyrics, music_artist, music_title) "
                          "VALUES ('liedmond001', 'Ein Lied', 'ready', 1, 'Band', 'Nachtlied')")
    monkeypatch.setattr(lyrics_service, "load_lyrics",
                        lambda vid: {"plain": "Der Mond und die Sterne leuchten" if vid == "liedmond001" else ""})

    url, model = await semantic_index.config()
    while await semantic_items.index_batch(url, model):
        pass
    assert (await semantic_items.overview(model)) == {"channel": 2, "playlist": 1, "lyrics": 1, "feed": 1}

    backen = (await _search("Sauerteig backen", precision="ausgewogen"))[2]
    channels = backen.sections["kanaele"].items
    assert [c.channel_name for c in channels][:1] == ["Backstube"] and channels[0].meaning
    assert [f.video_id for f in backen.sections["abos"].items] == ["feedbrot001"]   # geladene fallen heraus

    sterne = (await _search("Teleskop", precision="ausgewogen"))[2]
    assert "liedmond001" in [v.id for v in sterne.sections["sinngemaess"].items]
    assert [p.name for p in sterne.sections["playlists"].items] == ["Sterne schauen"]


async def test_feed_wird_nicht_jedes_mal_ganz_durchsucht(ai, test_db, monkeypatch):
    """Ist alles gerechnet, sieht der nächste Durchgang nur neuere Einträge an
    (vorher alle 2 Min. alle 100.000, gemessen 1,1 s); Neues kommt trotzdem dran."""
    from app.services import semantic_items
    semantic_items._codes.clear()
    await test_db.execute("INSERT INTO rss_entries (video_id, channel_id, title) VALUES ('feedalt0001', 'UCx', 'Brot backen')")
    url, model = await semantic_index.config()
    while await semantic_items.index_batch(url, model):
        pass
    assert semantic_items._feed_done["upto"] > 0
    assert await semantic_items._feed(model, 10) == []
    await test_db.execute("INSERT INTO rss_entries (video_id, channel_id, title) VALUES ('feedneu0001', 'UCx', 'Teleskop bauen')")
    assert [ref for ref, _ in await semantic_items._feed(model, 10)] == ["feedneu0001"]


async def test_abschnitte_beginnen_nicht_jede_runde_vorn(ai, test_db, monkeypatch):
    """Der Lesezeiger der Abschnitte bleibt zwischen den Runden stehen; von vorn
    nur bei einem anderen Modell."""
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('abschn00001', 'T', 'ready')")
    await test_db.execute("INSERT INTO transcripts (video_id, language, status) VALUES ('abschn00001', 'de', 'ok')")
    for n in range(3):
        await test_db.execute("INSERT INTO transcript_chunks (video_id, start, end, text) VALUES ('abschn00001', ?, ?, 'Mond und Sterne')", (n, n + 1))
    url, model = await semantic_index.config()
    monkeypatch.setattr(semantic_index, "PASSAGE_SLICE_S", 0.2)
    await semantic_index._passages_slice((url, model))
    cursor = semantic_index._chunk_cursor
    assert cursor > 0
    await semantic_index._passages_slice((url, model))
    assert semantic_index._chunk_cursor == cursor            # früher wieder 0
    await semantic_index.index_chunk_batch(url, "anderes-modell")
    assert semantic_index._chunk_cursor_for == (test_db.generation, "anderes-modell")


async def test_abschnitte_ohne_neues_gehen_nicht_den_ganzen_bestand_durch(ai, test_db, monkeypatch):
    """Fehlt keiner oder antwortet der KI-Dienst nicht, bleibt der Zeiger trotzdem stehen, wo der Bestand gerechnet ist
    (vorher begann jede Runde wieder vorn, 43 s bei 594.000 Abschnitten)."""
    async def abschnitt(n):
        await test_db.execute("INSERT INTO transcript_chunks (video_id, start, end, text) "
                              "VALUES ('abschn00001', ?, ?, 'Mond und Sterne')", (n, n + 1))
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('abschn00001', 'T', 'ready')")
    await test_db.execute("INSERT INTO transcripts (video_id, language, status) VALUES ('abschn00001', 'de', 'ok')")
    url, model = await semantic_index.config()
    for n in range(3):
        await abschnitt(n)
    while await semantic_index.index_chunk_batch(url, model):
        pass
    monkeypatch.setattr(semantic_index, "_chunk_cursor_for", (0, ""))      # Neustart, nichts fehlt
    assert await semantic_index.index_chunk_batch(url, model) == 0
    assert semantic_index._chunk_cursor == 3

    await abschnitt(3)
    echt = semantic_index.embed_texts

    async def stumm(*args, **kwargs):
        raise ConnectionError("KI-Dienst aus")
    monkeypatch.setattr(semantic_index, "embed_texts", stumm)
    with pytest.raises(ConnectionError):
        await semantic_index.index_chunk_batch(url, model)
    assert semantic_index._chunk_cursor == 3                               # steht vor dem fehlenden
    assert await semantic_index.pending_chunks(model) == 1
    monkeypatch.setattr(semantic_index, "embed_texts", echt)
    assert await semantic_index.index_chunk_batch(url, model) == 1         # und holt ihn nach
    assert await semantic_index.pending_chunks(model) == 0


async def test_suche_wartet_auf_keine_hintergrundarbeit(ai, test_db):
    """Alles, was die Bedeutungssuche liest, läuft auch, während im Hintergrund eine lange Abfrage arbeitet."""
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('sternvideo1', 'Mond und Sterne', 'ready')")
    await test_db.execute("INSERT INTO transcripts (video_id, language, status) VALUES ('sternvideo1', 'de', 'ok')")
    await test_db.execute("INSERT INTO transcript_chunks (video_id, start, end, text) VALUES ('sternvideo1', 0, 1, 'Mond und Sterne')")
    await test_db.execute("INSERT INTO subscriptions (channel_id, channel_name) VALUES ('UCstern', 'Mond und Sterne')")
    cfg = await semantic_index.config()
    await semantic_index.mark_missing()
    for batch in (semantic_index.index_batch, semantic_items.index_batch, semantic_index.index_chunk_batch):
        while await batch(*cfg):
            pass
    lang = asyncio.create_task(test_db.background.fetch_val(
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"))
    await asyncio.sleep(0.1)
    level = await semantic_index.precision()
    async with asyncio.timeout(10):
        assert await semantic_index.search("Mond", level) is not None
        assert await semantic_index.search_passages("Mond", level) is not None
        await semantic_items.search("Mond", "channel", level)
        assert (await semantic_items.overview(cfg[1]))["channel"] == 1
    assert not lang.done()
    await test_db.background.conn.interrupt()
    with pytest.raises(sqlite3.OperationalError):
        await lang


async def _bestand_mit_vektoren(db):
    await db.execute("INSERT INTO videos (id, title, status) VALUES ('sternvideo1', 'Mond und Sterne', 'ready')")
    await db.execute("INSERT INTO transcripts (video_id, language, status) VALUES ('sternvideo1', 'de', 'ok')")
    await db.execute("INSERT INTO transcript_chunks (video_id, start, end, text) VALUES ('sternvideo1', 0, 1, 'Mond und Sterne')")
    await db.execute("INSERT INTO subscriptions (channel_id, channel_name) VALUES ('UCstern', 'Mond und Sterne')")
    cfg = await semantic_index.config()
    await semantic_index.mark_missing()
    for batch in (semantic_index.index_batch, semantic_items.index_batch, semantic_index.index_chunk_batch):
        while await batch(*cfg):
            pass
    semantic_index._matrix = None                                          # wie nach einem Neustart
    semantic_items._codes.clear()


async def test_nach_dem_vorladen_liest_die_suche_keine_schluessel_mehr(ai, test_db, monkeypatch):
    """Vorladen braucht den KI-Dienst nicht und nimmt der ersten Suche das Laden ab (TV-6)."""
    monkeypatch.setattr(semantic_index, "_chunk_codes", semantic_index._ChunkCodes())
    await _bestand_mit_vektoren(test_db)
    ai["up"] = False
    await semantic_index.preload()
    ai["up"] = True
    semantic_index.reset_availability()

    gelesen = []
    echt = test_db.search.fetch_all

    async def mitschreiben(sql, params=None):
        zeilen = await echt(sql, params)
        gelesen.append((sql, len(zeilen)))
        return zeilen
    monkeypatch.setattr(test_db.search, "fetch_all", mitschreiben)
    level = await semantic_index.precision()
    assert await semantic_index.search("Mond", level)
    assert await semantic_index.search_passages("Mond", level) is not None
    assert await semantic_items.search("Mond", "channel", level)
    ganze_bestaende = [sql for sql, zeilen in gelesen if zeilen and " IN (SELECT value" not in sql]
    assert ganze_bestaende == []


async def test_vorladen_ruht_ohne_bedeutungssuche(ai, test_db, set_setting):
    await _bestand_mit_vektoren(test_db)
    await set_setting("ai.enabled", "false")
    await semantic_index.preload()
    assert semantic_index._matrix is None and not semantic_items._codes


async def test_gleichzeitiges_laden_haengt_nichts_doppelt_an(ai, test_db, monkeypatch):
    schluessel = semantic_index._ChunkCodes()
    monkeypatch.setattr(semantic_index, "_chunk_codes", schluessel)
    await _bestand_mit_vektoren(test_db)
    modell = (await semantic_index.config())[1]
    await asyncio.gather(*(schluessel.refresh(modell) for _ in range(4)))
    assert len(schluessel.index) == 1


async def test_uebersicht_wartet_nicht_auf_das_zaehlen(ai, test_db, monkeypatch):
    """Nach dem Start kennt niemand die Zahl fehlender Abschnitte. Seiten zeigen dann nichts, statt zu warten (TV-7)."""
    from app.services import shared_cache
    shared_cache.clear()
    await _bestand_mit_vektoren(test_db)
    await test_db.execute("INSERT INTO transcript_chunks (video_id, start, end, text) SELECT video_id, 5, 6, 'neu' FROM transcript_chunks LIMIT 1")
    monkeypatch.setattr(semantic_index, "_chunk_cursor", 0)                 # wie nach einem Neustart
    modell = (await semantic_index.config())[1]
    lang = asyncio.create_task(test_db.background.fetch_val(
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"))
    await asyncio.sleep(0.1)
    async with asyncio.timeout(5):
        assert await semantic_index.known_pending_chunks(modell) is None
        assert (await semantic_index.overview())["passages_pending"] is None
    await test_db.background.conn.interrupt()
    with pytest.raises(Exception):
        await lang
    async with asyncio.timeout(5):
        while await semantic_index.known_pending_chunks(modell) is None:
            await asyncio.sleep(0.02)
    assert await semantic_index.known_pending_chunks(modell) == 1


async def test_stand_der_videovektoren_liest_keine_vektoren(test_db):
    plan = await test_db.fetch_all(
        "EXPLAIN QUERY PLAN SELECT COUNT(*), COALESCE(MAX(updated_at), '') FROM video_embeddings WHERE model = 'm'")
    assert "COVERING INDEX" in plan[0]["detail"]


# ─── Beschäftigter KI-Dienst (HELF-190) ───────────────────────────────

@pytest.fixture
async def leitstelle(ai, set_setting, monkeypatch):
    """Weg über die Leitstelle; auskunft bestimmt, was sie auf die Einschätzung antwortet."""
    auskunft = {"sofort": True, "wartezeit_s": 0.0, "abgelehnt": None}

    async def einschaetzung(url, model):
        return semantic_index.Estimate(**auskunft)
    monkeypatch.setattr(semantic_index, "estimate", einschaetzung)
    await set_setting("ai.route", "leitstelle")
    await set_setting("ai.leitstelle_url", "http://leitstelle.test/v1")
    semantic_index.reset_availability()
    return auskunft


async def test_erreichbarkeit_reiht_in_der_leitstelle_nichts_ein(ai, leitstelle):
    leitstelle.update(sofort=False, wartezeit_s=500.0)
    assert await semantic_index.available()              # beschäftigt ist nicht weg
    assert ai["n"] == 0
    leitstelle.update(abgelehnt="modell_fehlt")
    semantic_index.reset_availability()
    assert not await semantic_index.available()


@pytest.mark.parametrize("sofort, wartezeit, sinngemaess", [
    (True, 0.0, True), (False, 5.0, True), (False, 60.0, False), (False, None, False)])
async def test_suche_wartet_nur_so_lange_wie_sinnvoll(ai, leitstelle, test_db, sofort, wartezeit, sinngemaess):
    await _add(test_db, "sternvideo1", "Mond und Sterne")
    await semantic_index.mark_missing()
    await _index()
    leitstelle.update(sofort=sofort, wartezeit_s=wartezeit)
    vorher = ai["n"]
    words, _, overview = await _search("Mond")
    assert words == ["sternvideo1"]                      # Worttreffer gibt es immer
    assert overview.semantic is sinngemaess
    assert ai["n"] - vorher == (1 if sinngemaess else 0)


async def test_bekannte_suche_fragt_den_beschaeftigten_dienst_nicht(ai, leitstelle, test_db):
    await _add(test_db, "sternvideo1", "Mond und Sterne")
    await semantic_index.mark_missing()
    await _index()
    await _search("Mond")
    leitstelle.update(sofort=False, wartezeit_s=60.0)
    assert (await _search("Mond"))[2].semantic is True


async def test_gescheiterte_anfrage_wird_nicht_je_bereich_wiederholt(ai, leitstelle, monkeypatch):
    versuche = []

    async def scheitert(*args, **kwargs):
        versuche.append(args[0])
        raise TimeoutError
    monkeypatch.setattr(semantic_index, "embed_texts", scheitert)
    assert (await _search("Mond"))[2].semantic is False
    assert versuche == [["Mond"]]
