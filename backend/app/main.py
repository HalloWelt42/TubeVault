"""
TubeVault Backend – Main Application v1.4.0
© HalloWelt42 – Private Nutzung

Selbstgehostetes Video-Vault & Streaming-System
FastAPI Backend mit yt-dlp, FFmpeg und SQLite
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import (
    VERSION, APP_NAME, HOST, PORT,
    CORS_ORIGINS, THUMBNAILS_DIR, SUBTITLES_DIR, AVATARS_DIR, DATA_DIR,
    ensure_directories,
)
from app.database import db
from app.services.download_service import download_service
from app.services.job_service import job_service
from app.services.rss_service import rss_service
from app.services.task_manager import task_manager
from app.services import video_classifier
from app.routers import (
    videos, downloads, player, favorites, categories, settings, system,
    jobs, subscriptions, playlists, chapters, search, exports, imports,
    ad_markers, own_collection, music, video_repair, backup, api_endpoints, cleanup, transcripts as transcripts_router,
    feed_router, channel_playlists, lyrics, blocked_channels, ignored_videos,
    cookies, restore, dubbing, collections as collections_router, remote, languages, ffmpeg_source,
)

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# httpx loggt jeden HTTP-Request (auch erwartbare 404s) → nur Warnungen zeigen
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def _backfill_banners():
    """Externe Banner-URLs beim Start lokal cachen."""
    import asyncio
    await asyncio.sleep(30)  # Warte bis System bereit
    try:
        import httpx
        from app.config import BANNERS_DIR
        BANNERS_DIR.mkdir(parents=True, exist_ok=True)
        rows = await db.fetch_all(
            "SELECT channel_id, banner_url FROM subscriptions "
            "WHERE banner_url IS NOT NULL AND banner_url NOT LIKE '/api/%'")
        cached = 0
        for row in rows:
            dest = BANNERS_DIR / f"{row['channel_id']}.jpg"
            if dest.exists() and dest.stat().st_size > 1000:
                await db.execute(
                    "UPDATE subscriptions SET banner_url = ? WHERE channel_id = ?",
                    (f"/api/subscriptions/banner/{row['channel_id']}", row["channel_id"]))
                cached += 1
                continue
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    resp = await client.get(row["banner_url"])
                    if resp.status_code == 200 and len(resp.content) > 1000:
                        dest.write_bytes(resp.content)
                        await db.execute(
                            "UPDATE subscriptions SET banner_url = ? WHERE channel_id = ?",
                            (f"/api/subscriptions/banner/{row['channel_id']}", row["channel_id"]))
                        cached += 1
            except Exception:
                pass
            await asyncio.sleep(1)
        if cached:
            logger.info(f"Banner-Backfill: {cached} Banner lokal gecacht")
    except Exception as e:
        logger.warning(f"Banner-Backfill Fehler: {e}")


async def _drip_cron_loop():
    """Alle 15 Minuten fällige Kanäle und Playlists nach und nach laden (drip)."""
    from app.services import drip
    await asyncio.sleep(120)  # 2 Min warten bis System bereit
    logger.info("[DRIP-CRON] Drip-Feed-Timer gestartet (alle 15 Min)")
    while True:
        try:
            await drip.run_due()
        except Exception as e:
            logger.error(f"[DRIP-CRON] Fehler: {e}", exc_info=True)
        await asyncio.sleep(900)  # 15 Minuten


async def _rss_cron_loop():
    """Interner RSS-Cron: Ruft alle 5 Min rss_service.tick() auf.
    Ersetzt externen System-Cron komplett."""
    await asyncio.sleep(60)  # 1 Min warten bis System bereit
    logger.info("[RSS-CRON] Interner RSS-Timer gestartet (alle 5 Min)")
    while True:
        try:
            result = await rss_service.tick(max_feeds=20)
            new = result.get("new_videos", 0)
            status = result.get("status", "?")
            if new > 0:
                from app.routers.jobs import activity_ws
                await activity_ws.broadcast({
                    "type": "feed_updated",
                    "new_videos": new,
                })
                logger.info(f"[RSS-CRON] {new} neue Videos gefunden")
            elif status not in ("idle", "disabled"):
                logger.debug(f"[RSS-CRON] Tick: {status}")
        except Exception as e:
            logger.error(f"[RSS-CRON] Fehler: {e}")
        await asyncio.sleep(300)  # 5 Minuten


async def _userdata_export_loop():
    """Täglicher Nutzerdaten-Export (JSONL + Rotation) – Teil der
    Meta-Redundanz: zusammen mit den info.json-Sidecars (texts/<id>/info.json)
    lässt sich die DB komplett offline wiederherstellen."""
    await asyncio.sleep(180)  # Systemstart abwarten
    while True:
        try:
            from app.services import userdata_export
            await userdata_export.export_userdata()
        except Exception as e:
            logger.error(f"[USERDATA-EXPORT] Fehler: {e}")
        await asyncio.sleep(86400)  # 24 h


async def _resume_interrupted_upgrades():
    """Altlast heilen: Früher setzte "neu laden" das Video auf 'upgrading' und
    löschte die Datei vorab. Scheiterte der Download, blieb das Video für immer
    unsichtbar. Solche Videos kehren in die Listen zurück; fehlt die Datei,
    wird der vom Nutzer gewünschte Download erneut eingereiht. Ist der Medienordner nicht erreichbar (NETZ-28),
    wird nichts eingereiht: Die Datei fehlt dann nicht wirklich."""
    from app.config import VIDEOS_DIR
    from app.services import missing_guard
    from app.utils.file_utils import is_media_file
    rows = await db.fetch_all(
        "SELECT id, file_path FROM videos WHERE status = 'upgrading'")
    reachable = bool(rows) and await asyncio.to_thread(missing_guard.root_reachable, VIDEOS_DIR)
    for row in rows:
        await db.execute("UPDATE videos SET status = 'ready' WHERE id = ?", (row["id"],))
        if not reachable or is_media_file(row["file_path"]):
            continue
        try:
            await download_service.add_to_queue(
                f"https://www.youtube.com/watch?v={row['id']}", force=True)
            logger.info(f"[STARTUP] {row['id']}: unterbrochenes Neu-Laden wieder eingereiht")
        except ValueError as e:
            logger.info(f"[STARTUP] {row['id']}: nicht neu eingereiht ({e})")


async def _ghost_check_bg():
    """Ghost-Bereinigung im Hintergrund (blockiert den Start NICHT).

    Die Datei-Existenzprüfung über alle 'ready'-Videos ist auf einer grossen
    USB-Platte zehntausende einzelne stat()-Aufrufe. Frueher lief das synchron
    im Lifespan-Startup und blockierte den Event-Loop minutenlang (der Server
    band den Port erst danach). Jetzt: einmal die Zeilen laden, die stat()-Schleife
    in einem Thread abarbeiten (Event-Loop bleibt frei), nur die tatsaechlichen
    Ghosts per DB-Update markieren.

    Markiert wird nur, wenn der Bestand erreichbar ist (ghost_videos, NETZ-28): Startet der Rechner vor dem
    Netzlaufwerk, bleibt jedes Video, wie es ist.
    """
    try:
        from app.services import ghost_videos
        result = await ghost_videos.beim_start()
        if result is None:
            return
        if result.blocked_reason:
            logger.warning(f"[STARTUP] Ghost-Prüfung ausgesetzt: {result.blocked_reason}")
        elif result.marked:
            logger.info(f"[STARTUP] {result.marked} Ghost-Einträge bereinigt (keine Datei)")
    except Exception as e:
        logger.warning(f"[STARTUP] Ghost-Check Fehler: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application Lifecycle: Startup und Shutdown."""
    # --- STARTUP ---
    logger.info(f"[START] {APP_NAME} v{VERSION} startet...")
    ensure_directories()
    await db.connect()
    # DB-Identitäts-Audit: macht im Log sofort sichtbar, WELCHE DB geladen wurde
    # (Schutz gegen früheren Bug: versehentlich falsche/leere DB gekoppelt).
    try:
        _audit = await db.audit_identity()
        logger.info(
            f"[DB-AUDIT] {_audit['db_path']} | {_audit['size_bytes'] // 1048576} MB | "
            f"videos={_audit['videos']} subs={_audit['subscriptions']} "
            f"schema=v{_audit['schema_version']}"
        )
        _min_raw = await db.fetch_val(
            "SELECT value FROM settings WHERE key='system.expected_min_videos'")
        _min = int(_min_raw) if _min_raw and str(_min_raw).isdigit() else 1000
        if _audit["videos"] < _min:
            logger.warning(
                f"[DB-AUDIT] WARNUNG: nur {_audit['videos']} Videos (< erwartetem "
                f"Minimum {_min}) – falsche oder leere DB gemountet? "
                f"Pfad: {_audit['db_path']}"
            )
    except Exception as e:
        logger.warning(f"[DB-AUDIT] Fehler beim Identitäts-Check: {e}")
    # Ghost-Einträge (Videos ohne Datei) asynchron im Hintergrund bereinigen –
    # blockiert den Serverstart nicht mehr (siehe _ghost_check_bg).
    job_service.set_loop(asyncio.get_event_loop())
    await job_service.startup()
    await _resume_interrupted_upgrades()
    asyncio.create_task(_ghost_check_bg())
    await download_service.start_worker()
    # Download-Progress auch über Activity-WS senden (unified WS)
    from app.routers.jobs import activity_ws
    download_service.add_progress_callback(activity_ws.broadcast)
    await rss_service.start_worker()
    await rss_service.resume_avatar_jobs()
    # ─── Hintergrund-Tasks über TaskManager registrieren ─────────
    task_manager.register("rss_cron", "Kanalprüfung (alle 5 Min.)",
                          _rss_cron_loop, auto_restart=True, essential=True)
    task_manager.register("drip_cron", "Bestand nachladen (alle 15 Min.)",
                          _drip_cron_loop, auto_restart=True, essential=True)
    from app.services import auto_scan
    task_manager.register("auto_scan", "Ungescannte Kanäle erfassen (alle 2 Std.)",
                          auto_scan.loop, auto_restart=True, essential=False)
    from app.services import update_check
    task_manager.register("update_check", "Nach neuer Version sehen",
                          update_check.loop, auto_restart=True, essential=False)
    from app.services import subtitle_import
    task_manager.register("subtitle_import", "Mitgeladene Untertitel einlesen",
                          subtitle_import.loop, auto_restart=True, essential=False)
    task_manager.register("thumbnail_backfill", "Fehlende Vorschaubilder nachholen",
                          rss_service.backfill_missing_thumbnails, auto_restart=False, essential=False)
    task_manager.register("banner_backfill", "Fehlende Kanalbanner nachholen",
                          _backfill_banners, auto_restart=False, essential=False)
    task_manager.register("userdata_export", "Nutzerdaten sichern (täglich)",
                          _userdata_export_loop, auto_restart=True, essential=False)
    from app.services import search_index
    task_manager.register("type_check", "Video-Typen bei der Quelle prüfen",
                          video_classifier.verify_backlog, auto_restart=True, essential=False)
    from app.services import semantic_index
    task_manager.register("semantic_index", "Bedeutungssuche: Videos einbetten",
                          semantic_index.background_index, auto_restart=True, essential=False)
    from app.services import category_rules
    task_manager.register("category_rules", "Kategorien: neue Videos nach Regeln einordnen",
                          category_rules.worker, auto_restart=True, essential=False)
    # Externe Archive: Erreichbarkeit überwachen, bei Rückkehr wahlweise
    # scannen (archive.mount_check_interval) - wurde früher nie gestartet
    from app.services.archive_service import archive_service
    task_manager.register("archive_mounts", "Externe Archive überwachen",
                          archive_service._mount_watcher_loop, auto_restart=True, essential=False)
    from app.services import ad_segments
    task_manager.register("ad_transcript_rebuild", "Transkripte ohne Werbestellen neu bilden",
                          ad_segments.background_rebuild, auto_restart=False, essential=False)
    from app.services import content_files
    task_manager.register("content_files", "Inhalte als Datei nachziehen",
                          content_files.loop, auto_restart=True, essential=False)
    from app.services import own_scan
    task_manager.register("own_scan", "Eigene Videos einlesen",
                          own_scan.worker, auto_restart=True, essential=False)
    from app.services import music_files
    task_manager.register("music_files", "Eigene Musiksammlung einlesen",
                          music_files.background_scan, auto_restart=True, essential=False)
    task_manager.register("search_index", "Suchindex nachziehen",
                          search_index.background_catch_up, auto_restart=False, essential=False)
    from app.services import video_tags
    task_manager.register("video_tags", "Schlagwort-Index nachziehen",
                          video_tags.background_catch_up, auto_restart=False, essential=False)
    from app.services import feed_keywords
    task_manager.register("feed_keywords", "Schlagwort-Index des Feeds nachziehen",
                          feed_keywords.INDEX.background_catch_up, auto_restart=False, essential=False)
    from app.services import language_assign
    task_manager.register("languages", "Sprache von Videos, Feed und Kanälen zuordnen",
                          language_assign.worker, auto_restart=True, essential=False)
    from app.services import playback_media
    task_manager.register("playback_media", "Kompatible Fassungen umpacken und umwandeln",
                          playback_media.worker, auto_restart=True, essential=False)
    from app.services import loop_watch
    task_manager.register("loop_watch", "Hänger der Ereignisschleife melden",
                          loop_watch.loop, auto_restart=True, essential=False)
    await task_manager.start_all()
    logger.info(f"[OK] {APP_NAME} v{VERSION} bereit")
    logger.info(f"   API: http://{HOST}:{PORT}")
    logger.info(f"   Docs: http://{HOST}:{PORT}/docs")
    logger.info(f"   Daten: {DATA_DIR}")

    yield

    # --- SHUTDOWN ---
    logger.info(f"[STOP] {APP_NAME} wird heruntergefahren...")
    await task_manager.stop_all()
    await rss_service.stop_worker()
    await download_service.stop_worker()
    await job_service.shutdown()
    await db.disconnect()
    logger.info(f"[BYE] {APP_NAME} gestoppt")


# --- App erstellen ---
app = FastAPI(
    title=APP_NAME,
    description="Selbstgehostetes Video-Vault & Streaming-System – YouTube + eigene Videos",
    version=VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# --- CORS ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)


# --- API Access Logging Middleware ---
import time as _time
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest

# Pfade die nicht geloggt werden sollen (High-Frequency / WS / Static)
_LOG_SKIP = {"/api/system/health", "/api/system/badges", "/api/system/ws/logs",
             "/api/system/ws/progress", "/api/downloads/ws/progress",
             "/api/system/tasks", "/api/jobs/active", "/api/jobs/stats",
             "/api/jobs/ws", "/api/system/logs/frontend"}
_LOG_SKIP_PREFIXES = ("/thumbnails/", "/avatars/", "/subtitles/", "/api/player/")


class APIAccessLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: StarletteRequest, call_next):
        path = request.url.path
        # Skip noise
        if path in _LOG_SKIP or any(path.startswith(p) for p in _LOG_SKIP_PREFIXES):
            return await call_next(request)
        from app.routers.system import log_buffer
        start = _time.time()
        try:
            response = await call_next(request)
        except Exception:
            # Unbehandelter Fehler: sonst sähe ihn nur die Konsole des Servers
            # (uvicorn protokolliert an der Wurzel vorbei), nie das Live-Log
            logging.getLogger("api").exception(f"Unbehandelter Fehler bei {request.method} {path}")
            log_buffer.push_api(request.method, path, 500, (_time.time() - start) * 1000,
                                client=request.client.host if request.client else "")
            raise
        duration_ms = (_time.time() - start) * 1000
        # Nur /api/ Pfade loggen
        if path.startswith("/api/"):
            log_buffer.push_api(
                method=request.method,
                path=path,
                status=response.status_code,
                duration_ms=duration_ms,
                client=request.client.host if request.client else "",
            )
            # Slow-Request Warning (>2s)
            if duration_ms > 2000:
                log_buffer.push_event(
                    cat="api", level="WARNING", name="slow-req",
                    msg=f"SLOW {request.method} {path} → {duration_ms:.0f}ms",
                    rate_key=f"slow:{path}", rate_seconds=10,
                )
        return response


app.add_middleware(APIAccessLogMiddleware)

# --- Static Files ---
THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)
SUBTITLES_DIR.mkdir(parents=True, exist_ok=True)
AVATARS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/thumbnails", StaticFiles(directory=str(THUMBNAILS_DIR)), name="thumbnails")
app.mount("/subtitles", StaticFiles(directory=str(SUBTITLES_DIR)), name="subtitles")
app.mount("/avatars", StaticFiles(directory=str(AVATARS_DIR)), name="avatars")

# --- Router registrieren ---
# Core
app.include_router(videos.router)
app.include_router(downloads.router)
app.include_router(player.router)
# Organisation
app.include_router(favorites.router)
app.include_router(categories.router)
app.include_router(playlists.router)
app.include_router(chapters.router)
app.include_router(ad_markers.router)
# YouTube
app.include_router(search.router)
app.include_router(subscriptions.router)
app.include_router(feed_router.router)
app.include_router(channel_playlists.router)
app.include_router(imports.router)
app.include_router(own_collection.router)
app.include_router(music.router)
app.include_router(collections_router.router)
app.include_router(video_repair.router)
app.include_router(cleanup.router)
app.include_router(transcripts_router.router)
app.include_router(backup.router)
# System
app.include_router(settings.router)
app.include_router(system.router)
app.include_router(api_endpoints.router)
app.include_router(jobs.router)
app.include_router(exports.router)
app.include_router(lyrics.router)
app.include_router(blocked_channels.router)
app.include_router(ignored_videos.router)
app.include_router(cookies.router)
app.include_router(restore.router)
app.include_router(dubbing.router)
app.include_router(remote.router)
app.include_router(languages.router)
app.include_router(ffmpeg_source.router)


# --- Root Endpoint ---
@app.get("/")
async def root():
    return {
        "app": APP_NAME,
        "version": VERSION,
        "status": "running",
        "docs": "/docs",
        "api": "/api",
    }


@app.get("/api")
async def api_overview():
    """API-Übersicht aller verfügbaren Endpunkte."""
    return {
        "app": APP_NAME,
        "version": VERSION,
        "endpoints": {
            "videos": {
                "list": "GET /api/videos",
                "info": "GET /api/videos/info?url=...",
                "detail": "GET /api/videos/{id}",
                "update": "PUT /api/videos/{id}",
                "delete": "DELETE /api/videos/{id}",
                "stats": "GET /api/videos/stats",
                "tags": "GET /api/videos/tags",
                "history": "GET /api/videos/history",
                "position": "GET/POST /api/videos/{id}/position",
                "language": "POST /api/videos/language/batch",
            },
            "languages": {
                "catalog": "GET /api/languages",
                "filter": "language=de,en (und = ohne Sprache) an /api/videos, /api/subscriptions, "
                          "/api/subscriptions/feed, /api/search",
            },
            "downloads": {
                "add": "POST /api/downloads",
                "batch": "POST /api/downloads/batch",
                "queue": "GET /api/downloads",
                "cancel": "DELETE /api/downloads/{id}",
                "retry": "POST /api/downloads/{id}/retry",
                "websocket": "WS /api/downloads/ws/progress",
            },
            "player": {
                "stream": "GET /api/player/{video_id}",
                "stream_specific": "GET /api/player/{video_id}/stream/{stream_id}",
                "thumbnail": "GET /api/player/{video_id}/thumbnail",
                "subtitles": "GET /api/player/{video_id}/subtitles",
                "subtitle_download": "POST /api/player/{video_id}/subtitles/download",
                "audio_extract": "POST /api/player/{video_id}/audio/extract",
                "audio_get": "GET /api/player/{video_id}/audio",
            },
            "search": {
                "all": "GET /api/search?q=... (alle Bereiche; Suchsprache: \"Wortfolge\", -Wort, oder, "
                       "kanal:, sprache:, länge:, jahr:, in:)",
                "section": "GET /api/search/section/{videos|gesagt|kapitel|abos|kanaele|playlists|musik|sinngemaess}",
                "spots": "GET /api/search/spots/{video_id}?q=...",
                "complete": "GET /api/search/complete?q=...",
                "saved": "GET|POST /api/search/saved, PUT|DELETE /api/search/saved/{id}, POST .../seen",
                "source": "GET /api/search/youtube/full?q=... (Quelle, nur auf Wunsch)",
            },
            "import": {
                "youtube_playlist": "POST /api/import/youtube-playlist",
                "download_selected": "POST /api/import/youtube-playlist/download-selected",
                "channel_videos": "GET /api/import/channel-videos/{channel_id}",
                "url_list": "POST /api/import/url-list",
                "local_video": "POST /api/import/local-video",
                "scan_directory": "POST /api/import/scan-directory",
            },
            "playlists": {
                "list": "GET /api/playlists",
                "create": "POST /api/playlists",
                "detail": "GET /api/playlists/{id}",
                "update": "PUT /api/playlists/{id}",
                "delete": "DELETE /api/playlists/{id}",
                "add_video": "POST /api/playlists/{id}/videos",
                "remove_video": "DELETE /api/playlists/{id}/videos/{video_id}",
                "reorder": "PUT /api/playlists/{id}/reorder",
            },
            "chapters": {
                "get": "GET /api/chapters/{video_id}",
                "add": "POST /api/chapters/{video_id}",
                "update": "PUT /api/chapters/{id}",
                "delete": "DELETE /api/chapters/{id}",
                "fetch_yt": "POST /api/chapters/{video_id}/fetch",
            },
            "favorites": {
                "list": "GET /api/favorites",
                "lists": "GET /api/favorites/lists",
                "add": "POST /api/favorites",
                "remove": "DELETE /api/favorites/{id}",
                "check": "GET /api/favorites/check/{video_id}",
            },
            "categories": {
                "list": "GET /api/categories",
                "overview": "GET /api/categories/overview",
                "create": "POST /api/categories",
                "update": "PUT /api/categories/{id}",
                "delete": "DELETE /api/categories/{id}",
                "rules": "PUT /api/categories/{id}/rules",
                "preview": "POST /api/categories/preview",
                "videos": "GET /api/collections?source=category:{id}",
                "topics": "GET|POST /api/categories/topics",
            },
            "subscriptions": {
                "list": "GET /api/subscriptions",
                "add": "POST /api/subscriptions",
                "feed": "GET /api/subscriptions/feed",
                "channel": "GET /api/subscriptions/channel/{id}",
            },
            "exports": {
                "list": "GET /api/exports",
                "backup": "POST /api/exports/backup",
                "download_backup": "GET /api/exports/backup/download",
                "videos_json": "GET /api/exports/videos/json",
                "videos_csv": "GET /api/exports/videos/csv",
                "subscriptions_csv": "GET /api/exports/subscriptions/csv",
                "playlists_json": "GET /api/exports/playlists/json",
            },
            "settings": {
                "all": "GET /api/settings",
                "get": "GET /api/settings/{key}",
                "update": "PUT /api/settings/{key}",
                "reset": "POST /api/settings/reset",
            },
            "system": {
                "health": "GET /api/system/health",
                "version": "GET /api/system/version",
                "stats": "GET /api/system/stats",
                "storage": "GET /api/system/storage",
                "cleanup": "POST /api/system/cleanup-temp",
            },
        },
    }
