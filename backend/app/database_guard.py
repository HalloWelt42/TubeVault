"""
TubeVault - Schutz der Datenbank vor Ausfällen (TV-14)

Fällt eine Platte aus oder ist sie beim Start nicht eingehängt, liegt am Ort der Datenbank nichts, eine leere Datei oder
eine alte, falsche. TubeVault darf dann nie still neu anfangen: Es wartet, sagt den Grund und macht weiter, sobald die
richtige Datenbank wieder da ist.

- check(): vor jedem Öffnen. Fehlt die Datei, ist sie leer, keine TubeVault-Datenbank oder nicht die von zuletzt, gibt es
  DatabaseUnavailable. Neu angelegt wird nur mit der Marke der bewussten Einrichtung (NEU_EINRICHTEN_MARKE).
- remember(): Kennung und Umfang der benutzten Datenbank in config/datenbank.json. Die Kennung steht in der Datenbank
  selbst (PRAGMA application_id), eine Sicherung trägt also dieselbe.
- replace(): tauscht die geschlossene Datenbank gegen eine geprüfte Kopie, in einem Schritt.
- watch(): im Betrieb. Verschwindet die Datei oder meldet SQLite Lesefehler, beendet sich TubeVault, statt ins Leere zu
  schreiben; der nächste Start wartet in app/startpruefung.py.

Achtung: Die Datei einer geöffneten Datenbank nie selbst öffnen und schließen. Das löst alle Sperren, die SQLite in
diesem Prozess hält, und kann die Datenbank beschädigen. watch() fragt deshalb nur den Dateistatus ab.
"""
import asyncio
import json
import logging
import os
import secrets
import shutil
import signal
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

from app import config

logger = logging.getLogger(__name__)

# Erlaubt einmalig eine neue Datenbank (einrichten.sh, einrichten.ps1); liegt neben ihr und wird danach entfernt
NEU_EINRICHTEN_MARKE = ".neu-einrichten"

# So viele Prüfungen in Folge müssen scheitern, bevor TubeVault sich beendet (ein kurzer Aussetzer zählt nicht)
WATCH_S = 10
FAILURES = 3
STAT_TIMEOUT_S = 8
# Hat eine Datenbank ohne Kennung weniger als diesen Anteil der zuletzt gezählten Videos, ist es die falsche
MIN_SHARE = 0.5


class DatabaseUnavailable(RuntimeError):
    """Die Datenbank ist nicht benutzbar; der Text nennt Grund und Abhilfe für den Nutzer."""


def memory_path() -> Path:
    return config.CONFIG_DIR / "datenbank.json"


def uri(path: Path, create: bool = False) -> str:
    """Adresse für SQLite, die ohne create nie eine Datei anlegt."""
    return f"file:{quote(str(path))}?mode={'rwc' if create else 'rw'}"


def copy_target_uri(path: Path) -> str:
    """Adresse für eine neue Kopie, die nur ihr eigener Lauf kennt, deshalb ohne Dateisperren: Auf einer Netzablage
    verweigert der Server sie mitunter sogar dem eigenen Prozess, und SQLite wartete dann ohne Ende (TV-20)."""
    return f"file:{quote(str(path))}?mode=rwc&nolock=1"


def _remembered(path: Path) -> dict:
    try:
        entry = json.loads(memory_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return entry if entry.get("pfad") == str(path) else {}


def _unusable(path: Path) -> str | None:
    """Was dagegen spricht, diese Datei als Datenbank zu benutzen, oder None. Nie für eine geöffnete Datenbank."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return "Die Datenbank fehlt. Meist ist die Platte nicht eingehängt oder ein Ordner in der .env stimmt nicht."
    except OSError as e:
        return f"Die Platte mit der Datenbank antwortet nicht ({e.strerror})."
    if size == 0:
        return "Die Datei der Datenbank ist leer. Bitte eine Sicherung zurückspielen."
    if not os.access(path, os.W_OK):
        return "Die Datenbank ist nur lesbar. Meist hat das System die Platte nach einem Fehler gesperrt."
    try:
        with closing(sqlite3.connect(uri(path), uri=True, timeout=30)) as connection:
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE name IN ('videos', 'settings')")}
            if tables != {"videos", "settings"}:
                return "Das ist keine Datenbank von TubeVault oder nur eine unvollständige Kopie. Bitte eine Sicherung zurückspielen."
            connection.execute("SELECT COUNT(*) FROM videos").fetchone()
    except sqlite3.Error as e:
        return f"Die Datenbank lässt sich nicht lesen ({e}). Bitte die Platte prüfen oder eine Sicherung zurückspielen."
    return None


def _wrong(path: Path) -> str | None:
    """Ob hier eine andere Datenbank liegt als zuletzt, etwa eine alte auf der Systemplatte."""
    last = _remembered(path)
    if not last:
        return None
    with closing(sqlite3.connect(uri(path), uri=True, timeout=30)) as connection:
        identity = connection.execute("PRAGMA application_id").fetchone()[0]
        videos = connection.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
    foreign = identity and last.get("kennung") and identity != last["kennung"]
    shrunk = not identity and videos < last.get("videos", 0) * MIN_SHARE
    if foreign or shrunk:
        return (f"Hier liegt eine andere Datenbank als zuletzt ({videos} statt {last.get('videos', 0)} Videos). Meist ist die "
                f"richtige Platte nicht eingehängt. Ist der Wechsel gewollt, die Datei {memory_path()} löschen.")
    return None


def check(path: Path, allow_create: bool = False) -> bool:
    """Darf diese Datenbank geöffnet werden? True, wenn eine neue angelegt werden soll; sonst DatabaseUnavailable."""
    marked = (path.parent / NEU_EINRICHTEN_MARKE).exists()
    problem = _unusable(path) or _wrong(path)
    if problem is None:
        return False
    empty = not path.exists() or path.stat().st_size == 0
    if empty and (allow_create or marked):
        return True
    raise DatabaseUnavailable(f"{problem} Erwartet unter {path}. TubeVault legt von selbst keine neue an.")


def replace(path: Path, source: Path) -> None:
    """Setzt source an die Stelle der geschlossenen Datenbank. Erst wird vollständig kopiert und geprüft, dann in einem
    Schritt getauscht: Bricht es vorher ab, bleibt die bisherige unberührt."""
    part = path.with_name(f".{path.name}.neu")
    try:
        shutil.copyfile(source, part)
        with open(part, "rb+") as f:
            os.fsync(f.fileno())
        if problem := _unusable(part):
            raise DatabaseUnavailable(f"Diese Sicherung ist nicht brauchbar: {problem}")
        for rest in ("-wal", "-shm"):
            path.with_name(path.name + rest).unlink(missing_ok=True)
        os.replace(part, path)
    finally:
        for rest in ("", "-wal", "-shm"):
            part.with_name(part.name + rest).unlink(missing_ok=True)
    memory_path().unlink(missing_ok=True)       # bewusster Wechsel: ab jetzt gilt diese


async def remember(database) -> None:
    """Merkt sich, welche Datenbank gerade benutzt wird; ohne Kennung bekommt sie eine."""
    identity = await database.fetch_val("PRAGMA application_id")
    if not identity:
        identity = secrets.randbelow(2**31 - 1) + 1
        await database.execute(f"PRAGMA application_id = {identity}")
    entry = {"pfad": str(database.db_path), "kennung": identity, "videos": await database.fetch_val("SELECT COUNT(*) FROM videos") or 0,
             "gemerkt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    target = memory_path()
    part = target.with_suffix(".teil")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(json.dumps(entry), encoding="utf-8")
        os.replace(part, target)
    except OSError as e:
        logger.warning(f"[DATENBANK] Merkdatei nicht geschrieben: {e}")


class Health:
    """Fehler der Platte, die SQLite im laufenden Betrieb meldet; watch() holt sie ab."""

    CODES = (sqlite3.SQLITE_IOERR, sqlite3.SQLITE_READONLY)

    def __init__(self) -> None:
        self.error: str | None = None

    def report(self, error: sqlite3.Error) -> None:
        if (getattr(error, "sqlite_errorcode", 0) or 0) & 0xFF in self.CODES:
            self.error = str(error)

    def take(self) -> str | None:
        error, self.error = self.error, None
        return error


health = Health()


async def _gone(path: Path) -> str | None:
    """Warum die geöffnete Datenbank gerade nicht erreichbar ist, oder None."""
    if error := health.take():
        return f"Fehler beim Zugriff: {error}"
    try:
        size = (await asyncio.wait_for(asyncio.to_thread(path.stat), STAT_TIMEOUT_S)).st_size
    except FileNotFoundError:
        return "die Datei ist verschwunden"
    except (OSError, asyncio.TimeoutError) as e:
        return f"die Platte antwortet nicht ({e or 'Zeitüberschreitung'})"
    return None if size else "die Datei ist leer"


def _stop() -> None:
    """Geordnet beenden; Docker startet neu, und die Startprüfung wartet auf die Datenbank."""
    os.kill(os.getpid(), signal.SIGTERM)
    asyncio.get_running_loop().call_later(20, os._exit, 1)     # hängt das Beenden an der toten Platte


async def watch(path: Path | None = None) -> None:
    """Hintergrundarbeit: beendet TubeVault, wenn die Datenbank im Betrieb wegbricht."""
    path = path or config.DB_PATH
    failures = 0
    while True:
        await asyncio.sleep(WATCH_S)
        reason = await _gone(path)
        failures = failures + 1 if reason else 0
        if reason:
            logger.error(f"[DATENBANK] Nicht erreichbar, {reason} ({failures} von {FAILURES}): {path}")
        if failures >= FAILURES:
            logger.critical("[DATENBANK] TubeVault hält an und wartet, bis die Datenbank wieder da ist")
            _stop()
            return
