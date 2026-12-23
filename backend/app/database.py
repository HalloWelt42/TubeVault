"""
TubeVault Backend – Datenbank v1.5.1
© HalloWelt42 – Private Nutzung
"""

import aiosqlite
import asyncio
import itertools
import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from app.config import DB_PATH

logger = logging.getLogger(__name__)

# Erlaubt einmalig das Anlegen einer neuen Datenbank (einrichten.sh, Neueinrichtung); wird danach entfernt
NEU_EINRICHTEN_MARKE = ".neu-einrichten"

SCHEMA_VERSION = 61

SCHEMA_SQL = """
-- Videos (YouTube + lokale eigene Videos)
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    channel_name TEXT,
    channel_id TEXT,
    description TEXT,
    duration INTEGER,
    upload_date TEXT,
    download_date TEXT,
    thumbnail_path TEXT,
    view_count INTEGER,
    like_count INTEGER,
    tags TEXT DEFAULT '[]',
    status TEXT DEFAULT 'pending',
    file_path TEXT,
    file_size INTEGER,
    storage_type TEXT DEFAULT 'local',
    archive_id INTEGER,
    notes TEXT,
    rating INTEGER DEFAULT 0,
    play_count INTEGER DEFAULT 0,
    last_played TEXT,
    last_position INTEGER DEFAULT 0,
    source TEXT DEFAULT 'youtube',
    source_url TEXT,
    video_type TEXT DEFAULT 'video',
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now')),
    is_archived INTEGER DEFAULT 0,
    is_music INTEGER,
    music_source TEXT,                -- 'user' (von Hand) | 'auto' (eindeutig erkannt), siehe music_flag
    music_certain INTEGER DEFAULT 0,  -- beim Laden eindeutig als Musik erkannt (music_flag, v58)
    music_artist TEXT,
    music_title TEXT,
    music_album TEXT,
    has_lyrics INTEGER DEFAULT 0,
    lyrics_source TEXT,
    lrclib_id INTEGER,
    FOREIGN KEY (archive_id) REFERENCES archives(id) ON DELETE SET NULL
);

-- Streams: Separate Audio/Video-Spuren
CREATE TABLE IF NOT EXISTS streams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    stream_type TEXT NOT NULL,
    itag INTEGER,
    mime_type TEXT,
    quality TEXT,
    codec TEXT,
    language TEXT,
    file_path TEXT,
    file_size INTEGER,
    bitrate INTEGER,
    sample_rate INTEGER,
    channels INTEGER,
    fps REAL,
    resolution TEXT,
    is_default BOOLEAN DEFAULT 0,
    is_combined BOOLEAN DEFAULT 0,
    downloaded BOOLEAN DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);

-- Stream-Kombinationen (DEPRECATED: FFprobe-Stream-Analyse-Feature entfernt.
-- Tabelle bleibt nur damit alte DBs nicht migrieren müssen – wird nicht
-- mehr beschrieben/gelesen. Kann bei einem späteren Schema-Cleanup
-- ersatzlos gedroppt werden.)
CREATE TABLE IF NOT EXISTS stream_combinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    name TEXT,
    video_stream_id INTEGER,
    audio_stream_id INTEGER,
    audio_offset_ms INTEGER DEFAULT 0,
    is_default BOOLEAN DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    FOREIGN KEY (video_stream_id) REFERENCES streams(id),
    FOREIGN KEY (audio_stream_id) REFERENCES streams(id)
);

-- Kapitel (YouTube-Kapitel + manuell erstellte)
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    title TEXT NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL,
    thumbnail_url TEXT,
    source TEXT DEFAULT 'youtube',
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);

-- Werbemarken (automatisch übersprungen beim Abspielen)
CREATE TABLE IF NOT EXISTS ad_markers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    label TEXT DEFAULT 'Werbung',
    source TEXT DEFAULT 'manual',
    category TEXT,
    sb_uuid TEXT,
    votes INTEGER,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);

-- Favoriten
CREATE TABLE IF NOT EXISTS favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    list_name TEXT DEFAULT 'Standard',
    position INTEGER DEFAULT 0,
    added_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);

-- Kategorien (hierarchisch)
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    color TEXT DEFAULT '#6366f1',
    icon TEXT DEFAULT 'folder',
    parent_id INTEGER,
    sort_order INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (parent_id) REFERENCES categories(id) ON DELETE SET NULL
);

-- Video <-> Kategorie (M:N)
CREATE TABLE IF NOT EXISTS video_categories (
    video_id TEXT NOT NULL,
    category_id INTEGER NOT NULL,
    PRIMARY KEY (video_id, category_id),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
);

-- Playlists (lokal + importierte YouTube-Playlists)
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    source TEXT DEFAULT 'manual',
    source_url TEXT,
    source_id TEXT,
    thumbnail_path TEXT,
    video_count INTEGER DEFAULT 0,
    channel_id TEXT,
    visibility TEXT DEFAULT 'global',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS playlist_videos (
    playlist_id INTEGER NOT NULL,
    video_id TEXT NOT NULL,
    position INTEGER DEFAULT 0,
    PRIMARY KEY (playlist_id, video_id),
    FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE,
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);

-- Einstellungen
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    description TEXT,
    category TEXT DEFAULT 'general'
);

-- Watch-History
CREATE TABLE IF NOT EXISTS watch_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    watched_at TEXT DEFAULT (datetime('now')),
    position INTEGER DEFAULT 0,
    completed BOOLEAN DEFAULT 0,
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);

-- Schema-Version
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT DEFAULT (datetime('now'))
);

-- Abonnements (YouTube-Kanäle)
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL UNIQUE,
    channel_name TEXT,
    channel_url TEXT,
    thumbnail_url TEXT,
    avatar_path TEXT,
    channel_description TEXT,
    subscriber_count INTEGER,
    auto_download BOOLEAN DEFAULT 0,
    download_quality TEXT,            -- NULL = Standard-Qualität aus den Einstellungen
    audio_only BOOLEAN DEFAULT 0,
    category_id INTEGER,              -- ohne Funktion (Altbestand)
    last_checked TEXT,
    last_video_date TEXT,
    last_scanned TEXT,
    check_interval INTEGER DEFAULT 3600,
    error_count INTEGER DEFAULT 0,
    last_error TEXT,
    enabled BOOLEAN DEFAULT 1,
    video_count INTEGER DEFAULT 0,
    shorts_count INTEGER DEFAULT 0,
    live_count INTEGER DEFAULT 0,
    banner_url TEXT,
    channel_tags TEXT DEFAULT '[]',
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
);

-- Text-Export-Registry (DB=Referenz, Dokumente liegen in /app/data/texts/<id>.<kind>.<ext>)
CREATE TABLE IF NOT EXISTS text_files (
    video_id    TEXT NOT NULL,
    kind        TEXT NOT NULL,        -- 'description' | 'chapters' | 'tags' | 'notes' | ...
    filename    TEXT NOT NULL,        -- '<video_id>.<kind>.<ext>'
    size_bytes  INTEGER DEFAULT 0,
    sha256      TEXT,                 -- Content-Hash für Mismatch-Detektion
    synced_at   TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (video_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_text_files_kind ON text_files(kind);

-- Dauerhaft ignorierte Videos (nicht erneut automatisch laden)
CREATE TABLE IF NOT EXISTS ignored_videos (
    video_id TEXT PRIMARY KEY,
    channel_id TEXT,
    reason TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ignored_videos_channel ON ignored_videos(channel_id);

-- Geblockte Channels (nicht in YouTube-Suche anzeigen)
CREATE TABLE IF NOT EXISTS blocked_channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL UNIQUE,
    channel_name TEXT,
    reason TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

-- RSS-Einträge (erkannte Videos aus Feeds)
CREATE TABLE IF NOT EXISTS rss_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    title TEXT,
    published TEXT,
    thumbnail_url TEXT,
    duration INTEGER,
    views INTEGER,
    description TEXT,
    video_type TEXT DEFAULT 'video',
    keywords TEXT DEFAULT '[]',
    status TEXT DEFAULT 'new',
    auto_queued BOOLEAN DEFAULT 0,
    auto_pending INTEGER DEFAULT 0,
    dismissed BOOLEAN DEFAULT 0,
    feed_status TEXT DEFAULT 'active',
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(video_id, channel_id)
);

-- Unified Job System
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    status TEXT DEFAULT 'queued',
    progress REAL DEFAULT 0,
    result TEXT,
    error_message TEXT,
    metadata TEXT DEFAULT '{}',
    parent_id INTEGER,
    priority INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')),
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (parent_id) REFERENCES jobs(id) ON DELETE SET NULL
);

-- Archive-Speicherorte (Funktion entfernt, leer; bleibt, weil videos.archive_id darauf verweist)
CREATE TABLE IF NOT EXISTS archives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    mount_path TEXT NOT NULL UNIQUE,
    type TEXT DEFAULT 'external',
    is_default BOOLEAN DEFAULT 0,
    auto_scan BOOLEAN DEFAULT 1,
    scan_pattern TEXT DEFAULT '*.mp4,*.mkv,*.webm',
    last_scan TEXT,
    last_seen TEXT,
    total_videos INTEGER DEFAULT 0,
    total_size INTEGER DEFAULT 0,
    enabled BOOLEAN DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

-- Video-Archiv-Zuordnung (Funktion entfernt, leer)
CREATE TABLE IF NOT EXISTS video_archives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    archive_id INTEGER NOT NULL,
    file_path TEXT NOT NULL,
    file_size INTEGER,
    file_hash TEXT,
    discovered_at TEXT DEFAULT (datetime('now')),
    UNIQUE(video_id, archive_id),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    FOREIGN KEY (archive_id) REFERENCES archives(id) ON DELETE CASCADE
);

-- Kanal-Playlists (YouTube)
CREATE TABLE IF NOT EXISTS channel_playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL,
    playlist_id TEXT NOT NULL UNIQUE,
    title TEXT,
    description TEXT,
    thumbnail_url TEXT,
    video_count INTEGER DEFAULT 0,
    video_ids TEXT DEFAULT '[]',
    fetched_at TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (channel_id) REFERENCES subscriptions(channel_id) ON DELETE CASCADE
);

"""

# Indizes separat – werden NACH Migration ausgeführt
INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(status);
CREATE INDEX IF NOT EXISTS idx_videos_archived ON videos(is_archived);
CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel_id);
CREATE INDEX IF NOT EXISTS idx_videos_title ON videos(title);
CREATE INDEX IF NOT EXISTS idx_videos_source ON videos(source);
CREATE INDEX IF NOT EXISTS idx_streams_video ON streams(video_id);
CREATE INDEX IF NOT EXISTS idx_chapters_video ON chapters(video_id);
CREATE INDEX IF NOT EXISTS idx_favorites_video ON favorites(video_id);
CREATE INDEX IF NOT EXISTS idx_favorites_list ON favorites(list_name);
CREATE INDEX IF NOT EXISTS idx_watch_history_video ON watch_history(video_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_channel ON subscriptions(channel_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_enabled ON subscriptions(enabled);
CREATE INDEX IF NOT EXISTS idx_rss_entries_status ON rss_entries(status);
CREATE INDEX IF NOT EXISTS idx_rss_entries_channel ON rss_entries(channel_id);
CREATE INDEX IF NOT EXISTS idx_rss_entries_type ON rss_entries(video_type);
CREATE INDEX IF NOT EXISTS idx_rss_entries_auto_pending ON rss_entries(auto_pending) WHERE auto_pending = 1;
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_type ON jobs(type);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_archives_mount ON archives(mount_path);
CREATE INDEX IF NOT EXISTS idx_video_archives_video ON video_archives(video_id);
CREATE INDEX IF NOT EXISTS idx_video_archives_archive ON video_archives(archive_id);
CREATE INDEX IF NOT EXISTS idx_channel_playlists_channel ON channel_playlists(channel_id);

-- ─── Composite-Indexe (v2.4.x Performance-Phase) ───────────────────────
-- Library-Standard-Query: status='ready' AND is_archived=0 ORDER BY upload_date DESC
-- (bei 13k+ Videos merkbar schneller als einzelne Indexe + Sort)
CREATE INDEX IF NOT EXISTS idx_videos_status_archived_upload ON videos(status, is_archived, upload_date DESC);
-- Channel-Detail: is_archived=0 AND channel_id=? ORDER BY upload_date
CREATE INDEX IF NOT EXISTS idx_videos_channel_archived ON videos(channel_id, is_archived, upload_date DESC);
-- Queue-Pick: type='download' AND status='queued' ORDER BY priority DESC, created_at ASC
CREATE INDEX IF NOT EXISTS idx_jobs_queue_pick ON jobs(type, status, priority DESC, created_at ASC);
-- Jobs per Video-ID (viele EXISTS-Subqueries in rss/feed/search): expression-index
-- auf json_extract(metadata, '$.video_id') – spart Full-Scan ueber jobs bei Feed-Darstellung
CREATE INDEX IF NOT EXISTS idx_jobs_metadata_video_id ON jobs(type, json_extract(metadata, '$.video_id'));
-- RSS-Entries Feed-Darstellung: channel + feed_status sortiert nach published
CREATE INDEX IF NOT EXISTS idx_rss_entries_channel_feed_status ON rss_entries(channel_id, feed_status, published DESC);
-- Feed nach Zeitraum und in Reihenfolge, ohne den ganzen Bestand zu lesen (feed_list)
CREATE INDEX IF NOT EXISTS idx_rss_entries_published ON rss_entries(published DESC, id DESC);
-- Hat sich der Bestand der Videovektoren geändert? Ohne Index las jede Suche dafür alle Vektoren (semantic_index)
CREATE INDEX IF NOT EXISTS idx_video_embeddings_stamp ON video_embeddings(model, updated_at);
-- Später, Weggelegt, Ausgeblendet: wenige unter Hunderttausenden
CREATE INDEX IF NOT EXISTS idx_rss_entries_set_aside ON rss_entries(feed_status) WHERE feed_status != 'active';
"""

# Standardwerte kommen aus dem Einstellungs-Schema (eine Liste für Datenbank,
# Prüfung und Oberfläche).
from app.settings_schema import default_rows as _default_setting_rows, REMOVED_KEYS as _REMOVED_SETTING_KEYS

DEFAULT_SETTINGS = _default_setting_rows()

# Jedes Verbinden bekommt eine neue Nummer (Teil des Datenstands, data_version)
_CONNECTIONS = itertools.count(1)


class _Reading:
    """Lesen über eine Verbindung; alle Abfragen darüber laufen nacheinander."""

    _connection: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if not self._connection:
            raise RuntimeError("Datenbank nicht verbunden")
        return self._connection

    async def fetch_one(self, sql: str, params=None):
        cursor = await self.conn.execute(sql, params or ())
        return await cursor.fetchone()

    async def fetch_all(self, sql: str, params=None):
        cursor = await self.conn.execute(sql, params or ())
        return await cursor.fetchall()

    async def fetch_val(self, sql: str, params=None):
        row = await self.fetch_one(sql, params)
        return row[0] if row else None


class ReadConnection(_Reading):
    """Weitere Verbindung, nur zum Lesen, für Abfragen, die lange dauern dürfen.

    Über eine Verbindung läuft alles nacheinander: eine Abfrage von 40 s ließ jede Seite 40 s warten (TV-5). Deshalb hat
    die Datenbank drei, und jede Abfrage gehört auf genau eine davon:
      - db             alles, was schreibt, und was eine Seite zeigt
      - db.background  lange Abfragen der Hintergrundarbeiten; darauf wartet nie eine Seite
      - db.search      was die Suche selbst liest: Vektoren und Wortliste (SearchConnection)
    Zu sehen ist nur Festgeschriebenes. Wer eigene Schreibungen lesen will, schreibt sie vorher fest."""

    def __init__(self, name: str):
        self._name = name

    async def connect(self, db_path: Path) -> None:
        from app.services import db_watch
        self._connection = await aiosqlite.connect(str(db_path))
        self._connection.row_factory = aiosqlite.Row
        db_watch.install(self._connection, name=f"Datenbank ({self._name})", count_waits=False)
        await self._connection.execute("PRAGMA query_only=ON")

    async def disconnect(self) -> None:
        if self._connection:
            await self._connection.interrupt()    # nicht auf eine lange Abfrage warten
            await self._connection.close()
            self._connection = None


def _release_after_lock(connection: aiosqlite.Connection) -> None:
    """Scheitert ein Schreiben an einer Sperre von außen, die begonnene Transaktion gleich wieder schließen.

    Python öffnet sie vor jedem Schreiben von selbst. Blieb sie nach "database is locked" offen, sah TubeVault bis zum
    Neustart den alten Stand, und jedes weitere Schreiben scheiterte sofort (HELF-288). Verloren geht dabei nichts:
    Hätte die Transaktion schon etwas geschrieben, gehörte ihr die Sperre und sie könnte nicht daran scheitern.
    Greift an der Warteschlange von aiosqlite, damit auch Schreiben über db.conn abgedeckt ist."""
    original = connection._execute

    async def execute(fn, *args, **kwargs):
        def run():
            try:
                return fn(*args, **kwargs)
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY and connection._conn.in_transaction:
                    connection._conn.rollback()
                    logger.warning("Datenbank: Schreiben an einer Sperre von außen gescheitert, Transaktion geschlossen")
                raise
        return await original(run)

    connection._execute = execute


class SearchConnection(ReadConnection):
    """Verbindung der Suche, mit Helfern für verstreute Zeilen.

    Eine neue Bedeutungssuche bewertet rund 5.000 Vektoren, die quer über mehrere GB liegen. Nacheinander gelesen
    dauerte das auf dem Pi 3 bis 6 s, zu viert ein Viertel davon; acht brachten nicht mehr (TV-7)."""

    PARTS = 4
    SMALL = 200          # so wenige liest eine Verbindung allein

    def __init__(self, name: str):
        super().__init__(name)
        self._helpers = [ReadConnection(name) for _ in range(self.PARTS - 1)]

    async def connect(self, db_path: Path) -> None:
        await super().connect(db_path)
        for helper in self._helpers:
            await helper.connect(db_path)

    async def disconnect(self) -> None:
        for helper in self._helpers:
            await helper.disconnect()
        await super().disconnect()

    async def fetch_scattered(self, sql: str, ids: list, params: tuple = ()) -> list:
        """Zeilen zu vielen Kennungen, gleichzeitig über alle Verbindungen gelesen. Der letzte Platzhalter in sql
        nimmt die Kennungen als JSON-Liste. Die Reihenfolge ist nicht festgelegt."""
        if not ids:
            return []
        readers = [self, *self._helpers] if len(ids) > self.SMALL else [self]
        ordered = sorted(ids)                       # Nachbarn in einen Teil: sie liegen oft auf derselben Seite
        size = -(-len(ordered) // len(readers))
        parts = await asyncio.gather(*(
            reader.fetch_all(sql, (*params, json.dumps(ordered[i * size:(i + 1) * size])))
            for i, reader in enumerate(readers)))
        return [row for part in parts for row in part]


class Database(_Reading):
    """Async SQLite Database Manager."""

    def __init__(self, db_path: Path = DB_PATH, allow_create: bool = False):
        self.db_path = db_path
        self.allow_create = allow_create
        self._generation = 0
        self.background = ReadConnection("Hintergrund")
        self.search = SearchConnection("Suche")

    def _ensure_may_open(self) -> None:
        """Nie still eine neue, leere Datenbank anlegen (NETZ-28).

        Fehlt die Datei, ist fast immer ein Laufwerk nicht eingehängt oder ein Ordner falsch angebunden; eine neue leere
        Datenbank würde dann die echte verdecken, und die Bereinigungen räumten nach ihr auf. Neu angelegt wird nur bei
        einer bewussten Einrichtung: einrichten.sh legt dafür die Marke NEU_EINRICHTEN_MARKE neben die Datenbank, oder
        der Aufrufer erlaubt es ausdrücklich (Tests, Testdaten)."""
        if self.db_path.exists():
            return
        marke = self.db_path.parent / NEU_EINRICHTEN_MARKE
        if self.allow_create or marke.exists():
            logger.info(f"Neue Datenbank wird angelegt: {self.db_path}")
            return
        logger.critical(f"ABBRUCH: Datenbank nicht gefunden: {self.db_path}. Laufwerk eingehängt?")
        raise SystemExit(
            f"Datenbank nicht gefunden: {self.db_path}. TubeVault legt keine neue an, solange nicht eingerichtet wird "
            f"(Marke {NEU_EINRICHTEN_MARKE} neben der Datenbank, siehe HANDBUCH.md)."
        )

    async def connect(self):
        self._ensure_may_open()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = await aiosqlite.connect(str(self.db_path))
        self._generation = next(_CONNECTIONS)
        self._connection.row_factory = aiosqlite.Row
        # Wer hält die eine Verbindung wie lange? Langsame Schritte ins Live-Log
        from app.services import db_watch
        _release_after_lock(self._connection)
        db_watch.install(self._connection)
        await self._connection.execute("PRAGMA journal_mode=WAL")
        await self._connection.execute("PRAGMA foreign_keys=ON")
        await self._init_schema()
        for reader in (self.background, self.search):
            await reader.connect(self.db_path)
        (self.db_path.parent / NEU_EINRICHTEN_MARKE).unlink(missing_ok=True)
        logger.info(f"Datenbank verbunden: {self.db_path}")

    async def audit_identity(self) -> dict:
        """Identitäts-Snapshot der verbundenen DB für das Startup-Audit-Log.
        Schutz gegen versehentlich falsch gemountete oder leere DB (früherer
        Bug: falsche DB neu gekoppelt). Reine Lesung, keine Seiteneffekte."""
        try:
            realpath = os.path.realpath(str(self.db_path))
        except Exception:
            realpath = str(self.db_path)
        try:
            size = os.path.getsize(self.db_path)
        except OSError:
            size = 0
        videos = await self.fetch_val("SELECT COUNT(*) FROM videos") or 0
        subs = await self.fetch_val("SELECT COUNT(*) FROM subscriptions") or 0
        schema = await self.fetch_val("SELECT MAX(version) FROM schema_version") or 0
        return {
            "db_path": realpath,
            "size_bytes": size,
            "videos": videos,
            "subscriptions": subs,
            "schema_version": schema,
        }

    async def disconnect(self):
        for reader in (self.background, self.search):
            await reader.disconnect()
        if self._connection:
            await self._connection.close()
            self._connection = None
            logger.info("Datenbank getrennt")

    async def commit(self):
        """Expliziter Commit (für Batch-Operationen)."""
        if self._connection:
            await self._connection.commit()

    async def _init_schema(self):
        # 1. Tabellen erstellen (ohne Indexes auf neue Spalten)
        await self._connection.executescript(SCHEMA_SQL)

        # 2. Version prüfen
        cursor = await self._connection.execute(
            "SELECT MAX(version) FROM schema_version"
        )
        row = await cursor.fetchone()
        current_version = row[0] if row[0] else 0

        # 3. Migration v4: AI raus, neue Felder rein
        if current_version < 4:
            migrations = [
                "ALTER TABLE videos ADD COLUMN last_position INTEGER DEFAULT 0",
                "ALTER TABLE videos ADD COLUMN source TEXT DEFAULT 'youtube'",
                "ALTER TABLE videos ADD COLUMN source_url TEXT",
                "ALTER TABLE playlists ADD COLUMN source_url TEXT",
                "ALTER TABLE playlists ADD COLUMN video_count INTEGER DEFAULT 0",
                "ALTER TABLE subscriptions ADD COLUMN audio_only BOOLEAN DEFAULT 0",
            ]
            for sql in migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass
            await self._connection.execute("DELETE FROM settings WHERE category = 'ai'")

        # Migration v5: rss_entries + subscriptions erweitern
        if current_version < 5:
            v5_migrations = [
                "ALTER TABLE rss_entries ADD COLUMN duration INTEGER",
                "ALTER TABLE rss_entries ADD COLUMN views INTEGER",
                "ALTER TABLE rss_entries ADD COLUMN description TEXT",
                "ALTER TABLE subscriptions ADD COLUMN channel_description TEXT",
                "ALTER TABLE subscriptions ADD COLUMN subscriber_count INTEGER",
                "ALTER TABLE subscriptions ADD COLUMN last_scanned TEXT",
            ]
            for sql in v5_migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass

        # Migration v6: video_type, keywords, banner, shorts/live counts, tags
        if current_version < 6:
            v6_migrations = [
                "ALTER TABLE rss_entries ADD COLUMN video_type TEXT DEFAULT 'video'",
                "ALTER TABLE rss_entries ADD COLUMN keywords TEXT DEFAULT '[]'",
                "ALTER TABLE subscriptions ADD COLUMN banner_url TEXT",
                "ALTER TABLE subscriptions ADD COLUMN shorts_count INTEGER DEFAULT 0",
                "ALTER TABLE subscriptions ADD COLUMN live_count INTEGER DEFAULT 0",
                "ALTER TABLE subscriptions ADD COLUMN channel_tags TEXT DEFAULT '[]'",
            ]
            for sql in v6_migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass

        # Migration v7: video_type in videos-Tabelle + Backfill aus rss_entries
        if current_version < 7:
            v7_migrations = [
                "ALTER TABLE videos ADD COLUMN video_type TEXT DEFAULT 'video'",
                """UPDATE videos SET video_type = (
                    SELECT COALESCE(r.video_type, 'video')
                    FROM rss_entries r
                    WHERE r.video_id = videos.id
                    LIMIT 1
                ) WHERE EXISTS (
                    SELECT 1 FROM rss_entries r WHERE r.video_id = videos.id
                )""",
            ]
            for sql in v7_migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass

        # Migration v8: feed_status statt dismissed, background refresh
        if current_version < 8:
            v8_migrations = [
                # Neue Spalte feed_status (active/later/archived/dismissed)
                "ALTER TABLE rss_entries ADD COLUMN feed_status TEXT DEFAULT 'active'",
                # Bestehende dismissed=1 migrieren
                "UPDATE rss_entries SET feed_status = 'dismissed' WHERE dismissed = 1",
                # Bestehende dismissed=0 als active
                "UPDATE rss_entries SET feed_status = 'active' WHERE dismissed = 0 OR dismissed IS NULL",
                # max_age_days von 7 auf 30 erhoehen (mehr Videos im Feed)
                "UPDATE settings SET value = '90' WHERE key = 'rss.max_age_days' AND value = '7'",
            ]
            for sql in v8_migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass

        # Migration v9: Download-Queue Auto-Retry
        if current_version < 9:
            v9_migrations = [
                "ALTER TABLE download_queue ADD COLUMN retry_count INTEGER DEFAULT 0",
                "ALTER TABLE download_queue ADD COLUMN retry_after TEXT",
                "ALTER TABLE download_queue ADD COLUMN max_retries INTEGER DEFAULT 3",
            ]
            for sql in v9_migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass

        # Migration v10: max_age_days auf 90 erhoehen + Rescan aller Kanaele
        if current_version < 10:
            v10_migrations = [
                "UPDATE settings SET value = '90' WHERE key = 'rss.max_age_days'",
                # Alle Kanaele als 'nie gecheckt' markieren → Rescan mit neuem max_age
                "UPDATE subscriptions SET last_checked = NULL WHERE enabled = 1",
            ]
            for sql in v10_migrations:
                try:
                    await self._connection.execute(sql)
                except Exception:
                    pass

        # Migration v11: check_interval Reset (Bug: wurde bei Fehler verdoppelt, nie zurueckgesetzt)
        if current_version < 11:
            v11_migrations = [
                # Alle aufgeblähten Intervalle auf den rss.interval-Wert zurücksetzen
                """UPDATE subscriptions SET check_interval = COALESCE(
                     (SELECT CAST(value AS INTEGER) FROM settings WHERE key = 'rss.interval'),
                     1800
                   ) WHERE check_interval > 3600 AND error_count = 0""",
                # Fehler-Kanäle: Intervall proportional zum Error-Count, max 24h
                """UPDATE subscriptions SET check_interval = MIN(
                     COALESCE((SELECT CAST(value AS INTEGER) FROM settings WHERE key = 'rss.interval'), 1800)
                     * (1 + error_count),
                     86400
                   ) WHERE error_count > 0""",
            ]
            for sql in v11_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v11: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v11 Fehler: {e}")

        # Migration v12: import_path Spalte fuer eigene Videos
        if current_version < 12:
            v12_migrations = [
                "ALTER TABLE videos ADD COLUMN import_path TEXT",
                # Bestehende lokale Videos: import_path = file_path
                "UPDATE videos SET import_path = file_path WHERE source = 'local'",
            ]
            for sql in v12_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v12: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v12 Fehler: {e}")

        # Migration v13: ad_markers um source/category/sb_uuid erweitern
        if current_version < 13:
            v13_migrations = [
                "ALTER TABLE ad_markers ADD COLUMN source TEXT DEFAULT 'manual'",
                "ALTER TABLE ad_markers ADD COLUMN category TEXT",
                "ALTER TABLE ad_markers ADD COLUMN sb_uuid TEXT",
                "ALTER TABLE ad_markers ADD COLUMN votes INTEGER",
            ]
            for sql in v13_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v13: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v13 Fehler: {e}")

        # Migration v14: channel_playlists Tabelle
        if current_version < 14:
            v14_migrations = [
                """CREATE TABLE IF NOT EXISTS channel_playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT NOT NULL,
                    playlist_id TEXT NOT NULL UNIQUE,
                    title TEXT,
                    description TEXT,
                    thumbnail_url TEXT,
                    video_count INTEGER DEFAULT 0,
                    video_ids TEXT DEFAULT '[]',
                    fetched_at TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (channel_id) REFERENCES subscriptions(channel_id) ON DELETE CASCADE
                )""",
                "CREATE INDEX IF NOT EXISTS idx_channel_playlists_channel ON channel_playlists(channel_id)",
            ]
            for sql in v14_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v14: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v14 Fehler: {e}")

        if current_version < 15:
            v15_migrations = [
                """CREATE TABLE IF NOT EXISTS video_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id TEXT NOT NULL,
                    linked_video_id TEXT NOT NULL,
                    source_url TEXT,
                    created_at TEXT DEFAULT (datetime('now')),
                    UNIQUE(video_id, linked_video_id)
                )""",
                "CREATE INDEX IF NOT EXISTS idx_video_links_video ON video_links(video_id)",
                "CREATE INDEX IF NOT EXISTS idx_video_links_linked ON video_links(linked_video_id)",
            ]
            for sql in v15_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v15: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v15 Fehler: {e}")

        # Migration v16: Like/Dislike-Daten + API-Endpoints-Registry
        if current_version < 16:
            v16_migrations = [
                "ALTER TABLE videos ADD COLUMN dislike_count INTEGER",
                "ALTER TABLE videos ADD COLUMN like_ratio REAL",
                "ALTER TABLE videos ADD COLUMN likes_fetched_at TEXT",
                """CREATE TABLE IF NOT EXISTS api_endpoints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    label TEXT NOT NULL,
                    url TEXT NOT NULL,
                    category TEXT DEFAULT 'external',
                    enabled BOOLEAN DEFAULT 1,
                    test_path TEXT,
                    description TEXT,
                    last_tested TEXT,
                    last_status TEXT,
                    sort_order INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT (datetime('now'))
                )""",
            ]
            for sql in v16_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v16: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v16 Fehler: {e}")

            # Standard-Endpunkte einfügen
            default_endpoints = [
                ("ryd_api", "Return YouTube Dislike", "https://returnyoutubedislikeapi.com", "external", "/votes?videoId=dQw4w9WgXcQ", "Like/Dislike-Daten für Videos", 1),
                ("backend_api", "TubeVault Backend", "http://localhost:8031", "internal", "/api/system/health", "Eigenes Backend (FastAPI)", 0),
                ("youtube_rss", "YouTube RSS", "https://www.youtube.com", "external", "/feeds/videos.xml?channel_id=UC_x5XG1OV2P6uZZ5FSM9Ttw", "YouTube RSS-Feeds für Abos", 2),
                ("lrclib_api", "LRCLIB", "https://lrclib.net/api", "external", "/search?q=test", "Lyrics-Datenbank (Synced + Plain)", 3),
                ("sponsorblock_api", "SponsorBlock", "https://sponsor.ajay.app", "external", "/api/skipSegments?videoID=dQw4w9WgXcQ&categories=[%22sponsor%22]", "Werbung/Sponsor-Segmente in Videos", 4),
                ("youtube_thumbs", "YouTube Thumbnails", "https://i.ytimg.com", "external", "/vi/dQw4w9WgXcQ/hqdefault.jpg", "Video-Vorschaubilder von YouTube", 5),
            ]
            for name, label, url, cat, test, desc, sort in default_endpoints:
                try:
                    await self._connection.execute(
                        "INSERT OR IGNORE INTO api_endpoints (name, label, url, category, test_path, description, sort_order) VALUES (?,?,?,?,?,?,?)",
                        (name, label, url, cat, test, desc, sort)
                    )
                except Exception:
                    pass

        # Migration v17: is_archived Flag + Kategorie-Hierarchie entfernen
        if current_version < 17:
            v17_migrations = [
                "ALTER TABLE videos ADD COLUMN is_archived INTEGER DEFAULT 0",
            ]
            for sql in v17_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v17: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v17 Fehler: {e}")

        # Migration v18: Batch-Queue für Schleich-Downloads
        if current_version < 18:
            v18_migrations = [
                """CREATE TABLE IF NOT EXISTS batch_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT,
                    channel_name TEXT,
                    thumbnail_url TEXT,
                    duration INTEGER,
                    source_playlist TEXT,
                    source_playlist_title TEXT,
                    status TEXT DEFAULT 'waiting',
                    added_at TEXT DEFAULT (datetime('now')),
                    started_at TEXT,
                    completed_at TEXT,
                    removed_at TEXT,
                    removal_reason TEXT,
                    error_message TEXT,
                    batch_group INTEGER
                )""",
            ]
            for sql in v18_migrations:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v18: batch_queue OK")
                except Exception as e:
                    logger.warning(f"Migration v18 Fehler: {e}")

        # Migration v19: AI-Thumbnail-Analyse Spalten
        if current_version < 19:
            for sql in [
                "ALTER TABLE videos ADD COLUMN ai_analysis TEXT DEFAULT NULL",
                "ALTER TABLE videos ADD COLUMN ai_analyzed_at TEXT DEFAULT NULL",
                "ALTER TABLE rss_entries ADD COLUMN ai_analysis TEXT DEFAULT NULL",
            ]:
                try:
                    await self._connection.execute(sql)
                    logger.info(f"Migration v19: {sql[:60]}… OK")
                except Exception as e:
                    logger.warning(f"Migration v19 Fehler: {e}")

        # Migration v20: download_queue Tabelle entfernen (ersetzt durch jobs)
        if current_version < 20:
            try:
                await self._connection.execute("DROP TABLE IF EXISTS download_queue")
                logger.info("Migration v20: download_queue Tabelle entfernt (→ jobs)")
            except Exception as e:
                logger.warning(f"Migration v20 Fehler: {e}")

        if current_version < 21:
            try:
                from app.utils.tag_utils import sanitize_tags_json
                # Videos: tags bereinigen
                rows = await self._connection.execute_fetchall(
                    "SELECT id, tags FROM videos WHERE tags IS NOT NULL AND tags != '[]'"
                )
                cleaned_v = 0
                for row in rows:
                    old = row[1]
                    new = sanitize_tags_json(old)
                    if old != new:
                        await self._connection.execute(
                            "UPDATE videos SET tags = ? WHERE id = ?", (new, row[0]))
                        cleaned_v += 1
                # Subscriptions: channel_tags bereinigen
                rows2 = await self._connection.execute_fetchall(
                    "SELECT id, channel_tags FROM subscriptions WHERE channel_tags IS NOT NULL AND channel_tags != '[]'"
                )
                cleaned_s = 0
                for row in rows2:
                    old = row[1]
                    new = sanitize_tags_json(old)
                    if old != new:
                        await self._connection.execute(
                            "UPDATE subscriptions SET channel_tags = ? WHERE id = ?", (new, row[0]))
                        cleaned_s += 1
                # rss_entries: keywords bereinigen
                rows3 = await self._connection.execute_fetchall(
                    "SELECT id, keywords FROM rss_entries WHERE keywords IS NOT NULL AND keywords != '[]'"
                )
                cleaned_r = 0
                for row in rows3:
                    old = row[1]
                    new = sanitize_tags_json(old)
                    if old != new:
                        await self._connection.execute(
                            "UPDATE rss_entries SET keywords = ? WHERE id = ?", (new, row[0]))
                        cleaned_r += 1
                logger.info(f"Migration v21: Tags bereinigt – {cleaned_v} Videos, {cleaned_s} Subs, {cleaned_r} RSS")
            except Exception as e:
                logger.warning(f"Migration v21 Fehler: {e}")

        if current_version < 22:
            # v22: Musik/Lyrics-Spalten
            for col, typedef in [
                ("is_music", "INTEGER"),
                ("music_artist", "TEXT"),
                ("music_title", "TEXT"),
                ("music_album", "TEXT"),
                ("has_lyrics", "INTEGER DEFAULT 0"),
                ("lyrics_source", "TEXT"),
                ("lrclib_id", "INTEGER"),
            ]:
                try:
                    await self._connection.execute(f"ALTER TABLE videos ADD COLUMN {col} {typedef}")
                except Exception:
                    pass  # Spalte existiert bereits
            logger.info("Migration v22: Musik/Lyrics-Spalten hinzugefügt")

        if current_version < 23:
            try:
                await self._connection.execute("ALTER TABLE videos ADD COLUMN lrclib_id INTEGER")
            except Exception:
                pass  # Spalte existiert bereits
            logger.info("Migration v23: lrclib_id Spalte hinzugefügt")

        if current_version < 24:
            # Playlists: Kanal-Verknüpfung + Sichtbarkeit
            for col, typedef in [
                ("channel_id", "TEXT"),
                ("visibility", "TEXT DEFAULT 'global'"),
            ]:
                try:
                    await self._connection.execute(f"ALTER TABLE playlists ADD COLUMN {col} {typedef}")
                except Exception:
                    pass
            # Bestehende YouTube-Imports verknüpfen
            try:
                await self._connection.execute("""
                    UPDATE playlists SET channel_id = (
                        SELECT cp.channel_id FROM channel_playlists cp
                        WHERE cp.playlist_id = playlists.source_id
                    ) WHERE source = 'youtube' AND source_id IS NOT NULL AND channel_id IS NULL
                """)
            except Exception:
                pass
            logger.info("Migration v24: Playlists channel_id + visibility")

        if current_version < 25:
            # Fix: Backend-URL 8021 → 8031
            try:
                await self._connection.execute(
                    "UPDATE api_endpoints SET url = 'http://localhost:8031' WHERE name = 'backend_api' AND url = 'http://localhost:8021'"
                )
            except Exception:
                pass
            # Neue Service-Endpoints hinzufügen
            new_eps = [
                ("lrclib_api", "LRCLIB", "https://lrclib.net/api", "external", "/search?q=test", "Lyrics-Datenbank (Synced + Plain)", 3),
                ("sponsorblock_api", "SponsorBlock", "https://sponsor.ajay.app", "external", "/api/skipSegments?videoID=dQw4w9WgXcQ&categories=[%22sponsor%22]", "Werbung/Sponsor-Segmente in Videos", 4),
                ("youtube_thumbs", "YouTube Thumbnails", "https://i.ytimg.com", "external", "/vi/dQw4w9WgXcQ/hqdefault.jpg", "Video-Vorschaubilder von YouTube", 5),
            ]
            for name, label, url, cat, test, desc, sort in new_eps:
                try:
                    await self._connection.execute(
                        "INSERT OR IGNORE INTO api_endpoints (name, label, url, category, test_path, description, sort_order) VALUES (?,?,?,?,?,?,?)",
                        (name, label, url, cat, test, desc, sort)
                    )
                except Exception:
                    pass
            logger.info("Migration v25: API-Endpoints Cleanup + neue Services")

        # Migration v26: Enrichment-Log (Auto-Anreicherung Tracking)
        if current_version < 26:
            try:
                await self._connection.executescript("""
                    CREATE TABLE IF NOT EXISTS enrichment_log (
                        video_id TEXT NOT NULL,
                        type TEXT NOT NULL,
                        attempted_at TEXT NOT NULL DEFAULT (datetime('now')),
                        success INTEGER DEFAULT 0,
                        result_count INTEGER DEFAULT 0,
                        error TEXT,
                        PRIMARY KEY (video_id, type)
                    );
                """)
                logger.info("Migration v26: enrichment_log Tabelle erstellt")
            except Exception as e:
                logger.warning(f"Migration v26 Fehler: {e}")

        if current_version < 28:
            try:
                # Drip-Feed Spalten
                for col, default in [
                    ("drip_enabled", "0"), ("drip_count", "3"),
                    ("drip_auto_archive", "0"), ("drip_next_run", "NULL"),
                    ("drip_completed_at", "NULL"), ("suggest_exclude", "0"),
                ]:
                    try:
                        await self._connection.execute(
                            f"ALTER TABLE subscriptions ADD COLUMN {col} {'TEXT' if 'run' in col or 'completed' in col else 'INTEGER'} DEFAULT {default}"
                        )
                    except Exception:
                        pass

                # Video suggest_override
                try:
                    await self._connection.execute(
                        "ALTER TABLE videos ADD COLUMN suggest_override TEXT DEFAULT NULL"
                    )
                except Exception:
                    pass

                await self._connection.commit()
                logger.info("Migration v28: drip-feed + suggest-exclude Spalten")
            except Exception as e:
                logger.warning(f"Migration v28 Fehler: {e}")

        if current_version < 30:
            # Tag-Bereinigung: Kaputte Tags aus YouTube-Titeln reparieren
            import json as _json
            from app.utils.tag_utils import sanitize_tags
            rows = await self._connection.execute_fetchall(
                "SELECT id, tags FROM videos WHERE tags IS NOT NULL AND tags != '[]'"
            )
            cleaned = 0
            for row in rows:
                try:
                    tags = _json.loads(row[1]) if isinstance(row[1], str) else row[1]
                    if not isinstance(tags, list):
                        continue
                    sanitized = sanitize_tags(tags)
                    if sanitized != tags:
                        await self._connection.execute(
                            "UPDATE videos SET tags = ? WHERE id = ?",
                            (_json.dumps(sanitized, ensure_ascii=False), row[0])
                        )
                        cleaned += 1
                except Exception:
                    pass
            await self._connection.commit()
            logger.info(f"Migration v30: {cleaned} Videos mit bereinigten Tags")

            # FTS5 Volltextsuche
            await self._connection.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS videos_fts USING fts5(
                    id UNINDEXED, title, channel_name, description, tags, notes,
                    content='videos', content_rowid='rowid',
                    tokenize='unicode61 remove_diacritics 2'
                )
            """)
            # FTS5 initial befüllen
            await self._connection.execute("""
                INSERT OR REPLACE INTO videos_fts(rowid, id, title, channel_name, description, tags, notes)
                SELECT rowid, id, COALESCE(title,''), COALESCE(channel_name,''),
                       COALESCE(description,''), COALESCE(tags,''), COALESCE(notes,'')
                FROM videos WHERE status = 'ready'
            """)
            await self._connection.commit()
            fts_count = await self._connection.execute_fetchall("SELECT COUNT(*) FROM videos_fts")
            logger.info(f"Migration v30: FTS5 Index erstellt ({fts_count[0][0]} Einträge)")

            # Dead Settings entfernen
            dead_settings = [
                'archive.scan_interval', 'archive.auto_scan',
                'archive.scan_patterns', 'archive.extract_id_from_filename',
                'rss.batch_size'
            ]
            for key in dead_settings:
                await self._connection.execute(
                    "DELETE FROM settings WHERE key = ?", (key,)
                )
            await self._connection.commit()
            logger.info(f"Migration v30: {len(dead_settings)} tote Settings entfernt")

        # v32: Suchindex mit eigener, stabiler Dokumentnummer und Triggern.
        # Ersetzt den an videos.rowid gebundenen Altindex (siehe search_index).
        from app.services import search_index
        # v54: Liedtexte im Index (neue Spalte) - der Index wird einmal neu aufgebaut
        await search_index.install_schema(self._connection, rebuild=current_version < 54)
        if current_version < 54:
            await self._connection.commit()
            logger.info("Migration v32/v54: Suchindex neu angelegt, Videos werden nachgezogen")

        # v59: eigener Schlagwort-Index (video_tags): genaue Suche nach Schlagwörtern
        # mit Umlauten und fremden Schriften; der Bestand wird im Hintergrund aufgenommen
        from app.services import video_tags
        await video_tags.install_schema(self._connection, backfill=current_version < 59)
        # v60: derselbe Index für die Schlagwörter des Feeds (feed_keywords)
        from app.services import feed_keywords
        await feed_keywords.INDEX.install_schema(self._connection, backfill=current_version < 60)

        # v33: Kanalname am Video per Trigger erzwingen, Bestand auffüllen
        # (siehe channel_identity). Füllt nur Leeres, überschreibt nichts.
        from app.services import channel_identity
        repaired = await channel_identity.install(
            self._connection, repair=current_version < 33)
        if current_version < 33:
            await self._connection.commit()
            logger.info(f"Migration v33: Kanal-Zuordnung, {repaired} Videos ergänzt")

        if current_version < 34:
            # Kanal-Qualität: leer bedeutet ab jetzt "Standard aus den
            # Einstellungen". Kanäle, deren Wert heute beiden Standards gleicht,
            # verhalten sich unverändert, folgen künftig aber einer geänderten
            # Einstellung. Abweichend gesetzte Kanäle behalten ihren Wert.
            await self._connection.execute(
                """UPDATE subscriptions SET download_quality = NULL
                   WHERE download_quality = (SELECT value FROM settings WHERE key = 'rss.auto_quality')
                     AND download_quality = (SELECT value FROM settings WHERE key = 'download.quality')""")
            await self._connection.commit()
            logger.info("Migration v34: wirkungslose Einstellungen entfernt, Kanal-Qualität erbt Standard")

        if current_version < 35:
            # Sprache der Original-Tonspur (z.B. 'en', 'de'); leer = unbekannt
            try:
                await self._connection.execute("ALTER TABLE videos ADD COLUMN language TEXT")
            except Exception as e:
                if "duplicate column" not in str(e).lower():
                    raise
            await self._connection.commit()
            logger.info("Migration v35: videos.language")

        if current_version < 40:
            # Auto-Download: am Tageslimit vorgemerkte Videos (werden nachgeholt)
            try:
                await self._connection.execute(
                    "ALTER TABLE rss_entries ADD COLUMN auto_pending INTEGER DEFAULT 0")
            except Exception as e:
                if "duplicate column" not in str(e).lower():
                    raise
            await self._connection.commit()
            logger.info("Migration v40: rss_entries.auto_pending")

        # Einstellungen ohne Wirkung entfernen (siehe settings_schema) - bei
        # jedem Start, damit auch später gestrichene verschwinden.
        for key in _REMOVED_SETTING_KEYS:
            await self._connection.execute("DELETE FROM settings WHERE key = ?", (key,))

        if current_version < 39:
            # Der Selbsttest des Backends zeigte auf eine Adresse, die es nicht
            # gibt, und stand deshalb dauerhaft auf Fehler.
            await self._connection.execute(
                "UPDATE api_endpoints SET test_path = '/api/system/health', last_status = NULL "
                "WHERE name = 'backend_api' AND test_path = '/api/system/info'")
            await self._connection.commit()

        if current_version < 38:
            # "Shorts im Feed ausblenden" wird zu "Shorts ausschliessen" (überall)
            await self._connection.execute(
                """INSERT OR REPLACE INTO settings (key, value, description, category)
                   SELECT 'shorts.exclude', value, 'Shorts ausschliessen', 'feed'
                   FROM settings WHERE key = 'feed.hide_shorts'""")
            await self._connection.execute("DELETE FROM settings WHERE key = 'feed.hide_shorts'")
            await self._connection.commit()

        if current_version < 37:
            # Geprüft-Kennzeichen für den Video-Typ (siehe video_classifier):
            # 0 = ungeprüft, 1 = von der Quelle bestätigt, 2 = vom Nutzer gesetzt.
            # Der Bestand gilt als ungeprüft und wird im Hintergrund nachgeholt.
            for table in ("videos", "rss_entries"):
                try:
                    await self._connection.execute(
                        f"ALTER TABLE {table} ADD COLUMN type_verified INTEGER DEFAULT 0")
                except Exception as e:
                    if "duplicate column" not in str(e).lower():
                        raise
            await self._connection.commit()
            logger.info("Migration v37: Typ-Prüfung (type_verified)")

        # Short-Regel (braucht type_verified, deshalb nach v37): Stichtag und Kanal-Ausnahmen (Trigger bei jedem Start
        # sicherstellen; den Bestand richtet die Regel beim ersten Mal)
        from app.services import video_classifier as _video_classifier
        await _video_classifier.install_rules(self._connection)
        # Angaben der Videodateien für die abspielbare Fassung je Gerät (HELF-242)
        from app.services import playback_media as _playback_media
        await _playback_media.install_schema(self._connection)
        if current_version < 41:
            logger.info("Migration v41: Short-Regel (Stichtag 14.09.2020, Kanal-Ausnahmen)")

        # Bedeutungssuche (optionale Erweiterung): Vektoren und Warteliste
        from app.services import semantic_index, transcripts
        await transcripts.install_schema(self._connection)   # vor den Vektoren (Trigger)
        await semantic_index.install_schema(self._connection)

        # v52: Kategorien mit Regeln (Kanal, Schlagwort, inhaltlich wie); braucht
        # die Vektoren (Trigger). Bisherige Zuordnungen bleiben und gelten als von Hand.
        from app.services import category_rules, category_topics
        added = await category_rules.install_schema(self._connection)
        await category_topics.install_schema(self._connection)
        if added:
            logger.info(f"Migration v52: Kategorie-Zuordnung um {', '.join(added)} ergänzt, Bestand gilt als von Hand")

        # v42: Werbestellen - Abgleich mit dem Dienst, Transkripte ohne Werbung
        from app.services import ad_segments
        await ad_segments.install_schema(self._connection, backfill=current_version < 42)

        # Eigene Videos: eingelesene Ordner und der Stand jeder Datei.
        # v46: Tabellen des alten Einlese-Assistenten (v27/v29) entfallen
        from app.services import own_scan
        await own_scan.install_schema(self._connection)
        if current_version < 46:
            await self._connection.executescript(
                "DROP TABLE IF EXISTS scan_staging; DROP TABLE IF EXISTS scan_sessions;")
            await self._connection.commit()
            logger.info("Migration v46: alter Einlese-Assistent entfernt")

        # v47: Musik nur noch eindeutig automatisch, sonst von Hand (music_flag).
        # Nutzerentscheidung 15.10.2026: Bestand zurück auf "keine Musik".
        from app.services import (audio_export, audiobook_flag, audiobooks, deleted_videos, meta_sidecar, music_exclusions,
                                  music_files, music_flag, music_video_hiding, semantic_items)
        await music_files.install_schema(self._connection)
        await music_exclusions.install_schema(self._connection)    # ausgeschlossene Alben (16.10.2026)
        await music_video_hiding.install_schema(self._connection)  # abgewählte Videos der Musik (19.10.2026)
        from app.services import playlist_items
        await playlist_items.install_schema(self._connection)      # Dateien der Sammlung in Wiedergabelisten
        await audiobooks.install_schema(self._connection)
        await audiobook_flag.install_schema(self._connection)
        # v51: Hörbücher und Hörspiele unter den Videos einmal erkennen (Titel, Schlagwörter)
        if current_version < 51:
            found = await audiobook_flag.backfill(self._connection)
            logger.info(f"Migration v51: {found} Videos als Hörbuch oder Hörspiel erkannt")
        await semantic_items.install_schema(self._connection)
        await deleted_videos.install_schema(self._connection)
        from app.services import auto_scan
        await auto_scan.install_schema(self._connection)
        await meta_sidecar.install_schema(self._connection)
        await music_flag.install_schema(self._connection)
        await audio_export.install_schema(self._connection)
        try:
            await self._connection.execute("ALTER TABLE videos ADD COLUMN music_source TEXT")
        except Exception:
            pass  # Spalte existiert bereits
        # v48: Wiederholung - v47 übersah Videos ohne Beschreibung (NULL in der Regel)
        if current_version < 48:
            reset = await music_flag.reset_to_certain(self._connection)
            logger.info(f"Migration v47/v48: {reset} Videos nicht mehr als Musik, nur Eindeutiges bleibt")

        # v50: Vorübergehende Fehler (gedrosselt, Format fehlt) landeten wegen
        # "Video unavailable" im Text dauerhaft auf der Sperrliste (error_classifier).
        # Diese Fehlerzustände entfallen, die Videos sind wieder ladbar.
        if current_version < 50:
            cursor = await self._connection.execute(
                """DELETE FROM ignored_videos WHERE reason LIKE '%try again later%'
                   OR reason LIKE '%rate-limited%' OR reason LIKE '%format is not available%'""")
            await self._connection.commit()
            logger.info(f"Migration v50: {cursor.rowcount} nur vorübergehend gesperrte Videos wieder ladbar")

        # v49: Playlists laden ihre noch fehlenden Videos nach und nach (drip)
        for column in ("drip_enabled INTEGER DEFAULT 0", "drip_count INTEGER DEFAULT 3",
                       "drip_next_run TEXT", "drip_completed_at TEXT"):
            try:
                await self._connection.execute(f"ALTER TABLE playlists ADD COLUMN {column}")
            except Exception:
                pass  # Spalte existiert bereits

        # v43: Prüftakt nach dem Alter des neuesten Videos (rss_service.interval_for).
        # Nutzerentscheidung 15.10.2026: Grundtakt 2x täglich, höchstens 30 Tage.
        # Nur die alten Standardwerte werden ersetzt, eigene Werte bleiben.
        if current_version < 43:
            await self._connection.executescript("""
                UPDATE settings SET value = '43200' WHERE key = 'rss.interval' AND value = '1800';
                UPDATE settings SET value = '2592000' WHERE key = 'rss.max_interval' AND value = '86400';
                UPDATE subscriptions SET check_interval = MIN(
                    MAX(COALESCE(CAST((julianday('now') - julianday(last_video_date)) * 86400 / 4 AS INTEGER), 0),
                        COALESCE((SELECT CAST(value AS INTEGER) FROM settings WHERE key = 'rss.interval'), 43200)),
                    COALESCE((SELECT CAST(value AS INTEGER) FROM settings WHERE key = 'rss.max_interval'), 2592000))
                WHERE COALESCE(error_count, 0) = 0;
            """)
            await self._connection.commit()
            logger.info("Migration v43: Prüftakt nach dem Alter des neuesten Videos")

        # v44: Kanäle mit der früher fest eingetragenen Qualität 720p, die der
        # Nutzer nie sehen konnte (Auswahl nur bei Auto-Download), folgen
        # wieder der Standard-Qualität aus den Einstellungen
        if current_version < 44:
            await self._connection.execute(
                """UPDATE subscriptions SET download_quality = NULL
                   WHERE download_quality = '720p' AND COALESCE(auto_download, 0) = 0""")
            await self._connection.commit()
            logger.info("Migration v44: Kanalqualität ohne eigene Wahl folgt dem Standard")

        # v45: "ohne Grenze" heißt jetzt 0. Werte jenseits der Grenzen standen
        # für "alles" (z.B. 9000 Tage, 5000000 Downloads am Tag) und wurden in
        # der Oberfläche abgeschnitten angezeigt
        if current_version < 45:
            await self._connection.executescript("""
                UPDATE settings SET value = '0' WHERE key = 'rss.max_age_days' AND CAST(value AS INTEGER) > 3650;
                UPDATE settings SET value = '0' WHERE key = 'rss.auto_dl_daily_limit' AND CAST(value AS INTEGER) > 1000;
            """)
            await self._connection.commit()
            logger.info("Migration v45: Videoalter und Tageslimit 'ohne Grenze' als 0")

        # v53: Sprache als durchgängiger Aspekt (language_assign): Herkunft je
        # Video, Sprache je Feed-Eintrag, abgeleitete Kanalsprache. Vorhandene
        # Angaben gelten als Angabe beim Laden; den Rest zieht der Hintergrundlauf nach.
        from app.services import language_assign
        adopted = await language_assign.install_schema(self._connection, adopt_existing=current_version < 53)
        if current_version < 53:
            logger.info(f"Migration v53: Sprache je Video, Feed-Eintrag und Kanal, {adopted} Angaben übernommen")

        # v54: Suche über alles (services/search): Volltext über Kapitel und Feed,
        # gemerkte Suchen; Transkripte merken sich, ob sie eingelesen wurden
        from app.services.search import index as search_extra_index, saved as saved_searches
        await search_extra_index.install_schema(self._connection, build=current_version < 54)
        # v61: Schlagwörter des Feeds entschlüsselt im Volltext (vorher rohes JSON mit \u-Umschreibung)
        if 54 <= current_version < 61:
            started = time.monotonic()
            rewritten = await search_extra_index.reindex_feed_keywords(self._connection)
            logger.info(f"Migration v61: {rewritten} Feed-Einträge mit Schlagwörtern im Volltext neu geschrieben "
                        f"({time.monotonic() - started:.1f} s)")
        await saved_searches.install_schema(self._connection)
        if current_version < 54:
            logger.info("Migration v54: Kapitel und Feed durchsuchbar, gemerkte Suchen")

        # v55: Bedeutungssuche zweistufig (vector_store): Binärschlüssel zu jedem
        # gespeicherten Vektor der Abschnitte und übrigen Arten nachtragen
        if current_version < 55:
            from app.services import semantic_index
            chunks = await semantic_index.fill_codes(self._connection, "chunk_embeddings", "seq")
            items = await semantic_index.fill_codes(self._connection, "item_embeddings", "rowid")
            logger.info(f"Migration v55: Binärschlüssel für {chunks} Abschnitte und {items} weitere Vektoren")

        # v56: Geräuschmarken der Quelle ("[Musik]") aus dem Gesagten entfernen
        if current_version < 56:
            from app.services import transcripts as transcript_service
            cleaned = await transcript_service.remove_annotations(self._connection)
            logger.info(f"Migration v56: Geräuschmarken aus {cleaned} Abschnitten entfernt, Volltext neu")

        # v57: Inhalte als Datei (content_files) - alle geladenen Videos für ihre
        # Begleitdatei vormerken; fehlende werden im Hintergrund geschrieben,
        # vorhandene und unveränderte bleiben unberührt. Beschreibungen und
        # Kapitel ohne Datei findet content_files selbst.
        if current_version < 57:
            from app.services import meta_sidecar
            await meta_sidecar.install_schema(self._connection)
            cursor = await self._connection.execute(
                "INSERT OR IGNORE INTO sidecar_stale (video_id) SELECT id FROM videos WHERE status = 'ready'")
            await self._connection.commit()
            logger.info(f"Migration v57: {cursor.rowcount} Videos für ihre Begleitdatei vorgemerkt")

        # v58: Beschreibung nur noch als Datei (text_export.write_description).
        # Die Auslöser für Suchindex und Bedeutungssuche lauschen nicht mehr auf
        # die Spalte - sonst setzte ihr Leeren (content_files) alle Videos auf die
        # Wartelisten; Dateiänderungen melden sich selbst. "Eindeutig Musik"
        # wird als Merkmal festgehalten, solange die Beschreibung noch dort steht.
        if current_version < 58:
            from app.services import music_flag, search_index, semantic_index
            await self._connection.executescript(
                "DROP TRIGGER IF EXISTS trg_search_dirty_update; DROP TRIGGER IF EXISTS trg_semantic_dirty_update;")
            await self._connection.executescript(search_index.UPDATE_TRIGGER_SQL + semantic_index.UPDATE_TRIGGER_SQL)
            try:
                await self._connection.execute("ALTER TABLE videos ADD COLUMN music_certain INTEGER DEFAULT 0")
            except Exception:
                pass  # Spalte existiert bereits
            cursor = await self._connection.execute(
                f"UPDATE videos SET music_certain = 1 WHERE {music_flag.CERTAIN_SQL}")
            await self._connection.commit()
            logger.info(f"Migration v58: Auslöser ohne Beschreibung, {cursor.rowcount} Videos eindeutig Musik")

        # v36: zusätzliche Tonspuren und Warteliste der Nachvertonung
        from app.services import audio_tracks, dubbing
        await self._connection.executescript(audio_tracks.SCHEMA_SQL)
        await dubbing.install_schema(self._connection)

        # Feed: letzter Besuch und der letzte rücknehmbare Vorgang
        from app.services import feed_list, feed_visit
        await feed_visit.install_schema(self._connection)
        await self._connection.executescript(feed_list.SCHEMA_SQL)

        # 4. Indexes NACH Migration (braucht source-Spalte)
        await self._connection.executescript(INDEXES_SQL)

        if current_version < SCHEMA_VERSION:
            await self._connection.execute(
                "INSERT OR REPLACE INTO schema_version (version) VALUES (?)",
                (SCHEMA_VERSION,)
            )

        for key, value, desc, cat in DEFAULT_SETTINGS:
            await self._connection.execute(
                """INSERT OR IGNORE INTO settings (key, value, description, category)
                   VALUES (?, ?, ?, ?)""",
                (key, value, desc, cat)
            )

        await self._connection.commit()
        logger.info(f"Schema v{SCHEMA_VERSION} initialisiert")

    async def execute(self, sql: str, params=None):
        cursor = await self.conn.execute(sql, params or ())
        await self.conn.commit()
        return cursor

    async def copy_to(self, target: Path) -> None:
        """Vollständige, in sich stimmige Kopie der laufenden Datenbank (VACUUM INTO) über eine eigene Verbindung:
        bei mehreren GB dauert das Minuten, und so lange laufen Lesen und Schreiben normal weiter."""
        def copy() -> None:
            with closing(sqlite3.connect(str(self.db_path), timeout=30)) as connection:
                connection.execute("VACUUM INTO ?", (str(target),))
        await asyncio.to_thread(copy)

    @property
    def generation(self) -> int:
        """Nummer der Verbindung; neu nach jedem Verbinden, also auch nach dem Zurückspielen einer Sicherung."""
        return self._generation

    async def data_version(self) -> tuple[int, int, int]:
        """Datenstand: ändert sich mit jeder Schreibung über diese Verbindung
        (total_changes), mit jeder einer anderen Verbindung (PRAGMA data_version)
        und mit jedem neuen Verbinden (Wiederherstellen). Gleicher Stand heißt
        gleicher Inhalt - für Zwischenergebnisse, die so lange gelten
        (shared_cache.for_version). Kostet zwei Abfragen ohne Tabellenzugriff."""
        changes = await self.fetch_val("SELECT total_changes()")
        others = await self.fetch_val("PRAGMA data_version")
        return self._generation, changes, others

    # ─── Suchindex (Delegation) ─────────────────────────────────────
    # Aufbau, Pflege und Abfrage liegen in app.services.search_index. Die
    # Methoden hier bleiben als bekannte Einstiegspunkte erhalten.

    async def fts_sync_video(self, video_id: str):
        """Ein Video sofort im Suchindex nachziehen."""
        from app.services import search_index
        await search_index.mark_dirty(video_id)
        await search_index.flush()


# Singleton
db = Database()
