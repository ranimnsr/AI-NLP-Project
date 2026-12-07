"""Routage natif / scan avec PyMuPDF.

Usage :
    python src/route.py data/raw/*.pdf [--json outputs/routing.json]

Décision par page (seuils dans THRESHOLDS, à recalibrer sur le corpus de dev) :
  - empty           : < min_chars caractères et peu d'image -> ne vote pas
  - scan            : < min_chars caractères mais page couverte d'images (pas de couche texte)
  - scan            : couche texte présente mais illisible (trop de U+FFFD / zone privée)
  - scan_text_layer : texte présent MAIS page couverte à >= image_cover_scan par une image
                      (scan déjà OCRisé : on refait l'OCR, la couche existante n'est pas fiable)
  - native          : sinon
Décision document : route = "scan" si les pages scan* >= les pages native (égalité -> scan,
l'OCR fonctionnant aussi sur du natif), sinon "native". `mixed=True` si les deux coexistent.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pymupdf

THRESHOLDS = {
    "min_chars": 30,          # caractères non blancs pour considérer qu'une couche texte existe
    "bad_char_ratio": 0.10,   # au-delà, la couche texte est jugée inexploitable
    "image_cover_scan": 0.90, # fraction de la page couverte d'images => image pleine page
    "image_cover_empty": 0.30,
}


@dataclass
class PageInfo:
    page: int
    n_chars: int
    bad_char_ratio: float
    image_cover: float
    decision: str


@dataclass
class RouteResult:
    path: str
    pages: int
    route: str
    mixed: bool
    seconds: float
    page_info: list[PageInfo] = field(default_factory=list)


def _is_bad_char(c: str) -> bool:
    o = ord(c)
    return c == "�" or 0xE000 <= o <= 0xF8FF or (o < 32 and c not in "\t\n\r")


def _image_cover(page: pymupdf.Page) -> float:
    """Fraction de la page couverte par des images (union approchée : somme plafonnée à 1)."""
    area = abs(page.rect)
    if area == 0:
        return 0.0
    total = 0.0
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if not r.is_empty:
            total += abs(r)
    return min(total / area, 1.0)


def classify_page(page: pymupdf.Page, t: dict = THRESHOLDS) -> PageInfo:
    text = page.get_text("text")
    chars = [c for c in text if not c.isspace()]
    n = len(chars)
    bad = sum(_is_bad_char(c) for c in chars) / n if n else 0.0
    cover = _image_cover(page)
    if n < t["min_chars"]:
        decision = "scan" if cover >= t["image_cover_empty"] else "empty"
    elif bad > t["bad_char_ratio"]:
        decision = "scan"
    elif cover >= t["image_cover_scan"]:
        decision = "scan_text_layer"
    else:
        decision = "native"
    return PageInfo(page.number + 1, n, round(bad, 4), round(cover, 4), decision)


def route_pdf(path: Path) -> RouteResult:
    t0 = time.perf_counter()
    with pymupdf.open(path) as doc:
        infos = [classify_page(p) for p in doc]
        n_pages = doc.page_count
    n_native = sum(i.decision == "native" for i in infos)
    n_scan = sum(i.decision.startswith("scan") for i in infos)
    route = "scan" if n_scan >= n_native and n_scan > 0 else "native"
    if n_native == 0 and n_scan == 0:  # document entièrement vide de texte et d'images
        route = "scan"
    return RouteResult(str(path), n_pages, route, n_native > 0 and n_scan > 0,
                       round(time.perf_counter() - t0, 4), infos)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdfs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path, help="écrit le rapport détaillé en JSON")
    args = ap.parse_args(argv)

    results = []
    for p in args.pdfs:
        r = route_pdf(p)
        results.append(r)
        print(f"{p.name:32} pages={r.pages:<3} route={r.route:<6} mixed={r.mixed!s:<5} "
              f"{r.seconds * 1000:.1f} ms")
        for i in r.page_info:
            print(f"    p{i.page:<3} chars={i.n_chars:<6} bad={i.bad_char_ratio:<6} "
                  f"img_cover={i.image_cover:<6} -> {i.decision}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2),
                             encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
