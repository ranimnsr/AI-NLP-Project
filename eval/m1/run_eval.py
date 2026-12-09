"""Évalue les sorties du pipeline contre les annotations.

Usage :
    python -m eval.m1.run_eval [--configs pymupdf docling full] [--pred outputs] [--out outputs/eval]
                            [--docs fr_synth_001 fr_synth_scan_001 ...]

Pour chaque configuration et chaque document ayant une annotation de structure (ou dont le
document source en a une, colonne derive_de de sources.csv) : métriques par document
(eval/m1/metrics.py) -> <out>/metrics_<config>.csv, puis un résumé micro-moyenné par configuration
et par route -> <out>/summary.csv. Les temps par page viennent de <pred>/<config>/runs.jsonl.

Garde-fou : par défaut, les documents marqués `test` dans sources.csv sont EXCLUS (corpus figé,
à n'évaluer qu'à la fin) ; --include-test pour les inclure.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from core.paths import ROOT
from eval.m1.metrics import evaluate_doc

ANN = ROOT / "eval" / "m1" / "annotations"


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def sources() -> dict[str, dict]:
    with (ROOT / "data/sources.csv").open(encoding="utf-8") as f:
        return {r["doc_id"]: r for r in csv.DictReader(f)}


def reference(doc_id: str, src: dict) -> tuple[list[dict] | None, list[dict] | None, bool]:
    """(structure, critique, boîtes_utilisables)."""
    s, c = ANN / "structure" / f"{doc_id}.jsonl", ANN / "critical" / f"{doc_id}.jsonl"
    if s.exists():
        return load_jsonl(s), load_jsonl(c) if c.exists() else None, True
    parent = src.get(doc_id, {}).get("derive_de")
    if parent and (ANN / "structure" / f"{parent}.jsonl").exists():
        c2 = ANN / "critical" / f"{parent}.jsonl"
        return load_jsonl(ANN / "structure" / f"{parent}.jsonl"), load_jsonl(c2) if c2.exists() else None, False
    return None, None, False


def last_runs(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {r["doc_id"]: r for r in load_jsonl(path)}  # la dernière exécution l'emporte


SUM_KEYS = ["cer_page", "wer_page", "cer_blocks", "type_error_rate", "order_distance", "teds",
            "teds_struct", "block_recall", "block_precision"]


def summarize(rows: list[dict]) -> dict:
    out = {"docs": len(rows), "pages": sum(r["pages"] for r in rows)}
    for k in SUM_KEYS:
        vals = [r[k] for r in rows if r.get(k) is not None]
        out[k] = round(sum(vals) / len(vals), 4) if vals else None  # moyenne des documents
    for kind in ("numbers", "dates"):
        tp = sum(r[f"{kind}_tp"] for r in rows if f"{kind}_tp" in r)
        nr = sum(r[f"{kind}_n_ref"] for r in rows if f"{kind}_tp" in r)
        np_ = sum(r[f"{kind}_n_pred"] for r in rows if f"{kind}_tp" in r)
        out[f"{kind}_recall"] = round(tp / nr, 4) if nr else None
        out[f"{kind}_precision"] = round(tp / np_, 4) if np_ else None
    out["numbers_low"] = sum(r.get("numbers_low", 0) for r in rows)
    out["numbers_low_and_wrong"] = sum(r.get("numbers_low_and_wrong", 0) for r in rows)
    out["numbers_wrong"] = sum(r.get("numbers_wrong", 0) for r in rows)
    sp = [r["s_per_page"] for r in rows if r.get("s_per_page") is not None]
    out["s_per_page"] = round(sum(sp) / len(sp), 2) if sp else None
    return out


def flatten(m: dict) -> dict:
    out = {}
    for k, v in m.items():
        if isinstance(v, dict) and k in ("numbers", "dates"):
            out.update({f"{k}_{kk}": vv for kk, vv in v.items()})
        elif isinstance(v, dict):
            out[k] = json.dumps(v, ensure_ascii=False)
        else:
            out[k] = v
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", nargs="+", default=["pymupdf", "docling", "full"])
    ap.add_argument("--pred", type=Path, default=ROOT / "outputs")
    ap.add_argument("--out", type=Path, default=ROOT / "outputs" / "eval")
    ap.add_argument("--docs", nargs="*")
    ap.add_argument("--include-test", action="store_true")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    src = sources()
    args.out.mkdir(parents=True, exist_ok=True)
    summary = []
    for config in args.configs:
        runs = last_runs(args.pred / config / "runs.jsonl")
        rows = []
        for pred_path in sorted((args.pred / config).glob("*.json")):
            doc_id = pred_path.stem
            if args.docs and doc_id not in args.docs:
                continue
            if src.get(doc_id, {}).get("split") == "test" and not args.include_test:
                continue
            ref, crit, boxes = reference(doc_id, src)
            if ref is None:
                continue
            m = flatten(evaluate_doc(ref, json.loads(pred_path.read_text(encoding="utf-8")), crit, boxes))
            m["config"] = config
            m["ref_boxes"] = boxes
            m["s_per_page"] = runs.get(doc_id, {}).get("s_per_page")
            rows.append(m)
        if not rows:
            continue
        keys = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("config", "doc_id", "route"), k))
        with (args.out / f"metrics_{config}.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
        for route in ("native", "scan"):
            sel = [r for r in rows if r["route"] == route]
            if sel:
                summary.append({"config": config, "route": route, **summarize(sel)})
    if summary:
        with (args.out / "summary.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(summary[0]))
            w.writeheader()
            w.writerows(summary)
        cols = ["config", "route", "docs", "cer_page", "cer_blocks", "type_error_rate", "order_distance",
                "teds", "numbers_recall", "numbers_precision", "dates_recall", "numbers_low",
                "numbers_low_and_wrong", "numbers_wrong", "s_per_page"]
        print("\t".join(cols))
        for s in summary:
            print("\t".join("" if s.get(c) is None else str(s.get(c)) for c in cols))
    else:
        print("Aucun document évaluable (annotations manquantes ?)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
