"""Seconde lecture OCR d'une page (double lecture des scans).

Moteurs :
  - "rapidocr"       : RapidOCR, modèles PaddleOCR PP-OCRv6 (les mêmes que Docling) à 300 dpi
                       sur l'image prétraitée -> « deux passes » ;
  - "rapidocr_latin" : RapidOCR, modèle de reconnaissance latin PP-OCRv3 -> « deux moteurs »
                       (mesuré : perd des accents, plus lent) ;
  - "tesseract"      : Tesseract `fra` via pytesseract, si le binaire est installé.
Chaque moteur renvoie des lignes : (bbox en points PDF, origine en haut à gauche, texte, score).
"""
from __future__ import annotations

import shutil
import statistics
from functools import lru_cache

import numpy as np
import pymupdf
from PIL import Image, ImageOps

ENGINES = ("rapidocr", "rapidocr_latin", "tesseract")


def page_image(page: pymupdf.Page, dpi: int, contrast: bool = False) -> Image.Image:
    """Rendu de la page. Pas d'autocontraste par défaut : il dégradait RapidOCR (voir preprocess.py)."""
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return ImageOps.autocontrast(img.convert("L"), cutoff=1).convert("RGB") if contrast else img


@lru_cache(maxsize=2)
def _rapid(latin: bool):
    import logging
    from rapidocr import RapidOCR
    logging.getLogger("RapidOCR").setLevel(logging.WARNING)
    if not latin:
        return RapidOCR()
    from rapidocr import LangRec, ModelType, OCRVersion
    return RapidOCR(params={"Rec.lang_type": LangRec.LATIN, "Rec.ocr_version": OCRVersion.PPOCRV4,
                            "Rec.model_type": ModelType.MOBILE})


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def read_page(page: pymupdf.Page, engine: str = "rapidocr", dpi: int = 300) -> list[tuple]:
    if engine not in ENGINES:
        raise ValueError(engine)
    img = page_image(page, dpi)
    s = 72 / dpi
    lines = []
    if engine.startswith("rapidocr"):
        res = _rapid(engine == "rapidocr_latin")(np.asarray(img))
        if res.boxes is None:
            return []
        for box, txt, sc in zip(res.boxes, res.txts, res.scores):
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            lines.append(([min(xs) * s, min(ys) * s, max(xs) * s, max(ys) * s], txt, float(sc)))
    else:
        if not tesseract_available():
            raise RuntimeError("Tesseract n'est pas installé (binaire absent du PATH)")
        import pytesseract
        d = pytesseract.image_to_data(img, lang="fra", output_type=pytesseract.Output.DICT)
        groups: dict[tuple, list[int]] = {}
        for i, w in enumerate(d["text"]):
            if w.strip():
                groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
        for idx in groups.values():
            x0 = min(d["left"][i] for i in idx); y0 = min(d["top"][i] for i in idx)
            x1 = max(d["left"][i] + d["width"][i] for i in idx); y1 = max(d["top"][i] + d["height"][i] for i in idx)
            conf = statistics.mean(float(d["conf"][i]) for i in idx) / 100
            lines.append(([x0 * s, y0 * s, x1 * s, y1 * s], " ".join(d["text"][i] for i in idx), conf))
    return lines


def assign_lines(blocks: list[dict], lines: list[tuple], margin: float = 2.0) -> dict[int, list[tuple]]:
    """{index du bloc : lignes dont le centre tombe dans sa bbox (élargie de `margin`)}.
    Une ligne va au plus petit bloc qui la contient (blocs imbriqués : table / figure)."""
    out: dict[int, list[tuple]] = {}
    for ln in lines:
        cx, cy = (ln[0][0] + ln[0][2]) / 2, (ln[0][1] + ln[0][3]) / 2
        hits = [i for i, b in enumerate(blocks)
                if b["bbox"][0] - margin <= cx <= b["bbox"][2] + margin
                and b["bbox"][1] - margin <= cy <= b["bbox"][3] + margin]
        if hits:
            i = min(hits, key=lambda i: (blocks[i]["bbox"][2] - blocks[i]["bbox"][0])
                    * (blocks[i]["bbox"][3] - blocks[i]["bbox"][1]))
            out.setdefault(i, []).append(ln)
    return out


def lines_text(lines: list[tuple]) -> str:
    """Texte des lignes dans l'ordre haut -> bas puis gauche -> droite (même rangée à ±4 pt)."""
    rows: list[list[tuple]] = []
    for ln in sorted(lines, key=lambda l: (l[0][1] + l[0][3]) / 2):
        cy = (ln[0][1] + ln[0][3]) / 2
        if rows and abs(cy - statistics.mean((r[0][1] + r[0][3]) / 2 for r in rows[-1])) <= 4:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    return " ".join(" ".join(l[1] for l in sorted(r, key=lambda l: l[0][0])) for r in rows)


def line_height(lines: list[tuple]) -> float | None:
    return statistics.median(l[0][3] - l[0][1] for l in lines) if lines else None
