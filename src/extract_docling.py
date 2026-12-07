"""Docling -> blocs DocJSON (utilisé par src/pipeline.py, configurations `docling` et `full`).

- OCR activé seulement si route = scan ;
- en-têtes et pieds de page inclus (couche FURNITURE) ;
- bbox en points, origine en haut à gauche ; tableaux exportés en HTML (+ markdown dans `text`) ;
- `confidence` = score Docling de la PAGE (mean_score) ; la confiance par bloc des scans est
  calculée ensuite dans pipeline.py (double lecture) ;
- un élément à cheval sur plusieurs pages n'est rattaché qu'à sa première page.
"""
from __future__ import annotations

import logging
import math

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import ContentLayer, TableItem

log = logging.getLogger(__name__)

# Étiquettes Docling (DocItemLabel.value) -> type du contrat DocJSON.
# Les étiquettes repliées sur "paragraph" perdent de l'information (caption, footnote, formula...) :
# point à discuter avec M2/M3 (voir README).
LABEL_MAP = {
    "title": "title",
    "section_header": "section_header",
    "paragraph": "paragraph",
    "text": "paragraph",
    "caption": "paragraph",
    "footnote": "paragraph",
    "formula": "paragraph",
    "code": "paragraph",
    "reference": "paragraph",
    "list_item": "list_item",
    "table": "table",
    "document_index": "table",
    "picture": "figure",
    "chart": "figure",
    "page_header": "header",
    "page_footer": "footer",
    "checkbox_selected": "form_field",
    "checkbox_unselected": "form_field",
    "form": "form_field",
    "key_value_region": "form_field",
    "field_region": "form_field",
    "field_item": "form_field",
    "field_key": "form_field",
    "field_value": "form_field",
    "field_heading": "form_field",
    "field_hint": "form_field",
    "empty_value": "form_field",
    "handwritten_text": "paragraph",
}
# Étiquettes présentes dans docling-core 2.108 mais non mappées volontairement (grading_scale,
# marker, track) : elles tombent sur "paragraph" avec un avertissement.


def build_converter(do_ocr: bool) -> DocumentConverter:
    opts = PdfPipelineOptions()
    opts.do_ocr = do_ocr
    opts.do_table_structure = True
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})


def _page_conf(res, page_no: int) -> float | None:
    conf = getattr(res, "confidence", None)
    pages = getattr(conf, "pages", None) or {}
    p = pages.get(page_no)
    score = getattr(p, "mean_score", None) if p is not None else None
    if score is None or (isinstance(score, float) and math.isnan(score)):
        return None
    return round(float(score), 4)


def to_docjson(res, doc_id: str, route: str) -> dict:
    """Résultat de conversion Docling -> DocJSON (nombres et dates vides : ajoutés par pipeline.py)."""
    d = res.document
    blocks, per_page = [], {}
    # Par défaut iterate_items() ne parcourt que ContentLayer.BODY : les en-têtes et pieds de page
    # (couche FURNITURE) seraient perdus. On inclut les deux couches.
    layers = {ContentLayer.BODY, ContentLayer.FURNITURE}
    for item, _level in d.iterate_items(included_content_layers=layers):
        if not getattr(item, "prov", None):
            continue
        label = item.label.value if hasattr(item.label, "value") else str(item.label)
        btype = LABEL_MAP.get(label)
        if btype is None:
            btype = "paragraph"
            log.warning("%s : étiquette Docling inconnue '%s' -> paragraph", doc_id, label)
        prov = item.prov[0]
        page_no = prov.page_no
        h = d.pages[page_no].size.height
        bb = prov.bbox.to_top_left_origin(page_height=h)
        x0, x1 = sorted((bb.l, bb.r))
        y0, y1 = sorted((bb.t, bb.b))
        bbox = [round(max(v, 0.0), 2) for v in (x0, y0, x1, y1)]

        if isinstance(item, TableItem):
            table_html = item.export_to_html(doc=d)
            text = item.export_to_markdown(doc=d)
        else:
            table_html = None
            text = getattr(item, "text", "") or ""
        if btype == "table" and not table_html:
            table_html = "<table></table>"  # table détectée mais structure vide
            log.warning("%s : table sans HTML p%d", doc_id, page_no)

        conf = _page_conf(res, page_no)
        blocks.append({
            "block_id": "",
            "page": page_no,
            "order": 0,
            "type": btype,
            "lang": "fr",
            "dir": "ltr",
            "bbox": bbox,
            "text": text,
            "table_html": table_html,
            "alt_text": None,
            "numbers": [],
            "dates": [],
            "confidence": conf if conf is not None else 0.0,
            "source": "ocr" if route == "scan" and btype != "figure" else "docling",
        })
    # Ordre : page par page ; dans la page, en-têtes d'abord, pieds de page en dernier, le reste
    # dans l'ordre de lecture Docling (tri stable). Les éléments FURNITURE peuvent sortir hors de
    # leur page dans l'ordre Docling, ce qui violerait la règle « page_monotonic ».
    rank = {"header": 0, "footer": 2}
    blocks.sort(key=lambda b: (b["page"], rank.get(b["type"], 1)))
    for k, b in enumerate(blocks, 1):
        per_page[b["page"]] = per_page.get(b["page"], 0) + 1
        b["order"], b["block_id"] = k, f"p{b['page']}_b{per_page[b['page']]:02d}"
    return {"doc_id": doc_id, "pages": len(d.pages), "route": route, "blocks": blocks}
