"""
TubeVault Backend – Ignored Videos Router v1.0.0
Videos die dauerhaft nicht erneut geladen werden sollen
(fehlerhafte / gelöschte / geo-blocked / manuell ausgeschlossene).
© HalloWelt42 – Private Nutzung
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.database import db
from app.services import excluded_videos

router = APIRouter(prefix="/api/ignored-videos", tags=["IgnoredVideos"])


class IgnoreRequest(BaseModel):
    video_id: str
    channel_id: str | None = None
    reason: str | None = None


# Je Aufruf freigegeben; größere Mengen schickt die Oberfläche in Teilen
MAX_RELEASE_PER_CALL = 500


class ReleaseRequest(BaseModel):
    video_ids: list[str] = Field(min_length=1, max_length=MAX_RELEASE_PER_CALL)


class ReleaseResult(BaseModel):
    released: int


@router.get("/page", response_model=excluded_videos.ExcludedPage)
async def excluded_page(kind: Optional[excluded_videos.Kind] = None, channel_id: Optional[str] = None,
                        offset: int = Query(0, ge=0), limit: int = Query(60, ge=1, le=200)):
    """Ausgeschlossene Videos mit Titel, Kanal und Grund (Seite Aufräumen)."""
    return await excluded_videos.list_videos(kind, channel_id, offset, limit)


@router.get("/ids", response_model=list[str])
async def excluded_ids(kind: Optional[excluded_videos.Kind] = None, channel_id: Optional[str] = None):
    return await excluded_videos.all_ids(kind, channel_id)


@router.get("/filters", response_model=excluded_videos.ExcludedFilters)
async def excluded_filters(kind: Optional[excluded_videos.Kind] = None, channel_id: Optional[str] = None):
    return await excluded_videos.filters(kind, channel_id)


@router.post("/release", response_model=ReleaseResult)
async def release_videos(request: ReleaseRequest):
    """Sperre aufheben; geladen wird dabei nichts."""
    return ReleaseResult(released=await excluded_videos.release(request.video_ids))


@router.get("")
async def list_ignored(channel_id: str | None = None):
    """Alle ignorierten Videos. Optional: nur für einen Channel."""
    if channel_id:
        rows = await db.fetch_all(
            "SELECT * FROM ignored_videos WHERE channel_id = ? ORDER BY created_at DESC",
            (channel_id,)
        )
    else:
        rows = await db.fetch_all(
            "SELECT * FROM ignored_videos ORDER BY created_at DESC"
        )
    return [dict(r) for r in rows]


@router.post("")
async def ignore_video(req: IgnoreRequest):
    """Video zur Ignore-Liste hinzufügen."""
    if not req.video_id:
        raise HTTPException(status_code=400, detail="video_id required")
    # Channel-ID aus rss_entries oder videos ableiten falls nicht übergeben
    channel_id = req.channel_id
    if not channel_id:
        row = await db.fetch_one(
            "SELECT channel_id FROM videos WHERE id = ? UNION SELECT channel_id FROM rss_entries WHERE video_id = ? LIMIT 1",
            (req.video_id, req.video_id)
        )
        if row:
            channel_id = row["channel_id"]
    await db.execute(
        """INSERT OR REPLACE INTO ignored_videos (video_id, channel_id, reason)
           VALUES (?, ?, ?)""",
        (req.video_id, channel_id, req.reason)
    )
    return {"video_id": req.video_id, "ignored": True}


@router.delete("/{video_id}")
async def unignore_video(video_id: str):
    """Video wieder aufnehmen."""
    await db.execute("DELETE FROM ignored_videos WHERE video_id = ?", (video_id,))
    return {"video_id": video_id, "ignored": False}


async def get_ignored_ids() -> set[str]:
    """Set aller ignorierten video_ids – für Filter im RSS/Auto-Download."""
    rows = await db.fetch_all("SELECT video_id FROM ignored_videos")
    return {r["video_id"] for r in rows}
