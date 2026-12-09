"""Pipeline M1 complet : PDF (ou image JPG/PNG/TIFF) -> DocJSON validé.

Usage :
    python -m m1.pipeline data/raw/*.pdf [--config full|docling|pymupdf] [--out outputs]
                           [--second-reader rapidocr|rapidocr_latin|tesseract|none] [--no-deskew]

Image en entrée : placée dans un PDF d'une page (m1/image_input.py), donc route = scan ;
bbox en points avec page = pixels × 72 / dpi (dpi de l'image, 300 par défaut ; `image_dpi` dans runs.jsonl).

Configurations (pour les comparaisons de l'évaluation) :
  pymupdf : couche texte + heuristiques (m1/extract_pymupdf.py), pas d'OCR      [référence brute]
  docling : Docling seul (OCR seulement si route=scan)                          [Docling seul]
  full    : Docling + redressement des scans + corrections (m1/postprocess.py)
            + double lecture des nombres sur scan + confiance par bloc          [Docling + corrections]
Toutes les configurations extraient les nombres et les dates (core/numbers_dates.py).

Sorties : <out>/<config>/<doc_id>.json, <out>/<config>/runs.jsonl (temps, angles, corrections),
          logs/validation_errors.jsonl (erreurs de validation).

`confidence` du bloc :
  native : score Docling de la page (mean_score) ;
  scan   : score de la page × accord entre les deux lectures du bloc (1 - distance d'édition
           normalisée) quand une seconde lecture est disponible.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import pymupdf
from rapidfuzz.distance import Levenshtein

from core import numbers_dates
from core.geometry import rotate_bbox
from core.paths import ROOT
from core.validate import validate_file
from m1 import extract_pymupdf, image_input, ocr_second, postprocess
from m1.preprocess import deskew_pdf
from m1.route import route_pdf

CONFIGS = ("pymupdf", "docling", "full")
_CONVERTERS: dict = {}


def load_models(route: str) -> float:
    """Charge les modèles Docling (une fois par processus). -> secondes de chargement (0 si déjà fait).
    Séparé du traitement pour que le temps par page ne compte pas le chargement."""
    from docling.datamodel.base_models import InputFormat
    from m1.extract_docling import build_converter
    ocr = route == "scan"
    if ocr in _CONVERTERS:
        return 0.0
    t = time.perf_counter()
    _CONVERTERS[ocr] = build_converter(do_ocr=ocr)
    _CONVERTERS[ocr].initialize_pipeline(InputFormat.PDF)
    return round(time.perf_counter() - t, 2)


def _docling(pdf: Path, route: str, doc_id: str) -> tuple[dict, object]:
    from m1.extract_docling import to_docjson
    ocr = route == "scan"
    load_models(route)
    res = _CONVERTERS[ocr].convert(str(pdf))
    return to_docjson(res, doc_id, route), res


def _norm(t: str) -> str:
    """Texte comparable entre les deux lectures : sans balisage markdown des tableaux Docling
    (« | », lignes « --- »), espaces fusionnés. Sans cela, l'accord d'un tableau est toujours bas."""
    t = re.sub(r"-{3,}", " ", t.replace("|", " "))
    return " ".join(t.split())


def _native_line_heights(pdf: Path, blocks: list[dict]) -> dict[int, float]:
    """Taille de police maximale des spans dont le centre est dans le bloc (PDF natif)."""
    out = {}
    with pymupdf.open(pdf) as d:
        spans_by_page = {}
        for i, b in enumerate(blocks):
            if b["page"] not in spans_by_page:
                spans_by_page[b["page"]] = [
                    (s["bbox"], s["size"]) for bl in d[b["page"] - 1].get_text("dict")["blocks"]
                    for l in bl.get("lines", []) for s in l["spans"] if s["text"].strip()]
            x0, y0, x1, y1 = b["bbox"]
            sizes = [sz for bb, sz in spans_by_page[b["page"]]
                     if x0 - 1 <= (bb[0] + bb[2]) / 2 <= x1 + 1 and y0 - 1 <= (bb[1] + bb[3]) / 2 <= y1 + 1]
            if sizes:
                out[i] = max(sizes)
    return out


def _add_numbers_dates(doc: dict) -> None:
    for b in doc["blocks"]:
        b["numbers"], b["dates"] = numbers_dates.extract(b["text"])


def _double_read(doc: dict, pdf_for_ocr: Path, engine: str, page_scores: dict[int, float]) -> dict:
    """Seconde lecture des pages ; marque `low` les nombres non confirmés ; confiance par bloc.
    Renvoie {index du bloc: hauteur de ligne} (utilisé par la règle du titre)."""
    heights = {}
    with pymupdf.open(pdf_for_ocr) as d:
        for pno in sorted({b["page"] for b in doc["blocks"]}):
            idx = [i for i, b in enumerate(doc["blocks"]) if b["page"] == pno]
            lines = ocr_second.read_page(d[pno - 1], engine=engine)
            assigned = ocr_second.assign_lines([doc["blocks"][i] for i in idx], lines)
            for k, i in enumerate(idx):
                b, ls = doc["blocks"][i], assigned.get(k, [])
                h = ocr_second.line_height(ls)
                if h:
                    heights[i] = h
                if b["type"] == "figure":
                    continue
                second = ocr_second.lines_text(ls)
                agree = Levenshtein.normalized_similarity(_norm(b["text"]), _norm(second)) if b["text"] else 1.0
                b["confidence"] = round(page_scores.get(pno, b["confidence"]) * agree, 4)
                b["_second_text"] = second
    return heights


def _confirm_numbers(doc: dict) -> Counter:
    stats = Counter()
    for b in doc["blocks"]:
        second = b.pop("_second_text", None)
        if second is None:
            continue
        other = Counter(numbers_dates.number_key(n) for n in numbers_dates.extract(second)[0])
        for n in b["numbers"]:
            k = numbers_dates.number_key(n)
            if other[k] > 0:
                other[k] -= 1
                stats["high"] += 1
            else:
                n["confidence"] = "low"
                stats["low"] += 1
    return stats


def run(pdf: Path, config: str = "full", second_reader: str = "rapidocr", deskew: bool = True,
        out_dir: Path = ROOT / "outputs", log_path: Path = ROOT / "logs" / "validation_errors.jsonl",
        _extra: dict | None = None) -> dict:
    if image_input.is_image(pdf):  # JPG/PNG/TIFF -> PDF d'une page, puis chemin « scan » habituel
        with tempfile.TemporaryDirectory() as tmp:
            t = time.perf_counter()
            wrapped = Path(tmp) / f"{pdf.stem}.pdf"
            dpi = image_input.image_to_pdf(pdf, wrapped)
            extra = {"input": "image", "image_file": pdf.name, "image_dpi": dpi,
                     "image_to_pdf_s": round(time.perf_counter() - t, 2)}
            return run(wrapped, config, second_reader, deskew, out_dir, log_path, extra)
    doc_id = pdf.stem
    r = route_pdf(pdf)
    run_info = {"doc_id": doc_id, "config": config, "route": r.route, "pages": r.pages, **(_extra or {})}
    if config != "pymupdf":
        run_info["model_load_s"] = load_models(r.route)  # hors chronométrage du document
        if r.route == "scan" and config == "full" and second_reader.startswith("rapidocr"):
            ocr_second._rapid(second_reader == "rapidocr_latin")
    t0 = time.perf_counter()
    r = route_pdf(pdf)  # re-chronométré : le routage fait partie du temps par page
    t_route = time.perf_counter()

    if config == "pymupdf":
        doc = extract_pymupdf.extract(pdf, doc_id, r.route)
        _add_numbers_dates(doc)
    elif config == "docling":
        doc, _ = _docling(pdf, r.route, doc_id)
        _add_numbers_dates(doc)
    elif config == "full":
        with tempfile.TemporaryDirectory() as tmp:
            src, angles = pdf, None
            if r.route == "scan" and deskew:
                src = Path(tmp) / f"{doc_id}_deskew.pdf"
                angles = deskew_pdf(pdf, src)
                run_info["deskew_angles"] = angles
            doc, res = _docling(src, r.route, doc_id)
            heights_page = {p: res.document.pages[p].size.height for p in res.document.pages}
            page_scores = {b["page"]: b["confidence"] for b in doc["blocks"]}
            if r.route == "scan" and second_reader != "none":
                heights = _double_read(doc, src, second_reader, page_scores)
            elif r.route == "native":
                heights = _native_line_heights(pdf, doc["blocks"])
            else:
                heights = {}
            doc, corrections = postprocess.apply(doc, heights_page, heights)
            run_info["corrections"] = dict(Counter(c["rule"] for c in corrections))
            _add_numbers_dates(doc)
            run_info["numbers_double_read"] = dict(_confirm_numbers(doc))
            for b in doc["blocks"]:
                b.pop("_second_text", None)
            if angles:  # boîtes ramenées dans le repère du scan d'origine
                for b in doc["blocks"]:
                    a = angles[b["page"] - 1]
                    if a:
                        w = res.document.pages[b["page"]].size.width
                        b["bbox"] = rotate_bbox(b["bbox"], -a, w, heights_page[b["page"]])
    else:
        raise ValueError(config)

    dt = time.perf_counter() - t0
    run_info.update(seconds=round(dt, 2), s_per_page=round(dt / max(r.pages, 1), 2),
                    route_ms=round((t_route - t0) * 1000, 1), blocks=len(doc["blocks"]))
    dest = out_dir / config
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{doc_id}.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    errs = validate_file(out, log_path)
    run_info["valid"] = not errs
    with (dest / "runs.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(run_info, ensure_ascii=False) + "\n")
    return run_info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdfs", nargs="+", type=Path)
    ap.add_argument("--config", choices=CONFIGS, default="full")
    ap.add_argument("--out", type=Path, default=ROOT / "outputs")
    ap.add_argument("--second-reader", choices=(*ocr_second.ENGINES, "none"), default="rapidocr")
    ap.add_argument("--no-deskew", action="store_true")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bad = 0
    for pdf in args.pdfs:
        info = run(pdf, args.config, args.second_reader, not args.no_deskew, args.out)
        bad += not info["valid"]
        print(json.dumps(info, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
