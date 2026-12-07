import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
from metrics import (cer, cohen_kappa, critical_scores, evaluate_doc, iou, match_blocks,  # noqa: E402
                     order_distance, teds, wer)

T = "<table><tr><th>Situation</th><th>Montant</th></tr><tr><td>Seul</td><td>300 €</td></tr></table>"


def blk(order, page, bbox, typ="paragraph", text="", **kw):
    return {"order": order, "page": page, "bbox": bbox, "type": typ, "text": text, "table_html": None,
            "numbers": [], "dates": [], **kw}


def ref(order, page, bbox, label="Text", text="", **kw):
    return {"order": order, "page": page, "bbox": bbox, "label": label, "text": text, "table_html": None, **kw}


def test_cer_wer():
    assert cer("abcd", "abcd") == (0, 4)
    assert cer("abcd", "abxd") == (1, 4)
    assert cer("a  b\nc", "a b c") == (0, 5)          # normalisation des espaces
    assert wer("le chat dort", "le chien dort") == (1, 3)


def test_iou_and_matching():
    assert iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1
    assert iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0
    r = [ref(1, 1, [0, 0, 100, 20]), ref(2, 1, [0, 30, 100, 50])]
    p = [blk(1, 1, [0, 31, 100, 50]), blk(2, 1, [0, 0, 100, 19]), blk(3, 1, [200, 0, 300, 20])]
    assert [(i, j) for i, j, _ in match_blocks(r, p)] == [(0, 1), (1, 0)]


def test_order_distance():
    r = [ref(k, 1, [0, 10 * k, 10, 10 * k + 5]) for k in range(1, 5)]
    same = [blk(k, 1, b["bbox"]) for k, b in enumerate(r, 1)]
    pairs = match_blocks(r, same)
    assert order_distance(r, same, pairs) == 0
    swapped = [blk(o, 1, b["bbox"]) for o, b in zip([2, 1, 3, 4], r)]
    assert order_distance(r, swapped, match_blocks(r, swapped)) == 0.5   # 2 substitutions / 4


def test_teds():
    assert teds(T, T) == 1.0
    assert teds(T, T.replace("300 €", "800 €")) < 1.0
    assert teds(T, T.replace("300 €", "800 €"), structure_only=True) == 1.0
    assert teds(T, None) == 0.0
    # th / thead / tbody : sans effet
    t2 = T.replace("<tr><th>Situation</th><th>Montant</th></tr>",
                   "<thead><tr><td>Situation</td><td>Montant</td></tr></thead>")
    assert teds(T, f"<html><body>{t2}</body></html>") == 1.0


def test_critical_scores_and_low_flags():
    crit = [{"kind": "number", "value": 300, "unit": "EUR"}, {"kind": "number", "value": 3, "unit": "mois"},
            {"kind": "date", "iso": "2027-03-15"}]
    pred = [blk(1, 1, [0, 0, 1, 1], numbers=[
        {"raw": "300 €", "value": 300, "unit": "EUR", "confidence": "high"},
        {"raw": "8 mois", "value": 8, "unit": "mois", "confidence": "low"}],
        dates=[{"raw": "15/03/2027", "iso": "2027-03-15"}])]
    s = critical_scores(crit, pred)
    assert s["numbers"]["tp"] == 1 and s["numbers"]["recall"] == 0.5 and s["numbers"]["precision"] == 0.5
    assert s["dates"]["f1"] == 1.0
    assert s["numbers_low"] == 1 and s["numbers_low_and_wrong"] == 1


def test_kappa():
    assert cohen_kappa([("a", "a"), ("b", "b")]) == 1.0
    assert cohen_kappa([("a", "b"), ("b", "a")]) == -1.0
    assert cohen_kappa([]) is None


def test_evaluate_doc_end_to_end():
    r = [ref(1, 1, [0, 0, 100, 20], "Title", "Aide fictive"),
         ref(2, 1, [0, 30, 100, 80], "Table", "x", table_html=T)]
    p = {"doc_id": "d", "route": "native", "pages": 1, "blocks": [
        blk(1, 1, [0, 0, 100, 20], "section_header", "Aide fictlve"),
        blk(2, 1, [0, 30, 100, 80], "table", "x", table_html=T)]}
    out = evaluate_doc(r, p, critical=[])
    assert out["n_matched"] == 2 and out["type_error_rate"] == 0.5
    assert out["type_confusions"] == {"title->section_header": 1}
    assert out["cer_blocks"] == pytest.approx(1 / 12, abs=1e-3)
    assert out["teds"] == 1.0
    out2 = evaluate_doc(r, p, boxes=False)
    assert "n_matched" not in out2 and out2["cer_page"] is not None
