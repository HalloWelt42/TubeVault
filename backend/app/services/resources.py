"""
Übersicht der Ressourcen für die Einstellungen (TV-14).

Eine Stelle sagt zu allem, woran TubeVault hängt: wo es liegt, ob es da ist, wofür es gebraucht wird, was ohne es nicht
geht und wie man es einrichtet. Die Oberfläche zeigt nur an.
"""
import asyncio
import os
import time
from enum import Enum
from pathlib import Path
from typing import Optional

import httpx
from pydantic import BaseModel

from app import config
from app.database import db
from app.services import dubbing, log_files, semantic_index, setting_values, sicherung, storage_guard
from app.utils.file_utils import get_disk_usage

PROBE_S = 4
DUBBER_FORGOTTEN_S = 7 * 86400     # so lange gilt ein stiller Nachvertoner als Ausfall, danach als abgeschafft


class State(str, Enum):
    OK = "ok"                # da und in Ordnung
    WARNING = "warnung"      # da, braucht aber Aufmerksamkeit
    MISSING = "fehlt"        # eingerichtet oder nötig, aber gerade nicht da
    OFF = "aus"              # wahlweise und nicht eingerichtet


class Resource(BaseModel):
    id: str
    name: str
    required: bool
    state: State
    state_text: str
    place: Optional[str] = None          # Ort auf dem Rechner oder Adresse
    used: Optional[int] = None           # belegt, in Bytes
    free: Optional[int] = None
    total: Optional[int] = None
    purpose: str                         # wofür TubeVault es braucht
    without: str                         # was ohne es nicht geht
    setup: list[str] = []                # Schritte zum Einrichten oder Ändern
    tab: Optional[str] = None            # Tab der Einstellungen, in dem es weitergeht


class Overview(BaseModel):
    storage: list[Resource]
    services: list[Resource]


def host_place(name: str, *parts: str) -> str:
    """Ordner auf dem Rechner, wie er in der .env steht; ohne Docker der Ordner, den TubeVault selbst sieht."""
    base = os.getenv(f"TUBEVAULT_ORT_{name}", "").rstrip("/")
    if not base:
        return str(config.DATA_DIR)
    here = os.getenv("TUBEVAULT_ORT_KLON", "")
    if base.startswith(".") and here.startswith("/"):
        base = os.path.normpath(f"{here}/{base}")
    return "/".join([base, *parts])


ENV_STEPS = "In der Datei .env neben docker-compose.yml"
RESTART = "Danach das Einrichtungsskript erneut starten (einrichten.sh, unter Windows einrichten.ps1)"


async def _disk(path: Path) -> tuple[Optional[int], Optional[int]]:
    try:
        usage = await asyncio.wait_for(asyncio.to_thread(get_disk_usage, str(path)), storage_guard.TIMEOUT_S)
    except asyncio.TimeoutError:
        return None, None
    return (usage["free"], usage["total"]) if usage["total"] else (None, None)


async def _database() -> Resource:
    size = (await asyncio.to_thread(config.DB_PATH.stat)).st_size if config.DB_PATH.exists() else 0
    videos = await db.fetch_val("SELECT COUNT(*) FROM videos WHERE status = 'ready'") or 0
    return Resource(
        id="datenbank", name="Datenbank", required=True, state=State.OK,
        state_text=f"{videos:,} Videos".replace(",", "."), used=size,
        place=os.getenv("TUBEVAULT_ORT_DATENBANK") or host_place("INDEX", "data", "db", "tubevault.db"),
        purpose="Alles, was TubeVault weiß: Videos, Abos, Playlists, Sehstand, Notizen und Einstellungen.",
        without="Ohne Datenbank läuft TubeVault nicht. Fehlt sie, wartet es und legt nie von selbst eine neue an.",
        setup=["Umziehen: TubeVault anhalten, den Ordner TUBEVAULT_INDEX ganz kopieren und den neuen Ort in die .env eintragen",
               "Nie auf ein Netzlaufwerk legen, das kann sie beschädigen",
               RESTART], tab="sicherung")


async def _fast_disk() -> Resource:
    problem = await storage_guard.in_time(storage_guard.index_problem)
    free, total = await _disk(config.DB_PATH.parent)
    return Resource(
        id="schnell", name="Schneller Ordner", required=True,
        state=State.WARNING if problem else State.OK, state_text=problem or "Bereit",
        place=host_place("INDEX"), free=free, total=total,
        purpose="Datenbank, Texte, Untertitel, Vorschaubilder und laufende Downloads. Eine SSD macht Suche und Listen schnell.",
        without="Ist er voll, lädt TubeVault nichts mehr, damit die Datenbank Platz behält.",
        setup=[f"{ENV_STEPS}: TUBEVAULT_INDEX=/Pfad/auf/der/SSD", "Beim Wechsel den bisherigen Ordner ganz mitnehmen", RESTART])


async def _large_disk() -> Resource:
    problem = await storage_guard.in_time(storage_guard.media_problem, await storage_guard.has_media())
    free, total = (None, None) if problem and "voll" not in problem else await _disk(config.VIDEOS_DIR)
    state = State.OK if not problem else State.WARNING if free is not None else State.MISSING
    return Resource(
        id="gross", name="Großer Ordner", required=True, state=state, state_text=problem or "Bereit",
        place=host_place("MEDIEN"), free=free, total=total,
        purpose="Die Videos, der Ton und die Sicherungen der Datenbank. Darf langsam sein, auch eine externe Platte oder ein NAS.",
        without="Fehlt er, bleibt alles durchsuchbar, nur Abspielen und Laden ruhen. Kein Video gilt deshalb als gelöscht.",
        setup=[f"{ENV_STEPS}: TUBEVAULT_MEDIEN=/Pfad/auf/der/großen/Platte", "Beim Wechsel den bisherigen Ordner ganz mitnehmen", RESTART])


async def _backups() -> Resource:
    try:
        stands = await asyncio.wait_for(asyncio.to_thread(sicherung.staende, config.BACKUP_DIR), storage_guard.TIMEOUT_S)
        newest = stands[0].stat().st_mtime if stands else None
    except (OSError, asyncio.TimeoutError):
        stands, newest = [], None
    age = (time.time() - newest) / 86400 if newest else None
    late = age is None or age > config.SICHERUNG_ABSTAND_TAGE * 2
    when = time.strftime("%d.%m.%Y %H:%M", time.localtime(newest)) if newest else None
    who = "TubeVault sichert von selbst" if config.SICHERUNG_SELBST else "Ein Zeitplan auf dem Rechner sichert"
    return Resource(
        id="sicherungen", name="Sicherungen", required=True, state=State.WARNING if late else State.OK,
        state_text=f"Zuletzt {when}, {len(stands)} vorhanden" if when else "Noch keine Sicherung",
        place=host_place("MEDIEN", "exports", "backups"),
        purpose=f"Kopien der Datenbank. {who}, frühestens alle {config.SICHERUNG_ABSTAND_TAGE} Tage; "
                f"die letzten {config.SICHERUNG_BEHALTEN} bleiben.",
        without="Geht die Datenbank kaputt, wären Abos, Playlists, Sehstand und Notizen verloren. Videos sichert TubeVault nicht mit.",
        setup=["Von Hand: Tab Sicherung, \"Jetzt sichern\"",
               "Zusätzlich herunterladen oder den Ordner auf einen anderen Rechner kopieren, falls die Platte ausfällt",
               "Zurückspielen: Tab Sicherung, Uhr-Symbol neben dem Stand; der bisherige Stand wird vorher gesichert",
               "Startet TubeVault wegen der Datenbank nicht mehr: README, Abschnitt Sicherung"],
        tab="sicherung")


async def _logs() -> Resource:
    used = await asyncio.to_thread(log_files.files.used)
    limit = await setting_values.get(log_files.SETTING)
    return Resource(
        id="logs", name="Logs", required=True, state=State.OK, state_text="Begrenzt",
        used=used, total=int(limit) * log_files.MB,
        place=host_place("INDEX", "data", "logs"),
        purpose="Was TubeVault tut und was dabei schiefging. Fehler stehen zusätzlich in eigenen Dateien und bleiben am längsten.",
        without="Ohne Logs lässt sich ein Fehler im Nachhinein nicht mehr klären.",
        setup=["Die Grenze steht im Tab Wartung"], tab="wartung")


async def _optional_folder(id: str, name: str, variable: str, path: Path, purpose: str, without: str) -> Resource:
    source = os.getenv(f"TUBEVAULT_ORT_{variable}", "")
    problem = None
    try:
        filled = await asyncio.wait_for(asyncio.to_thread(lambda: any(os.scandir(path))), storage_guard.TIMEOUT_S)
    except (OSError, asyncio.TimeoutError):
        filled, problem = False, "Der Ordner antwortet nicht"
    if filled:
        state, text = State.OK, "Eingebunden"
    elif source:
        state, text = State.MISSING, problem or "Eingetragen, aber leer. Ist die Platte eingehängt?"
    else:
        state, text = State.OFF, "Nicht eingerichtet"
    return Resource(id=id, name=name, required=False, state=state, state_text=text, place=source or None,
                    purpose=purpose, without=without,
                    setup=[f"{ENV_STEPS}: TUBEVAULT_{variable}=/Pfad/zum/Ordner", RESTART])


async def _reachable(url: str) -> bool:
    try:
        async with semantic_index.ki_client(PROBE_S) as client:
            return (await client.get(url)).status_code < 500
    except (httpx.HTTPError, ValueError, OSError):
        return False


async def _token_service() -> Resource:
    from app.utils.ytdlp_adapter import _POT_BASE_URL
    ok = await _reachable(f"{_POT_BASE_URL}/ping")
    return Resource(
        id="token", name="Token-Dienst", required=True, state=State.OK if ok else State.MISSING,
        state_text="Erreichbar" if ok else "Antwortet nicht", place=_POT_BASE_URL,
        purpose="Weist TubeVault beim Laden als normalen Abruf aus. Läuft als eigener Container mit.",
        without="Downloads scheitern öfter oder kommen nur in niedriger Qualität.",
        setup=["Kommt mit der Einrichtung von selbst", "Fehlt er: das Einrichtungsskript erneut starten"])


async def _ai_service() -> Resource:
    on, hub = await setting_values.is_on("ai.enabled"), await semantic_index.via_leitstelle()
    url = (await setting_values.get("ai.leitstelle_url" if hub else "ai.url")).strip()
    if not on:
        state, text = State.OFF, "Nicht eingeschaltet"
    elif not url:
        state, text = State.WARNING, "Eingeschaltet, aber ohne Adresse"
    elif await semantic_index.available():
        state, text = State.OK, "Erreichbar über die Leitstelle" if hub else "Erreichbar"
    else:
        state, text = State.MISSING, "Antwortet gerade nicht"
    return Resource(
        id="ki", name="KI-Dienst", required=False, state=state, state_text=text, place=url or None,
        purpose="Rechnet die Bedeutungssuche: Sie findet Verwandtes auch ohne dieselben Wörter.",
        without="Die Suche findet weiter alles nach Wörtern. Sonst fehlt nichts.",
        setup=["Ein KI-Programm mit OpenAI-kompatibler Schnittstelle im Heimnetz starten",
               f"Dort das Modell {semantic_index.EMBEDDING_MODEL} laden",
               "Im Tab KI die Adresse eintragen und die Bedeutungssuche einschalten"], tab="ki")


async def _hub() -> Resource:
    url = (await setting_values.get("ai.leitstelle_url")).strip().rstrip("/")
    ok = bool(url) and await _reachable(f"{url}/models")
    return Resource(
        id="leitstelle", name="Leitstelle", required=False,
        state=State.OFF if not url else State.OK if ok else State.MISSING,
        state_text="Nicht eingerichtet" if not url else "Erreichbar" if ok else "Antwortet nicht", place=url or None,
        purpose="Verteilt KI-Aufgaben und das Umwandeln von Videos auf mehrere eigene Rechner.",
        without="TubeVault spricht den KI-Dienst direkt an und wandelt Videos auf diesem Rechner um.",
        setup=["Nur nötig, wenn im Heimnetz eine Leitstelle läuft",
               "Im Tab Dienste Adresse und Schlüssel eintragen, im Tab KI den Weg auf \"Über die Leitstelle\" stellen"], tab="dienste")


async def _dubber() -> Resource:
    on, presence = await dubbing.is_enabled(), await dubbing.worker_presence()
    if presence.online:
        state, text = State.OK, "Bereit"
    elif on or (presence.seconds_ago or DUBBER_FORGOTTEN_S) < DUBBER_FORGOTTEN_S:
        state, text = State.MISSING, "Meldet sich nicht" if presence.last_seen else "Hat sich noch nie gemeldet"
    else:
        state, text = State.OFF, "Nicht eingerichtet"
    return Resource(
        id="nachvertoner", name="Nachvertoner", required=False, state=state, state_text=text,
        purpose="Spricht Videos in einer anderen Sprache nach und schreibt mit, was gesagt wird.",
        without="Videos laufen im Originalton. Mitgeladene Untertitel bleiben durchsuchbar.",
        setup=["Braucht einen starken Rechner mit Sprachdiensten; Anleitung in nachvertoner/README.md",
               "Danach im Tab KI die Nachvertonung einschalten"], tab="ki")


async def overview() -> Overview:
    storage = asyncio.gather(
        _database(), _fast_disk(), _large_disk(), _backups(), _logs(),
        _optional_folder("sammlung", "Eigene Videos", "SCAN_SOURCE", config.SCAN_DIR,
                         "Videodateien, die du schon hast; TubeVault ordnet sie zu und zeigt sie unter \"Eigene Videos\".",
                         "Die Seite \"Eigene Videos\" bleibt leer."),
        _optional_folder("musik", "Eigene Musik", "MUSIC_SOURCE", config.MUSIC_FILES_DIR,
                         "Deine Musiksammlung (FLAC, MP3 und andere). TubeVault liest sie nur und ändert nichts daran.",
                         "Die Musikseite zeigt nur Musikvideos."))
    services = asyncio.gather(_token_service(), _ai_service(), _hub(), _dubber())
    return Overview(storage=list(await storage), services=list(await services))
