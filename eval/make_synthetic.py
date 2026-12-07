"""Génère un document administratif FICTIF avec sa vérité terrain exacte, natif + scan simulé.

But : mesurer le pipeline de bout en bout (titre, paragraphes, liste, tableau des conditions,
date limite, schéma, en-têtes/pieds de page) sans attendre l'annotation manuelle.
Ce document n'est PAS le corpus d'évaluation : les règles du pipeline ont été écrites en le
connaissant, les scores obtenus dessus sont donc optimistes. Il sert de test de non-régression.

Usage :
    python eval/make_synthetic.py            # -> data/synthetic/fr_synth_001.pdf (+ fr_synth_scan_001.pdf)
                                             #    eval/annotations/{structure,critical}/fr_synth_*.jsonl
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from make_scan import make_scan, rotate_bbox  # noqa: E402

FONT = Path("C:/Windows/Fonts/arial.ttf")
FONT_B = Path("C:/Windows/Fonts/arialbd.ttf")
W, H = 595.0, 842.0
X0, X1 = 72.0, 523.0

DOC_ID, SCAN_ID = "fr_synth_001", "fr_synth_scan_001"

TABLE = [
    ["Situation", "Plafond de ressources", "Montant de l'aide"],
    ["Étudiant seul", "12 000 €", "300 €"],
    ["Couple", "18 500 €", "450 €"],
    ["Avec un enfant", "21 000 €", "600 €"],
]
CRITICAL = [
    ("number", "300 euros", 300, "EUR"), ("number", "12 000 €", 12000, "EUR"),
    ("number", "300 €", 300, "EUR"), ("number", "18 500 €", 18500, "EUR"),
    ("number", "450 €", 450, "EUR"), ("number", "21 000 €", 21000, "EUR"),
    ("number", "600 €", 600, "EUR"), ("number", "3 mois", 3, "mois"),
    ("number", "2 mois", 2, "mois"), ("number", "75 %", 75, "%"),
    ("date", "15 mars 2027", "2027-03-15"), ("date", "30 avril 2027", "2027-04-30"),
    ("date", "15/03/2027", "2027-03-15"),
]


def _fonts(page):
    if FONT.exists() and FONT_B.exists():
        page.insert_font(fontname="F", fontfile=str(FONT))
        page.insert_font(fontname="FB", fontfile=str(FONT_B))
        return "F", "FB"
    print("ATTENTION : Arial introuvable, police helv (le « € » sera perdu)", file=sys.stderr)
    return "helv", "hebo"


def _text_bbox(page, rect):
    """Boîte réelle du texte écrit dans `rect` (union des mots dont le centre est dans rect)."""
    ws = [pymupdf.Rect(w[:4]) for w in page.get_text("words")
          if rect.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))]
    r = ws[0]
    for w in ws[1:]:
        r |= w
    return [round(v, 2) for v in (r.x0, r.y0, r.x1, r.y1)]


class Writer:
    def __init__(self):
        self.doc = pymupdf.open()
        self.blocks = []

    def page(self):
        p = self.doc.new_page(width=W, height=H)
        self.f, self.fb = _fonts(p)
        return p

    def text(self, page, label, text, y, size=10.5, bold=False, x0=X0, x1=X1, lh=1.25, indent=0, ref_text=None):
        rect = pymupdf.Rect(x0 + indent, y, x1, y + 400)
        rest = page.insert_textbox(rect, text, fontname=self.fb if bold else self.f, fontsize=size,
                                   lineheight=lh)
        used = rect.height - rest
        bbox = _text_bbox(page, pymupdf.Rect(rect.x0, y, rect.x1, y + used + 1))
        self.blocks.append({"page": page.number + 1, "label": label, "bbox": bbox,
                            "text": text if ref_text is None else ref_text, "table_html": None})
        return y + used

    def table(self, page, rows, y, widths=(170, 150, 131), rh=20):
        xs = [X0]
        for w in widths:
            xs.append(xs[-1] + w)
        y_end = y + rh * len(rows)
        for i in range(len(rows) + 1):
            page.draw_line((X0, y + i * rh), (xs[-1], y + i * rh), width=0.7)
        for x in xs:
            page.draw_line((x, y), (x, y_end), width=0.7)
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                page.insert_textbox(pymupdf.Rect(xs[c] + 4, y + r * rh + 5, xs[c + 1] - 4, y + (r + 1) * rh),
                                    cell, fontname=self.fb if r == 0 else self.f, fontsize=9.5)
        head = "".join(f"<th>{c}</th>" for c in rows[0])
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows[1:])
        html = f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
        text = "\n".join(" | ".join(r) for r in rows)
        self.blocks.append({"page": page.number + 1, "label": "Table", "bbox": [X0, y, xs[-1], y_end],
                            "text": text, "table_html": html})
        return y_end

    def schema(self, page, y):
        """Schéma vectoriel : 3 étapes reliées par des flèches (texte inclus dans la figure)."""
        steps, bw, bh, gap = ["Dépôt", "Instruction", "Décision"], 110, 46, 60
        x = X0 + 25
        for i, s in enumerate(steps):
            r = pymupdf.Rect(x, y + 10, x + bw, y + 10 + bh)
            page.draw_rect(r, color=(0.1, 0.3, 0.6), fill=(0.85, 0.9, 1), width=1.2, radius=0.15)
            page.insert_textbox(pymupdf.Rect(r.x0, r.y0 + 15, r.x1, r.y1), s, fontname=self.fb,
                                fontsize=11, align=pymupdf.TEXT_ALIGN_CENTER)
            if i < len(steps) - 1:
                a, b = pymupdf.Point(r.x1 + 5, r.y0 + bh / 2), pymupdf.Point(r.x1 + gap - 5, r.y0 + bh / 2)
                page.draw_line(a, b, width=1.5)
                page.draw_polyline([b + (-7, -5), b, b + (-7, 5)], width=1.5)
            x += bw + gap
        box = [X0 + 25, y + 10, x - gap, y + 10 + bh]
        self.blocks.append({"page": page.number + 1, "label": "Picture", "bbox": box, "text": "",
                            "table_html": None})
        return y + 10 + bh + 8


def build(out_pdf: Path) -> list[dict]:
    w = Writer()
    # ---- page 1
    p = w.page()
    w.text(p, "Page-header", "Document fictif — jeu de test du module M1", 28, size=8)
    y = w.text(p, "Title", "Aide fictive à l'équipement numérique des étudiants", 70, size=17, bold=True)
    y = w.text(p, "Text", "Cette aide fictive est destinée aux étudiants boursiers qui souhaitent acheter "
               "un ordinateur. Son montant de base est de 300 euros par foyer. La demande doit être "
               "déposée au plus tard le 15 mars 2027.", y + 14)
    y = w.text(p, "Section-header", "Conditions d'attribution", y + 18, size=13, bold=True)
    y = w.text(p, "Text", "Le montant dépend de votre situation et de vos ressources annuelles :", y + 8)
    y = w.table(p, TABLE, y + 10)
    y = w.text(p, "Section-header", "Pièces à fournir", y + 22, size=13, bold=True)
    for item in ["• Une pièce d'identité en cours de validité.",
                 "• Un justificatif de domicile de moins de 3 mois.",
                 "• Le dernier avis d'imposition du foyer."]:
        # bbox : puce comprise (elle est imprimée) ; texte de référence : sans la puce (ANNOTATION.md)
        y = w.text(p, "List-item", item, y + 6, indent=12, ref_text=item.removeprefix("• "))
    w.text(p, "Page-footer", "Page 1/2", 805, size=8, x0=270, x1=330)
    # ---- page 2
    p = w.page()
    w.text(p, "Page-header", "Document fictif — jeu de test du module M1", 28, size=8)
    y = w.text(p, "Section-header", "Déroulement de la demande", 70, size=13, bold=True)
    y = w.schema(p, y + 8)
    y = w.text(p, "Caption", "Figure 1 : les trois étapes de la demande.", y, size=9)
    y = w.text(p, "Text", "La décision est notifiée dans un délai de 2 mois. Le versement intervient au "
               "plus tard le 30 avril 2027. Le taux de prise en charge est de 75 % du prix d'achat.", y + 16)
    y = w.text(p, "Section-header", "Date limite", y + 18, size=13, bold=True)
    w.text(p, "Text", "Date limite de dépôt du dossier : 15/03/2027.", y + 8)
    w.text(p, "Page-footer", "Page 2/2", 805, size=8, x0=270, x1=330)

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    w.doc.save(out_pdf)
    # ordre de lecture : page par page, en-tête d'abord, pied de page en dernier (ordre d'écriture
    # sauf le pied de page de la page 1 écrit avant... il est déjà en fin de page 1)
    blocks = sorted(w.blocks, key=lambda b: b["page"])  # tri stable : ordre d'écriture dans la page
    per_page = {}
    for i, b in enumerate(blocks, 1):
        per_page[b["page"]] = per_page.get(b["page"], 0) + 1
        b.update(order=i, block_id=f"p{b['page']}_b{per_page[b['page']]:02d}")
    return blocks


def write_refs(doc_id: str, blocks: list[dict]) -> None:
    sdir = ROOT / "eval/annotations/structure"
    cdir = ROOT / "eval/annotations/critical"
    sdir.mkdir(parents=True, exist_ok=True)
    cdir.mkdir(parents=True, exist_ok=True)
    with (sdir / f"{doc_id}.jsonl").open("w", encoding="utf-8") as f:
        for b in blocks:
            rec = {"doc_id": doc_id, "block_id": b["block_id"], "page": b["page"], "order": b["order"],
                   "label": b["label"], "bbox": b["bbox"], "text": b["text"], "table_html": b["table_html"]}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with (cdir / f"{doc_id}.jsonl").open("w", encoding="utf-8") as f:
        for kind, raw, *vals in CRITICAL:
            rec = {"doc_id": doc_id, "kind": kind, "raw": raw}
            rec.update({"value": vals[0], "unit": vals[1]} if kind == "number" else {"iso": vals[0]})
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def main() -> int:
    native = ROOT / "data/synthetic" / f"{DOC_ID}.pdf"
    scan = ROOT / "data/synthetic" / f"{SCAN_ID}.pdf"
    blocks = build(native)
    write_refs(DOC_ID, blocks)
    for scan_id, params in SCANS.items():
        scan = ROOT / "data/synthetic" / f"{scan_id}.pdf"
        angles = make_scan(native, scan, seed=0, **params)
        write_refs(scan_id, [dict(b, bbox=rotate_bbox(b["bbox"], angles[b["page"] - 1], W, H)) for b in blocks])
        print(f"{scan.name} : {params} -> angles {angles}")
    print(f"{native.name} : {len(blocks)} blocs de référence")
    return 0


# Variantes de scan : « facile » (proche d'un bon scanner) et « dégradée » (photo / fax médiocre)
SCANS = {
    SCAN_ID: dict(dpi=150, angle=1.2, noise_sd=12.0, blur=0.6, jpeg_quality=60),
    "fr_synth_scan_002": dict(dpi=100, angle=2.5, noise_sd=28.0, blur=1.1, jpeg_quality=35),
}


if __name__ == "__main__":
    sys.exit(main())
