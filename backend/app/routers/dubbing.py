"""
TubeVault - Nachvertonung und zusätzliche Tonspuren (Router) v1.1.0

Zwei Nutzer dieser Schnittstelle:
  - die Oberfläche: Videos vormerken, Warteliste ansehen, Tonspur umschalten
  - der Nachvertoner (eigenes Programm auf einem leistungsfähigen Rechner):
    Auftrag abholen, Lebenszeichen senden, Transkript sofort und Tonspur am
    Ende abliefern

Die Erweiterung ist abschaltbar (Einstellung dub.enabled). Ist sie aus,
nimmt die Warteliste nichts an; vorhandene Tonspuren bleiben abspielbar.
"""
import logging
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import config
from app.services import audio_tracks, dubbing, transcripts

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Nachvertonung"])

_UPLOAD_CHUNK = 1024 * 1024


# ─── Tonspuren eines Videos ───────────────────────────────────────────

@router.get("/api/videos/{video_id}/audio-tracks")
async def list_audio_tracks(video_id: str):
    """Zusätzliche Tonspuren eines Videos (die Original-Spur steckt im Video)."""
    return {"video_id": video_id, "tracks": await audio_tracks.list_tracks(video_id)}


@router.get("/api/player/{video_id}/track/{track_id}")
async def stream_audio_track(video_id: str, track_id: int):
    """Tonspur ausliefern (unterstützt Teilabrufe für das Springen im Player)."""
    path = await audio_tracks.track_file(video_id, track_id)
    if not path:
        raise HTTPException(status_code=404, detail="Tonspur nicht gefunden")
    return FileResponse(str(path), media_type=audio_tracks.mime_for(path))


@router.delete("/api/videos/{video_id}/audio-tracks/{track_id}")
async def delete_audio_track(video_id: str, track_id: int):
    if not await audio_tracks.delete_track(video_id, track_id):
        raise HTTPException(status_code=404, detail="Tonspur nicht gefunden")
    return {"deleted": True}


# ─── Warteliste (Oberfläche) ──────────────────────────────────────────

class EnqueueRequest(BaseModel):
    video_id: str
    target_language: Optional[str] = None            # leer = Deutsch
    voice: Optional[str] = None                      # leer = Vorauswahl
    subtitles: Optional[dubbing.SubtitleUse] = None  # leer = eingestellte Vorauswahl


class RevoiceRequest(BaseModel):
    voice: str


class VoiceReport(BaseModel):
    voices: list[str]


async def _require_enabled() -> None:
    if not await dubbing.is_enabled():
        raise HTTPException(status_code=409, detail="Die Nachvertonung ist in den Einstellungen ausgeschaltet")


@router.get("/api/dubbing/status")
async def dubbing_status():
    """Ist die Erweiterung eingeschaltet, und wie steht die Warteliste?"""
    return {"enabled": await dubbing.is_enabled(), "counts": await dubbing.counts()}


@router.get("/api/dubbing/overview", response_model=dubbing.DubbingOverview)
async def dubbing_overview():
    """Für die Seite im Takt: Zählungen je Reiter, Lebenszeichen des
    Nachvertoners und die laufenden Aufträge mit ihren Schritten."""
    return await dubbing.overview()


@router.post("/api/dubbing/requests")
async def enqueue_dubbing(request: EnqueueRequest):
    """Ein Video zur Nachvertonung vormerken, mit Stimme und Zielsprache."""
    await _require_enabled()
    return await dubbing.enqueue(
        request.video_id, request.target_language, request.voice, request.subtitles)


@router.get("/api/dubbing/voices", response_model=dubbing.VoiceChoice)
async def dubbing_voices():
    """Stimmen, die der Vertonungsdienst zuletzt gemeldet hat, samt Vorauswahl
    und Hörprobe (aus einer fertigen Tonspur mit dieser Stimme)."""
    return await dubbing.voice_choice()


@router.post("/api/dubbing/voices", response_model=dubbing.VoiceChoice)
async def report_dubbing_voices(report: VoiceReport):
    """Der Nachvertoner meldet die verfügbaren Stimmen."""
    await dubbing.report_voices(report.voices)
    return await dubbing.voice_choice()


@router.get("/api/dubbing/requests", response_model=dubbing.DubRequestPage)
async def list_dubbing_requests(tab: dubbing.Tab = "all", offset: int = 0, limit: int = dubbing.PAGE_SIZE):
    """Aufträge eines Reiters, seitenweise. Laufende stehen unter "all" nicht
    in der Liste, sondern mit ihren Schritten in der Übersicht."""
    return await dubbing.list_page(tab, offset, limit)


@router.post("/api/dubbing/requests/{request_id}/retry")
async def retry_dubbing(request_id: int):
    if not await dubbing.retry(request_id):
        raise HTTPException(status_code=409, detail="Nur fehlgeschlagene oder übersprungene Aufträge lassen sich wiederholen")
    return {"queued": True}


@router.post("/api/dubbing/requests/{request_id}/revoice", response_model=dubbing.EnqueueOutcome)
async def revoice_dubbing(request_id: int, request: RevoiceRequest):
    """Mit anderer Stimme neu vertonen (die vorhandene Tonspur bleibt, bis
    die neue sie ersetzt)."""
    await _require_enabled()
    return await dubbing.revoice(request_id, request.voice)


@router.post("/api/dubbing/requests/{request_id}/cancel")
async def cancel_dubbing(request_id: int):
    """Offenen Auftrag abbrechen; er bleibt als abgebrochen in der Liste."""
    if not await dubbing.cancel(request_id):
        raise HTTPException(status_code=409, detail="Nur wartende oder laufende Aufträge lassen sich abbrechen")
    return {"cancelled": True}


class HideRequest(BaseModel):
    ids: Optional[list[int]] = None    # leer = alle fertigen


class UnhideRequest(BaseModel):
    ids: list[int]


@router.post("/api/dubbing/hide")
async def hide_dubbings(request: HideRequest):
    """Abgeschlossene Aufträge aus der Liste ausblenden; Auftrag und Tonspur
    bleiben. Die Antwort nennt die betroffenen, passend für unhide."""
    return {"ids": await dubbing.hide(request.ids)}


@router.post("/api/dubbing/unhide")
async def unhide_dubbings(request: UnhideRequest):
    return {"ids": await dubbing.unhide(request.ids)}


@router.delete("/api/dubbing/requests/{request_id}")
async def remove_dubbing(request_id: int, with_track: bool = False):
    """Abgeschlossenen Auftrag endgültig entfernen. Die fertige Tonspur
    bleibt, außer with_track=true: dann wird sie mit gelöscht."""
    outcome = await dubbing.remove(request_id, with_track)
    if outcome == "missing":
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    if outcome == "open":
        raise HTTPException(status_code=409, detail="Offene Aufträge erst abbrechen")
    return {"removed": True}


# ─── Nachvertoner (eigenes Programm) ──────────────────────────────────

class ClaimRequest(BaseModel):
    worker: str


class ProgressRequest(BaseModel):
    progress: Optional[float] = None
    note: Optional[str] = None


class FailRequest(BaseModel):
    note: str
    skipped: bool = False   # True: nichts zu tun (z.B. Material ist schon deutsch)


@router.post("/api/dubbing/claim")
async def claim_dubbing(request: ClaimRequest):
    """Nächsten Auftrag abholen. Antwort enthält, wo das Video zu holen ist.
    Leere Warteliste oder ausgeschaltete Erweiterung: request = null."""
    if not await dubbing.is_enabled():
        return {"request": None}
    claimed = await dubbing.claim(request.worker.strip() or "nachvertoner")
    if not claimed:
        return {"request": None}
    return {
        "request": claimed,
        "media_url": f"/api/player/{claimed.video_id}",
        "result_url": f"/api/dubbing/requests/{claimed.id}/result",
        "transcript_url": f"/api/dubbing/requests/{claimed.id}/transcript",
    }


@router.get("/api/dubbing/requests/{request_id}/transcript")
async def dubbing_transcript(request_id: int):
    """Transkript aus den Untertiteln der Quelle, sofern der Auftrag es
    erlaubt und Untertitel existieren. Sonst transcript = null samt Grund,
    und der Vertonungsdienst transkribiert selbst."""
    request = await dubbing.get(request_id)
    if not request:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    return await transcripts.for_dubbing(request.video_id, request.subtitles)


@router.post("/api/dubbing/requests/{request_id}/transcript")
async def dubbing_transcript_delivered(request_id: int, result: transcripts.AiResult):
    """Das Transkript der Quelle, sobald der Bearbeiter es hat, nicht erst mit
    der Tonspur: abgelegt wie ein KI-Transkript und sofort sichtbar. Es bleibt,
    auch wenn die Vertonung danach scheitert oder abgebrochen wird. Nur während
    der Auftrag in Arbeit ist (sonst 409)."""
    job = await _in_arbeit(request_id)
    return {"ok": True, "transcript_chunks": await transcripts.from_dubbing(job.video_id, result)}


@router.post("/api/dubbing/requests/{request_id}/progress")
async def dubbing_progress(request_id: int, request: ProgressRequest):
    """Lebenszeichen mit Fortschritt. 409, wenn der Auftrag nicht mehr in
    Arbeit ist (entfernt oder neu vergeben) - der Nachvertoner bricht dann ab."""
    if not await dubbing.heartbeat(request_id, request.progress, request.note):
        raise HTTPException(status_code=409, detail="Auftrag ist nicht mehr in Arbeit")
    return {"ok": True}


@router.post("/api/dubbing/requests/{request_id}/fail")
async def dubbing_failed(request_id: int, request: FailRequest):
    if not await dubbing.report_failure(request_id, request.note, request.skipped):
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    return {"ok": True}


async def _in_arbeit(request_id: int) -> dubbing.DubRequest:
    job = await dubbing.get(request_id)
    if not job:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden")
    if job.status != "working":
        raise HTTPException(status_code=409, detail="Auftrag ist nicht mehr in Arbeit")
    return job


class DubTexts(BaseModel):
    """Was bei der Nachvertonung an Text entstand (beides wahlweise): das
    Transkript der Quelle (wird KI-Transkript, wenn es noch keines vom Autor
    gibt; wer es früher hat, liefert es vorab an .../transcript) und der Text
    der neuen Tonspur mit ihren Zeiten (wird Untertitel, gehört zur Spur)."""
    transcript: Optional[transcripts.AiResult] = None
    translation: Optional[transcripts.AiResult] = None


@router.post("/api/dubbing/requests/{request_id}/result")
async def dubbing_result(
    request_id: int,
    file: UploadFile = File(...),
    source_language: Optional[str] = Form(None),
    voice: Optional[str] = Form(None),
    texts: Optional[str] = Form(None, description="JSON wie DubTexts, wahlweise"),
):
    """Fertige Tonspur abliefern. Sie wird geprüft und als zusätzliche Tonspur
    am Video gespeichert; erst dann gilt der Auftrag als fertig. Mitgelieferte
    Texte werden mit der Spur übernommen (für jeden Bearbeiter gleich, nicht an
    eine bestimmte Umgebung gebunden)."""
    job = await _in_arbeit(request_id)
    try:
        mitgeliefert = DubTexts.model_validate_json(texts) if texts else None
    except ValueError as e:
        raise HTTPException(status_code=422, detail=f"Texte nicht lesbar: {e}")
    suffix = Path(file.filename or "").suffix.lower()

    config.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=config.TEMP_DIR, suffix=suffix, delete=False) as tmp:
        staged = Path(tmp.name)
        while chunk := await file.read(_UPLOAD_CHUNK):
            tmp.write(chunk)
    # Gleiche Sprache wie das Original: neu gesprochen, nicht übersetzt
    original = (source_language or job.source_language or "").strip().lower()
    revoiced = bool(original) and original == job.target_language.lower()
    label = f"{audio_tracks.language_name(job.target_language)} (neu gesprochen)" if revoiced else None
    try:
        track = await audio_tracks.store_track(
            job.video_id, job.target_language, staged, suffix=suffix,
            origin=audio_tracks.ORIGIN_REVOICE if revoiced else audio_tracks.ORIGIN_DUB,
            voice=voice or job.voice, label=label)
    except ValueError as e:
        staged.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=str(e))

    if source_language:
        from app.database import db
        await db.execute(
            "UPDATE videos SET language = ? WHERE id = ? AND COALESCE(language, '') = ''",
            (source_language.strip().lower()[:8], job.video_id))
    uebernommen = {}
    if mitgeliefert and mitgeliefert.transcript:
        uebernommen["transcript_chunks"] = await transcripts.from_dubbing(job.video_id, mitgeliefert.transcript)
    if mitgeliefert and mitgeliefert.translation:
        uebernommen["translation_sentences"] = transcripts.dub_subtitle(
            job.video_id, mitgeliefert.translation.model_copy(update={"language": job.target_language}))
    await dubbing.finish(request_id, "done")
    return {"ok": True, "track": track, **uebernommen}
