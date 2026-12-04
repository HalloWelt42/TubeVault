#!/usr/bin/env python3
"""TubeVault: leitet aus den Quellen in frontend/public den Symbolsatz für Browser-Tab, Startbildschirm und PWA ab.

Quellen (TV-1, Entwurf "Röhrenfernseher", Herkunft 00_Private/Entwürfe/App-Symbole/TubeVault 2026-12-04):
  app-symbol.svg               Grund und Motiv randlos (Startbildschirm, installierte App)
  app-symbol-maskierbar.svg    dasselbe, Motiv in der sicheren Zone (purpose maskable)
  symbol-klein.svg             kleine Fassung des App-Symbols für die Kopfleiste der App (wird nicht gerastert)
  favicon.svg                  das ursprüngliche Mini-Symbol für den Browser-Tab (bleibt, Nutzer TV-1)
Erzeugt in OEFFENTLICH:
  favicon.ico (16, 32, 48), favicon-32.png      aus favicon.svg, Durchsichtiges bleibt
  icon-192.png, icon-512.png                    aus app-symbol.svg (purpose any)
  icon-maskable-192.png, icon-maskable-512.png  aus app-symbol-maskierbar.svg (purpose maskable)
  apple-touch-icon.png                          180, aus app-symbol.svg, ohne Durchsichtigkeit
Eine Fassungskennung an den Adressen braucht es nicht: der Bau bettet apple-touch-icon und Manifest-Symbole als
data:-Adresse ein (frontend/symbol-einbetten.mjs), ein neues Symbol kommt so mit der neuen Seite.

Die Bilder liegen im Repo und werden nie zur Laufzeit erzeugt. Nach einer Änderung an einer Quelle neu erzeugen:
  /opt/homebrew/bin/python3.13 scripts/symbole.py      (braucht cairosvg und Pillow)
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import cairosvg
from PIL import Image

WURZEL = Path(__file__).resolve().parent.parent
OEFFENTLICH = WURZEL / "frontend" / "public"   # Ordner, den der Server der App als Wurzel ausliefert
SYMBOL = OEFFENTLICH / "app-symbol.svg"
MASKIERBAR = OEFFENTLICH / "app-symbol-maskierbar.svg"
TAB = OEFFENTLICH / "favicon.svg"


def rastern(svg: bytes, groesse: int) -> Image.Image:
    png = cairosvg.svg2png(bytestring=svg, output_width=groesse, output_height=groesse)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def speichern(bild: Image.Image, name: str) -> None:
    bild.save(OEFFENTLICH / name, optimize=True)


def main() -> None:
    symbol, maskierbar, tab = SYMBOL.read_bytes(), MASKIERBAR.read_bytes(), TAB.read_bytes()

    ico = [rastern(tab, g) for g in (48, 32, 16)]
    ico[0].save(OEFFENTLICH / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)], append_images=ico[1:])
    speichern(ico[1], "favicon-32.png")
    for groesse in (192, 512):
        speichern(rastern(symbol, groesse).convert("RGB"), f"icon-{groesse}.png")
        speichern(rastern(maskierbar, groesse).convert("RGB"), f"icon-maskable-{groesse}.png")
    speichern(rastern(symbol, 180).convert("RGB"), "apple-touch-icon.png")   # iOS füllt Durchsichtiges sonst schwarz

    print(f"Symbolsatz erzeugt in {OEFFENTLICH}")


if __name__ == "__main__":
    sys.exit(main())
