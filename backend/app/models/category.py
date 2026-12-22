"""
TubeVault – Favoriten, Einstellungen und System Models v1.0.0
(Die Kategorien stehen in app.models.categories.)
© HalloWelt42 – Private Nutzung
"""

from pydantic import BaseModel
from typing import Optional


# --- Favoriten ---

class FavoriteCreate(BaseModel):
    video_id: str
    list_name: str = "Standard"


class FavoriteResponse(BaseModel):
    id: int
    video_id: str
    list_name: str
    position: int
    added_at: str


class FavoriteListResponse(BaseModel):
    name: str
    count: int


# --- Einstellungen ---

class SettingUpdate(BaseModel):
    value: str


# --- System ---
