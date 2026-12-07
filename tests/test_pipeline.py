"""Tests de bout en bout sur le document fictif (eval/make_synthetic.py).
Les tests Docling sont marqués `slow` (chargement des modèles) : python -m pytest -m slow"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

import make_synthetic  # noqa: E402
import pipeline  # noqa: E402
from metrics import evaluate_doc  # noqa: E402
from preannotate import draft  # noqa: E402
from run_eval import load_jsonl  # noqa: E402


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    d = tmp_path_factory.mktemp("synth")
    pdf = d / "fr_synth_001.pdf"
    blocks = make_synthetic.build(pdf)
    return pdf, blocks, d


def _crit():
    return [{"kind": k, "value": v[0], "unit": v[1]} if k == "number" else {"kind": k, "iso": v[0]}
            for k, _raw, *v in make_synthetic.CRITICAL]


def test_pymupdf_baseline_end_to_end(synth):
    pdf, ref, d = synth
    info = pipeline.run(pdf, "pymupdf", out_dir=d / "out", log_path=d / "log.jsonl")
    assert info["valid"] and info["route"] == "native"
    doc = json.loads((d / "out/pymupdf/fr_synth_001.json").read_text(encoding="utf-8"))
    m = evaluate_doc(ref, doc, _crit())
    assert m["teds"] == 1.0                    # find_tables retrouve le tableau
    assert m["numbers"]["recall"] == 1.0 and m["dates"]["recall"] == 1.0


def test_preannotate_roundtrip(synth):
    pdf, ref, d = synth
    doc = json.loads((d / "out/pymupdf/fr_synth_001.json").read_text(encoding="utf-8"))
    rows = draft(doc)
    assert len(rows) == len(doc["blocks"]) and {"label", "bbox", "text"} <= set(rows[0])


@pytest.mark.slow
@pytest.mark.parametrize("config", ["docling", "full"])
def test_docling_configs_end_to_end(synth, config):
    pdf, ref, d = synth
    info = pipeline.run(pdf, config, out_dir=d / "out", log_path=d / "log.jsonl")
    assert info["valid"]
    doc = json.loads((d / f"out/{config}/fr_synth_001.json").read_text(encoding="utf-8"))
    m = evaluate_doc(ref, doc, _crit())
    assert m["block_recall"] == 1.0            # en-têtes et pieds de page compris (couche FURNITURE)
    assert m["teds"] == 1.0
    assert m["numbers"]["recall"] == 1.0 and m["dates"]["recall"] == 1.0
    if config == "full":
        assert m["type_error_rate"] == 0.0     # le titre est corrigé par R6


@pytest.mark.slow
def test_full_on_synthetic_scan(tmp_path):
    scan = ROOT / "data/synthetic/fr_synth_scan_001.pdf"
    if not scan.exists():
        pytest.skip("lancer d'abord python eval/make_synthetic.py")
    info = pipeline.run(scan, "full", out_dir=tmp_path, log_path=tmp_path / "log.jsonl")
    assert info["valid"] and info["route"] == "scan" and info["deskew_angles"] == [-1.2, 1.2]
    doc = json.loads((tmp_path / "full/fr_synth_scan_001.json").read_text(encoding="utf-8"))
    ref = load_jsonl(ROOT / "eval/annotations/structure/fr_synth_scan_001.jsonl")
    m = evaluate_doc(ref, doc, _crit())
    assert m["cer_page"] < 0.02 and m["block_recall"] >= 0.9
    assert all(b["source"] in ("ocr", "docling") for b in doc["blocks"])
