"""
TubeVault – Bedeutungssuche (Einbettungen) v1.0.0

Optionale Erweiterung zur Wortsuche: Jedes Video bekommt einen Vektor, der
seinen Inhalt beschreibt (Titel, Kanal, Tags, Anfang der Beschreibung). Eine
Suchanfrage wird ebenso in einen Vektor gewandelt; ähnliche Vektoren sind
inhaltlich verwandte Videos - auch wenn kein Wort übereinstimmt ("Brot
backen" findet "Sauerteig ansetzen").

Die Vektoren rechnet ein lokaler KI-Dienst mit OpenAI-kompatibler
Schnittstelle (Einstellung ai.url, Modell EMBEDDING_MODEL). TubeVault
speichert sie und vergleicht selbst. Ist der Dienst aus oder nicht
erreichbar, arbeitet die Suche unverändert als reine Wortsuche - nichts
hängt davon ab.

Aufbau:
    video_embeddings   video_id → Vektor (float32) samt Modell und Textprüfsumme
    semantic_dirty     Warteliste geänderter Videos (per Trigger gefüllt)
"""
import asyncio
import functools
import hashlib
import json
import logging
import os
import ssl
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote

import certifi
import httpx
from pydantic import BaseModel

from app.database import db
from app.services import setting_values, shared_cache

logger = logging.getLogger(__name__)

# Änderungen an Videos merken. Die Beschreibung fehlt bewusst: sie liegt als
# Datei, und text_export merkt das Video beim Schreiben selbst vor (mark_dirty).
UPDATE_TRIGGER_SQL = """
CREATE TRIGGER IF NOT EXISTS trg_semantic_dirty_update
AFTER UPDATE OF title, channel_name, tags, status ON videos
BEGIN
    INSERT OR IGNORE INTO semantic_dirty (video_id) VALUES (new.id);
END;
"""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS video_embeddings (
    video_id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS semantic_dirty (
    video_id TEXT PRIMARY KEY
);
CREATE TRIGGER IF NOT EXISTS trg_semantic_dirty_insert AFTER INSERT ON videos
BEGIN
    INSERT OR IGNORE INTO semantic_dirty (video_id) VALUES (new.id);
END;
-- Vektoren der Transkript-Abschnitte. seq wächst mit jedem neuen Vektor:
-- so lädt die Suche nur nach, was seit dem letzten Mal dazukam.
CREATE TABLE IF NOT EXISTS chunk_embeddings (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    chunk_id INTEGER NOT NULL UNIQUE,
    model TEXT NOT NULL,
    vector BLOB NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_chunk_embedding_delete AFTER DELETE ON transcript_chunks
BEGIN
    DELETE FROM chunk_embeddings WHERE chunk_id = old.id;
END;
CREATE TRIGGER IF NOT EXISTS trg_semantic_delete AFTER DELETE ON videos
BEGIN
    DELETE FROM video_embeddings WHERE video_id = old.id;
    DELETE FROM semantic_dirty WHERE video_id = old.id;
END;
""" + UPDATE_TRIGGER_SQL

# Kleine Stapel: der KI-Dienst arbeitet nacheinander, eine Suchanfrage soll
# während des Einbettens nicht lange hinter einem Stapel warten.
_BATCH = 16
_DESCRIPTION_CHARS = 1200
_REQUEST_TIMEOUT_S = 300        # Stapelarbeit wartet in der Leitstelle, bis ein Rechner frei ist
_QUERY_TIMEOUT_S = 10           # so lange darf das Rechnen einer Anfrage dauern
_QUERY_WAIT_S = 10              # so lange wartet eine Suche vorher auf einen Platz; sonst gleich nur Wörter
_PROBE_TIMEOUT_S = 4
_AVAILABILITY_TTL_S = 60
_IDLE_PAUSE_S = 300
_START_DELAY_S = 45             # erst der Start, dann das Einbetten
_PRELOAD_DELAY_S = 10
# Welche Videos gelten als inhaltlich verwandt? Zwei Bedingungen, beide nötig:
#   1. Mindest-Ähnlichkeit. An echten Titeln gemessen (bge-m3): passende
#      Treffer ab etwa 0,50, Zufallstreffer bei sinnlosen Anfragen bis etwa 0,48.
#   2. Das Video ragt aus der Masse heraus: mindestens z Standardabweichungen
#      über dem Durchschnitt aller Videos. Das fängt Anfragen ab, zu denen
#      alles ein wenig passt.
# Wie streng, wählt der Nutzer in Stufen (Einstellung ai.precision als
# Standard, je Suche umstellbar; Wunsch 15.10.2026). "Ausgewogen" sind die
# früher fest eingebauten Werte.
@dataclass(frozen=True)
class Precision:
    label: str
    min_similarity: float
    min_z: float
    top_k: int            # höchstens so viele Videos und Textstellen


PRECISIONS: dict[str, Precision] = {
    "weit": Precision("Weit", 0.45, 1.5, 150),
    "ausgewogen": Precision("Ausgewogen", 0.50, 2.5, 80),
    "genau": Precision("Genau", 0.55, 3.0, 50),
    "sehr_genau": Precision("Sehr genau", 0.60, 3.5, 30),
}
DEFAULT_PRECISION = "ausgewogen"
OFF = "aus"           # nur für eine einzelne Suche: reine Wortsuche
# Modell des KI-Dienstes für die Einbettungen (mehrsprachig)
EMBEDDING_MODEL = "text-embedding-bge-m3"
SMALL_COLLECTION = 200   # darunter sagt die Streuung wenig

_available: tuple[float, bool] = (0.0, False)
# Wird gesetzt, wenn sich die KI-Einstellungen ändern
_wake = asyncio.Event()
# Vorladen und Suchen holen dieselben Daten nur einmal; getrennt, damit "Ähnliche Videos" nicht auf Abschnitte wartet
_loading_videos = asyncio.Lock()
_loading_passages = asyncio.Lock()
_matrix = None                  # (ids, numpy-Matrix, Stempel)
_query_cache: dict[tuple[str, str], list[float]] = {}


async def install_schema(connection) -> None:
    await connection.executescript(SCHEMA_SQL)
    # Binärschlüssel je Vektor (vector_store) samt Index, der ihn ohne die
    # Vektoren liefert; der frühere Index nur über das Modell ist darin enthalten
    try:
        await connection.execute("ALTER TABLE chunk_embeddings ADD COLUMN code BLOB")
    except Exception:
        pass  # Spalte existiert bereits
    await connection.executescript("""
        DROP INDEX IF EXISTS idx_chunk_embeddings_model;
        CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_codes ON chunk_embeddings(model, seq, chunk_id, code);
    """)


async def fill_codes(connection, table: str, key: str) -> int:
    """Fehlende Binärschlüssel aus den gespeicherten Vektoren nachtragen
    (einmalig nach dem Umbau; neue Vektoren bekommen ihn beim Speichern)."""
    from app.services import vector_store
    done = 0
    while True:
        cursor = await connection.execute(
            f"SELECT {key}, vector FROM {table} WHERE code IS NULL LIMIT 5000")
        rows = await cursor.fetchall()
        if not rows:
            return done
        codes = vector_store.codes_from_vectors(vector_store.vectors_from_bytes([row[1] for row in rows]))
        await connection.executemany(
            f"UPDATE {table} SET code = ? WHERE {key} = ?",
            [(code.tobytes(), row[0]) for code, row in zip(codes, rows)])
        await connection.commit()
        done += len(rows)


# ─── Einstellungen und Erreichbarkeit ─────────────────────────────────

@functools.cache
def tls_pruefung() -> ssl.SSLContext:
    """Zertifikatsprüfung für den KI-Dienst: die üblichen Stellen und dazu die Zertifikatsstelle aus TUBEVAULT_CA_DATEI
    (die Hausstelle, von der die Leitstelle im Heimnetz ihr HTTPS-Zertifikat hat)."""
    kontext = ssl.create_default_context(cafile=certifi.where())
    ca = os.environ.get("TUBEVAULT_CA_DATEI", "").strip()
    if ca:
        kontext.load_verify_locations(ca)
    return kontext


def ki_client(timeout: float, **kwargs) -> httpx.AsyncClient:
    """Der eine Weg zum KI-Dienst (direkt oder Leitstelle), mit der Zertifikatsprüfung oben."""
    return httpx.AsyncClient(timeout=timeout, verify=tls_pruefung(), **kwargs)


async def via_leitstelle() -> bool:
    return (await setting_values.get("ai.route")) == "leitstelle"


async def config() -> Optional[tuple[str, str]]:
    """(Adresse, Modell), wenn die Erweiterung eingeschaltet und eingerichtet ist. Die Adresse folgt dem
    Weg zum KI-Dienst: direkt (ai.url) oder über die Leitstelle (ai.leitstelle_url)."""
    if (await setting_values.get("ai.enabled")) != "true":
        return None
    key = "ai.leitstelle_url" if await via_leitstelle() else "ai.url"
    url = (await setting_values.get(key)).strip().rstrip("/")
    return (url, EMBEDDING_MODEL) if url else None


async def headers(purpose: str, background: bool = False) -> dict[str, str]:
    """Köpfe einer KI-Anfrage. Über die Leitstelle: Schlüssel, lesbarer Titel (prozentkodiert, Köpfe
    tragen nur ASCII) und bei Stapelarbeit der Vorrang Hintergrund und die Art Masse (Leitstelle
    docs/ARBEITSLOGIK.md, LS-24: Masse kommt nach jeder Einzelarbeit und rechnet nur auf einem ruhigen Mac).
    Direkt: keine."""
    if not await via_leitstelle():
        return {}
    result = {"X-Leitstelle-Titel": quote(f"TubeVault: {purpose}")}
    key = (await setting_values.get("ai.leitstelle_key")).strip()
    if key:
        result["Authorization"] = f"Bearer {key}"
    if background:
        result["X-Leitstelle-Prioritaet"] = "hintergrund"
        result["X-Leitstelle-Art"] = "masse"
    # Erlaubnisliste externer Modelle: ohne sie weicht die Leitstelle nie nach extern aus
    extern = (await setting_values.get("ai.leitstelle_extern")).strip()
    if extern:
        result["X-Leitstelle-Extern"] = quote(extern, safe=",")
    return result


async def embed_texts(texts: list[str], url: str, model: str, timeout: float,
                      purpose: str = "Einbetten", background: bool = False) -> list[list[float]]:
    async with ki_client(timeout) as client:
        response = await client.post(f"{url}/embeddings", json={"model": model, "input": texts},
                                     headers=await headers(purpose, background))
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda item: item.get("index", 0))
    return [item["embedding"] for item in data]


class Estimate(BaseModel):
    """Auskunft der Leitstelle, was mit einer Einbettung jetzt geschähe (POST /v1/einschaetzung)."""
    sofort: bool
    wartezeit_s: Optional[float] = None         # None: unbekannt
    abgelehnt: Optional[str] = None


async def estimate(url: str, model: str) -> Estimate:
    """Fragt nur nach, reiht nichts ein."""
    async with ki_client(_PROBE_TIMEOUT_S) as client:
        response = await client.post(f"{url}/einschaetzung", json={"model": model},
                                     headers=await headers("Bedeutungssuche"))
        response.raise_for_status()
    return Estimate.model_validate(response.json())


async def _probe(url: str, model: str) -> bool:
    """Nimmt der KI-Dienst Einbettungen an? Die Leitstelle sagt es ohne Auftrag; eine Probe-Einbettung wartete dort
    hinter anderer Arbeit, und ein beschäftigter Dienst galt als nicht erreichbar (HELF-190)."""
    if await via_leitstelle():
        return (await estimate(url, model)).abgelehnt is None
    await embed_texts(["bereit"], url, model, timeout=_PROBE_TIMEOUT_S, purpose="Erreichbarkeit prüfen")
    return True


async def query_ready(query: str) -> bool:
    """Vektor einer Suchanfrage besorgen, bevor die einzelnen Bereiche suchen (sie nehmen ihn aus dem Zwischenspeicher).
    False: Es dauerte zu lange oder scheiterte, dann bleibt es bei den Worttreffern."""
    cfg = await config()
    if not cfg or not query.strip() or not await available():
        return False
    try:
        if _query_key(query, cfg[1]) not in _query_cache and await via_leitstelle():
            expected = await estimate(*cfg)
            wait = 0 if expected.sofort else expected.wartezeit_s
            if expected.abgelehnt or wait is None or wait > _QUERY_WAIT_S:
                logger.info(f"[BEDEUTUNG] KI-Dienst beschäftigt (Wartezeit {wait} s), Suche nur nach Wörtern")
                return False
        await query_vector(query, *cfg)
        return True
    except Exception as e:
        logger.info(f"[BEDEUTUNG] Suche nur nach Wörtern: {e.__class__.__name__}: {e}")
        reset_availability()
        return False


async def available() -> bool:
    """Ist der KI-Dienst gerade erreichbar? (kurz zwischengespeichert)"""
    global _available
    checked, ok = _available
    if time.time() - checked < _AVAILABILITY_TTL_S:
        return ok
    cfg = await config()
    ok = False
    if cfg:
        try:
            ok = await _probe(*cfg)
        except Exception as e:
            logger.debug(f"[BEDEUTUNG] KI-Dienst nicht erreichbar: {e.__class__.__name__}")
    _available = (time.time(), ok)
    return ok


def reset_availability() -> None:
    """Erreichbarkeit neu prüfen und den Hintergrundlauf sofort wecken -
    nach dem Einschalten soll nicht erst die Ruhepause ablaufen."""
    global _available
    _available = (0.0, False)
    _wake.set()


# ─── Index pflegen ────────────────────────────────────────────────────

def document_text(title: str, channel: str | None, tags, description: str | None) -> str:
    """Der Text, der ein Video für die Bedeutungssuche beschreibt."""
    try:
        tag_list = json.loads(tags) if isinstance(tags, str) else (tags or [])
    except (ValueError, TypeError):
        tag_list = []
    parts = [title or "", f"Kanal: {channel}" if channel else "",
             "Stichworte: " + ", ".join(map(str, tag_list[:20])) if tag_list else "",
             (description or "")[:_DESCRIPTION_CHARS]]
    return "\n".join(p for p in parts if p).strip()


def pack_vector(vector: list[float]) -> bytes:
    import numpy as np
    array = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(array))
    return (array / norm if norm else array).tobytes()


def pack_with_code(vector: list[float]) -> tuple[bytes, bytes]:
    """Normierter Vektor und sein Binärschlüssel (vector_store), zum Speichern."""
    import numpy as np
    from app.services import vector_store
    packed = pack_vector(vector)
    return packed, vector_store.binary_code(np.frombuffer(packed, dtype=np.float32))


async def pending() -> int:
    return await db.fetch_val("SELECT COUNT(*) FROM semantic_dirty") or 0


async def index_batch(url: str, model: str) -> int:
    """Einen Stapel wartender Videos einbetten. Gibt die Zahl der bearbeiteten zurück."""
    from app.services.text_resolver import get_description

    ids = [r["video_id"] for r in await db.fetch_all(
        "SELECT video_id FROM semantic_dirty LIMIT ?", (_BATCH,))]
    if not ids:
        return 0
    todo: list[tuple[str, str, str]] = []   # (video_id, text, hash)
    for video_id in ids:
        row = await db.fetch_one(
            "SELECT id, title, channel_name, tags, status FROM videos WHERE id = ?", (video_id,))
        if not row or row["status"] != "ready":
            await db.execute("DELETE FROM video_embeddings WHERE video_id = ?", (video_id,))
            continue
        text = document_text(row["title"], row["channel_name"], row["tags"], await get_description(video_id))
        text_hash = hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()
        known = await db.fetch_val(
            "SELECT text_hash FROM video_embeddings WHERE video_id = ?", (video_id,))
        if known != text_hash:
            todo.append((video_id, text, text_hash))

    if todo:
        vectors = await embed_texts([text for _, text, _ in todo], url, model, timeout=_REQUEST_TIMEOUT_S,
                                     purpose="Videos für die Bedeutungssuche einbetten", background=True)
        for (video_id, _text, text_hash), vector in zip(todo, vectors):
            await db.conn.execute(
                """INSERT INTO video_embeddings (video_id, model, text_hash, vector)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(video_id) DO UPDATE SET model = excluded.model,
                       text_hash = excluded.text_hash, vector = excluded.vector,
                       updated_at = datetime('now')""",
                (video_id, model, text_hash, pack_vector(vector)))
    placeholders = ",".join("?" * len(ids))
    await db.conn.execute(f"DELETE FROM semantic_dirty WHERE video_id IN ({placeholders})", ids)
    await db.conn.commit()
    return len(ids)


async def mark_dirty(video_id: str) -> None:
    """Ein Video neu einbetten (z.B. nach geänderter Beschreibungsdatei)."""
    await db.execute("INSERT OR IGNORE INTO semantic_dirty (video_id) VALUES (?)", (video_id,))


async def mark_missing() -> None:
    """Videos ohne Vektor (oder mit Vektor eines anderen Modells) vormerken."""
    cfg = await config()
    if not cfg:
        return
    missing = await db.background.fetch_all(
        """SELECT v.id FROM videos v LEFT JOIN video_embeddings e ON e.video_id = v.id
           WHERE v.status = 'ready' AND (e.video_id IS NULL OR e.model <> ?)""", (cfg[1],))
    if missing:
        await db.conn.executemany("INSERT OR IGNORE INTO semantic_dirty (video_id) VALUES (?)",
                                  [(row["id"],) for row in missing])
        await db.conn.commit()


PASSAGE_SLICE_S = 120


async def _passages_slice(cfg: tuple[str, str]) -> bool:
    """Abschnitte einbetten, höchstens PASSAGE_SLICE_S lang; True, wenn noch welche warten."""
    started = time.monotonic()
    while time.monotonic() - started < PASSAGE_SLICE_S:
        if not await index_chunk_batch(*cfg):
            return False
        await asyncio.sleep(0.05)
        if not await setting_values.is_on(PASSAGES_SWITCH):
            return False
    return True


async def preload() -> None:
    """Alles in den Speicher holen, was eine Suche braucht. Im Betrieb dauert das eine halbe Minute; ohne Vorladen
    wartete darauf, wer nach dem Start als Erster sucht (TV-6). Braucht den KI-Dienst nicht."""
    from app.services import semantic_items
    cfg = await config()
    if not cfg:
        return
    model = cfg[1]
    started = time.monotonic()
    try:
        await _load_matrix(model)
        for kind in semantic_items.KINDS:
            await semantic_items.loaded(kind, model)
        await _chunk_codes.refresh(model)
    except Exception as e:           # die Suche lädt dann selbst
        logger.warning(f"[BEDEUTUNG] Vorladen abgebrochen: {e.__class__.__name__}: {e}")
        return
    seconds = time.monotonic() - started
    if seconds >= 1:
        logger.info(f"[BEDEUTUNG] Suchdaten geladen ({seconds:.1f} s)")


async def background_index() -> None:
    """Hintergrundlauf: wartende Videos einbetten, solange der KI-Dienst
    erreichbar ist. Ist er aus, wird in Ruhe wieder nachgesehen."""
    await asyncio.sleep(_PRELOAD_DELAY_S)
    await preload()
    await asyncio.sleep(_START_DELAY_S - _PRELOAD_DELAY_S)
    while True:
        try:
            cfg = await config()
            if cfg and await available():
                await mark_missing()
                while await index_batch(*cfg):
                    await asyncio.sleep(0.05)
                # Kanäle, Playlists, Liedtexte, Feed-Einträge (semantic_items)
                from app.services import semantic_items
                while await semantic_items.index_batch(*cfg):
                    await asyncio.sleep(0.05)
                await preload()      # Neues gleich nachladen, nicht erst bei der nächsten Suche
                # Abschnitte des Gesagten: viele, deshalb nur eine Weile je Runde -
                # neue Videos und Feed-Einträge sollen nicht stundenlang warten
                if await setting_values.is_on(PASSAGES_SWITCH) and await _passages_slice(cfg):
                    continue   # es wartet noch mehr: gleich die nächste Runde
        except Exception as e:
            reset_availability()
            logger.info(f"[BEDEUTUNG] Einbetten unterbrochen: {e.__class__.__name__}: {e}")
        _wake.clear()
        try:
            await asyncio.wait_for(_wake.wait(), timeout=_IDLE_PAUSE_S)
        except asyncio.TimeoutError:
            pass


# ─── Transkript-Abschnitte ────────────────────────────────────────────

# Abschnitte ohne Vektor: der Lauf merkt sich, bis wohin er gekommen ist (neue
# Abschnitte bekommen immer größere Nummern), statt bei jedem Stapel alle schon
# gerechneten zu überspringen. Von vorn beginnt er nur beim Programmstart, nach
# dem Zurückspielen einer Sicherung und bei einem anderen Modell.
_chunk_cursor = 0
_chunk_cursor_for: tuple[int, str] = (0, "")     # (Verbindung, Modell), für die der Zeiger gilt
# Schalter: Abschnitte des Gesagten einbetten (lange Arbeit auf dem KI-Dienst)
PASSAGES_SWITCH = "ai.passages_enabled"


async def pending_chunks(model: str) -> int:
    """Wie viele Abschnitte noch fehlen; sobald der Lauf den Bestand kennt, zählt nur, was hinter dem Zeiger liegt.
    Vorher zählt es den ganzen Bestand, im Betrieb viele Sekunden: Seiten nehmen known_pending_chunks."""
    if _chunk_cursor and _chunk_cursor_for == (db.generation, model):
        return await db.fetch_val(
            """SELECT COUNT(*) FROM transcript_chunks c
               WHERE c.id > ? AND NOT EXISTS (SELECT 1 FROM chunk_embeddings e WHERE e.chunk_id = c.id AND e.model = ?)""",
            (_chunk_cursor, model)) or 0
    chunks = await db.background.fetch_val("SELECT COUNT(*) FROM transcript_chunks") or 0
    embedded = await db.background.fetch_val("SELECT COUNT(*) FROM chunk_embeddings WHERE model = ?", (model,)) or 0
    return max(0, chunks - embedded)


async def known_pending_chunks(model: str) -> Optional[int]:
    """Wie pending_chunks, wartet aber nie auf das Zählen des ganzen Bestands: None, bis es einmal fertig ist."""
    if _chunk_cursor and _chunk_cursor_for == (db.generation, model):
        return await pending_chunks(model)
    return shared_cache.latest(f"pending_chunks {db.generation} {model}", _IDLE_PAUSE_S, lambda: pending_chunks(model))


async def index_chunk_batch(url: str, model: str) -> int:
    """Einen Stapel Transkript-Abschnitte einbetten. Gibt die Zahl zurück."""
    global _chunk_cursor, _chunk_cursor_for
    if _chunk_cursor_for != (db.generation, model):
        _chunk_cursor, _chunk_cursor_for = 0, (db.generation, model)
    newest = await db.background.fetch_val("SELECT MAX(id) FROM transcript_chunks") or 0
    rows = await db.background.fetch_all(
        """SELECT c.id, c.text FROM transcript_chunks c
           WHERE c.id > ? AND NOT EXISTS (SELECT 1 FROM chunk_embeddings e WHERE e.chunk_id = c.id AND e.model = ?)
           ORDER BY c.id LIMIT ?""", (_chunk_cursor, model, _BATCH))
    # Vor dem ersten fehlenden Abschnitt ist alles gerechnet. Das gilt auch, wenn keiner fehlt oder der KI-Dienst gleich
    # nicht antwortet; sonst ginge die nächste Runde wieder den ganzen Bestand durch (43 s bei 594.000, TV-5)
    _chunk_cursor = rows[0]["id"] - 1 if rows else max(_chunk_cursor, newest)
    if not rows:
        return 0
    vectors = await embed_texts([row["text"] for row in rows], url, model, timeout=_REQUEST_TIMEOUT_S,
                                 purpose="Gesagtes einbetten", background=True)
    for row, vector in zip(rows, vectors):
        packed, code = pack_with_code(vector)
        await db.conn.execute(
            """INSERT INTO chunk_embeddings (chunk_id, model, vector, code) VALUES (?, ?, ?, ?)
               ON CONFLICT(chunk_id) DO UPDATE SET model = excluded.model, vector = excluded.vector,
                   code = excluded.code""",
            (row["id"], model, packed, code))
    await db.conn.commit()
    _chunk_cursor = rows[-1]["id"]
    return len(rows)


class _ChunkCodes:
    """Binärschlüssel der Abschnitte im Speicher (vector_store), neue werden
    blockweise angehängt - der Bestand wächst im Hintergrund laufend. Die
    Stichprobe für die Schwelle wird erneuert, wenn der Bestand um ein Viertel
    gewachsen ist. Gelöschte Abschnitte bleiben bis zum Neustart als Schlüssel
    stehen; ihr Vektor fehlt dann bei der Nachbewertung, der Treffer entfällt."""

    def __init__(self):
        from app.services import vector_store
        self.model = ""
        self.last_seq = 0
        self.index = vector_store.BinaryIndex()
        self.sample = None
        self.sampled_size = 0

    async def refresh(self, model: str) -> None:
        async with _loading_passages:    # gleichzeitige Suchen hängten dieselben Schlüssel sonst doppelt an
            await self._refresh(model)

    async def _refresh(self, model: str) -> None:
        from app.services import vector_store
        if model != self.model:
            self.__init__()
            self.model = model
        rows = await db.search.fetch_all(
            """SELECT seq, chunk_id, code FROM chunk_embeddings
               WHERE model = ? AND seq > ? AND code IS NOT NULL ORDER BY seq""", (model, self.last_seq))
        if rows:
            self.index.append(*await asyncio.to_thread(vector_store.keys_from_rows, rows, "chunk_id"))
            self.last_seq = rows[-1]["seq"]
        if len(self.index) and (self.sample is None or len(self.index) > self.sampled_size * 1.25):
            refs = [self.index.refs[i] for i in vector_store.sample_positions(len(self.index))]
            self.sample = vector_store.vectors_from_bytes(list((await _chunk_vectors_of(refs)).values()))
            self.sampled_size = len(self.index)


async def _chunk_vectors_of(chunk_ids: list[int]) -> dict[int, bytes]:
    if not chunk_ids:
        return {}
    rows = await db.search.fetch_scattered(
        "SELECT chunk_id, vector FROM chunk_embeddings WHERE chunk_id IN (SELECT value FROM json_each(?))", chunk_ids)
    return {row["chunk_id"]: row["vector"] for row in rows}


_chunk_codes = _ChunkCodes()


def _query_key(query: str, model: str) -> tuple[str, str]:
    return model, query.strip().casefold()


async def query_vector(query: str, url: str, model: str):
    """Vektor der Suchanfrage (normiert), aus dem Zwischenspeicher oder vom KI-Dienst."""
    import numpy as np
    key = _query_key(query, model)
    vector = _query_cache.get(key)
    if vector is None:
        vector = (await embed_texts([query.strip()], url, model, timeout=_QUERY_WAIT_S + _QUERY_TIMEOUT_S,
                                    purpose="Bedeutungssuche"))[0]
        if len(_query_cache) > 200:
            _query_cache.clear()
        _query_cache[key] = vector
    q = np.asarray(vector, dtype=np.float32)
    return q / (np.linalg.norm(q) or 1.0)


async def precision(choice: Optional[str] = None) -> Optional[Precision]:
    """Stufe einer Suche: gewählt, sonst der Standard aus den Einstellungen;
    None = Bedeutungssuche für diese Suche aus."""
    if choice == OFF:
        return None
    if choice not in PRECISIONS:
        choice = await setting_values.get("ai.precision")
    return PRECISIONS.get(choice) or PRECISIONS[DEFAULT_PRECISION]


def floor_from(stats: tuple[float, float], level: Precision, collection_size: int) -> float:
    """Schwelle aus Durchschnitt und Streuung aller Ähnlichkeiten. In kleinen
    Beständen sagt die Streuung wenig; dort genügt "über dem Durchschnitt"."""
    mean, deviation = stats
    z = level.min_z if collection_size >= SMALL_COLLECTION else 0.0
    return max(level.min_similarity, mean + z * deviation)


def score_floor(scores, level: Precision, collection_size: int) -> float:
    return floor_from((float(scores.mean()), float(scores.std())), level, collection_size)


def rule_floor(scores, level: Precision, collection_size: int) -> float:
    """Schwelle einer dauerhaften Regel ("Inhaltlich wie" einer Kategorie).

    Wie bei der Suche: Mindest-Ähnlichkeit der Stufe und deutlicher Abstand
    zur Masse. Die Masse wird hier robust gemessen (Median und mittlere
    Abweichung statt Durchschnitt und Streuung): ein Thema darf einen großen
    Teil der Sammlung ausmachen, ohne seine eigene Schwelle hochzutreiben.
    Ohne Obergrenze der Trefferzahl - eine Kategorie darf groß werden."""
    import numpy as np
    median = float(np.median(scores))
    if collection_size < SMALL_COLLECTION:
        return max(level.min_similarity, median)
    spread = float(np.median(np.abs(scores - median))) * 1.4826
    return max(level.min_similarity, median + level.min_z * spread)


async def text_vector(text: str):
    """Vektor eines Textes (normiert) oder None, wenn die KI gerade nicht
    zur Verfügung steht. Für Regeln, die einen Text mit Videos vergleichen."""
    cfg = await config()
    if not cfg or not text.strip() or not await available():
        return None
    try:
        return await query_vector(text, *cfg)
    except Exception:
        reset_availability()
        return None


async def all_vectors():
    """(Kennungen, Matrix) aller Videos mit Vektor des aktuellen Modells,
    oder None. Die Matrix ist dieselbe, mit der die Suche arbeitet."""
    cfg = await config()
    if not cfg:
        return None
    ids, matrix, _ = await _load_matrix(cfg[1])
    return (ids, matrix) if matrix is not None else None


async def search_passages(query: str, level: Precision) -> Optional[list[tuple[int, float]]]:
    """Inhaltlich ähnlichste Transkript-Abschnitte als (chunk_id, Ähnlichkeit),
    zweistufig (vector_store). None, wenn die Bedeutungssuche gerade nicht zur
    Verfügung steht."""
    from app.services import vector_store
    cfg = await config()
    if not cfg or not query.strip() or not await available():
        return None
    url, model = cfg
    await _chunk_codes.refresh(model)
    try:
        q = await query_vector(query, url, model)
    except Exception:
        reset_availability()
        return None
    candidates = await asyncio.to_thread(_chunk_codes.index.candidates, q)
    stats = vector_store.spread(_chunk_codes.sample, q)
    if not candidates or stats is None:
        return []
    found = await _chunk_vectors_of(candidates)
    floor = floor_from(stats, level, len(_chunk_codes.index))
    return await asyncio.to_thread(vector_store.best, found, q, floor, level.top_k)


# ─── Suchen ───────────────────────────────────────────────────────────

async def _load_matrix(model: str):
    """Alle Vektoren als Matrix im Speicher (neu geladen, wenn sich der Bestand ändert)."""
    async with _loading_videos:
        return await _read_matrix(model)


async def _read_matrix(model: str):
    global _matrix
    import numpy as np
    stamp = tuple(await db.search.fetch_one(
        "SELECT COUNT(*), COALESCE(MAX(updated_at), '') FROM video_embeddings WHERE model = ?", (model,)))
    if _matrix and _matrix[2] == (model, stamp):
        return _matrix
    rows = await db.search.fetch_all("SELECT video_id, vector FROM video_embeddings WHERE model = ?", (model,))
    if not rows:
        _matrix = ([], None, (model, stamp))
        return _matrix
    ids = [r["video_id"] for r in rows]
    matrix = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
    _matrix = (ids, matrix, (model, stamp))
    return _matrix


async def search(query: str, level: Precision) -> Optional[list[tuple[str, float]]]:
    """Inhaltlich ähnlichste Videos als (video_id, Ähnlichkeit), beste zuerst.
    None, wenn die Bedeutungssuche gerade nicht zur Verfügung steht."""
    cfg = await config()
    if not cfg or not query.strip() or not await available():
        return None
    url, model = cfg
    import numpy as np

    ids, matrix, _ = await _load_matrix(model)
    if matrix is None:
        return None
    try:
        q = await query_vector(query, url, model)
    except Exception:
        reset_availability()
        return None
    if q.shape[0] != matrix.shape[1]:
        return None   # Modell gewechselt, Vektoren werden gerade neu gerechnet
    scores = matrix @ q
    floor = score_floor(scores, level, len(ids))
    top = np.argsort(-scores)[:level.top_k]
    return [(ids[i], float(scores[i])) for i in top if scores[i] >= floor]


async def similar_to(video_id: str, candidates: list[str], limit: int = 50) -> Optional[list[str]]:
    """Kandidaten, deren Inhalt dem eines Videos am nächsten ist, beste
    zuerst - aus den gespeicherten Vektoren, ohne den KI-Dienst zu fragen.
    None, wenn die Bedeutungssuche aus ist oder das Video keinen Vektor hat."""
    cfg = await config()
    if not cfg:
        return None
    import numpy as np
    ids, matrix, _ = await _load_matrix(cfg[1])
    if matrix is None:
        return None
    position = {vid: i for i, vid in enumerate(ids)}
    if video_id not in position:
        return None
    rows = [position[c] for c in candidates if c in position and c != video_id]
    if not rows:
        return []
    scores = matrix[rows] @ matrix[position[video_id]]
    return [ids[rows[i]] for i in np.argsort(-scores)[:limit]]


async def overview() -> dict:
    cfg = await config()
    return {
        "enabled": cfg is not None,
        "available": await available() if cfg else False,
        "model": cfg[1] if cfg else None,
        "indexed": await db.fetch_val("SELECT COUNT(*) FROM video_embeddings") or 0,
        "pending": await pending(),
        "passages_indexed": await db.fetch_val("SELECT COUNT(*) FROM chunk_embeddings") or 0,
        "passages_pending": await known_pending_chunks(cfg[1]) if cfg else 0,     # None: wird noch gezählt
        "items_indexed": await _items_overview(cfg[1] if cfg else None),
    }


async def _items_overview(model: Optional[str]) -> dict:
    from app.services import semantic_items
    return await semantic_items.overview(model)
