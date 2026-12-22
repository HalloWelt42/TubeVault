"""
TubeVault - Feed-Liste

Die Einträge eines Reiters mit allen Filtern, und dasselbe als Auswahl zum
Verschieben: "Alle ausblenden" trifft genau das, was die Liste zeigt, weil
beide dieselbe Bedingung benutzen (FeedFilter.where).

Nachgeladen wird ab dem letzten Eintrag (keyset), nicht ab einem Versatz:
blendet man beim Rollen etwas aus, fehlt dahinter nichts.

Verschobenes merkt sich feed_moves (nur der letzte Vorgang), damit es sich
auch bei Hunderttausenden Einträgen mit einem Aufruf zurücknehmen lässt.
"""
import uuid
from typing import Literal, Optional

from pydantic import BaseModel

from app.database import db
from app.services import feed_scope, feed_visit, keyset, video_classifier

Status = Literal["active", "later", "archived", "dismissed"]
Tab = Literal["active", "later", "archived", "dismissed", "all"]
SET_ASIDE: tuple[Status, ...] = ("later", "archived", "dismissed")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS feed_moves (
    entry_id INTEGER PRIMARY KEY,
    move_id TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL
);
"""

SORT = [keyset.SortKey("r.published", desc=True, nulls_first=False), keyset.SortKey("r.id", desc=True, nulls_first=False)]
SORT_SIGNATURE = "feed:published"

FROM = "FROM rss_entries r JOIN subscriptions s ON r.channel_id = s.channel_id"


def _split(value: Optional[str]) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


class FeedFilter(BaseModel):
    """Was die Liste zeigt. Mehrfachauswahl als Komma-Liste, wie sie die Schnittstelle bekommt."""
    feed_tab: Tab = "active"
    channel_ids: Optional[str] = None
    video_types: Optional[str] = None
    keywords: Optional[str] = None             # mindestens eines der Schlagwörter
    duration_min: Optional[int] = None         # Sekunden
    duration_max: Optional[int] = None
    languages: Optional[list[str]] = None      # language.parse_filter, "und" = ohne Sprache
    days: Optional[int] = None                 # höchstens so alt (Erscheinen); nur im Reiter Aktiv
    since_id: Optional[int] = None             # seit einem Besuch dazugekommen (feed_visit); nur im Reiter Aktiv
    until_id: Optional[int] = None             # nur, was beim Laden der Liste schon da war (newest_id der Antwort)

    def _scope(self) -> tuple[list[str], list]:
        """Reiter und Zeitraum - die Bedingung, nach der auch der Zähler des Reiters zählt."""
        if self.feed_tab == "all":
            return [], []
        if self.feed_tab != "active":
            return ["r.feed_status != 'active'", "r.feed_status = ?"], [self.feed_tab]
        conditions, params = [feed_scope.new_entry("r")], []
        if self.since_id is not None:
            conditions.append(feed_visit.fresh_condition("r"))
            params.append(self.since_id)
        elif self.days is not None:
            conditions.append("r.published >= date('now', ?)")
            params.append(f"-{int(self.days)} days")
        return conditions, params

    async def where(self, *, language: bool = True, types: bool = True, narrowed: bool = True) -> tuple[str, list]:
        """Bedingung und Parameter auf rss_entries r. Für Zähler abschaltbar: die
        Sprache, die Art oder alle eingrenzenden Filter (narrowed)."""
        conditions, params = self._scope()
        if self.until_id is not None:
            conditions.append("r.id <= ?")
            params.append(self.until_id)

        def one_of(column: str, values: list[str]) -> None:
            if values:
                conditions.append(f"{column} IN ({','.join('?' * len(values))})")
                params.extend(values)

        if narrowed:
            one_of("r.channel_id", _split(self.channel_ids))
            if types:
                one_of("COALESCE(r.video_type, 'video')", _split(self.video_types))
            keywords = _split(self.keywords)
            if keywords:
                from app.services import feed_keywords
                await feed_keywords.INDEX.refresh_before_query()
                sql, values = feed_keywords.INDEX.condition(keywords, "r")
                conditions.append(sql)
                params.extend(values)
            if self.duration_min is not None:
                conditions.append("r.duration >= ?")
                params.append(self.duration_min)
            if self.duration_max is not None:
                conditions.append("r.duration <= ?")
                params.append(self.duration_max)
            if language and self.languages:
                from app.services import language as language_service
                sql, values = language_service.filter_sql("r.language", self.languages)
                conditions.append(sql)
                params.extend(values)
        # Shorts global ausgeschlossen? Dann fehlen sie in jeder Ansicht.
        return f"WHERE {' AND '.join(conditions) or '1=1'}" + await video_classifier.without_shorts("r"), params


async def _tab_counts(chosen: FeedFilter) -> dict[str, int]:
    """Zähler der Reiter: Aktiv mit dem gewählten Zeitraum, das Weggelegte ganz."""
    where, params = await FeedFilter(days=chosen.days, since_id=chosen.since_id).where()
    counts = {"active": await db.fetch_val(f"SELECT COUNT(*) {FROM} {where}", params) or 0}
    shorts = await video_classifier.without_shorts("r")
    rows = await db.fetch_all(
        f"SELECT r.feed_status, COUNT(*) {FROM} WHERE r.feed_status != 'active'{shorts} GROUP BY r.feed_status")
    found = {row[0]: row[1] for row in rows}
    return counts | {status: found.get(status, 0) for status in SET_ASIDE}


async def _counts(chosen: FeedFilter) -> dict:
    """Zähler über alle Treffer: gesamt, je Art, Reiter und Sprache, neu seit dem letzten Besuch."""
    from app.services import language_assign
    where, params = await chosen.where()
    without_language, language_params = await chosen.where(language=False)
    without_types, type_params = await chosen.where(types=False)
    types = {row[0]: row[1] for row in await db.fetch_all(
        f"SELECT COALESCE(r.video_type, 'video'), COUNT(*) {FROM} {without_types} GROUP BY 1", type_params)}
    languages = await language_assign.counts(f"{FROM} {without_language}", tuple(language_params), "r.language")
    return {
        "total": await db.fetch_val(f"SELECT COUNT(*) {FROM} {where}", params) or 0,
        "type_counts": {kind: types.get(kind, 0) for kind in ("video", "short", "live")},
        "tab_counts": await _tab_counts(chosen),
        "language_counts": [count.model_dump() for count in languages],
        "fresh": await feed_visit.fresh_count(),
        "newest_id": await db.fetch_val("SELECT MAX(id) FROM rss_entries") or 0,
    }


async def page(chosen: FeedFilter, page: int = 1, per_page: int = 50, after: Optional[str] = None) -> dict:
    """Eine Seite der Liste. after: next_cursor der vorigen Seite; dann kommen nur
    die Einträge dahinter, ohne die Zähler (sie stehen in der ersten Antwort)."""
    where, params = await chosen.where()
    offset = (page - 1) * per_page
    if after:
        condition, values = keyset.after_condition(SORT, keyset.decode(after, SORT_SIGNATURE))
        where, params, offset = f"{where} AND {condition}", [*params, *values], 0

    # queue_status: läuft oder wartet ein Download dieses Videos (Kachel zeigt es, Laden ist dann gesperrt)
    rows = await db.fetch_all(
        f"""SELECT r.*, s.channel_name, s.download_quality, s.audio_only,
                   v.status AS video_status,
                   COALESCE(r.video_type, 'video') AS video_type_safe,
                   COALESCE((SELECT j.status FROM jobs j
                             WHERE j.type = 'download'
                               AND json_extract(j.metadata, '$.video_id') = r.video_id
                               AND j.status IN ('queued', 'active', 'retry_wait')
                             LIMIT 1), '') AS queue_status
            {FROM}
            LEFT JOIN videos v ON r.video_id = v.id
            {where}
            ORDER BY {keyset.order_by(SORT)}
            LIMIT ? OFFSET ?""",
        [*params, per_page + 1, offset])   # einer mehr: gibt es danach noch etwas?
    has_more = len(rows) > per_page
    entries = [{**dict(row), "is_in_queue": 1 if row["queue_status"] else 0} for row in rows[:per_page]]
    result = {
        "entries": entries,
        "page": page,
        "per_page": per_page,
        "has_more": has_more,
        "next_cursor": keyset.next_cursor(SORT_SIGNATURE, entries[-1] if entries else None, ["published", "id"], has_more),
        "feed_tab": chosen.feed_tab,
    }
    return result if after else result | await _counts(chosen)


# ─── Alles Gezeigte verschieben, mit Rückweg ───────────────────

class Move(BaseModel):
    move_id: str
    count: int


async def move(chosen: FeedFilter, to_status: Status) -> Move:
    """Alle Einträge, auf die der Filter zutrifft, in einen anderen Reiter legen."""
    move_id = str(uuid.uuid4())
    where, params = await chosen.where()
    await db.execute("DELETE FROM feed_moves")
    cursor = await db.execute(
        f"""INSERT INTO feed_moves (entry_id, move_id, from_status, to_status)
            SELECT r.id, ?, COALESCE(r.feed_status, 'active'), ? {FROM} {where}""",
        [move_id, to_status, *params])
    await db.execute(
        """UPDATE rss_entries SET feed_status = ?, dismissed = ?
           WHERE id IN (SELECT entry_id FROM feed_moves WHERE move_id = ?)""",
        (to_status, int(to_status == "dismissed"), move_id))
    return Move(move_id=move_id, count=cursor.rowcount)


async def undo(move_id: str) -> int:
    """Einen Vorgang zurücknehmen; was seitdem einzeln weiterbewegt wurde, bleibt, wo es ist."""
    cursor = await db.execute(
        """UPDATE rss_entries SET
             feed_status = (SELECT m.from_status FROM feed_moves m WHERE m.entry_id = rss_entries.id),
             dismissed = (SELECT m.from_status = 'dismissed' FROM feed_moves m WHERE m.entry_id = rss_entries.id)
           WHERE id IN (SELECT entry_id FROM feed_moves WHERE move_id = ?)
             AND feed_status = (SELECT m.to_status FROM feed_moves m WHERE m.entry_id = rss_entries.id)""",
        (move_id,))
    await db.execute("DELETE FROM feed_moves WHERE move_id = ?", (move_id,))
    return cursor.rowcount
