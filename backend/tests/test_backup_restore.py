"""Zurückspielen über die Schnittstelle (routers/backup): der bisherige Stand bleibt, wenn etwas scheitert (TV-14)."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.routers import backup


@pytest.fixture
async def client(test_db, make_test_app, tmp_path, monkeypatch):
    ordner = tmp_path / "backups"
    ordner.mkdir()
    monkeypatch.setattr(backup, "BACKUP_DIR", ordner)
    monkeypatch.setattr(backup, "DB_DIR", test_db.db_path.parent)
    async with AsyncClient(transport=ASGITransport(app=make_test_app(backup.router)), base_url="http://test") as c:
        yield c


async def test_zurueckspielen_und_fehlerfall(client, test_db):
    if test_db.db_path.name != "tubevault.db":
        pytest.skip("Testdatenbank heißt anders")
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('a', 'A', 'ready')")
    await test_db.copy_to(backup.BACKUP_DIR / "tubevault_backup_1.db")
    await test_db.execute("INSERT INTO videos (id, title, status) VALUES ('b', 'B', 'ready')")
    (backup.BACKUP_DIR / "tubevault_backup_2.db").write_bytes(b"SQLite format 3\x00" + b"x" * 9000)

    antwort = await client.post("/api/backup/restore/tubevault_backup_2.db")
    assert antwort.status_code == 500 and "bisherige Stand gilt weiter" in antwort.json()["detail"]
    assert await test_db.fetch_val("SELECT COUNT(*) FROM videos") == 2

    antwort = await client.post("/api/backup/restore/tubevault_backup_1.db")
    assert antwort.status_code == 200
    assert await test_db.fetch_val("SELECT COUNT(*) FROM videos") == 1
    assert (backup.BACKUP_DIR / antwort.json()["safety_backup"]).exists()
