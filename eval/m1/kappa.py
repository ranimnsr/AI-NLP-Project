"""Accord inter-annotateurs (kappa de Cohen) sur les étiquettes de la couche structure.

Usage :
    python -m eval.m1.kappa [--a eval/m1/annotations/structure] [--b eval/m1/annotations/structure_b]

Pour chaque document annoté par les deux annotateurs : blocs appariés par IoU >= 0.5 (même
méthode que l'évaluation), puis kappa de Cohen sur les paires d'étiquettes. Les blocs non appariés
(désaccord de découpage) sont comptés à part : le kappa ne mesure que l'accord sur les étiquettes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.paths import ROOT
from eval.m1.metrics import cohen_kappa, match_blocks
from eval.m1.run_eval import load_jsonl



def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", type=Path, default=ROOT / "eval/m1/annotations/structure")
    ap.add_argument("--b", type=Path, default=ROOT / "eval/m1/annotations/structure_b")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pairs, unmatched_a, unmatched_b, docs = [], 0, 0, 0
    for fb in sorted(args.b.glob("*.jsonl")) if args.b.exists() else []:
        fa = args.a / fb.name
        if not fa.exists() or fb.name.endswith(".draft.jsonl"):
            continue
        a, b = load_jsonl(fa), load_jsonl(fb)
        m = match_blocks(a, b)
        pairs += [(a[i]["label"], b[j]["label"]) for i, j, _ in m]
        unmatched_a += len(a) - len(m)
        unmatched_b += len(b) - len(m)
        docs += 1
    if not docs:
        print(f"Aucun document doublement annoté (dossier {args.b})")
        return 0
    k = cohen_kappa(pairs)
    print(f"{docs} document(s), {len(pairs)} blocs appariés, kappa = {k}")
    print(f"blocs non appariés : annotateur A = {unmatched_a}, annotateur B = {unmatched_b}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
