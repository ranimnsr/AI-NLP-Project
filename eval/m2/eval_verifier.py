"""Mesure du vérificateur déterministe de M2 (m2/verify.py) sur eval/m2/cas_verificateur.jsonl.

Usage :
    python eval/m2/eval_verifier.py [--details]          # règles seules (hors ligne, < 1 s)
    python eval/m2/eval_verifier.py --juge [--details]   # règles + juge LLM (Groq, GROQ_API_KEY)

Chaque cas = (original, simplifié, attendu) avec attendu :
  fidèle  : reformulation correcte          -> bon si VALIDATED ou UNCHANGED (sinon fausse alerte)
  recopie : texte presque identique         -> bon si UNCHANGED
  erreur  : sens ou information modifiés    -> attrapée si REJECTED ou NEEDS_REVIEW
Sortie : tableau par cas, résumé, outputs/eval/m2_verifier.csv.

Attention : les cas ont été écrits par la même personne que les règles. Les scores sont donc
optimistes ; ils servent surtout à repérer ce que le contrôle ne PEUT PAS voir.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from m2.verify import verify  # noqa: E402
from m2.judge import judge as llm_judge  # noqa: E402

CASES = ROOT / "eval" / "m2" / "cas_verificateur.jsonl"
OUT = ROOT / "outputs" / "eval" / "m2_verifier{}.csv"


def good(expected: str, status: str) -> bool:
    return {"fidèle": status in ("VALIDATED", "UNCHANGED"),
            "recopie": status == "UNCHANGED",
            "erreur": status in ("REJECTED", "NEEDS_REVIEW")}[expected]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--details", action="store_true", help="afficher les écarts trouvés pour chaque cas")
    ap.add_argument("--juge", action="store_true", help="ajouter le juge LLM (m2/judge.py, appels Groq)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cases = [json.loads(l) for l in CASES.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows, stats = [], Counter()
    for c in cases:
        r = verify(c["original"], c["simplifie"], judge=llm_judge if args.juge else None)
        ok = good(c["attendu"], r.status)
        stats[(c["attendu"], ok)] += 1
        stats[(c["attendu"], r.status)] += 1
        found = "; ".join(f"[{i.severity}] {i.detail}" for i in r.issues if i.severity != "info")
        rows.append({"id": c["id"], "attendu": c["attendu"], "erreur": c["erreur"] or "", "statut": r.status,
                     "correct": ok, "ecarts": found, "origine": c["origine"]})
        mark = "ok " if ok else "RATÉ"
        print(f"{mark} {c['id']} {c['attendu']:<8} {r.status:<12} {c['erreur'] or ''}")
        if args.details and found:
            print(f"         {found}")
    n = Counter(c["attendu"] for c in cases)
    print()
    print(f"Fidèles acceptés        : {stats[('fidèle', True)]}/{n['fidèle']}"
          f"  (fausses alertes : {n['fidèle'] - stats[('fidèle', True)]})")
    print(f"Recopies reconnues      : {stats[('recopie', True)]}/{n['recopie']}")
    print(f"Erreurs attrapées       : {stats[('erreur', True)]}/{n['erreur']}"
          f"  (dont REJECTED : {stats[('erreur', 'REJECTED')]}, NEEDS_REVIEW : {stats[('erreur', 'NEEDS_REVIEW')]})")
    out = Path(str(OUT).format("_juge" if args.juge else ""))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"-> {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
