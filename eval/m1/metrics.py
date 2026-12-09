"""Métriques d'évaluation de M1 (couche structure + éléments critiques).

Toutes les fonctions comparent une PRÉDICTION (blocs DocJSON) à une RÉFÉRENCE (annotation JSONL,
voir eval/m1/ANNOTATION.md). Conventions :
  - textes normalisés par `norm` (NFKC, espaces fusionnés) avant CER/WER ;
  - appariement des blocs : par page, glouton par IoU décroissante, seuil IoU >= 0.5 ;
  - types comparés après conversion des étiquettes DocLayNet vers les types DocJSON.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from apted import APTED, Config
from lxml import html as lhtml
from rapidfuzz.distance import Levenshtein

LABEL_TO_TYPE = {
    "Title": "title", "Section-header": "section_header", "Text": "paragraph",
    "List-item": "list_item", "Table": "table", "Picture": "figure", "Form-field": "form_field",
    "Page-header": "header", "Page-footer": "footer", "Caption": "paragraph",
    "Footnote": "paragraph", "Formula": "paragraph",
}
NON_TEXT = {"table", "figure"}
IOU_MATCH = 0.5


# ------------------------------------------------------------------ texte
def norm(t: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", t or "")).strip()


def cer(ref: str, hyp: str) -> tuple[int, int]:
    """(distance d'édition en caractères, longueur de la référence)."""
    r, h = norm(ref), norm(hyp)
    return Levenshtein.distance(r, h), len(r)


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = norm(ref).split(), norm(hyp).split()
    return Levenshtein.distance(r, h), len(r)


def ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


# ------------------------------------------------------------------ boîtes
def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def match_blocks(ref: list[dict], pred: list[dict], thr: float = IOU_MATCH) -> list[tuple[int, int, float]]:
    """Appariement 1-1 par page (indices dans ref, pred, iou)."""
    pairs = []
    for page in {b["page"] for b in ref}:
        cand = sorted(((iou(r["bbox"], p["bbox"]), i, j)
                       for i, r in enumerate(ref) if r["page"] == page
                       for j, p in enumerate(pred) if p["page"] == page), reverse=True)
        used_r, used_p = set(), set()
        for v, i, j in cand:
            if v < thr:
                break
            if i not in used_r and j not in used_p:
                used_r.add(i); used_p.add(j)
                pairs.append((i, j, round(v, 4)))
    return sorted(pairs)


def ref_type(b: dict) -> str:
    return LABEL_TO_TYPE[b["label"]]


# ------------------------------------------------------------------ ordre de lecture
def order_distance(ref: list[dict], pred: list[dict], pairs) -> float | None:
    """Distance d'édition normalisée entre l'ordre de référence des blocs appariés et l'ordre
    dans lequel la prédiction les lit. 0 = même ordre ; calculée sur les blocs appariés seulement."""
    if len(pairs) < 2:
        return None
    seq_pred = [ref[i]["order"] for i, j, _ in sorted(pairs, key=lambda t: pred[t[1]]["order"])]
    seq_ref = sorted(seq_pred)
    return round(Levenshtein.distance(seq_ref, seq_pred) / len(seq_ref), 4)


# ------------------------------------------------------------------ TEDS
class _Node:
    def __init__(self, tag, colspan=1, rowspan=1, content=""):
        self.tag, self.colspan, self.rowspan, self.content = tag, colspan, rowspan, content
        self.children: list[_Node] = []


def html_to_tree(s: str | None) -> _Node | None:
    """<table> -> arbre table/tr/td. th est traité comme td ; thead/tbody sont aplatis
    (les références et Docling ne les utilisent pas de la même façon)."""
    if not s:
        return None
    try:
        root = lhtml.fromstring(s)
    except Exception:
        return None
    tables = [root] if root.tag == "table" else root.findall(".//table")
    if not tables:
        return None
    t = _Node("table")
    for tr in tables[0].iter("tr"):
        row = _Node("tr")
        for cell in tr:
            if cell.tag in ("td", "th"):
                row.children.append(_Node("td", int(cell.get("colspan", 1)), int(cell.get("rowspan", 1)),
                                          norm(cell.text_content())))
        t.children.append(row)
    return t


def _count(n: _Node) -> int:
    return 1 + sum(_count(c) for c in n.children)


class _TedsConfig(Config):
    def __init__(self, structure_only: bool):
        self.structure_only = structure_only

    def rename(self, a, b):
        if a.tag != b.tag or a.colspan != b.colspan or a.rowspan != b.rowspan:
            return 1.0
        if a.tag == "td" and not self.structure_only:
            m = max(len(a.content), len(b.content))
            return Levenshtein.distance(a.content, b.content) / m if m else 0.0
        return 0.0

    def children(self, n):
        return n.children


def teds(ref_html: str | None, pred_html: str | None, structure_only: bool = False) -> float:
    """TEDS (Zhong et al., 2020) : 1 - distance d'édition d'arbre / max(nœuds). 0 si une table manque."""
    a, b = html_to_tree(ref_html), html_to_tree(pred_html)
    if a is None or b is None:
        return 0.0
    d = APTED(a, b, _TedsConfig(structure_only)).compute_edit_distance()
    return round(1 - d / max(_count(a), _count(b)), 4)


# ------------------------------------------------------------------ nombres / dates
def prf(ref: Counter, pred: Counter) -> dict:
    tp = sum((ref & pred).values())
    p = tp / sum(pred.values()) if pred else None
    r = tp / sum(ref.values()) if ref else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "n_ref": sum(ref.values()), "n_pred": sum(pred.values()),
            "precision": None if p is None else round(p, 4), "recall": None if r is None else round(r, 4),
            "f1": None if f is None else round(f, 4)}


def critical_scores(critical: list[dict], pred_blocks: list[dict]) -> dict:
    nk = lambda value, unit: (round(float(value), 4), unit)  # noqa: E731
    ref_n = Counter(nk(c["value"], c["unit"]) for c in critical if c["kind"] == "number")
    ref_d = Counter(c["iso"] for c in critical if c["kind"] == "date")
    pred_nums = [n for b in pred_blocks for n in b.get("numbers", [])]
    pred_n = Counter(nk(n["value"], n["unit"]) for n in pred_nums)
    pred_d = Counter(d["iso"] for b in pred_blocks for d in b.get("dates", []))
    # double lecture : les nombres marqués « low » sont-ils vraiment les faux ?
    wrong = pred_n - ref_n
    low = [n for n in pred_nums if n["confidence"] == "low"]
    low_wrong = sum(1 for n in low if wrong[nk(n["value"], n["unit"])] > 0)
    return {"numbers": prf(ref_n, pred_n), "dates": prf(ref_d, pred_d),
            "numbers_low": len(low), "numbers_low_and_wrong": low_wrong,
            "numbers_wrong": sum(wrong.values())}


# ------------------------------------------------------------------ accord inter-annotateurs
def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    if not pairs:
        return None
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in ca) / (n * n)
    return round((po - pe) / (1 - pe), 4) if pe < 1 else 1.0


# ------------------------------------------------------------------ évaluation d'un document
def evaluate_doc(ref: list[dict], pred_doc: dict, critical: list[dict] | None = None,
                 boxes: bool = True) -> dict:
    """`boxes=False` : la référence vient d'un autre document (scan sans annotation propre) ->
    seules les métriques indépendantes des boîtes sont calculées."""
    pred = pred_doc["blocks"]
    out = {"doc_id": pred_doc["doc_id"], "route": pred_doc["route"], "pages": pred_doc["pages"],
           "n_ref": len(ref), "n_pred": len(pred)}

    # texte par page dans l'ordre de lecture (indépendant de l'appariement)
    e = n = we = wn = 0
    for page in sorted({b["page"] for b in ref}):
        rt = " ".join(b["text"] for b in sorted(ref, key=lambda b: b["order"])
                      if b["page"] == page and ref_type(b) not in NON_TEXT)
        pt = " ".join(b["text"] for b in sorted(pred, key=lambda b: b["order"])
                      if b["page"] == page and b["type"] not in NON_TEXT)
        d, l = cer(rt, pt); e += d; n += l
        d, l = wer(rt, pt); we += d; wn += l
    out.update(cer_page=ratio(e, n), wer_page=ratio(we, wn))

    if boxes:
        pairs = match_blocks(ref, pred)
        out["n_matched"] = len(pairs)
        out["block_recall"] = ratio(len(pairs), len(ref))
        out["block_precision"] = ratio(len(pairs), len(pred))
        mistyped = [(ref_type(ref[i]), pred[j]["type"]) for i, j, _ in pairs
                    if ref_type(ref[i]) != pred[j]["type"]]
        out["type_error_rate"] = ratio(len(mistyped), len(pairs))
        out["type_confusions"] = dict(Counter(f"{a}->{b}" for a, b in mistyped))
        e = n = we = wn = 0
        for i, j, _ in pairs:
            if ref_type(ref[i]) in NON_TEXT:
                continue
            d, l = cer(ref[i]["text"], pred[j]["text"]); e += d; n += l
            d, l = wer(ref[i]["text"], pred[j]["text"]); we += d; wn += l
        out.update(cer_blocks=ratio(e, n), wer_blocks=ratio(we, wn))
        out["order_distance"] = order_distance(ref, pred, pairs)
        tables = [i for i, r in enumerate(ref) if r["label"] == "Table"]
        by_ref = {i: j for i, j, _ in pairs}
        t_full, t_struct = [], []
        for i in tables:
            j = by_ref.get(i)
            ph = pred[j]["table_html"] if j is not None and pred[j]["type"] == "table" else None
            t_full.append(teds(ref[i]["table_html"], ph))
            t_struct.append(teds(ref[i]["table_html"], ph, structure_only=True))
        out["teds"] = round(sum(t_full) / len(t_full), 4) if t_full else None
        out["teds_struct"] = round(sum(t_struct) / len(t_struct), 4) if t_struct else None
    if critical is not None:
        out.update(critical_scores(critical, pred))
    return out
