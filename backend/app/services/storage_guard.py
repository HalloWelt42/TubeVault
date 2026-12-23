"""
Platten vor dem Laden prüfen (TV-14).

Fällt die große Platte aus, sieht TubeVault an ihrer Stelle einen leeren Ordner: Downloads landeten dann auf der
Systemplatte und wären später verdeckt. Läuft die schnelle Platte voll, kann die Datenbank nichts mehr schreiben. In
beiden Fällen lädt TubeVault nichts, die Warteschlange bleibt stehen, wie sie ist, und läuft von selbst weiter.
"""
import asyncio
import os
import shutil
import time
from pathlib import Path

from app import config
from app.database import db
from app.utils.file_utils import human_size

# Unter diesem freien Platz lädt TubeVault nichts mehr; auf der schnellen Platte schützt das die Datenbank
MIN_FREE = 2 * 1024 ** 3
TIMEOUT_S = 8
CACHE_S = 5


class StorageUnavailable(RuntimeError):
    """Eine Platte ist gerade nicht benutzbar; der Auftrag bleibt in der Warteschlange."""


def media_problem(expect_files: bool) -> str | None:
    """Was gegen die große Platte spricht. expect_files: Laut Datenbank liegen dort schon Videos."""
    root = config.VIDEOS_DIR
    try:
        with os.scandir(root) as entries:
            empty = next(entries, None) is None
    except OSError as e:
        return f"Die große Platte antwortet nicht ({e.strerror})"
    if empty and expect_files:
        return "Die große Platte ist nicht eingehängt"
    if not os.access(root, os.W_OK):
        return "Die große Platte ist nur lesbar"
    return _full(root, "Die große Platte")


def index_problem() -> str | None:
    return _full(config.DB_PATH.parent, "Die schnelle Platte")


def _full(path: Path, name: str) -> str | None:
    try:
        free = shutil.disk_usage(path).free
    except OSError as e:
        return f"{name} antwortet nicht ({e.strerror})"
    return f"{name} ist fast voll ({human_size(free).replace('.', ',')} frei)" if free < MIN_FREE else None


async def in_time(check, *args) -> str | None:
    """Prüfung im Faden; eine hängende Netzplatte hält so nichts auf."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(check, *args), TIMEOUT_S)
    except asyncio.TimeoutError:
        return "Die Platte antwortet nicht (Zeitüberschreitung)"


async def has_media() -> bool:
    return bool(await db.fetch_val(
        "SELECT 1 FROM videos WHERE status = 'ready' AND file_path LIKE ? LIMIT 1", (f"{config.VIDEOS_DIR}/%",)))


_last: tuple[float, str | None] = (0.0, None)


async def problem() -> str | None:
    """Warum gerade nichts geladen werden kann, oder None (kurz zwischengespeichert)."""
    global _last
    if time.monotonic() - _last[0] > CACHE_S:
        reason = await in_time(media_problem, await has_media()) or await in_time(index_problem)
        _last = (time.monotonic(), reason)
    return _last[1]


async def require() -> None:
    """Unmittelbar bevor eine Datei auf die große Platte kommt."""
    if reason := await in_time(media_problem, await has_media()):
        raise StorageUnavailable(reason)
