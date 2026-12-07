"""Collecte reproductible du corpus à partir de data/sources.csv.

Usage :
    python src/collect.py [--only fr_cerfa_002 ...] [--dry-run]

Pour chaque ligne cerfa / service_public avec une URL et sans sha256 :
  - télécharge le PDF (fiches Service-Public : https://www.service-public.gouv.fr/telecharger-pdf?path=<URL base64>) ;
  - vérifie l'en-tête %PDF ; enregistre data/raw/<doc_id>.pdf ;
  - remplit sha256 et date_recuperation dans sources.csv ;
  - contrôle automatique « fiche interactive » : si le PDF contient « Veuillez patienter » ou moins
    de 500 caractères, une alerte est ajoutée aux notes (le contenu n'est pas affiché : les documents
    de test ne doivent pas être consultés).
Les lignes JORF (Légifrance renvoie 403 aux scripts) et les scans sont ignorées.
Pause de 1 s entre deux requêtes.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data" / "sources.csv"
UA = {"User-Agent": "Mozilla/5.0 (projet de cours M1; collecte ponctuelle)"}


def download_url(row: dict) -> str:
    if row["categorie"] == "service_public":
        path = base64.b64encode(row["url"].encode()).decode()
        return f"https://www.service-public.gouv.fr/telecharger-pdf?path={path}"
    return row["url"]


def fetch(url: str, timeout: int = 120, retries: int = 3, wait: float = 15.0) -> bytes:
    """Téléchargement avec nouvelles tentatives (Service-Public renvoie parfois 504 : la génération
    du PDF côté serveur a expiré)."""
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:  # noqa: BLE001
            if attempt == retries:
                raise
            time.sleep(wait * (attempt + 1))
    raise RuntimeError("inaccessible")


def check_pdf(data: bytes) -> tuple[int, str | None]:
    """(nb de pages, alerte éventuelle)."""
    with pymupdf.open(stream=data, filetype="pdf") as d:
        text = "".join(p.get_text() for p in d)
        n = d.page_count
    if "Veuillez patienter" in text or len(text.strip()) < 500:
        return n, "ALERTE : PDF presque vide (fiche interactive ?) — à remplacer"
    return n, None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    with CSV.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    todo = [r for r in rows if r["categorie"] in ("cerfa", "service_public") and r["url"] and not r["sha256"]
            and (not args.only or r["doc_id"] in args.only)]
    print(f"{len(todo)} document(s) à collecter")
    ok = 0
    for r in todo:
        url = download_url(r)
        if args.dry_run:
            print("  ", r["doc_id"], url)
            continue
        try:
            data = fetch(url)
            if not data.startswith(b"%PDF"):
                raise ValueError("la réponse n'est pas un PDF")
            pages, alert = check_pdf(data)
        except Exception as e:  # noqa: BLE001 — on journalise et on continue
            print(f"  ÉCHEC {r['doc_id']} : {e}")
            continue
        (ROOT / "data" / "raw").mkdir(parents=True, exist_ok=True)
        (ROOT / "data" / "raw" / f"{r['doc_id']}.pdf").write_bytes(data)
        r["sha256"] = hashlib.sha256(data).hexdigest()
        r["date_recuperation"] = date.today().isoformat()
        r["notes"] = "; ".join(x for x in [r["notes"], f"{pages} page(s)", alert] if x)
        ok += 1
        print(f"  OK {r['doc_id']} ({pages} p.){' ' + alert if alert else ''}")
        with CSV.open("w", encoding="utf-8", newline="") as f:  # écrit après chaque document
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        time.sleep(1)
    print(f"{ok}/{len(todo)} collecté(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
