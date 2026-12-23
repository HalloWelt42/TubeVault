"""
TubeVault – Backup Router v1.5.79
DB-Backup erstellen, herunterladen, wiederherstellen.
© HalloWelt42 – Private Nutzung
"""

import asyncio
import logging
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import FileResponse

from app import database_guard
from app.config import BACKUP_DIR, DB_DIR
from app.database import db
from app.models.sicherung import Anlass, SicherungsLauf
from app.services import sicherung

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/backup", tags=["Backup"])


@router.post("/create", response_model=SicherungsLauf)
async def create_backup(anlass: Anlass = Anlass.HAND, frontend_version: str = None):
    """Datenbank sichern nach der Sicherungsregel (services/sicherung.py): der Anlass entscheidet, ob eine neue
    fällig ist, unverändert entsteht keine; jeder Lauf räumt auf höchstens sicherung_behalten Stände ab."""
    try:
        return await sicherung.sichern(anlass, BACKUP_DIR, frontend_version)
    except Exception as e:
        logger.error(f"[BACKUP] Sicherung fehlgeschlagen: {e}")
        raise HTTPException(status_code=500, detail=f"Sicherung fehlgeschlagen: {e}")


@router.get("/list")
async def list_backups():
    """Alle vorhandenen Backups auflisten."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backups = []
    for f in sorted(BACKUP_DIR.glob("tubevault_backup_*.db"), reverse=True):
        st = f.stat()
        backups.append({
            "filename": f.name,
            "size": st.st_size,
            "created_at": datetime.fromtimestamp(st.st_mtime).isoformat(),
        })
    return {"backups": backups}


@router.get("/download/{filename}")
async def download_backup(filename: str):
    """Backup-Datei herunterladen."""
    # Sicherheitscheck: kein Path-Traversal
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Ungültiger Dateiname")

    path = BACKUP_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Backup nicht gefunden")

    return FileResponse(
        str(path),
        media_type="application/x-sqlite3",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/delete/{filename}")
async def delete_backup(filename: str):
    """Backup-Datei löschen."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Ungültiger Dateiname")

    path = BACKUP_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Backup nicht gefunden")

    path.unlink()
    logger.info(f"[BACKUP] Gelöscht: {filename}")
    return {"status": "ok", "deleted": filename}


@router.post("/restore/{filename}")
async def restore_backup(filename: str):
    """Backup wiederherstellen. Ersetzt die aktive DB.
    ACHTUNG: Daten gehen verloren!"""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Ungültiger Dateiname")

    backup_path = BACKUP_DIR / filename
    if not backup_path.exists():
        raise HTTPException(status_code=404, detail="Backup nicht gefunden")

    async with sicherung.sperre:      # nie die Datei tauschen, aus der gerade eine Sicherung entsteht
        return await _restore(backup_path)


async def _restore(backup_path: Path) -> dict:
    db_path = DB_DIR / "tubevault.db"

    # Den jetzigen Stand zuerst sichern. Ist er beschädigt, geht nur die Kopie der geschlossenen Datei; gelingt auch die
    # nicht, wird nichts ersetzt (TV-14)
    safety = BACKUP_DIR / f"tubevault_pre_restore_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
    try:
        await db.copy_to(safety)
        saved = True
    except Exception as e:
        logger.error(f"[RESTORE] Sicherheits-Backup fehlgeschlagen, kopiere die Datei: {e}")
        safety.unlink(missing_ok=True)
        saved = False

    failure = None
    await db.disconnect()
    try:
        if not saved:
            await asyncio.to_thread(shutil.copyfile, db_path, safety)
        await asyncio.to_thread(database_guard.replace, db_path, backup_path)
    except Exception as e:
        failure = e
        logger.error(f"[RESTORE] Fehler: {e}")
    await db.connect()        # nach einem Fehler wieder mit der bisherigen Datenbank
    if failure:
        raise HTTPException(500, f"Nicht zurückgespielt, der bisherige Stand gilt weiter. {failure}")
    logger.info(f"[RESTORE] Wiederhergestellt aus: {backup_path.name}, vorher gesichert: {safety.name}")
    return {"status": "ok", "restored_from": backup_path.name, "safety_backup": safety.name}


@router.post("/restore-upload")
async def restore_from_upload(file: UploadFile = File(...)):
    """Backup aus Upload wiederherstellen."""
    if not file.filename.endswith(".db"):
        raise HTTPException(status_code=400, detail="Nur .db Dateien erlaubt")

    # Temporär speichern
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    upload_name = f"tubevault_uploaded_{ts}.db"
    upload_path = BACKUP_DIR / upload_name

    content = await file.read()
    if len(content) < 100:
        raise HTTPException(status_code=400, detail="Datei zu klein – keine gültige DB")

    # SQLite Magic Number Check
    if content[:16] != b"SQLite format 3\x00":
        raise HTTPException(status_code=400, detail="Keine gültige SQLite-Datenbank")

    upload_path.write_bytes(content)
    logger.info(f"[RESTORE] Upload gespeichert: {upload_name} ({len(content)} bytes)")

    # Restore via vorhandene Funktion
    return await restore_backup(upload_name)


@router.get("/stats")
async def backup_stats():
    """Statistiken über DB und Backups."""
    db_path = DB_DIR / "tubevault.db"
    db_size = db_path.stat().st_size if db_path.exists() else 0

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_files = list(BACKUP_DIR.glob("tubevault_*.db"))
    backup_size = sum(f.stat().st_size for f in backup_files)

    # Tabellen-Größen
    tables = {}
    for tbl in ["videos", "chapters", "rss_entries", "subscriptions",
                 "jobs", "categories", "settings", "streams",
                 "video_links", "playlists"]:
        try:
            count = await db.fetch_val(f"SELECT COUNT(*) FROM {tbl}")
            tables[tbl] = count or 0
        except Exception:
            tables[tbl] = -1

    return {
        "db_size": db_size,
        "backup_count": len(backup_files),
        "backup_total_size": backup_size,
        "tables": tables,
    }
