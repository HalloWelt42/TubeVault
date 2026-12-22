"""
TubeVault – Metadata Service v1.3.0
© HalloWelt42 – Private Nutzung
"""

import json
import logging
from datetime import datetime

from app.database import db
from app.services import keyset
from app.utils.file_utils import now_sqlite
from app.utils.tag_utils import sanitize_tags

logger = logging.getLogger(__name__)

HISTORY_PAUSED = "history.paused"

# Grund auf der Ignorierliste für vom Nutzer gelöschte Videos


class MetadataService:
    """Video-Metadaten verwalten und anreichern."""

    async def get_video(self, video_id: str) -> dict | None:
        """Einzelnes Video mit allen Details abrufen."""
        row = await db.fetch_one("SELECT * FROM videos WHERE id = ?", (video_id,))
        if not row:
            return None
        result = self._row_to_dict(row)
        # description kommt immer über den Resolver (File-first, DB-Fallback)
        from app.services.text_resolver import get_description
        result["description"] = await get_description(video_id) or ""
        # Kategorie-IDs und -Namen anhängen
        cats = await db.fetch_all(
            """SELECT c.id, c.name, c.color FROM video_categories vc
               JOIN categories c ON vc.category_id = c.id
               WHERE vc.video_id = ?""",
            (video_id,)
        )
        result["category_ids"] = [c["id"] for c in cats]
        result["category"] = cats[0]["name"] if cats else None
        return result

    async def get_videos(
        self,
        page: int = 1,
        per_page: int = 24,
        status: str | None = None,
        sort_by: str = "upload_date",
        sort_order: str = "desc",
        search: str | None = None,
        category_id: int | None = None,
        category_ids: str | None = None,
        channel_id: str | None = None,
        channel_ids: str | None = None,
        tag: str | None = None,
        tags: str | None = None,
        video_type: str | None = None,
        video_types: str | None = None,
        is_archived: bool | None = None,
        is_music: bool | None = None,
        has_extra_audio: bool | None = None,
        duration_min: int | None = None,
        duration_max: int | None = None,
        watch_states: str | None = None,
        languages: list[str] | None = None,
        with_language_counts: bool = False,
        after: str | None = None,
    ) -> dict:
        """Videos mit Paginierung, Filter und Sortierung abrufen.
        after: Cursor aus next_cursor einer vorigen Seite; dann folgt die Seite
        direkt hinter deren letztem Eintrag (page zählt nicht). Zum Nachladen
        beim Rollen: verschiebt sich der Bestand dazwischen, geht nichts
        verloren und nichts kommt doppelt (keyset.py).
        Mehrfachfilter: category_ids, channel_ids, video_types als Komma-getrennte Werte.
        is_archived: True=nur archivierte, False=nur nicht-archivierte, None=alle.
        duration_min, duration_max: Dauer in Sekunden, Grenzen eingeschlossen.
        watch_states: Sehstand, kommagetrennt (watch_state.STATES).
        languages: Sprachkürzel (language.parse_filter), "und" = ohne Sprache.
        with_language_counts: Zähler je Sprache mit allen Filtern außer der Sprache.
        """
        conditions, params = await self._filters(
            status=status, search=search, category_id=category_id, category_ids=category_ids,
            channel_id=channel_id, channel_ids=channel_ids, tag=tag, tags=tags, video_type=video_type,
            video_types=video_types, is_archived=is_archived, is_music=is_music, has_extra_audio=has_extra_audio,
            duration_min=duration_min, duration_max=duration_max, watch_states=watch_states)

        # Zähler je Sprache: alle Filter außer der Sprache selbst
        language_counts = None
        if with_language_counts:
            from app.services import language_assign
            language_counts = await language_assign.counts(
                f"FROM videos v WHERE {' AND '.join(conditions) or '1'}", params, "v.language")

        # Sprach-Filter (mehrfach, "und" = ohne Sprache)
        if languages:
            from app.services import language
            language_sql, language_params = language.filter_sql("v.language", languages)
            conditions.append(language_sql)
            params.extend(language_params)

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        # Erlaubte Sortierfelder
        allowed_sorts = {
            "created_at", "updated_at", "title", "duration",
            "download_date", "rating", "play_count", "file_size",
            "channel_name", "upload_date",
            "is_favorite",  # virtuell via EXISTS-Subquery auf favorites-Tabelle
        }
        if sort_by not in allowed_sorts:
            sort_by = "created_at"
        order = "DESC" if sort_order.lower() == "desc" else "ASC"

        # Sortierung – is_favorite ist virtuell und wird via EXISTS gebaut.
        # Zweiter Schlüssel created_at DESC, damit neue Videos bei gleichem
        # Sortierwert oben bleiben (wichtig bei NULL-Feldern wie upload_date).
        # v.id als letzter Schlüssel macht die Reihenfolge eindeutig: ohne ihn
        # ist sie bei Gleichstand (hunderte Videos mit demselben Upload-Tag)
        # zufällig, und seitenweises Nachladen liefert Videos doppelt oder nie.
        # NULLs ans Ende bei DESC, sonst stünden unbekannte Upload-Daten oben.
        desc = order == "DESC"
        if sort_by == "is_favorite":
            first = keyset.SortKey("(EXISTS (SELECT 1 FROM favorites f WHERE f.video_id = v.id))", desc, not desc)
        else:
            first = keyset.SortKey(f"v.{sort_by}", desc, not desc)
        keys = [first, keyset.SortKey("v.created_at", True, False), keyset.SortKey("v.id", False, False)]
        signature = f"{sort_by}:{order}"

        # Anzahl und Gesamtgröße aller Treffer
        summary = await db.fetch_one(
            f"SELECT COUNT(*) AS n, COALESCE(SUM(v.file_size), 0) AS bytes FROM videos v {where}", params)
        total = summary["n"]

        # Eine Seite: ab Cursor (Nachladen) oder ab Versatz (erste Seite, Sprung)
        page_where, page_params, offset = where, list(params), (page - 1) * per_page
        if after:
            condition, condition_params = keyset.after_condition(keys, keyset.decode(after, signature))
            page_where = f"{where} AND {condition}" if where else f"WHERE {condition}"
            page_params += condition_params
            offset = 0
        rows = await db.fetch_all(
            f"""SELECT v.*,
                       (SELECT GROUP_CONCAT(CASE WHEN a.origin = 'revoice' THEN 'neu' ELSE a.language END)
                        FROM audio_tracks a WHERE a.video_id = v.id) AS extra_audio,
                       {first.expr} AS _key0, v.created_at AS _key1, v.id AS _key2
                FROM videos v {page_where}
                ORDER BY {keyset.order_by(keys)}
                LIMIT ? OFFSET ?""",
            page_params + [per_page + 1, offset]   # eine mehr: gibt es danach noch etwas?
        )
        has_more = len(rows) > per_page
        rows = [dict(r) for r in rows[:per_page]]
        cursor = keyset.next_cursor(signature, rows[-1] if rows else None, ["_key0", "_key1", "_key2"], has_more)
        for r in rows:
            for k in ("_key0", "_key1", "_key2"):
                r.pop(k, None)

        total_pages = max(1, (total + per_page - 1) // per_page)

        return {
            "videos": [self._with_extra_audio(self._row_to_dict(r)) for r in rows],
            "total": total,
            "total_bytes": summary["bytes"],
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "language_counts": language_counts,
            "next_cursor": cursor,
        }

    async def _filters(
        self,
        status: str | None = None,
        search: str | None = None,
        category_id: int | None = None,
        category_ids: str | None = None,
        channel_id: str | None = None,
        channel_ids: str | None = None,
        tag: str | None = None,
        tags: str | None = None,
        video_type: str | None = None,
        video_types: str | None = None,
        is_archived: bool | None = None,
        is_music: bool | None = None,
        has_extra_audio: bool | None = None,
        duration_min: int | None = None,
        duration_max: int | None = None,
        watch_states: str | None = None,
    ) -> tuple[list[str], list]:
        """Bedingungen der Videoliste auf videos v (ohne Sprache): die eine
        Wahrheit für die Liste (get_videos) und ihre Schlagwortleiste (get_all_tags)."""
        conditions = []
        params = []

        # Archiv-Filter (Standard: nicht-archiviert)
        if is_archived is True:
            conditions.append("COALESCE(v.is_archived, 0) = 1")
        elif is_archived is False:
            conditions.append("COALESCE(v.is_archived, 0) = 0")

        if status:
            conditions.append("v.status = ?")
            params.append(status)
        else:
            # Standard: nur 'ready' Videos anzeigen (keine Stubs/Bookmarks/Pending)
            conditions.append("v.status = 'ready'")

        if search and search.strip():
            # Gleiche Regeln wie die globale Suche (eine Wahrheit, siehe search_index)
            from app.services import search_index
            await search_index.refresh_before_query()
            search_sql, search_params = search_index.condition(search, "v")
            conditions.append(search_sql)
            params.extend(search_params)

        # Kategorie-Filter: Mehrfach (category_ids) hat Vorrang vor Einzel (category_id)
        cat_ids = self._parse_multi_int(category_ids) if category_ids else ([category_id] if category_id else [])
        if cat_ids:
            placeholders = ",".join("?" * len(cat_ids))
            conditions.append(f"v.id IN (SELECT video_id FROM video_categories WHERE category_id IN ({placeholders}))")
            params.extend(cat_ids)

        # Kanal-Filter: Mehrfach (channel_ids) hat Vorrang vor Einzel (channel_id)
        ch_ids = self._parse_multi_str(channel_ids) if channel_ids else ([channel_id] if channel_id else [])
        if ch_ids:
            placeholders = ",".join("?" * len(ch_ids))
            conditions.append(f"v.channel_id IN ({placeholders})")
            params.extend(ch_ids)

        # Video-Typ-Filter: Mehrfach (video_types) hat Vorrang vor Einzel (video_type)
        vtypes = self._parse_multi_str(video_types) if video_types else ([video_type] if video_type else [])
        if vtypes:
            placeholders = ",".join("?" * len(vtypes))
            conditions.append(f"COALESCE(v.video_type, 'video') IN ({placeholders})")
            params.extend(vtypes)

        # Tag-Filter: Mehrfach (tags) hat Vorrang vor Einzel (tag), OR-verknüpft; genau,
        # Schreibweise egal, über den eigenen Index (video_tags)
        tag_list = self._parse_multi_str(tags) if tags else ([tag] if tag else [])
        if tag_list:
            from app.services import video_tags
            await video_tags.refresh_before_query()
            tag_sql, tag_params = video_tags.condition(tag_list, "v")
            conditions.append(tag_sql)
            params.extend(tag_params)

        # Shorts global ausgeschlossen?
        from app.services import video_classifier
        shorts_clause = await video_classifier.without_shorts("v")
        if shorts_clause:
            conditions.append(shorts_clause.removeprefix(" AND "))

        # Musik-Filter
        if is_music is True:
            conditions.append("v.is_music = 1")
        elif is_music is False:
            conditions.append("COALESCE(v.is_music, 0) = 0")

        # Nur Videos mit zusätzlicher Tonspur (z.B. nachvertont)
        if has_extra_audio:
            conditions.append("EXISTS (SELECT 1 FROM audio_tracks a WHERE a.video_id = v.id)")

        # Dauer in Sekunden (unbekannte Dauer fällt heraus, sobald eine Grenze gilt)
        if duration_min is not None:
            conditions.append("v.duration >= ?")
            params.append(duration_min)
        if duration_max is not None:
            conditions.append("v.duration <= ?")
            params.append(duration_max)

        # Sehstand: ungesehen, angefangen, gesehen (eine Regel, siehe watch_state)
        states = self._parse_multi_str(watch_states) if watch_states else []
        if states:
            from app.services import watch_state
            state_sql, state_params = watch_state.filter_sql(states, "v")
            conditions.append(state_sql)
            params.extend(state_params)

        return conditions, params

    @staticmethod
    def _with_extra_audio(video: dict) -> dict:
        """Zusätzliche Tonspuren als Liste (leer = nur Original): Sprachkürzel
        einer Übersetzung ("de") oder "neu" für eine in der Originalsprache neu
        gesprochene Spur."""
        video["extra_audio"] = [code for code in (video.get("extra_audio") or "").split(",") if code]
        return video

    async def update_video(self, video_id: str, updates: dict) -> dict | None:
        """Video-Metadaten aktualisieren."""
        # Category-IDs separat behandeln (M:N über video_categories)
        category_ids = updates.pop("category_ids", None)
        category_name = updates.pop("category", None)

        # Kategorien von Hand festlegen (category_rules: Abgewähltes gilt als
        # herausgenommen, Neues als von Hand hinzugefügt)
        from app.services import category_rules
        if category_ids is not None:
            await category_rules.set_video_categories(video_id, category_ids)
        elif category_name is not None:
            # Legacy: Kategorie per Name
            cat = await db.fetch_one("SELECT id FROM categories WHERE name = ?", (category_name,)) \
                if category_name else None
            await category_rules.set_video_categories(video_id, [cat["id"]] if cat else [])

        # suggest_override: Spezialbehandlung für Reset (leerer String = NULL)
        suggest_override_raw = updates.pop("suggest_override", None)
        reset_suggest = False
        if suggest_override_raw is not None:
            if suggest_override_raw in ("", "reset", "null"):
                reset_suggest = True  # Explizit auf NULL setzen

        allowed = {"title", "description", "channel_name", "notes", "rating", "tags", "video_type"}
        filtered = {k: v for k, v in updates.items() if k in allowed and v is not None}

        # suggest_override nach filtered-Erstellung einfügen
        if suggest_override_raw in ("include", "exclude"):
            filtered["suggest_override"] = suggest_override_raw

        # video_type validieren
        if "video_type" in filtered and filtered["video_type"] not in ("video", "short", "live"):
            filtered.pop("video_type")

        if not filtered and not reset_suggest and category_ids is None and category_name is None:
            return await self.get_video(video_id)

        if "tags" in filtered:
            filtered["tags"] = json.dumps(sanitize_tags(filtered["tags"]))

        if reset_suggest:
            await db.execute(
                "UPDATE videos SET suggest_override = NULL, updated_at = ? WHERE id = ?",
                (now_sqlite(), video_id))

        # Beschreibung nur als Datei (text_export.write_description), nie in der Spalte
        description = filtered.pop("description", None)
        if description is not None:
            from app.services import text_export
            await text_export.write_description(video_id, description)
            filtered.setdefault("updated_at", now_sqlite())

        if filtered:
            filtered["updated_at"] = now_sqlite()
            set_clause = ", ".join(f"{k} = ?" for k in filtered)
            values = list(filtered.values()) + [video_id]
            await db.execute(
                f"UPDATE videos SET {set_clause} WHERE id = ?", values
            )

        # Typ von Hand gesetzt: gilt auch für den Feed und bleibt vor der
        # automatischen Prüfung geschützt
        if "video_type" in filtered:
            from app.services import video_classifier
            await video_classifier.set_manual([video_id], filtered["video_type"])

        # Meta-Redundanz: Sidecar nachziehen (idempotent, wirft nie)
        from app.services import meta_sidecar
        await meta_sidecar.write_sidecar(video_id)

        return await self.get_video(video_id)

    # Alles, was an einem Video hängt. Löschen heisst: nichts davon bleibt.
    # (Tabelle, Spalte) - jede Zeile mit dieser Video-ID wird entfernt.
    _VIDEO_ROWS = (
        ("video_categories", "video_id"),
        ("favorites", "video_id"),
        ("playlist_videos", "video_id"),
        ("watch_history", "video_id"),
        ("streams", "video_id"),
        ("stream_combinations", "video_id"),
        ("chapters", "video_id"),
        ("ad_markers", "video_id"),
        ("video_links", "video_id"),
        ("video_links", "linked_video_id"),
        ("enrichment_log", "video_id"),
        ("text_files", "video_id"),
        ("audio_tracks", "video_id"),
        ("dub_requests", "video_id"),
        ("video_tags", "video_id"),
    )

    @staticmethod
    def _video_locations(video_id: str) -> list:
        """Alle Ordner, in denen TubeVault Dateien zu einem Video ablegt."""
        from app import config
        from app.services.storage import storage
        return [
            config.VIDEOS_DIR / video_id,
            config.THUMBNAILS_DIR / video_id,
            config.SUBTITLES_DIR / video_id,
            config.AUDIO_DIR / video_id,
            config.METADATA_DIR / video_id,
            config.DATA_DIR / "chapter_thumbs" / video_id,
            storage.video_dir(video_id),
        ]

    async def delete_video(self, video_id: str) -> bool:
        """Video aus der Bibliothek löschen: alle Dateien (Video, Vorschaubilder,
        Untertitel, Tonspuren, Texte, Kapitelbilder), die Zeilen in abhängigen
        Tabellen und der Treffer in der Suche verschwinden. Im Feed steht es
        wieder als nicht geladen.

        Die Angaben des Videos bleiben erhalten, und Auto-Download wie Drip
        holen es nie von selbst zurück (deleted_videos). Von Hand lässt es
        sich jederzeit erneut laden, dann kommen die eigenen Angaben zurück.
        Dateien außerhalb des Datenordners (z.B. Originale importierter
        eigener Videos) werden nicht angefasst."""
        import shutil
        from pathlib import Path
        from app import config
        from app.services import deleted_videos

        video = await self.get_video(video_id)
        if not video:
            return False
        await deleted_videos.remember(video)

        for location in self._video_locations(video_id):
            if location.exists():
                shutil.rmtree(location, ignore_errors=True)
        # Einzeldatei, die im Datenordner, aber nicht im Video-Ordner liegt
        file_path = video.get("file_path")
        if file_path:
            path = Path(file_path)
            try:
                inside = path.resolve().is_relative_to(config.DATA_DIR.resolve())
            except OSError:
                inside = False
            if inside and path.is_file():
                path.unlink(missing_ok=True)

        for table, column in self._VIDEO_ROWS:
            await db.execute(f"DELETE FROM {table} WHERE {column} = ?", (video_id,))
        await db.execute(
            "DELETE FROM jobs WHERE type='download' AND json_extract(metadata, '$.video_id') = ?",
            (video_id,))
        # Feed-Katalog bleibt, zeigt das Video aber wieder als nicht geladen
        await db.execute(
            "UPDATE rss_entries SET status = 'new', auto_queued = 0 WHERE video_id = ?", (video_id,))

        # Video selbst löschen (der Suchindex zieht per Trigger nach)
        await db.execute("DELETE FROM videos WHERE id = ?", (video_id,))

        await db.execute(
            """UPDATE playlists SET video_count = (
                SELECT COUNT(*) FROM playlist_videos WHERE playlist_id = playlists.id
            )"""
        )

        logger.info(f"Video gelöscht: {video_id} (Angaben bleiben, nie wieder automatisch geladen)")
        return True

    async def delete_channel_videos(self, channel_id: str) -> int:
        """Alle Videos eines Kanals löschen - wie jedes Löschen: die Angaben
        bleiben, und ein späteres neues Abo lädt sie nicht von selbst wieder."""
        rows = await db.fetch_all("SELECT id FROM videos WHERE channel_id = ?", (channel_id,))
        deleted = 0
        for row in rows:
            if await self.delete_video(row["id"]):
                deleted += 1
        return deleted

    async def record_play(self, video_id: str, position: int = 0):
        """Wiedergabe aufzeichnen (nicht, solange der Verlauf pausiert ist)."""
        from app.services import setting_values
        if await setting_values.is_on(HISTORY_PAUSED):
            return
        now = now_sqlite()
        await db.execute(
            "UPDATE videos SET play_count = play_count + 1, last_played = ?, updated_at = ? WHERE id = ?",
            (now, now, video_id)
        )
        await db.execute(
            "INSERT INTO watch_history (video_id, position) VALUES (?, ?)",
            (video_id, position)
        )

    async def save_position(self, video_id: str, position: int):
        """Wiedergabeposition speichern (auf videos + watch_history). Die
        gemerkte Stelle bleibt auch bei pausiertem Verlauf, nur der Eintrag
        im Verlauf entfällt dann."""
        from app.services import setting_values
        await db.execute(
            "UPDATE videos SET last_position = ? WHERE id = ?",
            (position, video_id)
        )
        if await setting_values.is_on(HISTORY_PAUSED):
            return
        await db.execute(
            """INSERT OR REPLACE INTO watch_history (video_id, position, watched_at)
               VALUES (?, ?, datetime('now'))""",
            (video_id, position)
        )

    async def get_last_position(self, video_id: str) -> int:
        """Letzte Wiedergabeposition abrufen."""
        val = await db.fetch_val(
            "SELECT last_position FROM videos WHERE id = ?",
            (video_id,)
        )
        return val or 0

    async def get_watch_history(
        self,
        page: int = 1,
        per_page: int = 24,
        search: str | None = None,
        channel_id: str | None = None,
        channel_ids: str | None = None,
        video_type: str | None = None,
        video_types: str | None = None,
        state: str | None = None,
        since: str | None = None,
    ) -> dict:
        """Watch-History mit Video-Details und Filtern abrufen.
        state: new | started | finished (watch_state); since: nur zuletzt
        gesehen ab diesem Zeitpunkt ('YYYY-MM-DD HH:MM:SS', UTC wie gespeichert)."""
        from app.services import watch_state
        conditions = []
        params = []

        if state in watch_state.STATES:
            conditions.append(f"{watch_state.state_sql('v')} = ?")
            params.append(state)
        if since:
            conditions.append("wh.watched_at >= ?")
            params.append(since)

        if search:
            conditions.append("(v.title LIKE ? OR v.channel_name LIKE ?)")
            term = f"%{search}%"
            params.extend([term, term])

        # Kanal-Filter
        ch_ids = self._parse_multi_str(channel_ids) if channel_ids else ([channel_id] if channel_id else [])
        if ch_ids:
            placeholders = ",".join("?" * len(ch_ids))
            conditions.append(f"v.channel_id IN ({placeholders})")
            params.extend(ch_ids)

        # Video-Typ-Filter
        vtypes = self._parse_multi_str(video_types) if video_types else ([video_type] if video_type else [])
        if vtypes:
            placeholders = ",".join("?" * len(vtypes))
            conditions.append(f"COALESCE(v.video_type, 'video') IN ({placeholders})")
            params.extend(vtypes)

        extra_where = f"AND {' AND '.join(conditions)}" if conditions else ""
        from app.services import video_classifier
        extra_where += await video_classifier.without_shorts("v")

        total = await db.fetch_val(
            f"""SELECT COUNT(*)
                FROM videos v
                JOIN (SELECT video_id, MAX(watched_at) AS watched_at FROM watch_history GROUP BY video_id) wh
                  ON v.id = wh.video_id
                WHERE 1=1 {extra_where}""",
            params
        )
        offset = (page - 1) * per_page

        rows = await db.fetch_all(
            f"""SELECT v.*, wh.watched_at as last_watched, wh.position as history_position,
                       wh.completed
                FROM videos v
                JOIN (
                    SELECT video_id, MAX(watched_at) as watched_at, position, completed
                    FROM watch_history GROUP BY video_id
                ) wh ON v.id = wh.video_id
                WHERE 1=1 {extra_where}
                ORDER BY wh.watched_at DESC, v.id
                LIMIT ? OFFSET ?""",
            params + [per_page, offset]
        )

        total_pages = max(1, (total + per_page - 1) // per_page)
        videos = []
        for r in rows:
            video = self._row_to_dict(r)
            # Stand wie überall (watch_state), für Fortschritt und "Zu Ende"
            video["position"] = video.get("last_position") or 0
            video["progress"] = watch_state.progress(video["position"], video.get("duration"))
            video["state"] = watch_state.state_of(video["position"], video.get("duration"))
            videos.append(video)
        return {
            "videos": videos,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }

    async def clear_watch_history(self, older_than_days: int | None = None) -> int:
        """Verlauf leeren, ganz oder nur älter als older_than_days. Gemerkte
        Stellen zum Weiterschauen und Wiedergabezahlen bleiben."""
        if older_than_days:
            cursor = await db.execute(
                "DELETE FROM watch_history WHERE watched_at < datetime('now', ?)", (f"-{int(older_than_days)} days",))
        else:
            cursor = await db.execute("DELETE FROM watch_history")
        return cursor.rowcount

    async def remove_from_history(self, video_id: str) -> list[dict]:
        """Ein Video aus dem Verlauf nehmen (seine gemerkte Stelle bleibt).
        Liefert die entfernten Einträge, damit es sich rückgängig machen lässt."""
        rows = [dict(r) for r in await db.fetch_all(
            "SELECT watched_at, position, completed FROM watch_history WHERE video_id = ?", (video_id,))]
        await db.execute("DELETE FROM watch_history WHERE video_id = ?", (video_id,))
        return rows

    async def restore_history(self, video_id: str, entries: list[dict]) -> int:
        """Entfernte Einträge wiederherstellen (Rückgängig)."""
        for entry in entries:
            await db.execute(
                "INSERT INTO watch_history (video_id, watched_at, position, completed) VALUES (?, ?, ?, ?)",
                (video_id, entry["watched_at"], entry.get("position") or 0, entry.get("completed") or 0))
        return len(entries)

    async def get_all_tags(
        self,
        video_type: str = None,
        video_types: str = None,
        channel_ids: str = None,
        category_ids: str = None,
        is_archived: bool = False,
        languages: list[str] | None = None,
        search: str | None = None,
        is_music: bool | None = None,
        has_extra_audio: bool | None = None,
        duration_min: int | None = None,
        duration_max: int | None = None,
        watch_states: str | None = None,
    ) -> list[dict]:
        """Schlagwörter der Videos, die die Liste mit denselben Filtern zeigt
        (gleicher Filteraufbau wie get_videos, ohne Schlagwortfilter), mit
        Anzahl: so viele Videos findet die Liste mit diesem Schlagwort. Gezählt
        wird über den eigenen Index (video_tags): je Schlüssel jedes Video
        einmal, angezeigt die häufigste Schreibweise, key ist der Schlüssel.

        Args:
          video_type:   'video' | 'short' | 'live' | 'music' (= is_music) | None
          video_types:  komma-getrennte Typ-Liste (hat Vorrang vor video_type)
          channel_ids:  komma-getrennte channel_id-Liste
          category_ids: komma-getrennte category_id-Liste (M2M über video_categories)
          is_archived:  True → nur archivierte, False → nur nicht-archivierte
          languages:    Sprachkürzel (language.parse_filter), "und" = ohne Sprache
          search, is_music, has_extra_audio, duration_min, duration_max, watch_states: wie in der Liste
        """
        if video_type == "music":
            video_type, is_music = None, True
        conditions, params = await self._filters(
            search=search, category_ids=category_ids, channel_ids=channel_ids, video_type=video_type,
            video_types=video_types, is_archived=bool(is_archived), is_music=is_music, has_extra_audio=has_extra_audio,
            duration_min=duration_min, duration_max=duration_max, watch_states=watch_states)
        if languages:
            from app.services import language
            language_sql, language_params = language.filter_sql("v.language", languages)
            conditions.append(language_sql)
            params.extend(language_params)
        from app.services import video_tags
        return await video_tags.counts(" AND ".join(conditions), params)

    async def get_stats(self) -> dict:
        """Statistiken abrufen. Zählungen zentral aus counts_service
        (eine Quelle der Wahrheit), Response-Shape unverändert."""
        from app.services.counts_service import counts_service as cs
        video_count = await cs.library_videos()
        total_size = await cs.library_size_bytes()
        total_duration = await cs.library_duration_seconds()
        streams_count = await cs.streams()
        categories_count = await cs.categories()
        favorites_count = await cs.favorites()
        archives_count = await cs.archived_videos()
        playlists_count = await cs.playlists_total()
        history_count = await cs.history_entries()

        return {
            "video_count": video_count,
            "total_videos": video_count,
            "total_size_bytes": total_size,
            "total_duration_seconds": total_duration,
            "streams_count": streams_count,
            "categories_count": categories_count,
            "favorites_count": favorites_count,
            "archives_count": archives_count,
            "playlists_count": playlists_count,
            "history_count": history_count,
        }

    @staticmethod
    def _parse_multi_int(val: str) -> list[int]:
        """Komma-getrennter String zu int-Liste: '1,3,5' -> [1, 3, 5]"""
        result = []
        for v in val.split(","):
            v = v.strip()
            if v.isdigit():
                result.append(int(v))
        return result

    @staticmethod
    def _parse_multi_str(val: str) -> list[str]:
        """Komma-getrennter String zu String-Liste: 'a,b,c' -> ['a', 'b', 'c']"""
        return [v.strip() for v in val.split(",") if v.strip()]

    def _row_to_dict(self, row) -> dict:
        """DB Row in Dictionary konvertieren mit JSON-Parsing."""
        d = dict(row)
        for key in ("tags",):
            if key in d and isinstance(d[key], str):
                try:
                    d[key] = json.loads(d[key])
                except (json.JSONDecodeError, TypeError):
                    d[key] = []
        # AI-Felder entfernen falls noch in alter DB
        d.pop("ai_summary", None)
        d.pop("ai_tags", None)
        return d


# Singleton
metadata_service = MetadataService()
