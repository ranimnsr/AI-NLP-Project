"""Mesure de la recherche de M3 (m3/index.py) sur eval/m3/questions.jsonl.

Usage :
    python eval/m3/eval_search.py [--details]

Chaque question vise UN document (celui que l'utilisateur consulte) et liste les blocs qui
contiennent la réponse (plusieurs quand la fiche répète le même texte dans plusieurs onglets).
Métriques, pour BM25 seul, plongements seuls et hybride :
  Recall@k : part des questions dont au moins un bon bloc est dans les k premiers résultats ;
  MRR      : moyenne de 1 / rang du premier bon bloc (0 s'il n'est pas dans les 10 premiers).
Questions écrites par la même personne que le code, après lecture des documents : scores optimistes.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from m3.index import Index  # noqa: E402

QUESTIONS = ROOT / "eval" / "m3" / "questions.jsonl"
OUT = ROOT / "outputs" / "eval" / "m3_search.csv"
MODES = ("bm25", "dense", "hybrid")
KS = (1, 3, 5)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--details", action="store_true", help="afficher les 3 premiers résultats de chaque question")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    qs = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]
    indexes = {d: Index.from_docs([json.loads((ROOT / "outputs" / "full" / f"{d}.json").read_text(encoding="utf-8"))])
               for d in sorted({q["doc_id"] for q in qs})}
    rows, summary = [], {m: {"mrr": 0.0, **{k: 0 for k in KS}} for m in MODES}
    for q in qs:
        row = {"id": q["id"], "question": q["question"]}
        for m in MODES:
            hits = indexes[q["doc_id"]].search(q["question"], k=10, mode=m)
            ids = [h.passage.block_id for h in hits]
            rank = next((r + 1 for r, b in enumerate(ids) if b in q["attendu"]), None)
            row[f"rang_{m}"] = rank or ""
            summary[m]["mrr"] += 1 / rank if rank else 0
            for k in KS:
                summary[m][k] += bool(rank and rank <= k)
            if args.details and m == "hybrid":
                mark = "ok " if rank == 1 else ("~  " if rank else "RATÉ")
                print(f"{mark} {q['id']} rang={rank} {q['question']}")
                for h in hits[:3]:
                    good = "*" if h.passage.block_id in q["attendu"] else " "
                    print(f"   {good} {h.passage.block_id} {h.ranks} {h.passage.text[:90]}")
        rows.append(row)
    n = len(qs)
    print(f"\n{n} questions sur {len(indexes)} documents\n")
    print(f"{'recherche':<10}" + "".join(f"Recall@{k:<4}" for k in KS) + "MRR")
    for m in MODES:
        s = summary[m]
        print(f"{m:<10}" + "".join(f"{s[k]:>2}/{n} {s[k]/n:4.0%}  "[:11] for k in KS) + f"{s['mrr']/n:.2f}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
