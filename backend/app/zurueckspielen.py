"""
TubeVault - Sicherung zurückspielen, wenn TubeVault selbst nicht startet (TV-14)

    docker compose stop tubevault-backend
    docker compose run --rm --no-deps tubevault-backend python -m app.zurueckspielen            zeigt die Sicherungen
    docker compose run --rm --no-deps tubevault-backend python -m app.zurueckspielen <Name>     spielt eine zurück
    docker compose start tubevault-backend

Die bisherige Datei bleibt unter anderem Namen neben der neuen liegen.
"""
import sys
import time

from app import config, database_guard


def main(names: list[str]) -> int:
    backups = sorted(config.BACKUP_DIR.rglob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not names:
        for path in backups:
            when = time.strftime("%d.%m.%Y %H:%M", time.localtime(path.stat().st_mtime))
            print(f"{when}  {path.stat().st_size / 1e6:9.1f} MB  {path.relative_to(config.BACKUP_DIR)}")
        print(f"{len(backups)} Sicherungen in {config.BACKUP_DIR}")
        return 0
    source = next((p for p in backups if str(p.relative_to(config.BACKUP_DIR)) == names[0]), None)
    if source is None:
        print(f"Diese Sicherung gibt es nicht: {names[0]}", file=sys.stderr)
        return 1
    current = config.DB_PATH
    if current.exists():
        kept = current.with_name(f"tubevault-vorher-{time.strftime('%Y%m%d-%H%M%S')}.db")
        for rest in ("", "-wal", "-shm"):
            part = current.with_name(current.name + rest)
            if part.exists():
                part.rename(kept.with_name(kept.name + rest))
        print(f"Bisherige Datenbank aufgehoben als {kept.name}")
    else:
        kept = None
    try:
        database_guard.replace(current, source)
    except Exception as e:
        if kept:
            for rest in ("", "-wal", "-shm"):
                part = kept.with_name(kept.name + rest)
                if part.exists():
                    part.rename(current.with_name(current.name + rest))
        print(f"Nichts verändert: {e}", file=sys.stderr)
        return 1
    print(f"Zurückgespielt: {source.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
