"""
ffmpeg auf dem Mac oder hier (MR-19).

Kontrakt:
- Vor jedem Lauf fragt TubeVault die Leitstelle (GET /v1/dienste), ob der ffmpeg-Dienst bereit ist.
  Bereit: der Auftrag geht an /v1/dienste/klangwerk-ffmpeg/ffmpeg/auftrag, die Eingaben als Adresse dieses Servers
  mit einer Marke je Lauf, der Fortschritt kommt laufend als "mac", die Ausgabe wird von derselben
  Instanz abgeholt und dort weggeräumt.
- Nicht bereit, nicht eingerichtet, Leitstelle nicht erreichbar oder Weg mittendrin abgerissen: ffmpeg
  rechnet hier mit denselben Argumenten, Fortschritt als "hier".
- Meldet ffmpeg auf dem Mac einen Fehler, gilt er (hier liefe es genauso schief).
- Die Marke liefert die Datei mit Sprüngen (Range) nur, solange der Lauf dauert.
"""
import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from app.routers import ffmpeg_source
from app.services import ffmpeg_runner as fr

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")
ERGEBNIS = b"\x00\x00\x00\x18ftypmp42" + b"x" * 1000


@pytest.fixture
async def eingerichtet(test_db, set_setting):
    await set_setting("ai.leitstelle_url", "https://leitstelle.test/v1")
    await set_setting("ai.leitstelle_key", "ls_geheim")
    await set_setting("media.self_url", "https://tube.test")
    return set_setting


class Leitstelle:
    """Nachgestellte Leitstelle mit ffmpeg-Dienst; zeichnet die Anfragen auf."""

    def __init__(self, zustand="bereit", meldungen=None, auftrag_status=200):
        self.zustand, self.auftrag_status = zustand, auftrag_status
        self.meldungen = meldungen if meldungen is not None else [
            {"art": "start", "auftrag": "a" * 32, "dauer_s": 2.0},
            {"art": "fortschritt", "auftrag": "a" * 32, "anteil": 0.5},
            {"art": "fertig", "auftrag": "a" * 32, "ausgaben": {"ziel": {"datei": "ziel.mp4", "bytes": len(ERGEBNIS)}}}]
        self.anfragen: list[httpx.Request] = []
        self.auftrag: dict = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.anfragen.append(request)
        pfad = request.url.path
        if pfad == "/v1/dienste":
            return httpx.Response(200, json={"data": [{"kennung": "klangwerk-ffmpeg", "zustand": self.zustand, "aufruf_erlaubt": True}]})
        if pfad == "/v1/dienste/klangwerk-ffmpeg/ffmpeg/auftrag":
            self.auftrag = json.loads(request.content)
            if self.auftrag_status != 200:
                return httpx.Response(self.auftrag_status, json={"error": {"message": "belegt"}})
            text = "".join(json.dumps(m) + "\n" for m in self.meldungen)
            return httpx.Response(200, text=text, headers={"X-Leitstelle-Instanz": "ffmpeg@mac128"})
        if pfad.startswith("/v1/dienste/klangwerk-ffmpeg/ffmpeg/ergebnis/") and request.method == "GET":
            return httpx.Response(200, content=ERGEBNIS)
        if pfad.startswith("/v1/dienste/klangwerk-ffmpeg/ffmpeg/ergebnis/") and request.method == "DELETE":
            return httpx.Response(200, json={})
        return httpx.Response(404)


@pytest.fixture
def leitstelle(monkeypatch):
    def setzen(ls: Leitstelle) -> Leitstelle:
        monkeypatch.setattr(fr, "ki_client", lambda timeout, **kw: httpx.AsyncClient(transport=httpx.MockTransport(ls), timeout=timeout))
        return ls
    return setzen


def _video(pfad: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(pfad)], check=True)
    return pfad


def _lauf(tmp_path: Path) -> fr.Lauf:
    return fr.Lauf(titel="Probe", eingaben={"quelle": tmp_path / "quelle.mp4"}, ausgaben={"ziel": tmp_path / "ziel.mp4"},
                   argumente=["-i", "{quelle}", "-c:v", "libx264", "-preset", "ultrafast", "{ziel}"],
                   nur_hier=["-threads", "1"], dauer_s=2.0, nice="10")


class Protokoll:
    def __init__(self):
        self.stufen: list[tuple[float, str]] = []

    async def __call__(self, anteil, ort):
        self.stufen.append((anteil, ort))


async def test_auf_dem_mac_mit_fortschritt_und_abholen(eingerichtet, leitstelle, tmp_path):
    ls = leitstelle(Leitstelle())
    lauf, p = _lauf(tmp_path), Protokoll()
    assert await fr.ausfuehren(lauf, p, lambda: False) == "mac"
    assert (tmp_path / "ziel.mp4").read_bytes() == ERGEBNIS
    assert p.stufen == [(0.5, "mac")]
    adresse = ls.auftrag["eingaben"]["quelle"]
    assert adresse.startswith("https://tube.test/api/ffmpeg/quelle/")
    marke = adresse.rsplit("/", 1)[1]
    assert ls.auftrag["argumente"] == [*fr.WIEDERAUFNAHME, "-headers", f"Authorization: Bearer tvq_{marke}\r\n",
                                       "-i", "{quelle}", "-c:v", "libx264", "-preset", "ultrafast", "{ziel}"]
    assert ls.auftrag["ausgaben"] == {"ziel": "mp4"} and ls.auftrag["dauer_s"] == 2.0
    abholen = [a for a in ls.anfragen if "/ergebnis/" in a.url.path]
    assert [a.method for a in abholen] == ["GET", "DELETE"]
    assert all(a.headers["X-Leitstelle-Instanz"] == "ffmpeg@mac128" for a in abholen)
    assert ls.anfragen[0].headers["Authorization"] == "Bearer ls_geheim"
    assert fr.quelle(adresse.rsplit("/", 1)[1]) is None           # Marke gilt nur während des Laufs


async def test_fehler_von_ffmpeg_auf_dem_mac_gilt(eingerichtet, leitstelle, tmp_path):
    leitstelle(Leitstelle(meldungen=[{"art": "start", "auftrag": "a" * 32},
                                     {"art": "fehler", "auftrag": "a" * 32, "meldung": "Unknown encoder"}]))
    with pytest.raises(fr.FfmpegFehler, match="Unknown encoder"):
        await fr.ausfuehren(_lauf(tmp_path), Protokoll(), lambda: False)


@needs_ffmpeg
@pytest.mark.parametrize("ls", [Leitstelle(zustand="aus"), Leitstelle(auftrag_status=503),
                                Leitstelle(meldungen=[{"art": "start", "auftrag": "a" * 32}])])
async def test_rueckfall_hier_mit_denselben_argumenten(eingerichtet, leitstelle, tmp_path, ls):
    """Dienst aus, Leitstelle lehnt ab, Strom reißt nach dem Start ab: ffmpeg rechnet hier."""
    leitstelle(ls)
    _video(tmp_path / "quelle.mp4")
    p = Protokoll()
    assert await fr.ausfuehren(_lauf(tmp_path), p, lambda: False) == "hier"
    assert (tmp_path / "ziel.mp4").stat().st_size > 1000
    assert p.stufen and all(ort == "hier" for _, ort in p.stufen)


@needs_ffmpeg
async def test_ohne_einrichtung_oder_auf_immer_hier_nur_hier(eingerichtet, leitstelle, tmp_path):
    ls = leitstelle(Leitstelle())
    _video(tmp_path / "quelle.mp4")
    await eingerichtet("media.ffmpeg_route", "local")
    assert await fr.ausfuehren(_lauf(tmp_path), Protokoll(), lambda: False) == "hier"
    await eingerichtet("media.ffmpeg_route", "leitstelle")
    await eingerichtet("media.self_url", "")
    assert await fr.ausfuehren(_lauf(tmp_path), Protokoll(), lambda: False) == "hier"
    assert ls.anfragen == []                                        # ohne eigene Adresse nicht einmal gefragt


async def test_leitstelle_nicht_erreichbar_heisst_hier(eingerichtet, monkeypatch, tmp_path):
    def weg(request):
        raise httpx.ConnectError("weg")
    monkeypatch.setattr(fr, "ki_client", lambda timeout, **kw: httpx.AsyncClient(transport=httpx.MockTransport(weg)))
    assert await fr._mac() is None


async def test_abbruch_beendet_den_lauf(eingerichtet, leitstelle, tmp_path):
    leitstelle(Leitstelle())
    with pytest.raises(fr.Abgebrochen):
        await fr.ausfuehren(_lauf(tmp_path), Protokoll(), lambda: True)


async def test_marke_liefert_mit_spruengen_nur_waehrend_des_laufs(async_client_factory, tmp_path):
    datei = tmp_path / "quelle.mp4"
    datei.write_bytes(bytes(range(256)) * 4)
    marke = fr._marken_geben({"quelle": datei})["quelle"]
    async with await async_client_factory(ffmpeg_source.router) as client:
        kopf = {"Authorization": f"Bearer tvq_{marke}"}
        assert (await client.get(f"/api/ffmpeg/quelle/{marke}", headers={"Range": "bytes=10-19"})).status_code == 404  # ohne Schlüssel
        r = await client.get(f"/api/ffmpeg/quelle/{marke}", headers={"Range": "bytes=10-19", **kopf})
        assert r.status_code == 206 and r.content == bytes(range(10, 20))
        fr._quellen.pop(marke)
        assert (await client.get(f"/api/ffmpeg/quelle/{marke}", headers=kopf)).status_code == 404
        assert (await client.get("/api/ffmpeg/quelle/erfunden")).status_code == 404


@needs_ffmpeg
async def test_ton_wird_nur_gewandelt_wenn_er_nicht_schon_aac_ist(tmp_path):
    """Zusammenführen nach dem Laden: AAC wird kopiert (fast keine Arbeit für den Pi), anderes nach AAC gewandelt."""
    aac, opus = tmp_path / "ton.m4a", tmp_path / "ton.webm"
    for ziel, codec in ((aac, "aac"), (opus, "libopus")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", "-c:a", codec, str(ziel)], check=True)
    assert await fr.ton_fuer_mp4(aac) == ["-c:a", "copy"]
    assert await fr.ton_fuer_mp4(opus) == ["-c:a", "aac", "-b:a", "192k"]
    assert await fr.ton_fuer_mp4(tmp_path / "fehlt.m4a") == ["-c:a", "aac", "-b:a", "192k"]
