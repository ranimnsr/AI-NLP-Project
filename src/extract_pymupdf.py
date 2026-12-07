"""Référence de comparaison « PyMuPDF seul » : couche texte + heuristiques de police, sans modèle.

- un bloc texte PyMuPDF = un bloc DocJSON, dans l'ordre de `get_text(sort=True)` ;
- typage : title = plus grande police de la page 1 si >= 1,3 × police du corps ;
  section_header = police >= 1,15 × corps, ou ligne unique en gras de moins de 120 caractères ;
  sinon paragraph ;
- tableaux : `page.find_tables()` (les blocs texte inclus dans un tableau sont retirés) ;
- figures : images matricielles seulement (les dessins vectoriels ne sont pas détectés) ;
- PDF scanné : aucune couche texte -> pas de blocs texte (cette méthode ne fait pas d'OCR).
Les corrections listes / champs / en-têtes ne sont PAS appliquées ici (c'est une référence brute).
"""
from __future__ import annotations

import html
import statistics

import pymupdf


def _block_info(b: dict) -> tuple[str, float, bool, int]:
    lines = [" ".join(s["text"] for s in l["spans"]).strip() for l in b["lines"]]
    spans = [s for l in b["lines"] for s in l["spans"] if s["text"].strip()]
    size = max((s["size"] for s in spans), default=0.0)
    bold = bool(spans) and all(s["flags"] & 16 or "bold" in s["font"].lower() for s in spans)
    return " ".join(x for x in lines if x), size, bold, len([x for x in lines if x])


def _table_html(rows: list[list]) -> str:
    def cell(c):
        return html.escape(" ".join(str(c or "").split()))
    head = "".join(f"<th>{cell(c)}</th>" for c in rows[0]) if rows else ""
    body = "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def extract(pdf_path, doc_id: str, route: str) -> dict:
    blocks = []
    with pymupdf.open(pdf_path) as doc:
        infos = []
        for page in doc:
            d = page.get_text("dict", sort=True)
            tabs = list(page.find_tables().tables) if route == "native" else []
            items = []
            for t in tabs:
                rows = t.extract()
                txt = "\n".join(" | ".join(" ".join(str(c or "").split()) for c in r) for r in rows)
                items.append(("table", list(t.bbox), txt, _table_html(rows), 0, False, 0))
            for b in d["blocks"]:
                r = pymupdf.Rect(b["bbox"])
                if any(pymupdf.Rect(t.bbox).contains((r.tl + r.br) / 2) for t in tabs):
                    continue
                if b["type"] == 1:
                    items.append(("figure", list(b["bbox"]), "", None, 0, False, 0))
                elif b["type"] == 0:
                    text, size, bold, n = _block_info(b)
                    if text:
                        items.append(("text", list(b["bbox"]), text, None, size, bold, n))
            items.sort(key=lambda it: (round(it[1][1], 0), it[1][0]))
            infos.append((page, items))
        sizes = [it[4] for _, items in infos for it in items if it[0] == "text" for _ in range(max(len(it[2]), 1))]
        body = statistics.median(sizes) if sizes else 10.0
        title_done = False
        for page, items in infos:
            big = max((it[4] for it in items if it[0] == "text"), default=0)
            for kind, bbox, text, table_html, size, bold, nlines in items:
                if kind == "text":
                    if not title_done and page.number == 0 and size == big and size >= 1.3 * body:
                        typ, title_done = "title", True
                    elif size >= 1.15 * body or (bold and nlines == 1 and len(text) < 120):
                        typ = "section_header"
                    else:
                        typ = "paragraph"
                else:
                    typ = kind
                blocks.append({"page": page.number + 1, "type": typ, "text": text, "table_html": table_html,
                               "bbox": [round(max(v, 0.0), 2) for v in bbox]})
        n_pages = doc.page_count
    per_page: dict[int, int] = {}
    out = []
    for k, b in enumerate(blocks, 1):
        per_page[b["page"]] = per_page.get(b["page"], 0) + 1
        out.append({"block_id": f"p{b['page']}_b{per_page[b['page']]:02d}", "page": b["page"], "order": k,
                    "type": b["type"], "lang": "fr", "dir": "ltr", "bbox": b["bbox"], "text": b["text"],
                    "table_html": b["table_html"], "alt_text": None, "numbers": [], "dates": [],
                    "confidence": 1.0, "source": "pdf_text"})
    return {"doc_id": doc_id, "pages": n_pages, "route": route, "blocks": out}
