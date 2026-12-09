"""Fabrique un « scan simulé » (dégradation synthétique) à partir d'un PDF natif.

Le PDF produit ne contient QUE des images (aucune couche texte), comme un vrai scan.
Usage local uniquement : ne pas republier le résultat (règle du corpus).

Usage :
    python -m tools.make_scan data/raw/fr_cerfa_15776.pdf data/scans/fr_scan_cerfa_15776.pdf --seed 0
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageFilter

from core.geometry import rotate_bbox  # noqa: F401  (réexporté pour les anciens appels)


def degrade(img: Image.Image, rng: np.random.Generator, angle: float, noise_sd: float,
            blur: float) -> Image.Image:
    """Niveaux de gris + légère rotation + flou + bruit gaussien (la compression JPEG vient après)."""
    g = img.convert("L").rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
    g = g.filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(g, dtype=np.float32) + rng.normal(0, noise_sd, (g.height, g.width))
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def page_angle(page_index: int, angle: float) -> float:
    """Angle appliqué à une page (signe alterné : +angle, -angle, ...)."""
    return angle * (1 if page_index % 2 == 0 else -1)




def make_scan(src: Path, dst: Path, dpi: int = 150, seed: int = 0, angle: float = 1.2,
              noise_sd: float = 12.0, blur: float = 0.6, jpeg_quality: int = 60) -> list[float]:
    """Écrit le scan simulé et renvoie l'angle appliqué à chaque page (degrés)."""
    rng = np.random.default_rng(seed)
    dst.parent.mkdir(parents=True, exist_ok=True)
    angles = []
    with pymupdf.open(src) as doc, pymupdf.open() as out:
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            angles.append(page_angle(page.number, angle))
            img = degrade(img, rng, angles[-1], noise_sd, blur)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=jpeg_quality)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, stream=buf.getvalue())
        out.save(dst, garbage=4, deflate=True)
    return angles


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    make_scan(args.src, args.dst, dpi=args.dpi, seed=args.seed)
    print(f"scan simulé écrit : {args.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
