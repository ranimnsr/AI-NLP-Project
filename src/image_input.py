"""Entrée image (JPG, PNG, TIFF) : l'image est placée dans un PDF d'une page, traité ensuite comme un scan.

Taille de la page : largeur_pts = largeur_px × 72 / dpi, où dpi est lu dans les métadonnées de l'image
(JFIF/EXIF) ; à défaut, DEFAULT_DPI (300, résolution courante d'un scanner de bureau).
=> Les `bbox` du DocJSON restent en points ; pour revenir aux pixels de l'image : px = pts × dpi / 72
   (le dpi utilisé est écrit dans runs.jsonl, champ `image_dpi`).
L'orientation EXIF (photos de téléphone) est appliquée avant la conversion.
Une image multipage (TIFF) donne une page par image.
"""
from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps, ImageSequence

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
DEFAULT_DPI = 300


def is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXT


def image_dpi(img: Image.Image, default: int = DEFAULT_DPI) -> float:
    """dpi horizontal déclaré par le fichier ; `default` s'il est absent ou invraisemblable (< 50)."""
    dpi = img.info.get("dpi")
    try:
        x = float(dpi[0]) if dpi else 0.0
    except (TypeError, ValueError, IndexError):
        x = 0.0
    return x if x >= 50 else float(default)


def image_to_pdf(src: Path, dst: Path, default_dpi: int = DEFAULT_DPI) -> float:
    """Écrit `dst` (PDF images seules, une page par image) ; renvoie le dpi utilisé."""
    with Image.open(src) as im, pymupdf.open() as out:
        dpi = image_dpi(im, default_dpi)
        for frame in ImageSequence.Iterator(im):
            f = ImageOps.exif_transpose(frame).convert("RGB")
            buf = io.BytesIO()
            f.save(buf, format="PNG")  # sans perte : pas de seconde compression JPEG
            page = out.new_page(width=f.width * 72 / dpi, height=f.height * 72 / dpi)
            page.insert_image(page.rect, stream=buf.getvalue())
        out.save(dst, garbage=4, deflate=True)
    return dpi
