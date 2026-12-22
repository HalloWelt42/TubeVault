"""
TubeVault – Import Router v1.3.1
YouTube-Playlist Import, URL-Listen, lokale Video-Registrierung
© HalloWelt42 – Private Nutzung
"""

import json
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from app.database import db
from app.config import VIDEOS_DIR, THUMBNAILS_DIR
from app.utils.file_utils import now_sqlite

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/import", tags=["Import"])


class URLListImport(BaseModel):
    urls: list[str]
    quality: Optional[str] = None   # leer = Kanal bzw. Einstellungen entscheiden
    auto_download: bool = False


# --- YouTube-Playlist Import ---

# --- Channel-Videos via pytubefix Channel ---

# --- URL-Listen Import ---

@router.post("/url-list")
async def import_url_list(data: URLListImport):
    """URLs aus Liste importieren (txt/csv kompatibel)."""
    from app.services.download_service import download_service

    results = []
    for url in data.urls:
        url = url.strip()
        if not url or url.startswith("#"):
            continue
        if data.auto_download:
            try:
                r = await download_service.add_to_queue(url, quality=data.quality)
                results.append(r)
            except Exception as e:
                results.append({"url": url, "status": "error", "error": str(e)})
        else:
            # Nur Info abrufen
            try:
                info = await download_service.get_video_info(url)
                results.append({"status": "resolved", **info})
            except Exception as e:
                results.append({"url": url, "status": "error", "error": str(e)})

    return {
        "total": len(results),
        "queued": len([r for r in results if r.get("status") == "queued"]),
        "resolved": len([r for r in results if r.get("status") == "resolved"]),
        "errors": len([r for r in results if r.get("status") == "error"]),
        "results": results,
    }


# --- Lokale Video-Registrierung (eigene Videos, nicht YouTube) ---

# --- FreeTube Import ---

class FreeTubeImport(BaseModel):
    """FreeTube Import aus profiles.db oder playlists.db."""
    type: str  # 'subscriptions' oder 'playlists'

@router.post("/freetube/subscriptions")
async def import_freetube_subscriptions(file: UploadFile = File(...)):
    """FreeTube Abonnements aus profiles.db importieren."""
    content = await file.read()
    
    # FreeTube profiles.db ist JSONL (eine JSON-Zeile pro Profil)
    lines = content.decode("utf-8", errors="replace").strip().split("\n")
    imported = 0
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
            # FreeTube subscriptions format
            subs = entry.get("subscriptions", [])
            if not subs and entry.get("name"):
                # Einzelnes Abo
                subs = [entry]
            
            for sub in subs:
                channel_id = sub.get("id") or sub.get("channelId")
                channel_name = sub.get("name") or sub.get("channelName", "")
                thumbnail = sub.get("thumbnail", "")
                
                if not channel_id:
                    continue
                
                await db.execute(
                    """INSERT OR IGNORE INTO subscriptions 
                       (channel_id, channel_name, thumbnail_url, auto_download)
                       VALUES (?, ?, ?, 0)""",
                    (channel_id, channel_name, thumbnail)
                )
                imported += 1
        except (json.JSONDecodeError, TypeError):
            continue
    
    return {"imported": imported, "source": "freetube_profiles"}


@router.post("/freetube/playlists")
async def import_freetube_playlists(file: UploadFile = File(...)):
    """FreeTube Playlists aus playlists.db importieren."""
    content = await file.read()
    lines = content.decode("utf-8", errors="replace").strip().split("\n")
    playlists_imported = 0
    videos_imported = 0
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
            pl_name = entry.get("playlistName", entry.get("name", "FreeTube Playlist"))
            videos = entry.get("videos", [])
            
            # Playlist erstellen
            cursor = await db.execute(
                """INSERT INTO playlists (name, source, video_count, description)
                   VALUES (?, 'freetube', ?, ?)""",
                (pl_name, len(videos), f"Importiert aus FreeTube ({len(videos)} Videos)")
            )
            pl_id = cursor.lastrowid
            playlists_imported += 1
            
            # Videos zur Playlist hinzufügen
            for i, v in enumerate(videos):
                vid = v.get("videoId") or v.get("id", "")
                if not vid:
                    continue
                
                # Video als Metadaten registrieren (noch nicht heruntergeladen)
                title = v.get("title", f"Video {vid}")
                channel = v.get("author") or v.get("channelName", "")
                duration = v.get("lengthSeconds", 0)
                
                await db.execute(
                    """INSERT OR IGNORE INTO videos 
                       (id, title, channel_name, duration, source, source_url, status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, 'freetube', ?, 'metadata', datetime('now'), datetime('now'))""",
                    (vid, title, channel, duration, f"https://www.youtube.com/watch?v={vid}")
                )
                
                await db.execute(
                    "INSERT OR IGNORE INTO playlist_videos (playlist_id, video_id, position) VALUES (?, ?, ?)",
                    (pl_id, vid, i)
                )
                videos_imported += 1
        except (json.JSONDecodeError, TypeError):
            continue
    
    return {
        "playlists_imported": playlists_imported,
        "videos_imported": videos_imported,
        "source": "freetube_playlists"
    }


# --- YouTube Takeout Import ---

@router.post("/youtube-takeout/watch-history")
async def import_youtube_takeout_history(file: UploadFile = File(...)):
    """YouTube Takeout Watch History (watch-history.json) importieren."""
    content = await file.read()
    
    try:
        data = json.loads(content.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Ungültige JSON-Datei")
    
    if not isinstance(data, list):
        raise HTTPException(status_code=400, detail="Erwarte JSON-Array")
    
    imported = 0
    for entry in data:
        url = entry.get("titleUrl", "")
        title = entry.get("title", "").replace("Watched ", "", 1)
        
        # Video-ID aus URL extrahieren
        vid = None
        if "watch?v=" in url:
            vid = url.split("watch?v=")[-1].split("&")[0]
        elif "youtu.be/" in url:
            vid = url.split("youtu.be/")[-1].split("?")[0]
        
        if not vid or len(vid) < 5:
            continue
        
        channel = ""
        subtitles = entry.get("subtitles", [])
        if subtitles:
            channel = subtitles[0].get("name", "")
        
        time_str = entry.get("time", "")
        
        # Video als Metadaten registrieren
        await db.execute(
            """INSERT OR IGNORE INTO videos 
               (id, title, channel_name, source, source_url, status, created_at, updated_at)
               VALUES (?, ?, ?, 'youtube_takeout', ?, 'metadata', datetime('now'), datetime('now'))""",
            (vid, title, channel, url)
        )
        
        # Watch History eintragen
        await db.execute(
            "INSERT OR IGNORE INTO watch_history (video_id, watched_at, completed) VALUES (?, ?, 0)",
            (vid, time_str or now_sqlite())
        )
        imported += 1
    
    return {"imported": imported, "total_entries": len(data), "source": "youtube_takeout_history"}


@router.post("/youtube-takeout/subscriptions")
async def import_youtube_takeout_subs(file: UploadFile = File(...)):
    """YouTube Takeout Subscriptions (subscriptions.csv oder .json) importieren."""
    content = await file.read()
    text = content.decode("utf-8", errors="replace")
    imported = 0
    
    # Versuche JSON
    try:
        data = json.loads(text)
        for entry in data:
            cid = entry.get("snippet", {}).get("resourceId", {}).get("channelId", "")
            name = entry.get("snippet", {}).get("title", "")
            thumb = entry.get("snippet", {}).get("thumbnails", {}).get("default", {}).get("url", "")
            if cid:
                await db.execute(
                    """INSERT OR IGNORE INTO subscriptions 
                       (channel_id, channel_name, thumbnail_url, source, auto_download)
                       VALUES (?, ?, ?, 'youtube_takeout', 0)""",
                    (cid, name, thumb)
                )
                imported += 1
        return {"imported": imported, "source": "youtube_takeout_subscriptions_json"}
    except (json.JSONDecodeError, TypeError):
        pass
    
    # Versuche CSV
    import csv
    import io
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    
    # YouTube Takeout CSV: Channel Id, Channel Url, Channel Title
    cid_idx = 0
    name_idx = 2
    if header:
        for i, h in enumerate(header):
            if "id" in h.lower():
                cid_idx = i
            if "title" in h.lower() or "name" in h.lower():
                name_idx = i
    
    for row in reader:
        if len(row) <= max(cid_idx, name_idx):
            continue
        cid = row[cid_idx].strip()
        name = row[name_idx].strip() if len(row) > name_idx else ""
        if cid and cid.startswith("UC"):
            await db.execute(
                """INSERT OR IGNORE INTO subscriptions 
                   (channel_id, channel_name, source, auto_download)
                   VALUES (?, ?, 'youtube_takeout', 0)""",
                (cid, name)
            )
            imported += 1
    
    return {"imported": imported, "source": "youtube_takeout_subscriptions_csv"}
