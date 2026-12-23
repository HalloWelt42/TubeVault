"""
Selbsttätige Sicherung (services/sicherung.loop): für alle, bei denen kein Zeitplan scripts/backup_db.sh aufruft.

Kontrakt:
- sichert nach der Regel in den Sicherungsordner, und ein Fehler beendet die Schleife nicht;
- ohne TUBEVAULT_SICHERUNG_SELBST ist sie aus.
"""
import asyncio

import pytest

from app import config
from app.models.sicherung import Anlass
from app.services import sicherung


@pytest.mark.asyncio
async def test_schleife_sichert_und_uebersteht_fehler(monkeypatch):
    laeufe = []
    fertig = asyncio.Event()

    async def sichern(anlass, ordner):
        laeufe.append((anlass, ordner))
        if len(laeufe) == 1:
            raise OSError("Platte voll")
        fertig.set()
        return type("Lauf", (), {"meldung": "Gesichert"})()

    monkeypatch.setattr(sicherung, "sichern", sichern)
    monkeypatch.setattr(sicherung, "ERSTE_PRUEFUNG_S", 0)
    monkeypatch.setattr(sicherung, "PRUEFABSTAND_S", 0)
    aufgabe = asyncio.create_task(sicherung.loop())
    await asyncio.wait_for(fertig.wait(), 5)
    aufgabe.cancel()
    assert laeufe[:2] == [(Anlass.REGELMAESSIG, config.BACKUP_DIR)] * 2


def test_ohne_angabe_aus():
    assert config.SICHERUNG_SELBST is False
