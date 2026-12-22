"""
TubeVault - Letzter Besuch im Feed

Was im Feed "neu" heißt, misst sich am letzten Besuch: alles, was seitdem
dazukam. Der Stand gilt für alle Geräte gemeinsam (eine Zeile).

  seen_id      bis hierher gesehen; daran misst sich der Zähler der Seitenleiste
  previous_id  Stand vor dem laufenden Besuch; daran misst sich die Ansicht
               "Neu", die sonst schon beim Öffnen leer wäre

Aufrufe im Abstand unter VISIT_GAP_MINUTES gehören zum selben Besuch: Neu
laden, zur Wiedergabe und zurück ändern an "Neu" nichts.

Gemessen wird an der laufenden Nummer der Einträge (id), nicht an der Zeit:
das trifft den Primärschlüssel und kostet auch bei Hunderttausenden nichts.
Nimmt ein Kanal seinen alten Bestand auf, sind das neue Nummern, aber keine
Neuigkeiten - es zählt nur, was höchstens FRESH_DAYS vor der Aufnahme erschien.
"""
from pydantic import BaseModel

from app.database import db
from app.services import feed_scope

VISIT_GAP_MINUTES = 30
FRESH_DAYS = 7

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS feed_visit (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    seen_id INTEGER NOT NULL,
    previous_id INTEGER NOT NULL,
    visited_at TEXT
);
"""


class Visit(BaseModel):
    since_id: int       # "Neu" in der Ansicht: alles mit größerer Nummer


async def install_schema(connection) -> None:
    """Tabelle anlegen; ohne Vorgeschichte gilt der letzte Tag als neu."""
    await connection.executescript(SCHEMA_SQL)
    await connection.execute(
        """INSERT OR IGNORE INTO feed_visit (id, seen_id, previous_id)
           SELECT 1, start, start FROM (
               SELECT COALESCE(MAX(id), 0) AS start FROM rss_entries WHERE created_at <= datetime('now', '-1 day'))
           WHERE NOT EXISTS (SELECT 1 FROM feed_visit)""")


def fresh_condition(alias: str = "r") -> str:
    """SQL-Bedingung mit einem Parameter (Nummer): seitdem dazugekommen und frisch erschienen."""
    return (f"({alias}.id > ? AND {alias}.published >= date({alias}.created_at, '-{FRESH_DAYS} days'))")


async def begin() -> Visit:
    """Der Feed wird geöffnet: Stand merken, der Zähler beginnt von vorn."""
    await db.execute(
        f"""UPDATE feed_visit SET
              previous_id = CASE WHEN visited_at IS NULL
                                   OR visited_at <= datetime('now', '-{VISIT_GAP_MINUTES} minutes')
                                 THEN seen_id ELSE previous_id END,
              seen_id = (SELECT COALESCE(MAX(id), 0) FROM rss_entries),
              visited_at = datetime('now')
            WHERE id = 1""")
    return Visit(since_id=await db.fetch_val("SELECT previous_id FROM feed_visit WHERE id = 1") or 0)


async def fresh_count() -> int:
    """Neu seit dem letzten Besuch (Zähler der Seitenleiste, Übersicht)."""
    from app.services import video_classifier
    seen = await db.fetch_val("SELECT seen_id FROM feed_visit WHERE id = 1") or 0
    return await db.fetch_val(
        f"""SELECT COUNT(*) FROM rss_entries r JOIN subscriptions s ON r.channel_id = s.channel_id
            WHERE {fresh_condition('r')} AND {feed_scope.new_entry('r')}"""
        + await video_classifier.without_shorts("r"), (seen,)) or 0
