"""
TubeVault – Download Service v1.8.48
Live-Progress, Stufen, FFmpeg-Merge, Rate-Limiting, Resume, Job-Tracking, Adaptive Cooldown
pytubefix: Chapters, Captions, Audio-Only nativ
© HalloWelt42 – Private Nutzung

Download-Stufen:
1. resolving         – Video-Info von YouTube laden
2. resolved          – Streams erkannt
3. downloading_video – Video-Spur wird heruntergeladen
4. downloading_audio – Audio-Spur wird heruntergeladen (nur adaptive)
5. merging           – FFmpeg merged Video+Audio
6. finalizing        – Thumbnail, DB-Eintrag
7. done              – Fertig
"""

import asyncio
import json
import logging
import os
import time as _time
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Callable

from pytubefix import Stream

from app.config import (
    VIDEOS_DIR, THUMBNAILS_DIR, STAGING_DIR,
    MAX_CONCURRENT_DOWNLOADS, DEFAULT_QUALITY, DEFAULT_FORMAT,
)
from app.database import db
from app.services.rate_limiter import rate_limiter
from app.services.job_service import STOP_PAUSE, job_service
from app.services import (audiobook_flag, deleted_videos, download_options, ffmpeg_runner, music_flag, reupload_guard,
                          setting_values, video_classifier)
from app.utils.file_utils import now_sqlite, future_sqlite, is_media_file, MIN_MEDIA_BYTES
from app.utils.pytube_client import make_youtube
from app.utils.ytdlp_adapter import DownloadStopped
from app.utils.tag_utils import sanitize_tags

# Reihenfolge der Video-Codecs innerhalb einer Auflösung (Einstellung download.codec)
CODEC_ORDERS = {"kompatibel": ("h264", "vp9", "av1"), "klein": ("av1", "vp9", "h264")}
_CODEC_PREFIXES = {"avc": "h264", "av01": "av1", "vp09": "vp9", "vp9": "vp9"}


def codec_family(stream) -> str:
    """h264 | av1 | vp9 | Rohname - aus der Codec-Kennung eines Stroms (z.B. avc1.640028)."""
    codecs = getattr(stream, "codecs", None) or [""]
    tag = (codecs[0] or "").lower()
    return next((family for prefix, family in _CODEC_PREFIXES.items() if tag.startswith(prefix)), tag)


def codec_rank(stream, order) -> int:
    family = codec_family(stream)
    return order.index(family) if family in order else len(order)

logger = logging.getLogger(__name__)

_last_ws_time: dict[int, float] = {}
WS_THROTTLE = 0.4

# Früherer Arbeitsordner eines Downloads im Video-Ordner auf der Medienfreigabe; nur noch zum Wegräumen von Resten (TV-3)
STAGING_DIRNAME = ".download"


def gleicher_datentraeger(a: Path, b: Path) -> bool:
    """Liegen beide auf demselben Dateisystem? Nur dann geht os.replace von a nach b."""
    return a.stat().st_dev == b.stat().st_dev


def staging_dir(vid: str) -> Path:
    """Arbeitsordner eines laufenden Downloads (lokal, config.STAGING_DIR). Bleibt beim Anhalten stehen, damit das
    Fortsetzen dort weiterlädt; Abbrechen und Abschluss räumen ihn weg."""
    return STAGING_DIR / vid



def _srt_to_vtt(srt_text: str) -> str:
    """SRT-Format zu WebVTT konvertieren."""
    # SRT nutzt Komma als Dezimaltrenner, VTT nutzt Punkt
    vtt = srt_text.replace(",", ".")
    # SRT-Nummern entfernen (Zeilen die nur Ziffern sind)
    lines = vtt.split("\n")
    cleaned = []
    for line in lines:
        if line.strip().isdigit():
            continue
        cleaned.append(line)
    return "WEBVTT\n\n" + "\n".join(cleaned).strip() + "\n"


def extract_video_id(url: str) -> Optional[str]:
    patterns = [
        r'(?:v=|\/v\/|youtu\.be\/|\/embed\/)([a-zA-Z0-9_-]{11})',
        r'^([a-zA-Z0-9_-]{11})$',
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def detect_video_type(yt, source_url: str = "") -> str:
    """Vorläufiger Typ aus den Angaben der Quelle: 'live' oder 'video' (bzw.
    'short', wenn die Adresse es ausdrücklich sagt). Die verbindliche
    Entscheidung Short/Video trifft video_classifier.classify()."""
    try:
        details = yt.vid_info.get("videoDetails", {})
        # Live-Erkennung
        if details.get("isLive"):
            return "live"
        if details.get("isLiveContent") or details.get("isPostLiveDvr"):
            return "live"
    except Exception:
        pass

    # Short-Erkennung: URL-basiert (zuverlässigster Indikator)
    url_to_check = source_url or ""
    try:
        url_to_check = url_to_check or getattr(yt, "watch_url", "") or ""
    except Exception:
        pass

    if "/shorts/" in url_to_check:
        return "short"

    # Short-Erkennung: Canonical URL aus microformat
    try:
        mf = yt.vid_info.get("microformat", {}).get("playerMicroformatRenderer", {})
        canonical = mf.get("urlCanonical", "")
        if "/shorts/" in canonical:
            return "short"
    except Exception:
        pass

    return "video"


class DownloadService:

    def __init__(self):
        self._active_downloads: dict[int, asyncio.Task] = {}
        self._inflight_videos: set[str] = set()  # video_ids mit gerade laufendem Download (Doppel-Schutz)
        self._progress_callbacks: list[Callable] = []
        self._worker_task: Optional[asyncio.Task] = None
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        # Aktuell laufender Job → wird vom Adapter-Hook genutzt um Job-Description
        # bei jedem yt-dlp-Retry zu aktualisieren (Live-UI-Sichtbarkeit der Versuche)
        self._current_job_id: Optional[int] = None
        self._current_video_id: Optional[str] = None
        self._phases_cache: dict[int, list] = {}  # job_id → letzte phases
        self._last_db_write: dict[int, float] = {}  # job_id → timestamp des letzten DB-Writes
        self._job_opts: dict[int, dict] = {}  # job_id → download_options (für _stage Phasen-Wahl)
        self._rate_samples: dict[int, list] = {}  # job_id → [(t_s, bytes_done), ...] für ETA-Berechnung
        # Cooldown-State (initialisiert in _queue_loop, hier Defaults für get_cooldown_state)
        self._cooldown = 30
        self._cooldown_base = 30
        self._cooldown_max = 7200
        self._cooldown_until = 0.0
        self._cooldown_active = False

    async def _get_setting(self, key: str, default: str = "") -> str:
        val = await db.fetch_val("SELECT value FROM settings WHERE key = ?", (key,))
        return val or default

    def add_progress_callback(self, cb: Callable):
        self._progress_callbacks.append(cb)

    def remove_progress_callback(self, cb: Callable):
        if cb in self._progress_callbacks:
            self._progress_callbacks.remove(cb)

    async def _ws_broadcast(self, data: dict):
        # Automatisch type-Feld setzen wenn nicht vorhanden
        if "type" not in data and "job_id" in data:
            data["type"] = "download_progress"
        # Phasen cachen wenn vorhanden
        job_id = data.get("job_id")
        if job_id and "phases" in data and data["phases"]:
            self._phases_cache[job_id] = data["phases"]

        # Progress periodisch in DB schreiben (alle 5s)
        # Damit GET /api/jobs auch während Downloads echten Fortschritt zeigt
        progress = data.get("progress")
        if job_id and progress is not None and data.get("type") == "download_progress":
            now = _time.time()
            last = self._last_db_write.get(job_id, 0)
            if now - last >= 5.0:
                self._last_db_write[job_id] = now
                try:
                    await db.execute(
                        "UPDATE jobs SET progress = ? WHERE id = ?",
                        (round(progress, 3), job_id)
                    )
                except Exception:
                    pass

        for cb in self._progress_callbacks:
            try:
                await cb(data)
            except Exception as e:
                logger.error(f"WS callback error: {e}")

    def _ws_broadcast_sync(self, data: dict):
        """Thread-safe broadcast. Caches + injects phases automatically."""
        job_id = data.get("job_id")
        stage = data.get("stage", "")
        # Phasen cachen wenn vorhanden
        if job_id and "phases" in data and data["phases"]:
            self._phases_cache[job_id] = data["phases"]
        elif job_id and job_id in self._phases_cache and "phases" not in data:
            # Cached phases injizieren + Status nach aktuellem Stage aktualisieren
            cached = self._phases_cache[job_id]
            stage_map = {
                "resolving": "resolving", "resolved": "resolving",
                "downloading_video": "downloading_video",
                "downloading_audio": "downloading_audio",
                "merging": "merging", "finalizing": "finalizing",
            }
            phase_id = stage_map.get(stage, stage)
            active_idx = next((i for i, p in enumerate(cached) if p["id"] == phase_id), -1)
            if active_idx >= 0:
                updated = []
                for i, p in enumerate(cached):
                    cp = {**p}
                    if i < active_idx:
                        cp["status"] = "done"
                    elif i == active_idx:
                        cp["status"] = "active"
                    else:
                        cp["status"] = "pending"
                    updated.append(cp)
                data["phases"] = updated
            else:
                data["phases"] = cached
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._ws_broadcast(data), self._loop)

    # Phasen-Definition für mehrstufigen Fortschrittsbalken
    PHASES = [
        {"id": "resolving",         "label": "Auflösen",  "start": 0.00, "end": 0.05, "color": "#90A4AE"},
        {"id": "downloading_video", "label": "Video ↓",   "start": 0.05, "end": 0.60, "color": "#4CAF50"},
        {"id": "downloading_audio", "label": "Audio ↓",   "start": 0.60, "end": 0.90, "color": "#2196F3"},
        {"id": "merging",           "label": "Merge",      "start": 0.90, "end": 0.96, "color": "#FF9800"},
        {"id": "finalizing",        "label": "Abschluss",  "start": 0.96, "end": 1.00, "color": "#9C27B0"},
    ]

    # Phasen ohne Merge (progressive Downloads)
    PHASES_PROGRESSIVE = [
        {"id": "resolving",         "label": "Auflösen",  "start": 0.00, "end": 0.05, "color": "#90A4AE"},
        {"id": "downloading_video", "label": "Video ↓",   "start": 0.05, "end": 0.90, "color": "#4CAF50"},
        {"id": "finalizing",        "label": "Abschluss",  "start": 0.90, "end": 1.00, "color": "#9C27B0"},
    ]

    # Phasen für Audio-Only
    PHASES_AUDIO = [
        {"id": "resolving",         "label": "Auflösen",  "start": 0.00, "end": 0.05, "color": "#90A4AE"},
        {"id": "downloading_audio", "label": "Audio ↓",   "start": 0.05, "end": 0.90, "color": "#2196F3"},
        {"id": "finalizing",        "label": "Abschluss",  "start": 0.90, "end": 1.00, "color": "#9C27B0"},
    ]

    def _get_phases(self, stage: str, opts: dict = None) -> list:
        """Passende Phasen-Definition basierend auf Download-Typ."""
        if opts and opts.get("audio_only"):
            return self.PHASES_AUDIO
        # Wenn wir schon in der Merge-Phase sind, ist es definitiv adaptive
        if stage in ("downloading_audio", "merging"):
            return self.PHASES
        if opts and opts.get("merge_audio", True):
            return self.PHASES  # Standard: adaptive assumed
        return self.PHASES_PROGRESSIVE

    async def _stage(self, job_id: int, vid: str, stage: str, progress: float, label: str,
                     opts: dict = None):
        """Stage-Update: WebSocket + Job-System mit Phasen-Info."""
        if stage in ("done", "error", "cancelled"):
            ws_status = stage
        else:
            ws_status = "active"

        # Fallback: opts aus _job_opts holen (wird in _process für jeden Job gesetzt)
        # So bekommen bestehende _stage()-Aufrufe automatisch die richtigen Phasen.
        if opts is None and job_id:
            opts = self._job_opts.get(job_id)

        # Phasen-Metadaten für Frontend
        phases = self._get_phases(stage, opts)
        # Stage → Phase Mapping (z.B. "resolved" → "resolving", "retry_wait" → keiner)
        stage_to_phase = {
            "resolving": "resolving", "resolved": "resolving",
            "downloading_video": "downloading_video",
            "downloading_audio": "downloading_audio",
            "merging": "merging",
            "finalizing": "finalizing",
        }
        phase_id = stage_to_phase.get(stage, stage)
        active_idx = next((i for i, p in enumerate(phases) if p["id"] == phase_id), -1)

        # Terminal-Stati: alle Phasen abgeschlossen (done) bzw. eingefroren (error/cancelled)
        if stage == "done":
            phases_info = [{**p, "status": "done"} for p in phases]
        elif stage in ("error", "cancelled", "parked"):
            # Bis zum aktuellen Fortschritt abgehakt, Rest pending; keine Phase "active"
            phases_info = []
            for i, p in enumerate(phases):
                if progress >= p["end"]:
                    phases_info.append({**p, "status": "done"})
                else:
                    phases_info.append({**p, "status": "pending"})
        else:
            phases_info = []
            for i, p in enumerate(phases):
                if i < active_idx:
                    status = "done"
                elif i == active_idx:
                    status = "active"
                else:
                    status = "pending"
                phases_info.append({**p, "status": status})

        await self._ws_broadcast({
            "type": "download_progress",
            "job_id": job_id, "queue_id": job_id, "video_id": vid,
            "status": ws_status, "progress": round(progress, 3),
            "stage": stage, "stage_label": label,
            "phases": phases_info,
        })
        if job_id and stage in ("done", "error", "cancelled"):
            self._phases_cache.pop(job_id, None)
            self._last_db_write.pop(job_id, None)
        if job_id and stage not in ("done", "error", "cancelled"):
            # DB direkt updaten OHNE job_service.notify() → verhindert doppelte WS-Message
            # _ws_broadcast oben hat die Live-Daten bereits gesendet
            try:
                await db.execute(
                    "UPDATE jobs SET progress = ?, description = ? WHERE id = ?",
                    (round(progress, 3), label, job_id)
                )
            except Exception:
                pass

    # --- Video-Info (gecacht) ---

    async def get_video_info(self, url: str) -> dict:
        video_id = extract_video_id(url)
        if not video_id:
            raise ValueError(f"Ungültige YouTube-URL: {url}")

        existing = await db.fetch_one("SELECT id, status FROM videos WHERE id = ?", (video_id,))

        await rate_limiter.acquire("pytubefix")

        def _fetch():
            try:
                yt = make_youtube(f"https://www.youtube.com/watch?v={video_id}")
            except Exception as e:
                logger.error(f"[VideoInfo] YouTube-Objekt erstellen fehlgeschlagen für {video_id}: {e}")
                raise ValueError(f"YouTube-Zugriff fehlgeschlagen: {e}")

            # Streams (häufigste Fehlerquelle bei pytubefix-Updates)
            streams = []
            unavailable_reason = None   # gesetzt wenn Streams nicht abrufbar
            try:
                for s in yt.streams:
                    try:
                        streams.append({
                            "itag": s.itag, "mime_type": s.mime_type, "type": s.type,
                            "quality": getattr(s, "resolution", None) or getattr(s, "abr", None),
                            "codec": s.codecs[0] if getattr(s, "codecs", None) else None,
                            "file_size": getattr(s, "filesize_approx", None),
                            "is_progressive": getattr(s, "is_progressive", False),
                            "is_adaptive": getattr(s, "is_adaptive", False),
                            "fps": getattr(s, "fps", None),
                        })
                    except Exception as se:
                        logger.debug(f"[VideoInfo] Stream-Eintrag übersprungen: {se}")
            except Exception as e:
                # WARUM keine Streams? (Members-Only / Geo / Age / Private …)
                # → an die UI durchreichen, statt still leere Liste zu liefern.
                from app.utils.ytdlp_adapter import _classify_yt_error
                unavailable_reason = _classify_yt_error(str(e))
                logger.warning(f"[VideoInfo] Streams laden fehlgeschlagen für {video_id}: "
                               f"cat={unavailable_reason} – {str(e)[:160]}")

            # Captions
            captions = []
            try:
                for cap in yt.captions:
                    captions.append({"code": cap.code, "name": cap.name})
            except Exception:
                pass

            # Chapters
            chapters = []
            try:
                for ch in yt.chapters:
                    chapters.append({
                        "title": ch.title,
                        "start_time": ch.start_seconds,
                        "end_time": ch.start_seconds + ch.duration,
                    })
            except Exception:
                pass

            # Video-Typ
            video_type = "video"
            try:
                video_type = detect_video_type(yt, url)
            except Exception:
                pass

            # Basis-Metadaten (jeweils einzeln abgesichert)
            def safe(fn, default=None):
                try:
                    return fn()
                except Exception:
                    return default

            return {
                "id": video_id,
                "title": safe(lambda: yt.title, video_id),
                "channel_name": safe(lambda: yt.author),
                "channel_id": safe(lambda: yt.channel_id),
                "description": safe(lambda: yt.description),
                "duration": safe(lambda: yt.length),
                "upload_date": safe(lambda: str(yt.publish_date) if yt.publish_date else None),
                "view_count": safe(lambda: yt.views),
                "thumbnail_url": safe(lambda: yt.thumbnail_url, f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"),
                "tags": safe(lambda: sanitize_tags(yt.keywords or []), []),
                "streams": streams,
                "unavailable_reason": unavailable_reason,
                "captions": captions, "chapters": chapters,
                "video_type": video_type,
                "already_downloaded": existing is not None,
                "existing_status": dict(existing)["status"] if existing else None,
            }

        try:
            result = await asyncio.get_event_loop().run_in_executor(None, _fetch)
            rate_limiter.success("pytubefix")
            # Short oder Video: die Quelle fragen (detect_video_type kennt nur "live")
            typed = await video_classifier.classify(
                video_id, is_live=result["video_type"] == "live", duration=result.get("duration"))
            result["video_type"] = typed.video_type
            return result
        except ValueError:
            raise  # Wird als 400 behandelt
        except Exception as e:
            logger.error(f"[VideoInfo] get_video_info fehlgeschlagen für {video_id}: {type(e).__name__}: {e}")
            rate_limiter.error("pytubefix", str(e))
            raise

    # --- Queue ---

    async def add_to_queue(self, url: str, quality: str = None, format: str = None,
                           download_thumbnail: bool = None, priority: int = 0,
                           itag: int = None, audio_itag: int = None,
                           merge_audio: bool = True,
                           subtitle_lang: str = None, audio_only: bool = None,
                           force: bool = False, origin: str = "manual") -> dict:
        """Download einreihen. Übergeben wird nur, was für diesen Download
        ausdrücklich gewählt wurde (None = nicht gewählt). Kanal-Vorgaben und
        Einstellungen löst download_options beim Start des Downloads auf.
        origin: 'manual' (von Hand) oder 'auto' (Auto-Download, Drip)."""
        video_id = extract_video_id(url)
        if not video_id:
            raise ValueError(f"Ungültige YouTube-URL: {url}")

        # Von Hand gestartet: eine frühere Sperre für automatische Downloads
        # (gelöscht, damals nicht verfügbar ...) gilt nicht für diesen Wunsch.
        if origin != "auto":
            await db.execute("DELETE FROM ignored_videos WHERE video_id = ?", (video_id,))

        # Duplikat-Check: bereits heruntergeladen?
        existing = await db.fetch_one(
            "SELECT id, status FROM videos WHERE id = ?", (video_id,)
        )
        if existing and existing["status"] == "ready" and not force:
            raise ValueError(f"Video {video_id} ist bereits heruntergeladen")

        # Duplikat-Check: in externem Archiv vorhanden?
        if not force:
            in_archive = await db.fetch_one(
                """SELECT va.*, a.name as archive_name, a.mount_path
                   FROM video_archives va JOIN archives a ON va.archive_id = a.id
                   WHERE va.video_id = ?""",
                (video_id,)
            )
            if in_archive:
                archive_name = in_archive["archive_name"]
                raise ValueError(
                    f"Video {video_id} existiert bereits im Archiv '{archive_name}'. "
                    f"Nutze force=true um trotzdem lokal herunterzuladen."
                )

        # Queue-Duplikat-Check (in jobs statt download_queue)
        dup = await db.fetch_one(
            "SELECT id FROM jobs WHERE type = 'download' AND status IN ('queued','active') AND json_extract(metadata, '$.video_id') = ?",
            (video_id,)
        )
        if dup:
            raise ValueError(f"Video {video_id} ist bereits in der Queue")

        # Titel aus vorhandenen Daten holen (rss_entries oder videos)
        known_title = None
        row = await db.fetch_one(
            "SELECT title FROM rss_entries WHERE video_id = ? AND title IS NOT NULL LIMIT 1",
            (video_id,)
        )
        if row and row["title"]:
            known_title = row["title"]
        else:
            row = await db.fetch_one(
                "SELECT title FROM videos WHERE id = ? AND title IS NOT NULL",
                (video_id,)
            )
            if row and row["title"]:
                known_title = row["title"]

        opts = download_options.explicit(
            quality=quality, download_thumbnail=download_thumbnail,
            itag=itag, audio_itag=audio_itag,
            merge_audio=None if merge_audio else False,
            subtitle_lang=subtitle_lang, audio_only=audio_only,
            origin="auto" if origin == "auto" else None,
        )
        full_url = f"https://www.youtube.com/watch?v={video_id}"
        display_title = known_title[:256] if known_title else video_id
        job = await job_service.create(
            job_type="download",
            title=display_title,
            description="In Warteschlange",
            metadata={
                "video_id": video_id, "url": full_url,
                "download_options": opts,
                "retry_count": 0, "max_retries": 3,
            },
            priority=priority,
        )
        job_id = job["id"]

        await self._ws_broadcast({
            "job_id": job_id, "queue_id": job_id, "video_id": video_id, "status": "queued",
            "progress": 0.0, "stage": "queued", "stage_label": "In Warteschlange",
        })
        return {"job_id": job_id, "queue_id": job_id, "video_id": video_id, "status": "queued"}

    async def add_batch_to_queue(self, urls: list[str], quality: str = None) -> list[dict]:
        results = []
        for u in urls:
            try:
                results.append(await self.add_to_queue(u, quality=quality))
            except Exception as e:
                results.append({"url": u, "status": "error", "error": str(e)})
        return results

    # --- Worker ---

    async def start_worker(self):
        if self._worker_task and not self._worker_task.done():
            return
        self._loop = asyncio.get_event_loop()
        # Retry-Hook registrieren: bei jedem yt-dlp-Retry wird der aktuelle
        # Job-Description live aktualisiert, damit das UI die Versuche
        # einzeln sieht statt nur das Endergebnis.
        try:
            from app.utils.ytdlp_adapter import set_retry_hook
            set_retry_hook(self._on_yt_retry)
        except Exception as e:
            logger.warning(f"set_retry_hook fehlgeschlagen: {e}")
        # Resume: stale 'active' Download-Jobs zurücksetzen auf 'queued'.
        # Hinweis: job_service._recover_stale_jobs() läuft davor und markiert active als error.
        # Dieser Call fängt den seltenen Fall ab, dass ein Worker-Restart ohne App-Restart passiert.
        stale_count = await job_service.requeue_many(
            statuses=["active"], job_type="download", reset_retry=False,
        )
        if stale_count > 0:
            logger.info(f"Resume: {stale_count} abgebrochene Downloads zurück in Queue")
        # Titel-Fixup: Jobs mit nur Video-ID → echten Titel aus RSS nachladen
        try:
            id_only_jobs = await db.fetch_all(
                "SELECT id, title, json_extract(metadata, '$.video_id') as vid FROM jobs "
                "WHERE type='download' AND status='queued' AND (length(title) = 11 OR title LIKE 'Download: %')"
            )
            fixed = 0
            for j in id_only_jobs:
                vid = j["vid"] or j["title"].replace("Download: ", "")
                real_title = await db.fetch_val(
                    "SELECT title FROM rss_entries WHERE video_id = ?", (vid,))
                if real_title:
                    await db.execute("UPDATE jobs SET title = ? WHERE id = ?",
                                     (real_title[:256], j["id"]))
                    fixed += 1
            if fixed:
                logger.info(f"Titel-Fixup: {fixed} queued Jobs mit echtem Titel aktualisiert")
        except Exception as e:
            logger.warning(f"Titel-Fixup Fehler: {e}")
        self._worker_task = asyncio.create_task(self._queue_loop())
        self._worker_task.add_done_callback(self._on_worker_done)
        # Watchdog starten
        if not getattr(self, '_watchdog_task', None) or self._watchdog_task.done():
            self._watchdog_task = asyncio.create_task(self._watchdog())
        # Throttle-Broadcast-Loop (3s-Tick, live auch während Downloads)
        if not getattr(self, '_throttle_task', None) or self._throttle_task.done():
            self._throttle_task = asyncio.create_task(self._throttle_broadcast_loop())
        logger.info("Download Worker gestartet")

    def _on_worker_done(self, task):
        """Callback wenn Worker-Task endet – loggt Fehler und plant Neustart."""
        try:
            exc = task.exception()
            if exc:
                logger.error(f"Download Worker abgestürzt: {exc}", exc_info=exc)
            else:
                logger.warning("Download Worker beendet (kein Fehler)")
        except asyncio.CancelledError:
            logger.info("Download Worker gestoppt (cancelled)")
            return
        # Auto-Restart über Watchdog (nicht direkt hier, da kein async-Kontext)
        logger.warning("Worker wird durch Watchdog neu gestartet…")

    async def _watchdog(self):
        """Prüft alle 30s ob der Worker lebt und startet ihn bei Bedarf neu."""
        while True:
            await asyncio.sleep(30)
            try:
                if not self._worker_task or self._worker_task.done():
                    logger.warning("[Watchdog] Worker tot – Neustart…")
                    self._worker_task = asyncio.create_task(self._queue_loop())
                    self._worker_task.add_done_callback(self._on_worker_done)
                    self._loop = asyncio.get_event_loop()
                    logger.info("[Watchdog] Worker neu gestartet")
            except Exception as e:
                logger.error(f"[Watchdog] Fehler: {e}")

    @property
    def worker_alive(self) -> bool:
        """Prüft ob der Worker-Task läuft."""
        return self._worker_task is not None and not self._worker_task.done()

    def _on_yt_retry(self, label: str, attempt: int, total: int, cat: str, msg: str):
        """Sync-Callback aus dem ytdlp_adapter bei jedem Retry-Versuch.
        Wir kennen den aktuell aktiven Job (single-job-worker) – damit
        können wir die Job-Description live aktualisieren, ohne den
        synchronen yt-dlp-Run zu blockieren.
        Wichtig: dieser Callback wird aus dem yt-dlp-Thread aufgerufen,
        also kein await – wir scheduln einen Task im event loop."""
        job_id = self._current_job_id
        loop = self._loop
        if not job_id or loop is None:
            return
        # Best-effort, kein Crash bei Loop-Problemen
        try:
            asyncio.run_coroutine_threadsafe(
                self._update_job_retry_status(job_id, msg), loop
            )
        except Exception:
            pass

    async def _update_job_retry_status(self, job_id: int, msg: str):
        try:
            await db.execute(
                "UPDATE jobs SET description = ? WHERE id = ?", (msg, job_id)
            )
            await self._ws_broadcast({
                "type": "job_update",
                "job_id": job_id,
                "queue_id": job_id,
                "description": msg,
            })
        except Exception as e:
            logger.debug(f"retry-status update {job_id}: {e}")

    async def restart_worker(self):
        """Worker-Task neu starten (z.B. nach Crash)."""
        logger.warning("Download Worker wird neu gestartet…")
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        self._worker_task = None
        await self.start_worker()
        return {"restarted": True, "alive": self.worker_alive}

    async def stop_worker(self):
        # Watchdog stoppen
        if getattr(self, '_watchdog_task', None) and not self._watchdog_task.done():
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except asyncio.CancelledError:
                pass
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    async def _queue_loop(self):
        # ─── Globaler Cooldown ────────────────────────
        # Basis: aus Setting (default 30s). Bei Fehler verdoppeln bis max 7200s.
        from app.constants import SettingsKeys as K, Defaults as D
        try:
            row = await db.fetch_one(
                "SELECT value FROM settings WHERE key=?",
                (K.DOWNLOAD_COOLDOWN_BASE_S,))
            self._cooldown_base = int(row["value"]) if row and row["value"] else D.COOLDOWN_BASE_S
        except Exception:
            self._cooldown_base = D.COOLDOWN_BASE_S
        self._cooldown = self._cooldown_base    # aktuelle Wartezeit in Sekunden
        self._cooldown_max = D.COOLDOWN_HARD_MAX_S
        self._cooldown_until = 0.0              # Timestamp wann Cooldown endet
        self._cooldown_active = False           # True während countdown läuft

        while True:
            try:
                # Retry-Wait Items prüfen: zurück auf queued wenn Zeit abgelaufen
                now = now_sqlite()
                retry_rows = await db.fetch_all(
                    "SELECT id, metadata FROM jobs WHERE type='download' AND status='retry_wait'"
                )
                for rr in retry_rows:
                    meta = json.loads(rr["metadata"] or "{}")
                    if meta.get("retry_after") and meta["retry_after"] <= now:
                        # retry_count NICHT reset — Retry-Zähler muss erhalten bleiben
                        await job_service.requeue(rr["id"], reset_retry=False, reset_progress=False)

                # Warten wenn Queue pausiert ist (User-Pause oder max-Cooldown-Pause)
                if job_service.is_paused():
                    await asyncio.sleep(3)
                    continue

                # Warten wenn ein SYSTEM-Job aktiv ist (Channel-Scan, Cleanup etc.)
                # RSS-Cycles laufen parallel zu Downloads – KEIN gegenseitiges Blockieren!
                has_blocking_job = await db.fetch_val(
                    """SELECT COUNT(*) FROM jobs
                       WHERE status='active'
                       AND type NOT IN ('download', 'rss_cycle', 'avatar_fetch')"""
                )
                if has_blocking_job:
                    await asyncio.sleep(3)
                    continue

                item = await db.fetch_one(
                    "SELECT * FROM jobs WHERE type='download' AND status='queued' ORDER BY priority DESC, created_at ASC LIMIT 1"
                )
                if item:
                    job_id = item["id"]

                    # Cooldown VOR dem eigentlichen Download abwarten
                    # Job bleibt 'queued' während Cooldown → blockiert nichts!
                    if self._cooldown > 0:
                        # Anti-Bot: ±30% Zufalls-Jitter macht den Rhythmus
                        # weniger maschinell. min 50% des Base-Werts, max +30%.
                        import random as _rnd
                        _jitter = _rnd.uniform(-0.3, 0.3)
                        _eff_cooldown = max(
                            int(self._cooldown_base * 0.5),
                            int(self._cooldown * (1.0 + _jitter)),
                        )
                        logger.info(
                            f"[cooldown] base={self._cooldown}s "
                            f"jitter={_jitter:+.2f} → effective={_eff_cooldown}s"
                        )
                        self._cooldown_until = _time.time() + _eff_cooldown
                        self._cooldown_active = True
                        await self._broadcast_cooldown()
                        remaining = _eff_cooldown
                        while remaining > 0:
                            sleep_step = min(remaining, 1.0)
                            await asyncio.sleep(sleep_step)
                            remaining -= sleep_step
                            # LIVE-Reaktion: wenn User _cooldown während Warten senkt,
                            # Countdown entsprechend kürzen (z.B. von 30s auf 5s).
                            if remaining > self._cooldown:
                                remaining = self._cooldown
                            self._cooldown_until = _time.time() + remaining
                            if remaining <= 0 or int(remaining) % 5 == 0:
                                await self._broadcast_cooldown()
                        self._cooldown_active = False
                        self._cooldown_until = 0.0
                        await self._broadcast_cooldown()

                        # Nach Cooldown: Pause prüfen
                        if job_service.is_paused():
                            continue

                        # System-Job aktiv? → warten
                        has_system = await db.fetch_val(
                            """SELECT COUNT(*) FROM jobs
                               WHERE status='active'
                               AND type NOT IN ('download', 'rss_cycle', 'avatar_fetch')"""
                        )
                        if has_system:
                            logger.info(f"Download {job_id} yielding to active system job")
                            await asyncio.sleep(3)
                            continue

                    # JETZT erst als aktiv markieren – Download startet wirklich.
                    # Doppel-start aus _process entfernt: wir übernehmen hier zentral via job_service.
                    await job_service.start(job_id, exclusive=False)

                    async with self._semaphore:
                        await self._process(dict(item))
                else:
                    await asyncio.sleep(2)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker error: {e}", exc_info=True)
                await asyncio.sleep(5)

    async def _broadcast_cooldown(self):
        """Cooldown-Status an Frontend senden (inkl. aktueller Throttle-Wert)."""
        remaining = max(0, self._cooldown_until - _time.time())
        try:
            from app.utils.ytdlp_adapter import get_current_throttle_kbps
            current_throttle = get_current_throttle_kbps()
        except Exception:
            current_throttle = 0
        await self._ws_broadcast({
            "type": "cooldown",
            "cooldown": self._cooldown,
            "cooldown_base": self._cooldown_base,
            "cooldown_until": self._cooldown_until,
            "cooldown_remaining": round(remaining),
            "cooldown_active": self._cooldown_active,
            "current_throttle_kbps": current_throttle,
        })

    async def _throttle_broadcast_loop(self):
        """Tickt alle 3s den aktuellen Throttle-Wert raus — auch während
        aktiver Downloads (wo kein Cooldown läuft). Frontend zeigt den
        dynamisch berechneten Wert live an."""
        import asyncio as _a
        while True:
            try:
                await _a.sleep(3)
                await self._broadcast_cooldown()
            except _a.CancelledError:
                break
            except Exception:
                pass

    async def reload_cooldown_base(self):
        """Cooldown-Base live aus Settings neu laden (z.B. nach Slider-Änderung).
        User-Override greift IMMER: auch wenn der exponentielle Backoff den
        aktuellen _cooldown hochgetrieben hat, wird er auf den neuen Base-Wert
        zurückgesetzt. Sonst wuerde die Einstellung 'scheinbar nicht greifen'."""
        from app.constants import SettingsKeys as K, Defaults as D
        try:
            row = await db.fetch_one(
                "SELECT value FROM settings WHERE key=?",
                (K.DOWNLOAD_COOLDOWN_BASE_S,))
            new_base = int(row["value"]) if row and row["value"] else D.COOLDOWN_BASE_S
            if new_base != self._cooldown_base:
                logger.info(f"Cooldown-Base: {self._cooldown_base}s → {new_base}s (aktuell={self._cooldown}s)")
                self._cooldown_base = max(0, new_base)
                # IMMER den aktiven _cooldown auf neuen Base setzen – User-Input
                # hat Vorrang ueber Backoff-Eskalation.
                self._cooldown = self._cooldown_base
                await self._broadcast_cooldown()
        except Exception as e:
            logger.warning(f"reload_cooldown_base failed: {e}")

    def get_cooldown_state(self) -> dict:
        """Cooldown-Status für System-Status-Endpoint."""
        remaining = max(0, self._cooldown_until - _time.time()) if self._cooldown_until else 0
        return {
            "cooldown": self._cooldown,
            "cooldown_base": getattr(self, '_cooldown_base', 30),
            "cooldown_remaining": round(remaining),
            "cooldown_active": getattr(self, '_cooldown_active', False),
        }

    # --- Download-Pipeline ---

    async def _process(self, item: dict):
        job_id = item["id"]
        meta_raw = json.loads(item.get("metadata") or "{}")
        vid = meta_raw.get("video_id", "")
        url = meta_raw.get("url", "")
        requested = meta_raw.get("download_options", {})
        if isinstance(requested, str):
            requested = json.loads(requested)
        # Jetzt auflösen (Auftrag > Kanal > Einstellungen): eine geänderte
        # Einstellung gilt damit auch für Aufträge, die schon warteten.
        effective = await download_options.effective(vid, requested)
        opts = effective.model_dump()
        logger.info(
            f"[OPTIONEN] {vid}: Qualität {effective.quality} (aus {effective.quality_source}), "
            f"Thumbnail={'ja' if effective.download_thumbnail else 'nein'}, "
            f"Untertitel={','.join(effective.subtitle_langs) or 'nein'}")

        # Opts für _stage()-Phasen-Wahl verfügbar machen (wird in finally aufgeräumt)
        self._job_opts[job_id] = opts

        # Pre-Check: ist das Video dauerhaft als ignoriert markiert?
        # (z.B. Members-Only beim letzten Versuch erkannt).
        # Dann den Job einfach LÖSCHEN – soll nicht mehr in der Queue stehen.
        if vid:
            ignored = await db.fetch_one(
                "SELECT reason FROM ignored_videos WHERE video_id = ?", (vid,)
            )
            if ignored:
                logger.info(f"[IGNORED-SKIP] {vid}: '{ignored['reason']}' – Job gelöscht ohne YouTube-Call")
                await db.execute(
                    "DELETE FROM jobs WHERE type='download' AND json_extract(metadata, '$.video_id') = ?",
                    (vid,),
                )
                await self._ws_broadcast({
                    "job_id": job_id, "queue_id": job_id, "video_id": vid,
                    "status": "removed", "progress": 0, "stage": "removed",
                    "stage_label": f"Ignoriert: {ignored['reason'][:60]}",
                })
                self._job_opts.pop(job_id, None)
                return

        # Doppel-Schutz: Läuft für dieses Video bereits ein Download (paralleler/
        # doppelter Job)? Dann NICHT ein zweites Mal starten – sonst schreiben zwei
        # Prozesse in denselben Ordner und senden widersprüchlichen Fortschritt
        # (Video↔Audio-Toggle im UI). Der Duplikat-Job wird verworfen; der bereits
        # laufende liefert das Video.
        if vid and vid in self._inflight_videos:
            logger.warning(f"[DUP-SKIP] {vid}: Download läuft bereits – Duplikat-Job {job_id} entfernt")
            await db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            await self._ws_broadcast({
                "job_id": job_id, "queue_id": job_id, "video_id": vid,
                "status": "removed", "progress": 0, "stage": "removed",
                "stage_label": "Duplikat – läuft bereits",
            })
            self._job_opts.pop(job_id, None)
            return
        if vid:
            self._inflight_videos.add(vid)

        # Job wurde bereits von _queue_loop via job_service.start(exclusive=False) auf active gesetzt.
        # KEIN zweiter start() hier — das war die Quelle von Doppel-Transitions.

        try:
            # Stage 1: RESOLVING (rate-limited)
            await rate_limiter.acquire("pytubefix")
            await self._stage(job_id, vid, "resolving", 0.02, "Video wird aufgelöst…")
            meta = await self._resolve(url)
            rate_limiter.success("pytubefix")
            await self._stage(job_id, vid, "resolved", 0.05,
                              f"Gefunden: {meta['title'][:120]} ({meta['stream_count']} Streams)")

            # Job-Titel aktualisieren mit echtem Video-Titel
            try:
                real_title = (meta['title'] or vid)[:256]
                await job_service.progress(job_id, 0.05, real_title)
                await db.execute(
                    "UPDATE jobs SET title = ? WHERE id = ?",
                    (real_title, job_id)
                )
            except Exception:
                pass

            # Ein Reupload eines schon geladenen Videos wird nicht noch einmal geladen
            twin = await reupload_guard.find_twin(
                vid, meta.get("channel_id"), meta.get("title"), meta.get("duration"))
            if twin:
                await self._skip_reupload(job_id, vid, twin)
                return

            # Stage 2+3: DOWNLOAD (rate-limited)
            await rate_limiter.acquire("download")
            final_path, file_size, stream_info, merged = await self._download(job_id, vid, url, opts, meta)
            rate_limiter.success("download")

            # Stage 4: FINALIZE
            await self._stage(job_id, vid, "finalizing", 0.96, "Thumbnail, Kapitel & DB-Eintrag…")
            thumb = None
            if opts.get("download_thumbnail", True) and meta.get("thumbnail_url"):
                thumb = await self._dl_thumbnail(vid, meta["thumbnail_url"])

            now = now_sqlite()
            tags_json = json.dumps(sanitize_tags(meta.get("tags", [])))
            source_url = f"https://www.youtube.com/watch?v={vid}"

            # Video-Typ: eine Stelle entscheidet (Quelle fragen, nicht raten)
            typed = await video_classifier.classify(
                vid, is_live=bool(meta.get("is_live")), duration=meta.get("duration"))
            video_type = typed.video_type

            # Video in DB: drei Fälle
            #   - schon fertig vorhanden  → erneutes Laden: nur die Datei wird
            #     ersetzt, vom Nutzer gepflegte Angaben (Titel, Tags, Typ,
            #     Beschreibung) bleiben; Leeres wird aufgefüllt
            #   - Platzhalter (Lesezeichen, Import-Stub) → Angaben übernehmen
            #   - unbekannt → neu anlegen
            existing_video = await db.fetch_one(
                "SELECT id, status, file_path FROM videos WHERE id = ?", (vid,))
            replaces_existing = bool(
                existing_video and existing_video["status"] in ("ready", "upgrading", "ghost"))
            if replaces_existing:
                await db.execute(
                    """UPDATE videos SET
                       title=COALESCE(NULLIF(title,''), ?),
                       channel_name=COALESCE(NULLIF(channel_name,''), ?),
                       channel_id=COALESCE(NULLIF(channel_id,''), ?),
                       duration=COALESCE(?, duration),
                       upload_date=COALESCE(upload_date, ?),
                       download_date=?, thumbnail_path=COALESCE(thumbnail_path, ?),
                       view_count=COALESCE(?, view_count),
                       status='ready', file_path=?, file_size=?, updated_at=?
                       WHERE id=?""",
                    (meta["title"], meta["channel_name"], meta["channel_id"],
                     meta["duration"], meta.get("upload_date"),
                     now, thumb, meta.get("view_count"),
                     str(final_path), file_size, now, vid))
                self._remove_replaced_file(existing_video["file_path"], final_path, vid)
            elif existing_video:
                await db.execute(
                    """UPDATE videos SET title=?, channel_name=?, channel_id=?,
                       duration=?, upload_date=?,
                       download_date=?, thumbnail_path=COALESCE(?,thumbnail_path),
                       view_count=?, tags=?, status='ready',
                       file_path=?, file_size=?,
                       source='youtube', source_url=?, video_type=?, updated_at=?
                       WHERE id=?""",
                    (meta["title"], meta["channel_name"], meta["channel_id"],
                     meta["duration"], meta.get("upload_date"),
                     now, thumb, meta.get("view_count"), tags_json,
                     str(final_path), file_size, source_url, video_type, now, vid))
            else:
                await db.execute(
                    """INSERT INTO videos
                       (id,title,channel_name,channel_id,duration,upload_date,
                        download_date,thumbnail_path,view_count,tags,status,file_path,file_size,
                        source,source_url,video_type,created_at,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,'ready',?,?,'youtube',?,?,?,?)""",
                    (vid, meta["title"], meta["channel_name"], meta["channel_id"],
                     meta["duration"], meta.get("upload_date"),
                     now, thumb, meta.get("view_count"), tags_json,
                     str(final_path), file_size, source_url, video_type, now, now))


            # Kanal mit "automatisch archivieren": erstmals geladene Videos
            # wandern einmalig beim Abschluss ins Archiv. Wer ein Video später
            # dearchiviert, behält es in der Bibliothek (auch bei erneutem Laden).
            if not replaces_existing:
                await db.execute(
                    """UPDATE videos SET is_archived = 1
                       WHERE id = ? AND EXISTS (
                           SELECT 1 FROM subscriptions s
                           WHERE s.channel_id = videos.channel_id AND s.drip_auto_archive = 1)""",
                    (vid,))

            # Geprüften Typ festhalten (auch am Feed-Eintrag); Nutzerwahl bleibt
            await video_classifier.apply(vid, typed)

            # Musik: nur Eindeutiges automatisch (music_flag), sonst legt der
            # Nutzer fest. Interpret/Titel der Quelle helfen der Liedtext-Suche.
            music = meta.get("music_info") or {}
            await db.execute(
                """UPDATE videos SET music_artist = COALESCE(music_artist, ?),
                       music_title = COALESCE(music_title, ?), music_album = COALESCE(music_album, ?)
                   WHERE id = ?""",
                (music.get("artist"), music.get("title"), music.get("album"), vid))
            await music_flag.apply_auto(vid, meta.get("channel_id"), meta.get("channel_name"), meta.get("description"))
            await audiobook_flag.apply_auto(vid, meta.get("title"), tags_json)
            # Früher gelöscht und jetzt ausdrücklich neu geladen: eigene Angaben zurück
            await deleted_videos.restore(vid)

            # Sprache: Angabe der Quelle zur (Original-)Tonspur festhalten und
            # neu bewerten; die Wahl des Nutzers bleibt (language_assign)
            from app.services import language, language_assign
            await language_assign.reassess(vid, meta.get("language"), language.QUELLE)

            # Beschreibung als Datei; erneutes Laden behält einen gepflegten Text
            try:
                from app.services import text_export
                await text_export.write_description(vid, meta["description"], keep_existing=replaces_existing)
            except Exception as e:
                logger.warning(f"Beschreibung {vid}: {e}")

            # Meta-Redundanz: info.json neben das Video (wirft nie)
            from app.services import meta_sidecar
            await meta_sidecar.write_sidecar(vid)

            # Es gibt genau EINE heruntergeladene Datei je Video. Alte Einträge
            # entfernen, sonst zeigt die Oberfläche nach erneutem Laden weiter
            # die frühere Qualität.
            await db.execute(
                "DELETE FROM streams WHERE video_id = ? AND downloaded = 1", (vid,))
            await db.execute(
                """INSERT INTO streams
                   (video_id,stream_type,itag,mime_type,quality,codec,file_path,file_size,is_default,is_combined,downloaded)
                   VALUES (?,?,?,?,?,?,?,?,1,?,1)""",
                (vid, stream_info["type"], stream_info["itag"], stream_info["mime"],
                 stream_info["quality"], stream_info["codec"],
                 str(final_path), file_size, 1 if not merged else 0)
            )

            # Kapitel speichern (pytubefix chapters) – NACH video INSERT
            if meta.get("chapters"):
                for ch in meta["chapters"]:
                    await db.execute(
                        """INSERT OR IGNORE INTO chapters (video_id, title, start_time, end_time, source)
                           VALUES (?, ?, ?, ?, 'youtube')""",
                        (vid, ch["title"], ch["start_time"], ch.get("end_time"), )
                    )
                try:
                    from app.services import text_export
                    await text_export.export_chapters(vid)
                except Exception as e:
                    logger.warning(f"text_export chapters {vid}: {e}")

            # DONE zuerst markieren – Captions blockieren NICHT den Abschluss!
            # Bei 429-Rate-Limits (120s Backoff) hing der Job vorher minutenlang
            # auf 100% bevor "fertig" gesetzt wurde.
            await self._stage(job_id, vid, "done", 1.0,
                              f"Fertig: {meta['title'][:50]} ({file_size/1024/1024:.1f} MB)")

            # Untertitel im Hintergrund (fire-and-forget) – darf hängen ohne Effekt
            langs = opts.get("subtitle_langs") or []
            if langs:
                async def _bg_subs(video_id, lang_list):
                    for lang in lang_list:
                        try:
                            await self.download_subtitles(video_id, lang)
                        except Exception as e:
                            logger.warning(f"[SUBS-BG] {video_id}/{lang}: {e}")
                asyncio.create_task(_bg_subs(vid, langs))

            # Auto-Link: Video in passende lokale Playlists einfügen
            try:
                from app.services.playlist_service import auto_link_video_to_playlists
                await auto_link_video_to_playlists(vid)
            except Exception as e:
                logger.debug(f"Auto-Link skip: {e}")

            # Job abschließen
            try:
                await job_service.complete(
                    job_id, f"{meta['title'][:50]} ({file_size/1024/1024:.1f} MB)"
                )
            except Exception:
                pass
            logger.info(f"[OK] {vid} fertig ({file_size/1024/1024:.1f}MB, merge={merged})")

            # FTS5 Index aktualisieren
            try:
                await db.fts_sync_video(vid)
            except Exception:
                pass

            # Erfolg → Cooldown auf Basis zurücksetzen
            if self._cooldown > self._cooldown_base:
                logger.info(f"Download OK → Cooldown {self._cooldown}s → {self._cooldown_base}s")
                self._cooldown = self._cooldown_base

            # Like/Dislike-Daten abrufen (Return YouTube Dislike API)
            try:
                from app.services.ryd_service import fetch_votes
                await fetch_votes(vid)
            except Exception as e:
                logger.debug(f"RYD-Fetch für {vid}: {e}")

        except DownloadStopped as stop:
            await self._after_stop(job_id, vid, stop.reason)
        except asyncio.CancelledError:
            # Das Programm wird beendet (Neustart, Aktualisierung): der Download
            # ist nicht gescheitert, er wurde unterbrochen. Zurück in die
            # Warteschlange, damit er nach dem Start von selbst weiterläuft -
            # sonst stünde er als Fehler da und müsste von Hand wiederholt werden.
            try:
                job_check = await job_service.get(job_id)
                if job_check and job_check.get("status") == "active":
                    await job_service.requeue(job_id, reset_retry=False)
                    logger.info(f"Download #{job_id} ({vid}) durch Beenden unterbrochen - wieder eingereiht")
            except Exception as requeue_error:
                logger.warning(f"Unterbrochener Download #{job_id} nicht wieder eingereiht: {requeue_error}")
            raise
        except Exception as e:
            err = str(e)[:500]
            logger.error(f"[ERR] {vid}: {e}", exc_info=True)
            rate_limiter.error("download", str(e)[:200])

            # Auto-Retry bei Throttle/Rate-Limit/Temporary Fehlern
            retry_count = meta_raw.get("retry_count", 0) or 0
            max_retries = meta_raw.get("max_retries", 3) or 3

            # Fehler klassifizieren (reine Funktion, siehe error_classifier.py)
            from app.services.error_classifier import classify as _classify
            _cls = _classify(err)
            is_throttle = _cls.throttle
            is_bot = _cls.bot
            is_temporary = _cls.temporary
            is_members_only = _cls.members_only
            is_unavailable = _cls.unavailable
            is_offline = _cls.offline

            if is_members_only:
                # Members-Only ist Bezahl-Inhalt. Permanent ignorieren UND
                # Job aus jobs löschen – soll nicht mehr in der Queue rumstehen.
                # Falls User später Member wird: ignored_videos-Eintrag entfernen
                # und Video neu queuen.
                err_clean = err.replace("ERROR: [youtube]", "").strip()
                for prefix in (f"{vid}:", f" {vid}:"):
                    if err_clean.startswith(prefix):
                        err_clean = err_clean[len(prefix):].strip()
                err_short = err_clean[:400]
                ch_row = await db.fetch_one(
                    "SELECT channel_id FROM videos WHERE id = ? "
                    "UNION SELECT channel_id FROM rss_entries WHERE video_id = ? LIMIT 1",
                    (vid, vid),
                )
                channel_id = ch_row["channel_id"] if ch_row else None
                await db.execute(
                    """INSERT OR REPLACE INTO ignored_videos (video_id, channel_id, reason)
                       VALUES (?, ?, ?)""",
                    (vid, channel_id, f"members-only · {err_short[:200]}"),
                )
                # Auch alle anderen queued/active Jobs für dasselbe Video weg
                await db.execute(
                    "DELETE FROM jobs WHERE type='download' AND json_extract(metadata, '$.video_id') = ?",
                    (vid,),
                )
                await self._ws_broadcast({
                    "job_id": job_id, "queue_id": job_id, "video_id": vid,
                    "status": "removed", "progress": 0, "stage": "removed",
                    "stage_label": "Members-Only · entfernt",
                })
                logger.info(f"[MEMBERS-ONLY-REMOVED] {vid} (channel={channel_id}) – Job(s) gelöscht: {err_short[:100]}")

            elif "live event will begin" in err.lower() or "premieres in" in err.lower():
                # Premiere/Live startet noch. Wartezeit = 1 Tag (24h) PLUS die
                # Zeitangabe aus dem Fehlertext (z.B. "premieres in 6 hours" → +6h),
                # dann neu einreihen. So wird nicht stündlich sinnlos gepollt.
                LIVE_COMING_MAX = 5  # nach 5 Anläufen (je ≥24h) parken statt endlos
                if retry_count >= LIVE_COMING_MAX:
                    await job_service.park(
                        job_id,
                        f"Premiere/Live nach {LIVE_COMING_MAX} Anläufen nicht gestartet – geparkt",
                    )
                    await self._ws_broadcast({
                        "job_id": job_id, "queue_id": job_id, "video_id": vid,
                        "status": "parked", "progress": 0, "stage": "parked",
                        "stage_label": "Premiere nicht gestartet · geparkt",
                    })
                    logger.info(f"[LIVE-COMING] {vid}: nach {LIVE_COMING_MAX} Anläufen geparkt")
                else:
                    from app.utils.file_utils import future_sqlite as _fs
                    extra = self._parse_wait_seconds(err)      # Zeit aus dem Text (Sek.)
                    wait = 86400 + extra                       # 24h + Textangabe
                    retry_after = _fs(seconds=wait)
                    hrs = wait // 3600
                    label = f"Premiere/Live · Retry in ~{hrs}h ({retry_count + 1}/{LIVE_COMING_MAX})"
                    await job_service.retry_wait(
                        job_id, error=label, retry_after=retry_after,
                        retry_count=retry_count + 1,
                    )
                    await self._ws_broadcast({
                        "job_id": job_id, "queue_id": job_id, "video_id": vid,
                        "status": "retry_wait", "progress": 0, "stage": "retry_wait",
                        "stage_label": f"Premiere · Retry in ~{hrs}h",
                    })
                    logger.info(f"[LIVE-COMING] {vid}: Retry in ~{hrs}h (24h + {extra}s aus Text)")

            elif is_offline:
                # Live-Aufzeichnung (noch) nicht als VOD verfügbar bzw. Stream
                # offline. NICHT permanent ignorieren (das war der Datenverlust-
                # Bug: 'recording is not available' → ignored_videos) – die VOD-
                # Fassung kommt oft erst später. Längerer Retry (6h) mit Cap,
                # dann parken (aufnehmbar) statt Verlust.
                OFFLINE_MAX = 8  # ~2 Tage bei 6h-Intervall
                if retry_count >= OFFLINE_MAX:
                    await job_service.park(
                        job_id,
                        f"Aufzeichnung nach {OFFLINE_MAX}×6h nicht verfügbar – geparkt",
                    )
                    await self._ws_broadcast({
                        "job_id": job_id, "queue_id": job_id, "video_id": vid,
                        "status": "parked", "progress": 0, "stage": "parked",
                        "stage_label": "Aufzeichnung nicht verfügbar · geparkt",
                    })
                    logger.info(f"[OFFLINE] {vid}: nach {OFFLINE_MAX}×6h geparkt")
                else:
                    from app.utils.file_utils import future_sqlite as _fs
                    retry_after = _fs(seconds=6 * 3600)
                    await job_service.retry_wait(
                        job_id,
                        error=f"Aufzeichnung noch nicht verfügbar · Retry in 6h ({retry_count + 1}/{OFFLINE_MAX})",
                        retry_after=retry_after,
                        retry_count=retry_count + 1,
                    )
                    await self._ws_broadcast({
                        "job_id": job_id, "queue_id": job_id, "video_id": vid,
                        "status": "retry_wait", "progress": 0, "stage": "retry_wait",
                        "stage_label": "Aufzeichnung noch nicht verfügbar (6h)",
                    })
                    logger.info(f"[OFFLINE] {vid}: Retry in 6h ({retry_count + 1}/{OFFLINE_MAX})")

            elif is_unavailable:
                # Permanent unbrauchbar (private/removed/age-gate/geo-blocked/copyright):
                # in ignored_videos + Job löschen, statt als parked rumstehen.
                # Wenn der User später meint das Video sei zugänglich, kann er
                # den ignored-Eintrag entfernen und neu queuen.
                err_clean = err.replace("ERROR: [youtube]", "").strip()
                for prefix in (f"{vid}:", f" {vid}:"):
                    if err_clean.startswith(prefix):
                        err_clean = err_clean[len(prefix):].strip()
                err_short = err_clean[:300]
                low = err.lower()
                if "not made this video available in your country" in low or "not available in your country" in low:
                    reason_tag = "geo-blocked"
                elif "sign in to confirm your age" in low or "age-restricted" in low:
                    reason_tag = "age-gate"
                elif "private video" in low:
                    reason_tag = "private"
                elif "removed" in low or "terminated" in low:
                    reason_tag = "removed"
                elif "copyright" in low:
                    reason_tag = "copyright"
                else:
                    reason_tag = "unavailable"
                ch_row = await db.fetch_one(
                    "SELECT channel_id FROM videos WHERE id = ? "
                    "UNION SELECT channel_id FROM rss_entries WHERE video_id = ? LIMIT 1",
                    (vid, vid),
                )
                channel_id = ch_row["channel_id"] if ch_row else None
                await db.execute(
                    """INSERT OR REPLACE INTO ignored_videos (video_id, channel_id, reason)
                       VALUES (?, ?, ?)""",
                    (vid, channel_id, f"{reason_tag} · {err_short[:200]}"),
                )
                await db.execute(
                    "DELETE FROM jobs WHERE type='download' AND json_extract(metadata, '$.video_id') = ?",
                    (vid,),
                )
                await self._ws_broadcast({
                    "job_id": job_id, "queue_id": job_id, "video_id": vid,
                    "status": "removed", "progress": 0, "stage": "removed",
                    "stage_label": f"{reason_tag} · entfernt",
                })
                logger.info(f"[IGNORED-{reason_tag.upper()}] {vid} (channel={channel_id}) – Job(s) gelöscht: {err_short[:100]}")

            elif (is_throttle or is_temporary or is_bot) and retry_count < max_retries:
                # Bot-Erkennung: mindestens 1 Stunde warten
                if is_bot:
                    delays = [3600, 3600, 7200]
                    logger.warning(f"[BOT] {vid}: YouTube Bot-Erkennung! Cooldown → 1 Stunde")
                else:
                    # Exponentieller Backoff: 2min, 5min, 15min
                    delays = [120, 300, 900]
                delay = delays[min(retry_count, len(delays) - 1)]
                retry_after = future_sqlite(seconds=delay)
                await job_service.retry_wait(
                    job_id,
                    error=f"Retry {retry_count + 1}/{max_retries} in {delay // 60}min – {err[:200]}",
                    retry_after=retry_after,
                    retry_count=retry_count + 1,
                )
                await self._ws_broadcast({
                    "job_id": job_id, "queue_id": job_id, "video_id": vid, "status": "retry_wait",
                    "progress": 0, "stage": "retry_wait",
                    "stage_label": f"Retry {retry_count + 1}/{max_retries} in {delay // 60}min",
                    "retry_after": retry_after,
                })
                logger.info(f"[RETRY] {vid}: Retry {retry_count + 1} in {delay}s ({('throttle' if is_throttle else 'temporary')})")

                # Adaptive Cooldown hochschrauben
                old_cd = self._cooldown
                if is_bot:
                    # Bot-Erkennung: sofort auf mindestens 1 Stunde
                    self._cooldown = max(3600, self._cooldown)
                    logger.warning(f"Bot-Erkennung bei {vid} → Cooldown {old_cd}s → {self._cooldown}s (1h Minimum)")
                else:
                    self._cooldown = min(self._cooldown * 2, self._cooldown_max)
                    logger.warning(f"Rate-Limit bei {vid} → Cooldown {old_cd}s → {self._cooldown}s")

                # Bei Maximum (2h) erreicht → harte Pause wie User
                if self._cooldown >= self._cooldown_max:
                    if not job_service.is_paused():
                        await job_service.pause_queue("rate_limit")
                        self._cooldown = self._cooldown_base  # Reset für nächsten Start
                        logger.warning(f"Cooldown-Maximum ({self._cooldown_max}s) erreicht → Queue pausiert")

            elif (is_throttle or is_temporary or is_bot) and retry_count >= max_retries:
                # Retries aufgebraucht → parken statt permanent error
                await job_service.park(job_id, f"Geparkt nach {max_retries} Retries: {err[:200]}")
                await self._ws_broadcast({
                    "job_id": job_id, "queue_id": job_id, "video_id": vid, "status": "parked",
                    "progress": 0, "stage": "parked", "stage_label": f"Geparkt (Retries erschöpft)",
                })
                logger.warning(f"[PARKED] {vid}: {max_retries} Retries erschöpft – geparkt")
            else:
                try:
                    await job_service.fail(job_id, err[:200])
                except Exception:
                    pass
                await self._ws_broadcast({
                    "job_id": job_id, "queue_id": job_id, "video_id": vid, "status": "error",
                    "progress": 0, "stage": "error", "stage_label": f"Fehler: {err[:80]}",
                    "error": err,
                })
        finally:
            _last_ws_time.pop(job_id, None)
            self._job_opts.pop(job_id, None)
            self._rate_samples.pop(job_id, None)
            if vid:
                self._inflight_videos.discard(vid)
            # Safety-Net: falls der Job trotzdem noch auf 'active' steht
            # (Exception im Exception-Handler, Netz-Ausfall etc.) → auf error setzen.
            # Verhindert Zombie-"active"-Einträge wie in der pytubefix-Nacht.
            try:
                job_check = await job_service.get(job_id)
                if job_check and job_check.get("status") == "active":
                    logger.warning(
                        f"Safety-Net: Job #{job_id} ({vid}) blieb auf 'active' nach _process — "
                        f"setze auf error"
                    )
                    await job_service.fail(
                        job_id,
                        "Unklarer Zustand nach Verarbeitung (Safety-Net)",
                    )
            except Exception as _safety_err:
                logger.error(
                    f"Safety-Net-Fehler für Job #{job_id}: {_safety_err}", exc_info=True
                )

    @staticmethod
    def _remove_replaced_file(old_path: str | None, new_path, vid: str) -> None:
        """Vorgängerdatei nach erfolgreichem Ersetzen löschen - nur wenn sie
        im Ordner dieses Videos liegt und nicht die neue Datei ist."""
        if not old_path:
            return
        old, new = Path(old_path), Path(new_path)
        video_dir = (VIDEOS_DIR / vid).resolve()
        try:
            if old.resolve() == new.resolve() or old.resolve().parent != video_dir:
                return
            if old.is_file():
                old.unlink()
                logger.info(f"[ERSETZT] {vid}: Vorgängerdatei entfernt ({old.name})")
        except OSError as e:
            logger.warning(f"[ERSETZT] {vid}: Vorgängerdatei nicht entfernt: {e}")

    async def _resolve(self, url: str) -> dict:
        def _r():
            yt = make_youtube(url)
            chapters = []
            try:
                for ch in yt.chapters:
                    chapters.append({
                        "title": ch.title,
                        "start_time": ch.start_seconds,
                        "end_time": ch.start_seconds + ch.duration,
                    })
            except Exception:
                pass
            # Livestream? (Short oder Video entscheidet der video_classifier)
            is_live = False
            try:
                details = yt.vid_info.get("videoDetails", {})
                is_live = bool(details.get("isLive") or details.get("isLiveContent")
                               or details.get("isPostLiveDvr"))
            except Exception:
                pass
            return {
                "title": yt.title, "channel_name": yt.author, "channel_id": yt.channel_id,
                "description": yt.description, "duration": yt.length,
                "upload_date": str(yt.publish_date) if yt.publish_date else None,
                "view_count": yt.views, "tags": sanitize_tags(yt.keywords or []),
                "thumbnail_url": yt.thumbnail_url, "stream_count": len(yt.streams),
                "chapters": chapters, "is_live": is_live,
                "music_info": getattr(yt, "music_info", None) or {},
                "language": getattr(yt, "language", None),
            }
        result = await asyncio.get_event_loop().run_in_executor(None, _r)
        return result

    async def _skip_reupload(self, job_id: int, vid: str, twin: reupload_guard.Twin):
        """Auftrag als erledigt abschließen, ohne zu laden: das Video liegt
        schon als twin in der Bibliothek. Der Auftrag merkt sich den Zwilling
        (für den Hinweis in der Downloadliste), der Feed-Eintrag gilt als
        erledigt."""
        logger.info(f"[REUPLOAD] {vid} ist dasselbe Video wie {twin.id} - nicht geladen")
        await db.execute(
            "UPDATE jobs SET metadata = json_set(COALESCE(metadata, '{}'), '$.same_as', json(?)) WHERE id = ?",
            (twin.model_dump_json(), job_id))
        await db.execute(
            """UPDATE rss_entries SET feed_status = 'dismissed', dismissed = 1
               WHERE video_id = ? AND COALESCE(feed_status, 'active') = 'active'""", (vid,))
        await job_service.complete(job_id, f"Schon vorhanden: {twin.title[:80]}")
        await self._stage(job_id, vid, "done", 1.0, "Schon vorhanden, nicht geladen")

    async def _after_stop(self, job_id: int, vid: str, reason: str):
        """Der Nutzer hat mitten im Laden angehalten oder abgebrochen.
        Angehalten: zurück in die Warteschlange; die Teildatei im Arbeitsordner
        bleibt, beim Fortsetzen lädt es dort weiter. Abgebrochen: der Job steht
        schon auf abgebrochen, die Teildateien kommen weg."""
        if reason == STOP_PAUSE:
            await job_service.requeue(job_id, reset_retry=False, reset_progress=False)
            label = "Angehalten - lädt beim Fortsetzen an dieser Stelle weiter"
            logger.info(f"Download #{job_id} ({vid}) angehalten, wieder eingereiht")
            status = "queued"
        else:
            job_service.clear_cancel(job_id)
            shutil.rmtree(staging_dir(vid), ignore_errors=True)
            label = "Abgebrochen"
            logger.info(f"Download #{job_id} ({vid}) abgebrochen, Teildateien entfernt")
            status = "cancelled"
        await self._ws_broadcast({"job_id": job_id, "queue_id": job_id, "video_id": vid, "status": status,
                                  "stage": status, "stage_label": label})

    async def _download(self, job_id: int, vid: str, url: str, opts: dict, meta: dict):
        # Tracking fürs Retry-Hook: welcher Job läuft gerade?
        self._current_job_id = job_id
        self._current_video_id = vid
        try:
            return await self._download_inner(job_id, vid, url, opts, meta)
        finally:
            self._current_job_id = None
            self._current_video_id = None

    async def _download_inner(self, job_id: int, vid: str, url: str, opts: dict, meta: dict):
        quality = opts.get("quality", DEFAULT_QUALITY)
        fmt = opts.get("format", DEFAULT_FORMAT)
        merge = opts.get("merge_audio", True)
        req_itag = opts.get("itag")
        req_audio_itag = opts.get("audio_itag")
        is_audio_only = opts.get("audio_only", False) or quality == "audio_only"
        codec_order = CODEC_ORDERS.get(await setting_values.get("download.codec"), CODEC_ORDERS["kompatibel"])

        # Geladen wird in einen lokalen Arbeitsordner (staging_dir), nicht auf
        # die Medienfreigabe. Erst ein vollständiges, geprüftes Ergebnis ersetzt
        # die bisherige Datei (_promote). Ein fehlgeschlagener Lauf lässt das
        # vorhandene Video damit unberührt - wichtig beim erneuten Laden.
        final_dir = VIDEOS_DIR / vid
        vdir = staging_dir(vid)
        vdir.mkdir(parents=True, exist_ok=True)
        # Teile eines Downloads von vor TV-3 im Video-Ordner sind nicht fortsetzbar: einmal wegräumen
        shutil.rmtree(final_dir / STAGING_DIRNAME, ignore_errors=True)
        dl = {"phase": "audio" if is_audio_only else "video", "done": 0, "total": 0}

        def _on_progress(stream, chunk, remaining):
            total = stream.filesize
            if total <= 0:
                return
            done = total - remaining
            dl["done"] = done
            dl["total"] = total
            pct = done / total

            if dl["phase"] == "video":
                overall = 0.05 + pct * 0.55
            elif is_audio_only:
                overall = 0.05 + pct * 0.85
            else:
                overall = 0.60 + pct * 0.30

            now_t = time.time()
            if now_t - _last_ws_time.get(job_id, 0) < WS_THROTTLE:
                return
            _last_ws_time[job_id] = now_t

            # Rate + ETA aus rollendem 10s-Fenster der Progress-Samples
            samples = self._rate_samples.setdefault(job_id, [])
            samples.append((now_t, done))
            cutoff = now_t - 10.0
            while samples and samples[0][0] < cutoff:
                samples.pop(0)
            eta_sec = None
            rate_bps = None
            if len(samples) >= 2:
                dt = samples[-1][0] - samples[0][0]
                db = samples[-1][1] - samples[0][1]
                if dt > 0.2 and db > 0:
                    rate_bps = db / dt
                    remaining_bytes = max(0, total - done)
                    eta_sec = int(remaining_bytes / rate_bps) if rate_bps > 0 else None

            mb_d = done / 1048576
            mb_t = total / 1048576
            phase_label = "Video" if dl["phase"] == "video" else "Audio"
            label_parts = [f"{phase_label}: {mb_d:.1f}/{mb_t:.1f} MB ({pct*100:.0f}%)"]
            if eta_sec is not None and eta_sec > 0:
                if eta_sec < 60:
                    label_parts.append(f"~{eta_sec}s")
                elif eta_sec < 3600:
                    label_parts.append(f"~{eta_sec // 60}min {eta_sec % 60}s")
                else:
                    label_parts.append(f"~{eta_sec // 3600}h {(eta_sec % 3600) // 60}min")
            if rate_bps and rate_bps > 10_000:
                mbps = rate_bps / 1_048_576
                if mbps >= 1:
                    label_parts.append(f"{mbps:.1f} MB/s")
                else:
                    label_parts.append(f"{rate_bps/1024:.0f} KB/s")

            self._ws_broadcast_sync({
                "job_id": job_id, "queue_id": job_id, "video_id": vid, "status": "active",
                "progress": round(overall, 3),
                "stage": f"downloading_{dl['phase']}",
                "stage_label": " · ".join(label_parts),
                "bytes_done": done, "bytes_total": total,
                "eta_seconds": eta_sec,
                "rate_bps": rate_bps,
            })

        def _do():
            # Anhalten und Abbrechen greifen sofort, auch mitten im Laden
            yt = make_youtube(url, on_progress_callback=_on_progress,
                              should_stop=lambda: job_service.stop_reason(job_id))
            vs = None
            aus = None
            adaptive = False

            if is_audio_only:
                # Audio-only: spezifischer Audio-itag oder best
                if req_audio_itag:
                    vs = yt.streams.get_by_itag(req_audio_itag)
                else:
                    vs = yt.streams.get_audio_only()
            elif req_itag:
                vs = yt.streams.get_by_itag(req_itag)
                # Wenn Video-only Stream → Audio dazu
                if vs and not vs.is_progressive:
                    adaptive = True
                    if req_audio_itag:
                        aus = yt.streams.get_by_itag(req_audio_itag)
                    elif merge:
                        aus = yt.streams.get_audio_only()
            else:
                progressive = self._pick_progressive(yt, quality, fmt)
                separate = self._pick_adaptive_video(yt, quality, codec_order) if merge else None
                vs = self._closest_to_wish(quality, progressive, separate)
                if vs is not None and vs is separate and vs is not progressive:
                    aus = yt.streams.get_audio_only()
                    adaptive = True
                if not vs:
                    vs = yt.streams.get_highest_resolution()
            if not vs:
                raise ValueError("Kein passender Stream")

            dl["phase"] = "audio" if is_audio_only else "video"
            suffix = vs.subtype or ("m4a" if is_audio_only else "mp4")
            vf = f"{'audio' if is_audio_only else 'video'}_tmp.{suffix}"
            vpath = vs.download(output_path=str(vdir), filename=vf)

            apath = None
            if adaptive and aus:
                dl["phase"] = "audio"
                dl["done"] = 0
                dl["total"] = 0
                af = f"audio_tmp.{aus.subtype or 'mp4'}"
                apath = aus.download(output_path=str(vdir), filename=af)

            si = {
                "type": vs.type, "itag": vs.itag, "mime": vs.mime_type,
                "quality": getattr(vs, "resolution", None) or getattr(vs, "abr", None),
                "codec": vs.codecs[0] if vs.codecs else None,
            }
            return vpath, apath, adaptive, si

        stage_name = "downloading_audio" if is_audio_only else "downloading_video"
        stage_label = "Audio wird heruntergeladen…" if is_audio_only else "Video wird heruntergeladen…"
        await self._stage(job_id, vid, stage_name, 0.06, stage_label)

        vpath, apath, adaptive, si = await asyncio.get_event_loop().run_in_executor(None, _do)

        final = vpath
        if adaptive and apath:
            duration = meta.get("duration", 0) or 0
            await self._stage(job_id, vid, "merging", 0.90, "FFmpeg: Merge wird vorbereitet…")
            final = await self._ffmpeg_merge(vdir, vpath, apath, duration, job_id, vid)

        # Integritäts-Check + Selbstheilung: bei Nicht-Audio-only MUSS Audio da sein.
        # Unter dem web/default-Client (SABR) gibt es für manche Videos keine
        # progressiven Formate mehr → der Fallback lädt einen Video-only-Stream und
        # finalisiert ihn (merge=False) → kein Ton. Statt zu scheitern laden wir die
        # Audiospur NACH und mergen sie an — der Download heilt sich selbst.
        if not is_audio_only:
            has_audio = await asyncio.get_event_loop().run_in_executor(
                None, self._has_audio_stream, final)
            if not has_audio:
                logger.warning(f"[AUDIO-RECOVERY] {vid}: video-only erkannt – lade Audiospur nach & merge")
                recovered = await self._recover_audio(vdir, final, url, meta, job_id, vid)
                ok = recovered and await asyncio.get_event_loop().run_in_executor(
                    None, self._has_audio_stream, recovered)
                if ok:
                    final = recovered
                    logger.info(f"[AUDIO-RECOVERY] {vid}: Audiospur erfolgreich nachgeladen")
                else:
                    raise RuntimeError(
                        "Audiospur fehlt (video-only) und Nachladen fehlgeschlagen")

        final = await asyncio.get_event_loop().run_in_executor(
            None, self._promote, Path(final), final_dir, is_audio_only)
        shutil.rmtree(vdir, ignore_errors=True)
        fsize = Path(final).stat().st_size
        return str(final), fsize, si, adaptive

    @staticmethod
    def _promote(staged: Path, final_dir: Path, is_audio_only: bool) -> Path:
        """Fertige Datei aus dem Arbeitsordner an ihren endgültigen Platz
        setzen (video.<ext> bzw. audio.<ext>). Liegt der Arbeitsordner auf einem
        anderen Datenträger (lokal, Ziel auf dem NAS), kommt die Datei erst unter
        einem verborgenen Namen neben das Ziel und wird dann umbenannt. os.replace
        tauscht atomar: ein laufender Abspielvorgang behält die alte Datei, neue
        Zugriffe sehen die neue."""
        if staged.stat().st_size < MIN_MEDIA_BYTES:
            raise RuntimeError(
                f"Download unvollständig: {staged.name} hat nur {staged.stat().st_size} Bytes")
        final_dir.mkdir(parents=True, exist_ok=True)
        target = final_dir / f"{'audio' if is_audio_only else 'video'}{staged.suffix}"
        if gleicher_datentraeger(staged, final_dir):
            os.replace(staged, target)
            return target
        neu = final_dir / f".{target.name}.neu"
        try:
            shutil.copyfile(staged, neu)
            with open(neu, "rb+") as f:
                os.fsync(f.fileno())
            os.replace(neu, target)
        except BaseException:
            neu.unlink(missing_ok=True)
            raise
        staged.unlink()
        return target

    async def _recover_audio(self, vdir: Path, video_path: str, url: str,
                             meta: dict, job_id: int, vid: str):
        """Rettet eine video-only Datei: passende Audiospur nachladen + mergen.
        Returns Pfad zur gemergten Datei oder None wenn kein Audio beschaffbar."""
        def _dl_audio():
            from app.utils.pytube_client import make_youtube
            yt = make_youtube(url)
            aus = yt.streams.get_audio_only()
            if not aus:
                return None
            af = f"audio_recover.{aus.subtype or 'm4a'}"
            return aus.download(output_path=str(vdir), filename=af)
        try:
            apath = await asyncio.get_event_loop().run_in_executor(None, _dl_audio)
        except Exception as e:
            logger.warning(f"[AUDIO-RECOVERY] {vid}: Audio-Download fehlgeschlagen: {e}")
            return None
        if not apath:
            logger.warning(f"[AUDIO-RECOVERY] {vid}: keine Audiospur verfügbar")
            return None
        duration = meta.get("duration", 0) or 0
        await self._stage(job_id, vid, "merging", 0.92, "Audiospur nachladen & mergen…")
        try:
            return await self._ffmpeg_merge(vdir, video_path, apath, duration, job_id, vid)
        except Exception as e:
            logger.warning(f"[AUDIO-RECOVERY] {vid}: Merge fehlgeschlagen: {e}")
            return None

    @staticmethod
    def _parse_wait_seconds(text: str) -> int:
        """Zeitangabe aus einem Live-/Premiere-Fehlertext in Sekunden.
        Erkennt z.B. 'premieres in 6 hours', 'begin in 2 days', '30 minutes',
        auch kombiniert ('1 day 3 hours'). Summe aller gefundenen Einheiten;
        0 wenn nichts erkennbar ('in a few moments')."""
        if not text:
            return 0
        units = {"day": 86400, "hour": 3600, "min": 60, "sec": 1}
        total = 0
        for num, unit in re.findall(r"(\d+)\s*(day|hour|min(?:ute)?|sec(?:ond)?)s?", text.lower()):
            for key, mult in units.items():
                if unit.startswith(key):
                    total += int(num) * mult
                    break
        return total

    @staticmethod
    def _has_audio_stream(path: str) -> bool:
        """True, wenn die Datei mindestens eine Audiospur enthält (ffprobe)."""
        try:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a",
                 "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
                capture_output=True, text=True, timeout=30,
            )
            return "audio" in (r.stdout or "")
        except Exception:
            # Im Zweifel NICHT fälschlich als kaputt markieren (ffprobe-Problem ≠ fehlender Ton)
            return True

    async def _ffmpeg_merge(self, vdir: Path, vpath: str, apath: str,
                            duration: float = 0, job_id: int = 0, vid: str = "") -> str:
        """FFmpeg Merge mit Live-Fortschritt via stderr-Parsing.

        Robustheit: die echte ffmpeg-Fehlermeldung wird eingefangen & geloggt
        (nicht nur der Exit-Code). Scheitert der schnelle 'copy'-Merge (z.B. weil
        der Videostream unter SABR leicht abgeschnitten ist), folgt EIN toleranter
        Retry mit fehler-toleranten Demux-Flags, der solche Reste noch rettet.
        """
        out = str(vdir / "video.mp4")
        # Ton schon AAC (die Regel bei m4a): nur kopieren, sonst rechnete der Pi jedes Mal den Ton neu (MR-19)
        ton = await ffmpeg_runner.ton_fuer_mp4(Path(apath))

        async def _run(pre_input_flags):
            """Ein ffmpeg-Lauf. Returns (returncode, letzte_diagnose_zeilen)."""
            cmd = (["ffmpeg", "-y", *pre_input_flags,
                    "-i", vpath, "-i", apath,
                    "-c:v", "copy", *ton,
                    "-movflags", "+faststart",
                    "-progress", "pipe:2", out])
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            errbuf: list[str] = []   # echte Diagnosezeilen (kein progress key=value)
            last_ws = 0.0
            merge_started = time.time()
            current_time_us = 0

            while True:
                line = await proc.stderr.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()

                # FFmpeg -progress gibt z.B. "out_time_us=12345678"
                if text.startswith("out_time_us="):
                    try:
                        current_time_us = int(text.split("=", 1)[1])
                    except (ValueError, IndexError):
                        pass
                # Fallback: klassisches "time=HH:MM:SS.xx" aus stderr
                elif "time=" in text:
                    m = re.search(r"time=(\d+):(\d+):(\d+)\.(\d+)", text)
                    if m:
                        h, mi, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
                        current_time_us = (h * 3600 + mi * 60 + s) * 1_000_000 + ms * 10_000
                elif text and "=" not in text:
                    # echte Meldung (Warnung/Fehler) – für Diagnose merken (nur Tail)
                    errbuf.append(text)
                    if len(errbuf) > 40:
                        del errbuf[:20]

                # WS-Update (max alle 500ms)
                now_t = time.time()
                if current_time_us > 0 and now_t - last_ws >= 0.5:
                    last_ws = now_t
                    current_sec = current_time_us / 1_000_000
                    elapsed = now_t - merge_started

                    if duration > 0:
                        merge_pct = min(current_sec / duration, 1.0)
                        # Merge-Phase liegt bei 0.90–0.96
                        overall = 0.90 + merge_pct * 0.06
                        eta_sec = (elapsed / merge_pct * (1 - merge_pct)) if merge_pct > 0.01 else 0
                        eta_str = f" · ~{int(eta_sec)}s" if eta_sec > 1 else ""
                        label = f"Merge: {current_sec:.0f}/{duration:.0f}s ({merge_pct*100:.0f}%){eta_str}"
                    else:
                        overall = 0.93
                        label = f"Merge: {current_sec:.0f}s verarbeitet…"

                    await self._stage(job_id, vid, "merging", round(overall, 3), label)

            await proc.wait()
            return proc.returncode, errbuf[-6:]

        rc, errtail = await _run([])
        if rc != 0:
            detail = " | ".join(errtail) or "keine Details"
            logger.warning(
                f"[MERGE] {vid}: copy-Merge fehlgeschlagen (code {rc}): {detail} "
                f"– toleranter Retry")
            # Toleranter Retry: abgeschnittene/leicht kaputte Demux-Reste überspringen
            rc, errtail = await _run(
                ["-err_detect", "ignore_err", "-fflags", "+genpts+discardcorrupt"])
        if rc != 0:
            detail = " | ".join(errtail) or "keine Details"
            raise RuntimeError(f"FFmpeg Fehler (code {rc}): {detail}")

        # Temp-Dateien aufräumen
        for f in (vpath, apath):
            try:
                os.remove(f)
            except OSError:
                pass
        return out

    def _closest_to_wish(self, quality, progressive, separate):
        """Zwischen fertigem Stream (Bild+Ton) und getrenntem Videostream den
        wählen, der der gewünschten Qualität am nächsten kommt, ohne sie zu
        überschreiten. Früher wurde der getrennte Stream nur ab 1080p geprüft:
        wer 720p oder 480p einstellte, bekam meist 360p, weil es fertige
        Streams kaum noch in höherer Auflösung gibt."""
        candidates = [s for s in (progressive, separate) if s is not None]
        if not candidates:
            return None
        if quality == "best" or not str(quality).rstrip("p").isdigit():
            # Höchste Auflösung; bei Gleichstand der fertige Stream (kein Merge nötig)
            return max(candidates, key=lambda s: (self._res_num(s), s is progressive))
        target = int(str(quality).rstrip("p"))
        within = [s for s in candidates if 0 < self._res_num(s) <= target]
        if within:
            return max(within, key=lambda s: (self._res_num(s), s is progressive))
        # Alles liegt über dem Wunsch: das Kleinste nehmen
        return min(candidates, key=lambda s: (self._res_num(s) or 10**6, s is not progressive))

    def _pick_progressive(self, yt, quality, fmt):
        if quality == "audio_only":
            return yt.streams.get_audio_only()
        if quality == "best":
            return yt.streams.get_highest_resolution()
        res = {"1080p":"1080p","720p":"720p","480p":"480p","360p":"360p","240p":"240p","144p":"144p"}.get(quality,"720p")
        s = yt.streams.filter(progressive=True, resolution=res, subtype=fmt).first()
        if s: return s
        s = yt.streams.filter(progressive=True, resolution=res).first()
        if s: return s
        return yt.streams.filter(progressive=True).order_by("resolution").desc().first()

    def _pick_adaptive_video(self, yt, quality, codec_order=("h264", "vp9", "av1")):
        """Videostrom (ohne Ton) zur gewünschten Qualität.

        Regel: Wenn der Nutzer eine konkrete Auflösung wählt (144p-2160p),
        bekommt er genau diese Auflösung (falls verfügbar) - NIE mehr!
        Erst wenn die exakte Auflösung nicht da ist, wird die nächst-kleinere
        unter dem Ziel gewählt (kein Upscale zu 4K bei Wunsch 1080p).
        'best' nimmt die höchste verfügbare.
        Innerhalb einer Auflösung entscheidet codec_order (Einstellung
        download.codec); früher kam der Codec zufällig (HELF-242).
        """
        all_video = list(yt.streams.filter(adaptive=True, type="video"))
        if not all_video:
            return None

        def _h(s):
            r = getattr(s, "resolution", "") or ""
            if r.endswith("p") and r[:-1].isdigit():
                return int(r[:-1])
            return 0

        def _best_codec(streams):
            return min(streams, key=lambda s: codec_rank(s, codec_order))

        def _at(height):
            return _best_codec([s for s in all_video if _h(s) == height])

        heights = sorted({_h(s) for s in all_video if _h(s) > 0}, reverse=True)
        target = {"2160p": 2160, "1440p": 1440, "1080p": 1080, "720p": 720,
                  "480p": 480, "360p": 360, "240p": 240, "144p": 144}.get(quality)
        if not heights:
            return _best_codec(all_video)
        if quality == "best" or not target:
            return _at(heights[0])
        # Exakt passende oder nächst-kleinere Auflösung (nie höher als gewünscht);
        # liegt alles darüber, die kleinste (nie mehr als nötig)
        below = [h for h in heights if h <= target]
        return _at(below[0] if below else heights[-1])

    def _res_num(self, s):
        if not s: return 0
        r = getattr(s, "resolution", "0p") or "0p"
        return int(r.replace("p","")) if r.replace("p","").isdigit() else 0

    async def _dl_thumbnail(self, vid: str, url: str) -> Optional[str]:
        import httpx
        tdir = THUMBNAILS_DIR / vid
        tp = tdir / "thumbnail.jpg"
        if tp.exists():
            return str(tp)
        tdir.mkdir(parents=True, exist_ok=True)
        try:
            await rate_limiter.acquire("thumbnail")
            from app.utils import source_net
            async with source_net.async_client() as c:
                r = await c.get(url, follow_redirects=True, timeout=15)
                r.raise_for_status()
                tp.write_bytes(r.content)
                rate_limiter.success("thumbnail")
                return str(tp)
        except Exception as e:
            rate_limiter.error("thumbnail", str(e)[:200])
            logger.warning(f"Thumb fail {vid}: {e}")
            return None

    async def download_subtitles(self, video_id: str, lang: str = "de") -> dict:
        """Untertitel für ein Video herunterladen.
        Findet sowohl manuelle ('de') als auch auto-generierte ('a.de') Untertitel.
        Speichert als echtes WebVTT-Format.

        Rate-Limiting:
          - Video-Metadaten-Call: rate_limiter 'pytubefix'
          - Pro Caption-Download (timedtext-API): rate_limiter 'caption' (≥2s)
          - Bei HTTP 429 auf einer Caption: breche ab statt alle Sprachen zu hämmern
        """
        from app.config import SUBTITLES_DIR

        sdir = SUBTITLES_DIR / video_id
        sdir.mkdir(parents=True, exist_ok=True)

        await rate_limiter.acquire("pytubefix")

        # 1) Verfügbare Captions bestimmen (ein Metadaten-Call)
        loop = asyncio.get_event_loop()
        def _list_caps():
            yt = make_youtube(f"https://www.youtube.com/watch?v={video_id}")
            return list(yt.captions)
        try:
            caps = await loop.run_in_executor(None, _list_caps)
            rate_limiter.success("pytubefix")
        except Exception as e:
            rate_limiter.error("pytubefix", str(e))
            raise ValueError(f"Untertitel-Metadaten fehlgeschlagen: {e}")

        # 2) Passende Captions filtern
        def _matches(code: str) -> bool:
            return (
                lang == "all"
                or code == lang or code.startswith(f"{lang}-")
                or code == f"a.{lang}" or code.startswith(f"a.{lang}-")
            )
        matching = [c for c in caps if _matches(c.code)]
        # Schlankes Log: nur Anzahl + matchende, nicht alle 150+ Sprachen
        logger.info(
            f"[SUBS] {video_id}: {len(caps)} Captions verfügbar, "
            f"{len(matching)} treffen lang={lang}"
        )

        # 3) Pro Caption: Download mit eigenem Rate-Limit; 429 → Abbruch der Session
        downloaded = []
        aborted_429 = False
        for cap in matching:
            if aborted_429:
                break
            code = cap.code
            vtt_path = sdir / f"{code}.vtt"
            await rate_limiter.acquire("caption")

            def _dl_one():
                srt_text = cap.generate_srt_captions()
                vtt_text = _srt_to_vtt(srt_text)
                vtt_path.write_text(vtt_text, encoding="utf-8")
                return {"code": code, "name": cap.name or code, "path": str(vtt_path)}

            try:
                entry = await loop.run_in_executor(None, _dl_one)
                downloaded.append(entry)
                rate_limiter.success("caption")
                logger.info(f"[SUBS] {video_id}: {code} gespeichert")
            except Exception as e:
                err = str(e)
                rate_limiter.error("caption", err[:200])
                if "429" in err or "too many requests" in err.lower():
                    logger.warning(
                        f"[SUBS] {video_id}: 429 bei {code} – restliche Untertitel "
                        f"übersprungen (werden beim nächsten Aufruf retryed)"
                    )
                    aborted_429 = True
                else:
                    logger.warning(f"[SUBS] {video_id}/{code} fehlgeschlagen: {err[:120]}")

        return {"video_id": video_id, "subtitles": downloaded, "count": len(downloaded)}

    async def extract_audio(self, video_id: str, format: str = "mp3") -> dict:
        """Audio aus heruntergeladenem Video extrahieren."""
        from app.config import AUDIO_DIR

        video = await db.fetch_one("SELECT file_path FROM videos WHERE id = ? AND status = 'ready'", (video_id,))
        if not video or not video["file_path"]:
            raise ValueError(f"Video {video_id} nicht gefunden oder nicht bereit")

        src = Path(video["file_path"])
        if not src.exists():
            raise ValueError(f"Video-Datei nicht gefunden: {src}")

        adir = AUDIO_DIR / video_id
        adir.mkdir(parents=True, exist_ok=True)

        ext = {"mp3": "mp3", "m4a": "m4a", "flac": "flac", "ogg": "ogg"}.get(format, "mp3")
        codec_map = {"mp3": "libmp3lame", "m4a": "aac", "flac": "flac", "ogg": "libvorbis"}
        codec = codec_map.get(format, "libmp3lame")
        out_path = adir / f"audio.{ext}"

        args = ["-i", "{quelle}", "-vn", "-c:a", codec, *(["-q:a", "2"] if format == "mp3" else []), "{ziel}"]
        try:
            # Neukodieren: auf dem Mac, wenn die Leitstelle einen bereit hat, sonst hier (MR-19)
            await ffmpeg_runner.umwandeln(f"Ton als {ext}", src, out_path, args)
        except ffmpeg_runner.FfmpegFehler as e:
            raise RuntimeError(f"FFmpeg Fehler: {str(e)[-200:]}") from None

        fsize = out_path.stat().st_size
        logger.info(f"Audio extrahiert: {video_id} → {ext} ({fsize / 1024 / 1024:.1f} MB)")
        return {
            "video_id": video_id,
            "format": format,
            "path": str(out_path),
            "file_size": fsize,
        }

    # --- Queue CRUD (über jobs-Tabelle) ---

    async def get_queue(self) -> dict:
        items = await db.fetch_all(
            "SELECT * FROM jobs WHERE type='download' ORDER BY status='active' DESC, priority DESC, created_at ASC"
        )
        result = []
        for i in items:
            item = dict(i)
            meta = json.loads(item.get("metadata") or "{}")
            vid = meta.get("video_id")
            # Kompatibilität: queue_id = job id
            item["queue_id"] = item["id"]
            item["video_id"] = vid
            item["url"] = meta.get("url", "")
            item["download_options"] = json.dumps(meta.get("download_options", {}))
            item["same_as"] = meta.get("same_as")   # Reupload: das schon vorhandene Video
            # Titel anreichern falls noch generisch
            if vid and item.get("title", "").startswith("Download:"):
                row = await db.fetch_one("SELECT title FROM videos WHERE id = ?", (vid,))
                if not row:
                    row = await db.fetch_one("SELECT title FROM rss_entries WHERE video_id = ?", (vid,))
                if row:
                    item["title"] = row["title"]
            result.append(item)
        # Zähler zentral aus counts_service (eine Quelle der Wahrheit).
        from app.services.counts_service import counts_service as _cs
        qc = await _cs.queue_counts()
        return {
            "queue": result,
            "active_count": qc["active"],
            "queued_count": qc["queued"],
            "completed_count": qc["done"],            # innerhalb Retention (Kompat)
            "completed_today_count": qc["done_today"],  # NEU: seit Mitternacht
            "error_count": qc["error"],
            "parked_count": qc["parked"],
            "cancelled_count": qc["cancelled"],
            "retry_wait_count": qc["retry_wait"],
            "failed_count": qc["failed"],             # error+parked (cancelled separat)
        }

    async def cancel_download(self, job_id: int):
        await job_service.cancel(job_id)
        job = await job_service.get(job_id)
        vid = ""
        if job and job.get("metadata"):
            vid = job["metadata"].get("video_id", "")
        await self._ws_broadcast({"job_id": job_id, "queue_id": job_id, "video_id": vid,
                                   "status": "cancelled", "stage": "cancelled", "stage_label": "Abgebrochen"})

    async def retry_download(self, job_id: int):
        """Einzelnen Download erneut versuchen (Status: error/cancelled/retry_wait/parked → queued)."""
        job = await job_service.get(job_id)
        if job and job.get("status") in ("error", "cancelled", "retry_wait", "parked"):
            await job_service.requeue(job_id, reset_retry=True, reset_progress=True)

    async def retry_all_failed(self) -> int:
        """Alle fehlgeschlagenen Download-Jobs zurück in Queue (error/cancelled/retry_wait/parked)."""
        return await job_service.requeue_many(
            statuses=["error", "cancelled", "retry_wait", "parked"],
            job_type="download",
            reset_retry=True,
        )

    async def retry_with_delay(self, job_id: int, delay_minutes: int = 5):
        """Download mit Verzögerung erneut versuchen (Status: retry_wait mit retry_after)."""
        retry_after = future_sqlite(minutes=delay_minutes)
        await job_service.retry_wait(
            job_id,
            error=f"Verzögerter Retry: startet in {delay_minutes} min",
            retry_after=retry_after,
            retry_count=0,
        )

    async def clear_completed(self):
        await db.execute("DELETE FROM jobs WHERE type='download' AND status IN ('done','cancelled')")


download_service = DownloadService()
