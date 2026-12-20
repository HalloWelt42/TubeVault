"""
TubeVault - Eingaben für ffmpeg auf dem Mac (MR-19)

ffmpeg auf dem Mac liest die Eingaben eines Laufs selbst, mit Sprüngen
(Range), unter einer Marke, die nur für diesen Lauf gilt (ffmpeg_runner).
"""
from fastapi import APIRouter, HTTPException, Request

from app.services import ffmpeg_runner
from app.utils.range_file import range_response

router = APIRouter(prefix="/api/ffmpeg", tags=["ffmpeg"])


@router.get("/quelle/{marke}")
async def quelle(marke: str, request: Request):
    pfad = ffmpeg_runner.quelle(marke)
    if pfad is None or not pfad.is_file():
        raise HTTPException(status_code=404, detail="Keine solche Eingabe (Lauf beendet oder Marke unbekannt)")
    return range_response(str(pfad), request)
