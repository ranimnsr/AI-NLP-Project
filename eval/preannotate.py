"""Pré-annotation : DocJSON -> brouillon JSONL de la couche structure, à corriger à la main.

Usage :
    python eval/preannotate.py outputs/full/fr_cerfa_002.json [--out eval/annotations/structure]

Le brouillon est écrit sous <doc_id>.draft.jsonl (jamais par-dessus une annotation existante).
Après correction, le renommer en <doc_id>.jsonl. Risque d'ancrage : relire chaque bloc.
Les types DocJSON sont convertis vers la taxonomie DocLayNet (+ Form-field).
Le champ `_check` signale ce qui mérite une attention particulière.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TYPE_TO_LABEL = {"title": "Title", "section_header": "Section-header", "paragraph": "Text",
                 "list_item": "List-item", "table": "Table", "figure": "Picture", "form_field": "Form-field",
                 "header": "Page-header", "footer": "Page-footer"}


def draft(doc: dict) -> list[dict]:
    out = []
    for b in doc["blocks"]:
        check = []
        if b["type"] == "paragraph" and b["text"].startswith(("Figure", "Tableau", "Source")):
            check.append("légende ? (Caption)")
        if b["source"] == "ocr":
            check.append("texte OCR : vérifier caractère par caractère")
        if b["type"] == "table":
            check.append("vérifier table_html (fusions de cellules)")
        out.append({"doc_id": doc["doc_id"], "block_id": b["block_id"], "page": b["page"], "order": b["order"],
                    "label": TYPE_TO_LABEL[b["type"]], "bbox": b["bbox"], "text": b["text"],
                    "table_html": b["table_html"], "_check": check})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("docjson", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "annotations" / "structure")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for p in args.docjson:
        doc = json.loads(p.read_text(encoding="utf-8"))
        dest = args.out / f"{doc['doc_id']}.draft.jsonl"
        if (args.out / f"{doc['doc_id']}.jsonl").exists():
            print(f"IGNORÉ {doc['doc_id']} : une annotation finale existe déjà")
            continue
        rows = draft(doc)
        dest.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{dest} : {len(rows)} blocs à relire")
    return 0


if __name__ == "__main__":
    sys.exit(main())
