"""Validateur DocJSON : schéma JSON (draft 2020-12) + règles sémantiques.

Usage :
    python src/validate.py fichier1.json [fichier2.json ...] [--log logs/validation_errors.jsonl]

Code de sortie : 0 si tous les fichiers sont valides, 1 sinon.
Chaque erreur est écrite en JSONL dans le journal : {"file", "doc_id", "path", "rule", "message", "ts"}.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "docjson.schema.json"
BLOCK_ID_RE = re.compile(r"^p(\d+)_b(\d+)$")


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def _err(path: str, rule: str, message: str) -> dict:
    return {"path": path, "rule": rule, "message": message}


def schema_errors(doc: dict) -> list[dict]:
    out = []
    for e in sorted(_validator().iter_errors(doc), key=lambda e: list(e.absolute_path)):
        path = "/" + "/".join(str(p) for p in e.absolute_path)
        out.append(_err(path, f"schema:{e.validator}", e.message))
    return out


def semantic_errors(doc: dict, m1_output: bool = True) -> list[dict]:
    """Règles non exprimables en JSON Schema. Suppose que le schéma est déjà respecté."""
    out = []
    blocks = doc["blocks"]
    seen_ids = set()
    for i, b in enumerate(blocks):
        p = f"/blocks/{i}"
        if b["block_id"] in seen_ids:
            out.append(_err(p + "/block_id", "unique_block_id", f"block_id dupliqué : {b['block_id']}"))
        seen_ids.add(b["block_id"])

        m = BLOCK_ID_RE.match(b["block_id"])
        if m and int(m.group(1)) != b["page"]:
            out.append(_err(p + "/block_id", "block_id_page",
                            f"{b['block_id']} ne correspond pas à page={b['page']}"))
        if b["page"] > doc["pages"]:
            out.append(_err(p + "/page", "page_range", f"page={b['page']} > pages={doc['pages']}"))

        x0, y0, x1, y1 = b["bbox"]
        if x0 > x1 or y0 > y1:
            out.append(_err(p + "/bbox", "bbox_order", f"bbox incohérente (x0>x1 ou y0>y1) : {b['bbox']}"))

        if m1_output and b["alt_text"] is not None:
            out.append(_err(p + "/alt_text", "m1_alt_text_null", "alt_text doit rester null en sortie de M1"))

        if doc["route"] == "native" and b["source"] == "ocr":
            out.append(_err(p + "/source", "route_source", "source=ocr dans un document routé native"))

    orders = [b["order"] for b in blocks]
    if orders != list(range(1, len(blocks) + 1)):
        out.append(_err("/blocks", "order_contiguous",
                        "order doit valoir 1..N dans l'ordre du tableau blocks"))
    pages_seq = [b["page"] for b in blocks]
    if pages_seq != sorted(pages_seq):
        out.append(_err("/blocks", "page_monotonic",
                        "l'ordre de lecture revient sur une page précédente"))
    return out


def validate_doc(doc: dict, m1_output: bool = True) -> list[dict]:
    errs = schema_errors(doc)
    if errs:  # les règles sémantiques supposent un document conforme au schéma
        return errs
    return semantic_errors(doc, m1_output=m1_output)


def validate_file(path: Path, log_path: Path | None = None, m1_output: bool = True) -> list[dict]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        errs, doc = [_err("/", "json_parse", str(e))], {}
    else:
        errs = validate_doc(doc, m1_output=m1_output)
    if log_path and errs:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with log_path.open("a", encoding="utf-8") as f:
            for e in errs:
                rec = {"file": str(path), "doc_id": doc.get("doc_id") if isinstance(doc, dict) else None,
                       **e, "ts": ts}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--log", type=Path, default=ROOT / "logs" / "validation_errors.jsonl")
    ap.add_argument("--not-m1", action="store_true", help="désactive les règles propres à la sortie M1 (alt_text)")
    args = ap.parse_args(argv)

    n_bad = 0
    for f in args.files:
        errs = validate_file(f, args.log, m1_output=not args.not_m1)
        if errs:
            n_bad += 1
            print(f"INVALIDE {f} ({len(errs)} erreur(s))")
            for e in errs[:20]:
                print(f"  {e['path']}  [{e['rule']}]  {e['message']}")
        else:
            print(f"OK       {f}")
    print(f"{len(args.files) - n_bad}/{len(args.files)} valide(s). Journal : {args.log}")
    return 1 if n_bad else 0


if __name__ == "__main__":
    sys.exit(main())
