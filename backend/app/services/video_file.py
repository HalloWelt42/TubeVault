"""
TubeVault - Videodatei

Die eine Stelle, die sagt, wo die Datei eines Videos liegt und ob es sie gibt.
"""
from pathlib import Path
from typing import Optional

from app.database import db


async def path_of(video_id: str) -> Optional[Path]:
    """Pfad der Videodatei, None ohne Eintrag oder wenn die Datei fehlt."""
    file_path = await db.fetch_val("SELECT file_path FROM videos WHERE id = ?", (video_id,))
    path = Path(file_path) if file_path else None
    return path if path and path.exists() else None
