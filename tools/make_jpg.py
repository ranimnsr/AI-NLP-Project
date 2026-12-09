"""Fabrique une image JPG d'une page de PDF, pour tester l'entrée image du pipeline.

  --scan  : niveaux de gris + rotation + flou + bruit (comme tools/make_scan.py), sinon couleur propre.
Le dpi est écrit dans les métadonnées JPEG (lu ensuite par m1/image_input.py).
Usage local uniquement : ne pas republier le résultat (règle du corpus).

Usage :
    python -m tools.make_jpg data/extra/fr_extra_tableau_001.pdf data/extra/fr_extra_tableau_jpg_001.jpg --scan
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from tools.make_scan import degrade


def make_jpg(src: Path, dst: Path, page: int = 1, dpi: int = 200, scan: bool = False, angle: float = 1.5,
             noise_sd: float = 12.0, blur: float = 0.6, quality: int = 70, seed: int = 0) -> None:
    with pymupdf.open(src) as d:
        pix = d[page - 1].get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    if scan:
        img = degrade(img, np.random.default_rng(seed), angle, noise_sd, blur)
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst, format="JPEG", quality=quality, dpi=(dpi, dpi))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--angle", type=float, default=1.5)
    ap.add_argument("--quality", type=int, default=70)
    args = ap.parse_args(argv)
    make_jpg(args.src, args.dst, args.page, args.dpi, args.scan, args.angle, quality=args.quality)
    print(f"JPG écrit : {args.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
