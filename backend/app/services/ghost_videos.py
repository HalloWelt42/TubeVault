"""
TubeVault - Videos ohne Datei

Die eine Stelle, die fertige Videos ohne Mediendatei auf status='ghost' setzt (Startprüfung, Bereinigung im System-Menü,
große Bereinigung). Markiert wird nur, wenn der Bestand erreichbar ist und nicht auf einmal zu viel fehlt
(missing_guard); sonst bleibt jedes Video, wie es ist (NETZ-28). Gelöscht wird hier nie etwas.
"""
import asyncio
import logging
import os
from collections import defaultdict
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

from app.config import AUDIO_DIR, GHOST_PRUEFUNG_ABSTAND_STUNDEN, VIDEOS_DIR
from app.database import db
from app.services import missing_guard
from app.utils.file_utils import MIN_MEDIA_BYTES, WORK_FILE_SUFFIXES, now_sqlite, past_sqlite

logger = logging.getLogger(__name__)
#: wann die Prüfung zuletzt ganz lief (settings), damit ein Neustart sie nicht wiederholt
ZULETZT = "ghost_pruefung_zuletzt"

MEDIA_ROOTS = (VIDEOS_DIR, AUDIO_DIR)


class GhostEntry(BaseModel):
    id: str
    title: Optional[str] = None
    file_path: Optional[str] = None


class GhostResult(BaseModel):
    ready: int
    found: int
    marked: int
    blocked_reason: str = ""
    entries: list[GhostEntry] = []


def _vorhandene(paths: list[str]) -> set[str]:
    """Die Pfade aus paths, unter denen eine brauchbare Mediendatei liegt (dieselbe Regel wie is_media_file).

    Je Ordner wird einmal aufgelistet statt jede Datei einzeln geprüft (NETZ-37): auf dem NAS kostet jede Einzelprüfung
    über SMB ein Öffnen und Schließen, eine Auflistung liefert viele Einträge je Anfrage, und die Größen kommen danach
    aus dem eben gefüllten Zwischenspeicher. Ein unlesbarer Ordner liefert nichts (seine Dateien fehlen dann; ob das
    markiert werden darf, entscheidet missing_guard)."""
    je_ordner: dict[str, set[str]] = defaultdict(set)
    for p in paths:
        if p:
            ordner, _, name = p.rpartition("/")
            je_ordner[ordner].add(name)
    da: set[str] = set()
    for ordner, namen in je_ordner.items():
        try:
            with os.scandir(ordner) as eintraege:
                for e in eintraege:
                    if (e.name in namen and not e.name.endswith(WORK_FILE_SUFFIXES) and e.is_file()
                            and e.stat().st_size >= MIN_MEDIA_BYTES):
                        da.add(f"{ordner}/{e.name}")
        except OSError:
            continue
    return da


def _roots_in_use(paths: list[str]) -> list[Path]:
    """Die Medienordner, unter denen mindestens eines der Videos liegt."""
    return [root for root in MEDIA_ROOTS if any(p.startswith(str(root)) for p in paths)]


async def mark_ghosts(force: bool = False) -> GhostResult:
    """Fertige Videos ohne Datei finden und als ghost markieren.

    Ist ein Medienordner nicht erreichbar, wird gar nicht erst gesucht (jede Prüfung einer Datei auf einem
    weggefallenen Netzlaufwerk wartet sonst einzeln auf eine Zeitgrenze). force markiert auch dann, wenn ungewöhnlich
    viel fehlt; das ist nur für ausdrückliches Aufräumen nach dem Löschen vieler Dateien von Hand gedacht.
    """
    rows = await db.fetch_all("SELECT id, title, file_path FROM videos WHERE status = 'ready'")
    paths = [r["file_path"] or "" for r in rows]
    roots = _roots_in_use(paths)
    gone = await asyncio.to_thread(missing_guard.unreachable_roots, roots)
    if gone and not force:
        verdict = missing_guard.judge(len(rows), len(rows), gone, "Videos ohne Datei")
        return GhostResult(ready=len(rows), found=0, marked=0, blocked_reason=verdict.reason)

    da = await asyncio.to_thread(_vorhandene, paths)
    ghosts = [r for r in rows if (r["file_path"] or "") not in da]
    entries = [GhostEntry(id=g["id"], title=g["title"], file_path=g["file_path"]) for g in ghosts]
    verdict = await asyncio.to_thread(missing_guard.judge, len(ghosts), len(rows), roots, "Videos ohne Datei")
    if not verdict.allowed and not force:
        return GhostResult(ready=len(rows), found=len(ghosts), marked=0,
                           blocked_reason=verdict.reason, entries=entries)
    for g in ghosts:
        await db.execute("UPDATE videos SET status = 'ghost' WHERE id = ? AND status = 'ready'", (g["id"],))
    await db.execute("INSERT INTO settings (key, value, description, category) VALUES (?, ?, ?, 'system') "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (ZULETZT, now_sqlite(), "Zuletzt ganz geprüft: Videos ohne Datei (NETZ-37)"))
    return GhostResult(ready=len(rows), found=len(ghosts), marked=len(ghosts), entries=entries)


async def beim_start() -> GhostResult | None:
    """Die Prüfung beim Start, höchstens alle GHOST_PRUEFUNG_ABSTAND_STUNDEN (NETZ-37); None, wenn sie noch frisch ist.
    Ausdrücklich (System-Menü, große Bereinigung) prüft mark_ghosts immer."""
    zuletzt = await db.fetch_val("SELECT value FROM settings WHERE key = ?", (ZULETZT,))
    if zuletzt and zuletzt > past_sqlite(hours=GHOST_PRUEFUNG_ABSTAND_STUNDEN):
        logger.info(f"[STARTUP] Ghost-Prüfung übersprungen: zuletzt {zuletzt}, Abstand {GHOST_PRUEFUNG_ABSTAND_STUNDEN} h")
        return None
    return await mark_ghosts()
