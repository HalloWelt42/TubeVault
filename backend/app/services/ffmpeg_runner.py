"""
TubeVault - ffmpeg auf dem Mac oder hier (MR-19)

Neukodieren kostet den Pi Minuten bis Stunden. Vor jedem solchen Lauf fragt
TubeVault die Leitstelle, ob dort ein ffmpeg-Dienst bereit ist (der Mac mit
128 GB zuerst, sonst der zweite Mac; das entscheidet die Leitstelle). Dann
rechnet der Mac: ffmpeg liest die Eingaben dort selbst über eine Adresse
dieses Servers (`/api/ffmpeg/quelle/<marke>`, gilt nur für diesen Lauf),
meldet laufend den Fortschritt, und die Ausgaben kommen über die Leitstelle
zurück. Ist kein Mac bereit oder die Leitstelle nicht erreichbar, rechnet
ffmpeg hier wie bisher. Bricht der Weg über den Mac mittendrin ab, rechnet
der Lauf hier von vorn.

Die Argumente sind auf beiden Wegen dieselben (`{name}` steht für eine
Eingabe oder Ausgabe); was nur hier oder nur auf dem Mac gilt (Kernbremse,
Wiederaufnahme beim Lesen übers Netz), gibt der Aufrufer je Ort an.

Einstellungen: media.ffmpeg_route (leitstelle | local), media.self_url
(Adresse, unter der der Mac diesen Server erreicht); die Leitstelle über
ai.leitstelle_url und ai.leitstelle_key.
"""
import asyncio
import json
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

import httpx
from pydantic import BaseModel

from app.services import setting_values
from app.services.semantic_index import ki_client

logger = logging.getLogger(__name__)

Ort = Literal["mac", "hier"]
FRAGE_S = 5.0                 # so lange darf die Frage nach dem Dienst dauern
QUELLE_GILT_S = 24 * 3600     # Marken verfallen spätestens dann, auch wenn ein Lauf hängen blieb
ORT_WORT = {"mac": "Mac", "hier": "Pi"}
# Auf dem Mac liest ffmpeg jede Eingabe über das Netz: bei einer Unterbrechung dort weiterlesen, wo es abriss
WIEDERAUFNAHME = ["-reconnect", "1", "-reconnect_on_network_error", "1", "-reconnect_delay_max", "30"]
# Die Marke reist zusätzlich als eigener Schlüssel von TubeVault: nur damit lässt der Vorbau den Mac ohne Anmeldung
# auf /api/ffmpeg/quelle/* durch (Verbund: eigene_schluessel, Vorsilbe tvq_)
VORSILBE = "tvq_"


def schluessel_kopf(marke: str) -> str:
    """Wert des Kopfes Authorization, mit dem der Mac eine Eingabe liest."""
    return f"Bearer {VORSILBE}{marke}"

Fortschritt = Callable[[float, Ort], Awaitable[None]]


class FfmpegFehler(RuntimeError):
    """ffmpeg hat den Lauf mit einem Fehler beendet (die Meldung von ffmpeg)."""


class Abgebrochen(Exception):
    """Der Aufrufer hat den Lauf abgebrochen."""


class Lauf(BaseModel):
    """Ein ffmpeg-Lauf: Argumente mit `{name}`, Eingaben und Ausgaben als Dateien hier."""

    titel: str
    eingaben: dict[str, Path]
    ausgaben: dict[str, Path]
    argumente: list[str]
    nur_hier: list[str] = []          # vor den Argumenten, nur hier (etwa -threads)
    nur_mac: list[str] = []           # vor den Argumenten, nur auf dem Mac (die Wiederaufnahme je Eingabe setzt der Lauf selbst)
    dauer_s: Optional[float] = None   # Länge der Ausgabe für den Anteil im Fortschritt
    nice: Optional[str] = None        # hier mit dieser Freundlichkeit (nice -n)


# ─── Eingaben für den Mac ─────────────────────────────────────────────

_quellen: dict[str, tuple[Path, float]] = {}


def quelle(marke: str) -> Optional[Path]:
    """Die Datei hinter einer Marke, solange ihr Lauf dauert."""
    eintrag = _quellen.get(marke)
    if not eintrag or eintrag[1] < time.time():
        return None
    return eintrag[0]


def _marken_geben(eingaben: dict[str, Path]) -> dict[str, str]:
    jetzt = time.time()
    for marke in [m for m, (_, bis) in _quellen.items() if bis < jetzt]:
        del _quellen[marke]
    marken = {name: secrets.token_urlsafe(24) for name in eingaben}
    for name, marke in marken.items():
        _quellen[marke] = (eingaben[name], jetzt + QUELLE_GILT_S)
    return marken


# ─── Wo rechnet ffmpeg? ───────────────────────────────────────────────

class _Mac(BaseModel):
    leitstelle: str        # Fassade mit /v1
    schluessel: str
    eigene: str            # Adresse dieses Servers für den Mac
    dienst: str            # Kennung des ffmpeg-Dienstes in der Leitstelle


async def _mac() -> Optional[_Mac]:
    """Die Leitstelle, wenn sie eingerichtet ist und ein ffmpeg-Dienst dort bereit ist; sonst None."""
    try:
        if (await setting_values.get("media.ffmpeg_route")) != "leitstelle":
            return None
        ziel = _Mac(leitstelle=(await setting_values.get("ai.leitstelle_url")).strip().rstrip("/"),
                    schluessel=(await setting_values.get("ai.leitstelle_key")).strip(),
                    eigene=(await setting_values.get("media.self_url")).strip().rstrip("/"),
                    dienst=(await setting_values.get("media.ffmpeg_service")).strip())
    except RuntimeError as e:   # Einstellungen nicht lesbar (Datenbank noch nicht offen): hier rechnen
        logger.info(f"[FFMPEG] Einstellungen nicht lesbar ({e}), ffmpeg rechnet hier")
        return None
    if not (ziel.leitstelle and ziel.schluessel and ziel.eigene and ziel.dienst):
        return None
    try:
        async with ki_client(FRAGE_S) as client:
            r = await client.get(f"{ziel.leitstelle}/dienste", headers={"Authorization": f"Bearer {ziel.schluessel}"})
            r.raise_for_status()
            dienst = next((d for d in r.json().get("data", []) if d.get("kennung") == ziel.dienst), None)
    except (httpx.HTTPError, ValueError) as e:
        logger.info(f"[FFMPEG] Leitstelle nicht erreichbar ({e.__class__.__name__}), ffmpeg rechnet hier")
        return None
    if not dienst or dienst.get("zustand") != "bereit" or dienst.get("aufruf_erlaubt") is False:
        logger.info(f"[FFMPEG] kein ffmpeg-Dienst bereit ({(dienst or {}).get('zustand', 'nicht eingetragen')}), ffmpeg rechnet hier")
        return None
    return ziel


async def ausfuehren(lauf: Lauf, fortschritt: Fortschritt, abgebrochen: Callable[[], bool]) -> Ort:
    """Den Lauf rechnen, auf dem Mac, wenn einer bereit ist, sonst hier. Gibt zurück, wo er rechnete."""
    ziel = await _mac()
    if ziel is not None:
        try:
            await _auf_dem_mac(ziel, lauf, fortschritt, abgebrochen)
            return "mac"
        except _MacWeg as e:
            logger.warning(f"[FFMPEG] {lauf.titel}: Weg über den Mac abgebrochen ({e}), rechne hier")
    await hier(lauf, fortschritt, abgebrochen)
    return "hier"


# ─── Auf dem Mac über die Leitstelle ──────────────────────────────────

class _MacWeg(Exception):
    """Der Weg über die Leitstelle ging nicht (nicht erreichbar, abgelehnt, abgerissen): dann rechnet es hier."""


def _ersetzt(argumente: list[str], werte: dict[str, str]) -> list[str]:
    if not werte:
        return list(argumente)
    muster = re.compile(r"\{(" + "|".join(re.escape(n) for n in werte) + r")\}")
    return [muster.sub(lambda m: werte[m.group(1)], a) for a in argumente]


def _fuer_den_mac(argumente: list[str], marken: dict[str, str]) -> list[str]:
    """Vor jedes -i einer Eingabe die Wiederaufnahme beim Lesen übers Netz und den Schlüssel ihrer Marke (gelten je
    Eingabe)."""
    aus: list[str] = []
    for i, a in enumerate(argumente):
        if a == "-i" and i + 1 < len(argumente):
            name = next((n for n in marken if "{" + n + "}" in argumente[i + 1]), None)
            if name is not None:
                aus += [*WIEDERAUFNAHME, "-headers", f"Authorization: {schluessel_kopf(marken[name])}\r\n"]
        aus.append(a)
    return aus


async def _zeilen(antwort: httpx.Response, ziel: asyncio.Queue) -> None:
    try:
        async for zeile in antwort.aiter_lines():
            if zeile.strip():
                await ziel.put(json.loads(zeile))
        await ziel.put(None)
    except (httpx.HTTPError, ValueError) as e:
        await ziel.put(e)


async def _auf_dem_mac(ziel: _Mac, lauf: Lauf, fortschritt: Fortschritt, abgebrochen: Callable[[], bool]) -> None:
    marken = _marken_geben(lauf.eingaben)
    kopf = {"Authorization": f"Bearer {ziel.schluessel}", "X-Leitstelle-Titel": quote(f"TubeVault: {lauf.titel}"[:200])}
    auftrag = {"eingaben": {n: f"{ziel.eigene}/api/ffmpeg/quelle/{m}" for n, m in marken.items()},
               "ausgaben": {n: p.suffix.lstrip(".").lower() or "bin" for n, p in lauf.ausgaben.items()},
               "argumente": [*lauf.nur_mac, *_fuer_den_mac(lauf.argumente, marken)], "dauer_s": lauf.dauer_s}
    basis = f"{ziel.leitstelle}/dienste/{ziel.dienst}/ffmpeg"
    try:
        # ohne Lesefrist: wartet der Auftrag in der Leitstelle auf einen Platz, kommt lange nichts
        async with ki_client(httpx.Timeout(30.0, read=None)) as client:
            async with client.stream("POST", f"{basis}/auftrag", json=auftrag, headers=kopf) as antwort:
                if antwort.status_code != 200:
                    text = (await antwort.aread()).decode(errors="replace")[:300]
                    if antwort.status_code == 422:
                        raise FfmpegFehler(f"Auftrag abgelehnt: {text}")
                    raise _MacWeg(f"Leitstelle antwortet {antwort.status_code}: {text}")
                instanz = antwort.headers.get("X-Leitstelle-Instanz")
                fertig = await _verfolgen(antwort, fortschritt, abgebrochen)
            await _abholen(client, basis, kopf, instanz, fertig, lauf)
    except httpx.HTTPError as e:
        raise _MacWeg(e.__class__.__name__) from None
    finally:
        for marke in marken.values():
            _quellen.pop(marke, None)


async def _verfolgen(antwort: httpx.Response, fortschritt: Fortschritt, abgebrochen: Callable[[], bool]) -> dict:
    """Die Meldungen des Dienstes lesen, bis fertig; prüft jede Sekunde auf Abbruch (dann endet ffmpeg dort)."""
    schlange: asyncio.Queue = asyncio.Queue()
    leser = asyncio.create_task(_zeilen(antwort, schlange))
    try:
        while True:
            if abgebrochen():
                raise Abgebrochen()
            try:
                m = await asyncio.wait_for(schlange.get(), 1.0)
            except asyncio.TimeoutError:
                continue
            if m is None:
                raise _MacWeg("Strom endete ohne Ergebnis")
            if isinstance(m, Exception):
                raise _MacWeg(f"Strom abgerissen ({m.__class__.__name__})")
            if m["art"] == "fortschritt" and m.get("anteil") is not None:
                await fortschritt(float(m["anteil"]), "mac")
            elif m["art"] == "fehler":
                raise FfmpegFehler(f"ffmpeg auf dem Mac: {m.get('meldung', '')}")
            elif m["art"] == "fertig":
                return m
    finally:
        leser.cancel()


async def _abholen(client: httpx.AsyncClient, basis: str, kopf: dict, instanz: Optional[str], fertig: dict, lauf: Lauf) -> None:
    """Die Ausgaben von derselben Instanz holen, dann dort wegräumen."""
    gebunden = {**kopf, **({"X-Leitstelle-Instanz": instanz} if instanz else {})}
    try:
        for name, ziel in lauf.ausgaben.items():
            datei = fertig["ausgaben"][name]["datei"]
            async with client.stream("GET", f"{basis}/ergebnis/{fertig['auftrag']}/{datei}", headers=gebunden) as r:
                if r.status_code != 200:
                    raise _MacWeg(f"Ergebnis nicht abholbar ({r.status_code})")
                with open(ziel, "wb") as f:
                    async for stueck in r.aiter_bytes(1024 * 1024):
                        f.write(stueck)
            if ziel.stat().st_size != fertig["ausgaben"][name]["bytes"]:
                raise _MacWeg(f"Ergebnis {name} unvollständig")
    finally:
        try:
            await client.delete(f"{basis}/ergebnis/{fertig['auftrag']}", headers=gebunden)
        except httpx.HTTPError:
            pass        # verfällt dort nach einer Stunde


# ─── Hier ─────────────────────────────────────────────────────────────

async def ton_fuer_mp4(pfad: Path, bitrate: str = "192k") -> list[str]:
    """Argumente für die erste Tonspur in einer mp4: kopieren, wenn sie schon AAC ist (fast keine Arbeit), sonst nach
    AAC wandeln. Kennt ffprobe die Spur nicht, wird gewandelt (sicher abspielbar)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
            str(pfad), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        ausgabe, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
        codec = ausgabe.decode(errors="replace").strip().split(",")[0]
    except (OSError, asyncio.TimeoutError):
        codec = ""
    return ["-c:a", "copy"] if codec == "aac" else ["-c:a", "aac", "-b:a", bitrate]


async def hier(lauf: Lauf, fortschritt: Fortschritt, abgebrochen: Callable[[], bool]) -> None:
    """Den Lauf hier rechnen (Rückfall, und für Läufe, die nur Daten umschichten)."""
    werte = {**{n: str(p) for n, p in lauf.eingaben.items()}, **{n: str(p) for n, p in lauf.ausgaben.items()}}
    befehl = [*(["nice", "-n", lauf.nice] if lauf.nice else []), "ffmpeg", "-hide_banner", "-nostdin", "-y",
              "-loglevel", "error", "-nostats", "-progress", "pipe:1", *lauf.nur_hier, *_ersetzt(lauf.argumente, werte)]
    proc = await asyncio.create_subprocess_exec(*befehl, stdin=asyncio.subprocess.DEVNULL,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    fehler = asyncio.create_task(proc.stderr.read())
    try:
        while line := await proc.stdout.readline():
            if abgebrochen():
                raise Abgebrochen()
            text = line.decode(errors="replace").strip()
            if text.startswith("out_time_us=") and lauf.dauer_s:
                try:
                    await fortschritt(min(int(text.split("=", 1)[1]) / 1e6 / lauf.dauer_s, 1.0), "hier")
                except ValueError:
                    pass
        meldung = (await fehler).decode(errors="replace").strip()
        if await proc.wait() != 0:
            raise FfmpegFehler(f"ffmpeg: {meldung[-300:] or 'Abbruch'}")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        fehler.cancel()


def ort_wort(ort: Ort) -> str:
    return ORT_WORT[ort]


async def umwandeln(titel: str, eingabe: Path, ausgabe: Path, argumente: list[str], dauer_s: Optional[float] = None) -> Ort:
    """Ein Lauf ohne Fortschrittsanzeige: `{quelle}` nach `{ziel}`, auf dem Mac oder hier (etwa Ton in ein anderes Format)."""
    async def still(_anteil: float, _ort: Ort) -> None:
        pass
    lauf = Lauf(titel=titel, eingaben={"quelle": eingabe}, ausgaben={"ziel": ausgabe}, argumente=argumente, dauer_s=dauer_s)
    return await ausfuehren(lauf, still, lambda: False)

