"""Module 2 — simplification contrôlée d'un DocJSON : générer -> vérifier -> nouvel essai -> décider.

Usage :
    python -m m2.simplify outputs/full/<doc_id>.json [--limit N] [--blocks p1_b06,p2_b03] [--out outputs/m2]

Entrée  : DocJSON produit par M1 (validé par src/validate.py avant tout traitement ; jamais modifié).
Sortie  : outputs/m2/<doc_id>.json, un « item » par bloc, relié au DocJSON par block_id.
Boucle  : 1 essai + 2 nouveaux essais au plus, avec la liste des problèmes trouvés dans le prompt.
Statuts : VALIDATED      simplification acceptée par les règles et le juge ;
          NEEDS_REVIEW   simplification gardée mais à relire (alerte des règles ou du juge, OCR incertain) ;
          REJECTED       aucune proposition correcte : on garde l'original ;
          UNCHANGED      bloc déjà simple ou presque pas modifié : on garde l'original.
Modèles : générateur openai/gpt-oss-120b (variable M2_GEN_MODEL), juge m2/judge.py (autre modèle).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from m2.facts import extract_facts
from m2.judge import judge
from m2.llm import LLMError, chat
from m2.verify import verify

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from validate import validate_doc  # noqa: E402

GEN_MODEL = os.environ.get("M2_GEN_MODEL", "openai/gpt-oss-120b")
SYSTEM = (Path(__file__).parent / "prompts" / "simplify_fr.txt").read_text(encoding="utf-8")
SIMPLIFIABLE = ("paragraph", "list_item")
MIN_WORDS = 15            # moins de 15 mots : déjà court, pas d'appel au modèle
MIN_CONFIDENCE = 0.8      # bloc de scan sous ce seuil : lecture OCR incertaine, on ne simplifie pas
MAX_ATTEMPTS = 3
RANK = {"VALIDATED": 0, "UNCHANGED": 1, "NEEDS_REVIEW": 2, "REJECTED": 3}
M2_VERSION = "0.1"


def sections(blocks: list[dict]) -> dict[str, str]:
    """block_id -> texte du dernier title / section_header qui le précède (ordre de lecture)."""
    out, current = {}, ""
    for b in sorted(blocks, key=lambda b: b["order"]):
        if b["type"] in ("title", "section_header"):
            current = b["text"]
        out[b["block_id"]] = current
    return out


def facts_to_keep(text: str) -> list[str]:
    f = extract_facts(text)
    keep = [n.raw for n in f.numbers] + [d.raw for d in f.dates] + sorted(f.urls) + sorted(f.codes) + sorted(f.acronyms)
    return list(dict.fromkeys(k.strip() for k in keep if k.strip()))


def prompt(text: str, section: str, keep: list[str], previous: str | None, problems: list[str]) -> list[dict]:
    user = (f"Section du document : {section or '(aucune)'}\n\nTexte à simplifier :\n{text}\n\n"
            f"Éléments à recopier exactement : {' | '.join(keep) if keep else '(aucun)'}")
    if previous is not None:
        user += ("\n\nTa proposition précédente a été refusée :\n" + previous +
                 "\nProblèmes détectés :\n- " + "\n- ".join(problems) + "\nPropose une nouvelle version qui corrige ces problèmes.")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def simplify_block(text: str, section: str = "") -> dict:
    """Boucle pour un bloc. Renvoie simplified, status, attempts, checks, warnings, history."""
    keep = facts_to_keep(text)
    history, previous, problems = [], None, []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            cand = chat(prompt(text, section, keep, previous, problems), GEN_MODEL,
                        temperature=0.2 if attempt == 1 else 0.5, max_tokens=4000, reasoning_effort="low")
        except LLMError as e:
            history.append({"attempt": attempt, "candidate": None, "status": "REJECTED", "issues": [f"[erreur] générateur : {e}"]})
            continue
        r = verify(text, cand, judge=judge)
        issues = [f"[{i.severity}] {i.detail}" for i in r.issues if i.severity != "info"]
        history.append({"attempt": attempt, "candidate": cand, "status": r.status, "issues": issues, "metrics": r.metrics})
        if r.status in ("VALIDATED", "UNCHANGED"):
            break
        previous, problems = cand, [i.split("] ", 1)[1] for i in issues]

    best = min(history, key=lambda h: RANK[h["status"]])
    status = best["status"]
    simplified = best["candidate"] if status in ("VALIDATED", "NEEDS_REVIEW") else text
    warnings = best["issues"] if status != "VALIDATED" else []
    if status == "REJECTED":
        warnings = ["aucune simplification fidèle après " + str(len(history)) + " essai(s) : texte original gardé"] + warnings
    return {"simplified": simplified, "status": status, "attempts": len(history),
            "checks": {"issues": best["issues"], "metrics": best.get("metrics", {})},
            "warnings": warnings, "history": history}


def process(doc: dict, only: set[str] | None = None, limit: int | None = None) -> dict:
    sec = sections(doc["blocks"])
    items, done = [], 0
    for b in sorted(doc["blocks"], key=lambda b: b["order"]):
        if b["type"] not in SIMPLIFIABLE or (only and b["block_id"] not in only):
            continue
        if limit is not None and done >= limit:
            break
        base = {"block_id": b["block_id"], "page": b["page"], "section": sec[b["block_id"]], "type": b["type"],
                "original": b["text"], "facts": facts_to_keep(b["text"])}
        scanned = b.get("source") == "ocr" or doc.get("route") == "scan"
        if scanned and (b.get("confidence") or 1) < MIN_CONFIDENCE:
            item = {"simplified": b["text"], "status": "NEEDS_REVIEW", "attempts": 0, "checks": {},
                    "warnings": [f"lecture OCR incertaine (confiance {b['confidence']}) : non simplifié"]}
        elif len(b["text"].split()) < MIN_WORDS:
            item = {"simplified": b["text"], "status": "UNCHANGED", "attempts": 0, "checks": {},
                    "warnings": [], "reason": f"moins de {MIN_WORDS} mots"}
        else:
            item = simplify_block(b["text"], sec[b["block_id"]])
            done += 1
        items.append(base | item)
    return {"doc_id": doc["doc_id"], "m2_version": M2_VERSION, "model": GEN_MODEL,
            "judge_model": os.environ.get("M2_JUDGE_MODEL", "qwen/qwen3.8-27b"), "items": items}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("docjson", type=Path)
    ap.add_argument("--out", type=Path, default=Path("outputs/m2"))
    ap.add_argument("--limit", type=int, help="nombre maximal de blocs envoyés au modèle")
    ap.add_argument("--blocks", help="liste de block_id séparés par des virgules")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    doc = json.loads(args.docjson.read_text(encoding="utf-8"))
    errs = validate_doc(doc)
    if errs:
        print(f"DocJSON invalide ({len(errs)} erreurs), arrêt : {errs[:3]}")
        return 1
    t = time.perf_counter()
    res = process(doc, set(args.blocks.split(",")) if args.blocks else None, args.limit)
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"{doc['doc_id']}.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    for it in res["items"]:
        print(f"\n=== {it['block_id']} [{it['status']}] essais : {it['attempts']}  section : {it['section'][:60]}")
        print(f"ORIGINAL   : {it['original']}")
        if it["simplified"] != it["original"]:
            print(f"SIMPLIFIÉ  : {it['simplified']}")
        for w in it["warnings"]:
            print(f"  ! {w}")
    counts = {s: sum(i["status"] == s for i in res["items"]) for s in RANK}
    print(f"\n{counts}  —  {time.perf_counter() - t:.0f} s  ->  {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
