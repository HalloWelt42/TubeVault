"""Alle geparkten Downloads fortsetzen (Knopf in der Aktivitätenleiste)."""
from app.routers import jobs


async def test_nur_geparkte_downloads_kommen_zurueck(test_db, async_client_factory):
    for typ, status in (("download", "parked"), ("download", "parked"), ("download", "error"), ("cleanup", "parked")):
        await test_db.execute("INSERT INTO jobs (type, title, status) VALUES (?, 'x', ?)", (typ, status))
    async with await async_client_factory(jobs.router) as client:
        assert (await client.post("/api/jobs/unpark-all")).json() == {"unparked": 2}
    rows = await test_db.fetch_all("SELECT type, status FROM jobs ORDER BY id")
    assert [(r["type"], r["status"]) for r in rows] == [
        ("download", "queued"), ("download", "queued"), ("download", "error"), ("cleanup", "parked")]
