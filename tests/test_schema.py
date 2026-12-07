import copy
import json
from pathlib import Path

import pytest

from validate import validate_doc, validate_file

EXAMPLES = sorted((Path(__file__).resolve().parents[1] / "schema" / "examples").glob("*.json"))


def load(name):
    return json.loads(next(p for p in EXAMPLES if p.name == name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_examples_are_valid(path):
    assert len(EXAMPLES) >= 2
    assert validate_file(path) == []


def rules(doc):
    return {e["rule"] for e in validate_doc(doc)}


@pytest.fixture
def doc():
    return load("example_native_cerfa.json")


def test_missing_required_field(doc):
    del doc["blocks"][0]["bbox"]
    assert "schema:required" in rules(doc)


def test_unknown_type(doc):
    doc["blocks"][0]["type"] = "caption"
    assert "schema:enum" in rules(doc)


def test_extra_property_rejected(doc):
    doc["blocks"][0]["foo"] = 1
    assert "schema:additionalProperties" in rules(doc)


def test_table_requires_html(doc):
    t = next(b for b in doc["blocks"] if b["type"] == "table")
    t["table_html"] = None
    assert rules(doc)


def test_non_table_must_have_null_html(doc):
    doc["blocks"][0]["table_html"] = "<table></table>"
    assert rules(doc)


def test_bbox_length(doc):
    doc["blocks"][0]["bbox"] = [1, 2, 3]
    assert rules(doc)


def test_bad_iso_date(doc):
    doc["blocks"][2]["dates"][0]["iso"] = "01/03/2026"
    assert "schema:pattern" in rules(doc)


def test_number_confidence_enum(doc):
    doc["blocks"][2]["numbers"][0]["confidence"] = 0.4
    assert rules(doc)


def test_order_must_be_contiguous(doc):
    doc["blocks"][1]["order"] = 7
    assert "order_contiguous" in rules(doc)


def test_duplicate_block_id(doc):
    doc["blocks"][1]["block_id"] = doc["blocks"][0]["block_id"]
    assert "unique_block_id" in rules(doc)


def test_block_id_page_mismatch(doc):
    doc["blocks"][0]["block_id"] = "p2_b01"
    assert "block_id_page" in rules(doc)


def test_page_out_of_range(doc):
    for b in doc["blocks"]:
        b["page"] = 2
        b["block_id"] = b["block_id"].replace("p1_", "p2_")
    assert "page_range" in rules(doc)


def test_inverted_bbox(doc):
    doc["blocks"][0]["bbox"] = [200, 20, 36, 48]
    assert "bbox_order" in rules(doc)


def test_m1_alt_text_must_be_null():
    d = load("example_scan_fiche.json")
    fig = next(b for b in d["blocks"] if b["type"] == "figure")
    fig["alt_text"] = "Logo"
    assert "m1_alt_text_null" in rules(d)
    assert validate_doc(copy.deepcopy(d), m1_output=False) == []


def test_ocr_source_in_native_doc(doc):
    doc["blocks"][0]["source"] = "ocr"
    assert "route_source" in rules(doc)


def test_invalid_json_is_logged(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("{not json", encoding="utf-8")
    log = tmp_path / "log.jsonl"
    errs = validate_file(f, log)
    assert errs and errs[0]["rule"] == "json_parse"
    assert json.loads(log.read_text(encoding="utf-8").splitlines()[0])["rule"] == "json_parse"
