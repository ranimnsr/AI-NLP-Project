"""Tests du routage sur des PDF synthétiques générés à la volée (aucune donnée du corpus)."""
import io

import pymupdf
import pytest
from PIL import Image

from m1.route import route_pdf

TEXT = "Article 1er. Le montant de l'aide est fixé à 150 euros à compter du 1er mars 2026."


def _png(w=600, h=800):
    buf = io.BytesIO()
    Image.new("L", (w, h), 200).save(buf, format="PNG")
    return buf.getvalue()


def _make(tmp_path, name, pages):
    """pages : liste de tuples (texte?, image pleine page?)"""
    doc = pymupdf.open()
    for text, image in pages:
        p = doc.new_page()
        if image:
            p.insert_image(p.rect, stream=_png())
        if text:
            p.insert_text((72, 100), TEXT, fontsize=11)
    path = tmp_path / name
    doc.save(path)
    doc.close()
    return path


def test_native(tmp_path):
    r = route_pdf(_make(tmp_path, "n.pdf", [(True, False), (True, False)]))
    assert r.route == "native" and not r.mixed
    assert [i.decision for i in r.page_info] == ["native", "native"]


def test_image_only_is_scan(tmp_path):
    r = route_pdf(_make(tmp_path, "s.pdf", [(False, True)]))
    assert r.route == "scan"
    assert r.page_info[0].decision == "scan"


def test_scan_with_ocr_layer(tmp_path):
    r = route_pdf(_make(tmp_path, "o.pdf", [(True, True)]))
    assert r.route == "scan"
    assert r.page_info[0].decision == "scan_text_layer"


def test_mixed_majority_native(tmp_path):
    r = route_pdf(_make(tmp_path, "m.pdf", [(True, False), (True, False), (False, True)]))
    assert r.route == "native" and r.mixed


def test_empty_pages_do_not_vote(tmp_path):
    r = route_pdf(_make(tmp_path, "e.pdf", [(True, False), (False, False)]))
    assert r.route == "native"
    assert r.page_info[1].decision == "empty"


@pytest.mark.parametrize("pages", [[(False, False)]])
def test_fully_empty_doc_goes_to_scan(tmp_path, pages):
    assert route_pdf(_make(tmp_path, "z.pdf", pages)).route == "scan"
