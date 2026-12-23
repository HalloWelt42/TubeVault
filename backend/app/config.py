"""
TubeVault Backend – Konfiguration v1.5.1
© HalloWelt42 – Private Nutzung
"""

import os
from pathlib import Path

# Basis-Pfade
BASE_DIR = Path(__file__).parent.parent
DATA_DIR = Path(os.getenv("TUBEVAULT_DATA_DIR", "/app/data"))
CONFIG_DIR = Path(os.getenv("TUBEVAULT_CONFIG_DIR", "/app/config"))

# Unterverzeichnisse
VIDEOS_DIR = DATA_DIR / "videos"
AUDIO_DIR = DATA_DIR / "audio"
THUMBNAILS_DIR = DATA_DIR / "thumbnails"
METADATA_DIR = DATA_DIR / "metadata"
SUBTITLES_DIR = DATA_DIR / "subtitles"
AVATARS_DIR = DATA_DIR / "avatars"
BANNERS_DIR = DATA_DIR / "banners"
DB_DIR = DATA_DIR / "db"
EXPORTS_DIR = DATA_DIR / "exports"
TEMP_DIR = DATA_DIR / "temp"
SCAN_DIR = DATA_DIR / "scan"
RSS_THUMBS_DIR = DATA_DIR / "rss_thumbs"
TEXTS_DIR = DATA_DIR / "texts"
LOGS_DIR = DATA_DIR / "logs"           # begrenzte Logdateien (services/log_files.py)
# Arbeitsordner laufender Downloads (TV-3), je Video ein Unterordner. Gehört auf eine lokale Platte, nicht auf die
# Medienfreigabe: ein Download legt dort viele Teile an und löscht sie wieder, und ein NAS mit Papierkorb behielte
# jedes davon (2,6 TB bis 21.12.2026). Nicht unter TEMP_DIR, das "Temp leeren" ganz löscht, auch mitten im Download.
STAGING_DIR = Path(os.getenv("TUBEVAULT_STAGING_DIR") or DATA_DIR / "downloads")
# Eigene Musiksammlung (FLAC usw.), im Container nur lesend eingehängt
# (docker-compose: TUBEVAULT_MUSIC_SOURCE); Cover-Ablage beschreibbar daneben
MUSIC_FILES_DIR = DATA_DIR / "musik"
MUSIC_COVERS_DIR = DATA_DIR / "musik_cover"

# Datenbank
DB_PATH = DB_DIR / "tubevault.db"

# Sicherungen der Datenbank (services/sicherung.py), auf dem Pi bei den Medien
BACKUP_DIR = EXPORTS_DIR / "backups"
# Sicherungsregel, die eine Stelle für App und scripts/backup_db.sh; überschreibbar über die Umgebung bzw. die .env
# des Klons (docker-compose.yml reicht sie durch, leer heißt Vorgabe):
# regelmäßig frühestens am sicherung_abstand_tage-ten Kalendertag nach der jüngsten Sicherung, vor dem Ausrollen nur,
# wenn die jüngste älter ist als sicherung_vor_ausrollen_ab_stunden, höchstens sicherung_behalten Stände (mindestens 1)
SICHERUNG_ABSTAND_TAGE = int(os.getenv("TUBEVAULT_SICHERUNG_ABSTAND_TAGE") or 7)
SICHERUNG_VOR_AUSROLLEN_AB_STUNDEN = int(os.getenv("TUBEVAULT_SICHERUNG_VOR_AUSROLLEN_AB_STUNDEN") or 24)
SICHERUNG_BEHALTEN = max(1, int(os.getenv("TUBEVAULT_SICHERUNG_BEHALTEN") or 3))
# Stößt TubeVault die regelmäßige Sicherung selbst an? Ab Werk ja (docker-compose.yml); aus, wo ein Zeitplan
# scripts/backup_db.sh aufruft. Ohne Angabe aus, damit Entwicklung und Tests nichts anlegen
SICHERUNG_SELBST = (os.getenv("TUBEVAULT_SICHERUNG_SELBST") or "false").strip().lower() in ("true", "1", "ja")
# Prüfung "Videos ohne Datei" beim Start höchstens alle so viele Stunden (NETZ-37): ein Neustart durch den Wächter
# nach einem kurzen Aussetzer des NAS ändert am Bestand nichts und löst keine neue Prüfung aus
GHOST_PRUEFUNG_ABSTAND_STUNDEN = int(os.getenv("TUBEVAULT_GHOST_PRUEFUNG_ABSTAND_STUNDEN") or 24)

# Server
HOST = os.getenv("TUBEVAULT_HOST", "0.0.0.0")
PORT = int(os.getenv("TUBEVAULT_PORT", "8031"))

# Downloads
MAX_CONCURRENT_DOWNLOADS = int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "1"))
DEFAULT_QUALITY = os.getenv("DEFAULT_QUALITY", "720p")
DEFAULT_FORMAT = os.getenv("DEFAULT_FORMAT", "mp4")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", str(1024 * 1024)))  # 1MB

# Versioning
VERSION = "2.112.1"
APP_NAME = "TubeVault"

# CORS – immer offen, keine Einschränkungen
CORS_ORIGINS = ["*"]


def ensure_directories():
    """Alle Datenverzeichnisse erstellen falls nicht vorhanden."""
    for d in [VIDEOS_DIR, AUDIO_DIR, THUMBNAILS_DIR, METADATA_DIR,
              SUBTITLES_DIR, AVATARS_DIR, BANNERS_DIR, DB_DIR, EXPORTS_DIR, TEMP_DIR, RSS_THUMBS_DIR, TEXTS_DIR,
              SCAN_DIR, STAGING_DIR]:
        d.mkdir(parents=True, exist_ok=True)
