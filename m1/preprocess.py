"""Prétraitement des scans : redressement (deskew) ; contraste optionnel (désactivé, voir deskew_pdf).

`deskew_pdf` écrit un PDF images-seules redressé, de même taille de page, et renvoie pour chaque
page l'angle `a` appliqué (image_redressée = scan.rotate(a)). Les boîtes trouvées sur le PDF
redressé se ramènent dans le repère du scan d'origine avec `make_scan.rotate_bbox(bbox, -a)`.

Estimation de l'angle : profil de projection horizontal de l'image binarisée ; l'angle retenu
maximise la variance des différences entre lignes successives (texte bien horizontal = profil
contrasté). Recherche grossière (pas de 0,5°) puis fine (0,05°) dans [-max_angle, +max_angle].
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageOps


def _score(binary: Image.Image, angle: float) -> float:
    a = np.asarray(binary.rotate(angle, resample=Image.NEAREST, fillcolor=0), dtype=np.float32)
    prof = a.sum(axis=1)
    return float(np.square(np.diff(prof)).sum())


def estimate_skew(img: Image.Image, max_angle: float = 5.0) -> float:
    g = ImageOps.grayscale(img)
    g.thumbnail((1000, 1000))
    binary = g.point(lambda v: 255 if v < 128 else 0)
    coarse = np.arange(-max_angle, max_angle + 1e-9, 0.5)
    best = max(coarse, key=lambda a: _score(binary, a))
    fine = np.arange(best - 0.5, best + 0.5 + 1e-9, 0.05)
    return round(float(max(fine, key=lambda a: _score(binary, a))), 2)


def deskew_pdf(src: Path, dst: Path, dpi: int = 300, min_angle: float = 0.2, contrast: bool = False) -> list[float]:
    """Redresse chaque page (si |angle| >= min_angle). -> angles appliqués.

    Réglages choisis par mesure sur les scans fictifs (tools/make_synthetic.py, 2026-12-03) :
      - min_angle = 0.2 : sur une page droite, l'estimation donne jusqu'à ±0,1° ;
      - contrast = False : l'autocontraste DÉGRADAIT l'OCR (scan dégradé : TEDS 0,41 avec contre
        0,90 sans ; CER page 0,41 contre 0,32) ;
      - dpi = 300 : meilleur que 200 sur le scan dégradé (CER page 0,24 contre 0,32).
    """
    angles = []
    dst.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(src) as doc, pymupdf.open() as out:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
            a = estimate_skew(img)
            a = a if abs(a) >= min_angle else 0.0
            if a:
                img = img.rotate(a, resample=Image.BICUBIC, fillcolor=255)
            if contrast:
                img = ImageOps.autocontrast(img, cutoff=1)
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, stream=buf.getvalue())
            angles.append(a)
        out.save(dst, garbage=4, deflate=True)
    return angles
