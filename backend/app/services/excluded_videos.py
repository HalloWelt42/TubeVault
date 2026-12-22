"""
TubeVault – Ausgeschlossene Videos

Was TubeVault nicht mehr von selbst lädt (ignored_videos): von Hand Gelöschtes
und Videos, die die Quelle verweigert hat. Hier entsteht daraus eine lesbare
Liste (Titel, Kanal, Grund, Datum), und hier werden Videos freigegeben.

Freigeben hebt nur die Sperre auf, geladen wird dabei nichts. Danach darf
"Nach und nach laden" (drip) das Video wieder holen, und der Kanal führt es
wieder als fehlend. Die gemerkten Angaben gelöschter Videos (deleted_videos)
bleiben liegen und kommen beim erneuten Laden zurück.
"""
from typing import Literal, Optional

from pydantic import BaseModel

from app.database import db
from app.services.deleted_videos import MANUALLY_DELETED

Kind = Literal["deleted", "manual", "members", "private", "age", "removed",
               "copyright", "country", "live", "unavailable", "other"]

# Der gespeicherte Grund ist ein freier Text aus vielen Fassungen. Die erste
# passende Zeile entscheidet; LIKE unterscheidet Groß und Klein nicht.
_KIND_PATTERNS: tuple[tuple[Kind, tuple[str, ...]], ...] = (
    ("deleted", (MANUALLY_DELETED,)),
    ("manual", ("Manuell ausgeschlossen%", "Von Hand ausgeschlossen%")),
    ("members", ("members-only%",)),
    ("private", ("private%", "%private video%")),
    ("age", ("age-gate%",)),
    ("removed", ("removed%",)),
    ("copyright", ("copyright%",)),
    ("country", ("geo-blocked%",)),
    ("live", ("Live-Stream%", "Premiere%", "Aufzeichnung%")),
    ("unavailable", ("unavailable%", "%video unavailable%", "%video is unavailable%",
                     "%video is not available%")),
)
_KIND_SQL = "CASE " + " ".join(
    f"WHEN {' OR '.join(f'''i.reason LIKE '{p}' ''' for p in patterns)} THEN '{kind}'"
    for kind, patterns in _KIND_PATTERNS) + " ELSE 'other' END"

_ORDER = "i.created_at DESC, i.video_id"


class ExcludedVideo(BaseModel):
    id: str
    title: Optional[str] = None
    channel_id: Optional[str] = None
    channel_name: Optional[str] = None
    duration: Optional[int] = None
    kind: Kind
    reason: Optional[str] = None
    excluded_at: Optional[str] = None


class ExcludedPage(BaseModel):
    videos: list[ExcludedVideo]
    total: int


class KindCount(BaseModel):
    kind: Kind
    videos: int


class ChannelCount(BaseModel):
    channel_id: str
    channel_name: Optional[str] = None
    videos: int


class ExcludedFilters(BaseModel):
    """Wonach sich filtern lässt; jede Zahl berücksichtigt den anderen Filter."""
    kinds: list[KindCount]
    channels: list[ChannelCount]


def _where(kind: Optional[Kind], channel_id: Optional[str]) -> tuple[str, list]:
    parts, params = ["1 = 1"], []
    if kind:
        parts.append(f"({_KIND_SQL}) = ?")
        params.append(kind)
    if channel_id:
        parts.append("i.channel_id = ?")
        params.append(channel_id)
    return " AND ".join(parts), params


async def _channel_names(channel_ids: set[str]) -> dict[str, str]:
    """Namen aus Abo, Bestand oder den Angaben gelöschter Videos, in dieser Reihenfolge."""
    names: dict[str, str] = {}
    ids = [c for c in channel_ids if c]
    if not ids:
        return names
    marks = ",".join("?" * len(ids))
    for table in ("deleted_videos", "videos", "subscriptions"):
        for row in await db.fetch_all(
                f"""SELECT channel_id, MAX(channel_name) AS name FROM {table}
                    WHERE channel_id IN ({marks}) AND channel_name <> '' GROUP BY channel_id""", ids):
            names[row["channel_id"]] = row["name"]
    return names


async def list_videos(kind: Optional[Kind] = None, channel_id: Optional[str] = None,
                      offset: int = 0, limit: int = 60) -> ExcludedPage:
    """Eine Seite, zuletzt Ausgeschlossenes zuerst."""
    where, params = _where(kind, channel_id)
    total = await db.fetch_val(f"SELECT COUNT(*) FROM ignored_videos i WHERE {where}", params) or 0
    rows = await db.fetch_all(
        f"""SELECT i.video_id AS id, i.channel_id, i.reason, i.created_at AS excluded_at,
                   {_KIND_SQL} AS kind,
                   COALESCE(NULLIF(d.title, ''), NULLIF(v.title, ''),
                       (SELECT r.title FROM rss_entries r
                        WHERE r.video_id = i.video_id AND r.title <> '' LIMIT 1)) AS title,
                   COALESCE(d.duration, v.duration,
                       (SELECT r.duration FROM rss_entries r
                        WHERE r.video_id = i.video_id AND r.duration > 0 LIMIT 1)) AS duration
            FROM ignored_videos i
            LEFT JOIN deleted_videos d ON d.video_id = i.video_id
            LEFT JOIN videos v ON v.id = i.video_id
            WHERE {where} ORDER BY {_ORDER} LIMIT ? OFFSET ?""", [*params, limit, offset])
    names = await _channel_names({r["channel_id"] for r in rows})
    return ExcludedPage(total=total, videos=[
        ExcludedVideo(**dict(r), channel_name=names.get(r["channel_id"])) for r in rows])


async def all_ids(kind: Optional[Kind] = None, channel_id: Optional[str] = None) -> list[str]:
    """Alle Kennungen der Auswahl (für "alle wählen" über alle Seiten)."""
    where, params = _where(kind, channel_id)
    return [r["video_id"] for r in await db.fetch_all(
        f"SELECT i.video_id FROM ignored_videos i WHERE {where} ORDER BY {_ORDER}", params)]


async def filters(kind: Optional[Kind] = None, channel_id: Optional[str] = None) -> ExcludedFilters:
    where, params = _where(None, channel_id)
    kinds = [KindCount(**dict(r)) for r in await db.fetch_all(
        f"""SELECT {_KIND_SQL} AS kind, COUNT(*) AS videos FROM ignored_videos i
            WHERE {where} GROUP BY 1 ORDER BY videos DESC, kind""", params)]
    where, params = _where(kind, None)
    rows = await db.fetch_all(
        f"""SELECT i.channel_id, COUNT(*) AS videos FROM ignored_videos i
            WHERE {where} AND i.channel_id IS NOT NULL
            GROUP BY i.channel_id ORDER BY videos DESC, i.channel_id""", params)
    names = await _channel_names({r["channel_id"] for r in rows})
    return ExcludedFilters(kinds=kinds, channels=[
        ChannelCount(**dict(r), channel_name=names.get(r["channel_id"])) for r in rows])


async def release(video_ids: list[str]) -> int:
    """Sperre aufheben. Liefert, wie viele Videos tatsächlich gesperrt waren."""
    ids = list(dict.fromkeys(video_ids))
    if not ids:
        return 0
    cursor = await db.execute(
        f"DELETE FROM ignored_videos WHERE video_id IN ({','.join('?' * len(ids))})", ids)
    return cursor.rowcount
