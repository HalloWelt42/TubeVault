"""
Logdateien mit fester Obergrenze (TV-14).

Zwei Reihen im Ordner data/logs der schnellen Platte: "betrieb" mit allen Meldungen ab INFO und "fehler" nur mit
Fehlern. Jede Reihe besteht aus Stücken von höchstens SEGMENT. Überschreiten beide zusammen die Grenze aus den
Einstellungen (system.log_max_mb), gehen zuerst die ältesten Stücke des Betriebs, Fehler erst, wenn sonst nichts mehr
übrig ist. Geschrieben wird in einem eigenen Faden, damit eine langsame Platte keine Seite aufhält.

Von der Grenze geht ELSEWHERE_MB ab: So viel belegen höchstens die Ausgaben der Container bei Docker
(docker-compose.yml, logging) und die Logs der Skripte (scripts/umgebung.sh) zusammen.
"""
import asyncio
import logging
import logging.handlers
import queue
import threading
import time
from pathlib import Path

from app.config import LOGS_DIR

MB = 1024 * 1024
SEGMENT = 5 * MB
ELSEWHERE_MB = 100
SETTING = "system.log_max_mb"
CHECK_S = 60

OPERATION, ERRORS = "betrieb", "fehler"
_FORMAT = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


class LogFiles(logging.Handler):
    """Schreibt die Stücke und hält die Grenze ein."""

    def __init__(self, folder: Path, limit: int = (1024 - ELSEWHERE_MB) * MB, segment: int = SEGMENT):
        super().__init__(logging.INFO)
        self.folder, self.limit, self.segment = folder, limit, segment
        self._current: dict[str, Path] = {}
        self._guard = threading.RLock()

    def segments(self, kind: str) -> list[Path]:
        """Alle Stücke einer Reihe, das älteste zuerst (die Zeit steht im Namen)."""
        return sorted(self.folder.glob(f"{kind}-*.log"))

    def used(self) -> int:
        return sum(p.stat().st_size for kind in (OPERATION, ERRORS) for p in self.segments(kind))

    def emit(self, record: logging.LogRecord) -> None:
        text = (_FORMAT.format(record) + "\n").encode("utf-8", "replace")
        try:
            with self._guard:
                self._write(OPERATION, text)
                if record.levelno >= logging.ERROR:
                    self._write(ERRORS, text)
        except OSError:
            pass            # Platte weg oder voll: Die Meldung steht noch in der Ausgabe des Containers

    def _write(self, kind: str, text: bytes) -> None:
        path = self._current.get(kind) or next(reversed(self.segments(kind)), None)
        if path is None or not path.exists() or path.stat().st_size + len(text) > self.segment:
            path = self.folder / f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}.log"
            self.folder.mkdir(parents=True, exist_ok=True)
            path.touch()
            self._current[kind] = path
            self.trim()
        self._current[kind] = path
        with open(path, "ab") as f:
            f.write(text)

    def trim(self) -> None:
        """Hält die Grenze ein. Die beiden Stücke, in die gerade geschrieben wird, bleiben und sind eingerechnet."""
        with self._guard:
            open_now = set(self._current.values())
            room = self.limit - 2 * self.segment
            size = sum(p.stat().st_size for kind in (OPERATION, ERRORS) for p in self.segments(kind) if p not in open_now)
            for kind in (OPERATION, ERRORS):
                for path in self.segments(kind):
                    if size <= room:
                        return
                    if path not in open_now:
                        size -= path.stat().st_size
                        path.unlink(missing_ok=True)


files = LogFiles(LOGS_DIR)
_queue: queue.Queue = queue.Queue(maxsize=10_000)


class _Feeder(logging.handlers.QueueHandler):
    """Reicht Meldungen an den Schreibfaden. Kommt er nicht nach, fällt eine aus, statt den Betrieb anzuhalten."""

    def enqueue(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            pass


_feeder = _Feeder(_queue)
_feeder.setLevel(logging.INFO)
_listener = logging.handlers.QueueListener(_queue, files)


def start() -> None:
    logging.getLogger().addHandler(_feeder)
    _listener.start()


def stop() -> None:
    logging.getLogger().removeHandler(_feeder)
    _listener.stop()


def record_error(name: str, text: str) -> None:
    """Fehler, die nicht über logging kommen: abgewiesene Abrufe und Meldungen aus dem Browser."""
    if _feeder in logging.getLogger().handlers:
        _feeder.enqueue(logging.LogRecord(name, logging.ERROR, "", 0, text, None, None))


async def loop() -> None:
    """Übernimmt die Grenze aus den Einstellungen, auch wenn sie im Betrieb kleiner wird."""
    from app.services import setting_values
    while True:
        files.limit = (int(await setting_values.get(SETTING)) - ELSEWHERE_MB) * MB
        await asyncio.to_thread(files.trim)
        await asyncio.sleep(CHECK_S)
