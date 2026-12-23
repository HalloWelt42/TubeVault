"""
TubeVault - Startprüfung (TV-14)

Läuft vor dem eigentlichen Start (entrypoint.sh). Ist die Datenbank benutzbar, endet sie sofort. Sonst antwortet sie auf
Port 8031 jeder Anfrage mit 503 und dem Grund, damit die Oberfläche ihn zeigen kann, und prüft alle paar Sekunden neu.
Nach einer Minute endet sie mit Fehler, Docker startet neu: Eine Platte, die erst nach dem Container eingehängt wurde,
sieht er nur nach einem Neustart. So geht es ohne Zutun weiter, sobald sie da ist.
"""
import json
import logging
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import config
from app.database_guard import DatabaseUnavailable, check

RETRY_S = 5
RESTART_S = 60
logger = logging.getLogger("startpruefung")


def problem() -> str | None:
    try:
        check(config.DB_PATH)
    except DatabaseUnavailable as e:
        return str(e)
    return None


class _Notice(BaseHTTPRequestHandler):
    reason = ""

    def _answer(self) -> None:
        body = json.dumps({"stoerung": "datenbank", "detail": self.reason, "version": config.VERSION},
                          ensure_ascii=False).encode()
        self.send_response(503)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _answer

    def log_message(self, *args) -> None:
        pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%H:%M:%S")
    reason = problem()
    if reason is None:
        return
    logger.critical(reason)
    _Notice.reason = reason
    server = ThreadingHTTPServer((config.HOST, config.PORT), _Notice)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    until = time.monotonic() + RESTART_S
    while reason is not None:
        if time.monotonic() > until:
            sys.exit(1)
        _Notice.reason = reason
        time.sleep(RETRY_S)
        reason = problem()
    server.shutdown()
    server.server_close()
    logger.info("Die Datenbank ist wieder da, TubeVault startet")


if __name__ == "__main__":
    main()
