import pymupdf
import pytest
from PIL import Image, ImageDraw

from core.geometry import rotate_bbox
from m1.ocr_second import assign_lines, line_height, lines_text
from m1.preprocess import deskew_pdf, estimate_skew


def _text_image(w=1200, h=1600):
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    for k in range(25):
        y = 100 + 55 * k
        d.rectangle([100, y, 1000 - (k % 4) * 80, y + 18], fill=0)  # « lignes de texte »
    return img


@pytest.mark.parametrize("angle", [-2.5, -1.2, 0.0, 1.2, 3.0])
def test_estimate_skew_recovers_angle(angle):
    img = _text_image().rotate(angle, resample=Image.BICUBIC, fillcolor=255)
    assert estimate_skew(img) == pytest.approx(-angle, abs=0.15)


def test_rotate_bbox_inverse():
    b = [100.0, 200.0, 300.0, 220.0]
    there = rotate_bbox(b, 2.0, 595, 842)
    assert there != b
    back = rotate_bbox(there, -2.0, 595, 842)
    # l'enveloppe d'une enveloppe grossit un peu : la boîte d'origine doit être contenue
    assert back[0] <= b[0] and back[1] <= b[1] and back[2] >= b[2] and back[3] >= b[3]
    assert rotate_bbox(b, 0.0, 595, 842) == b


def test_deskew_pdf_straight_page_untouched(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    for k in range(20):
        p.insert_text((72, 80 + 30 * k), "Ligne de texte bien horizontale numéro %d" % k, fontsize=12)
    src = tmp_path / "s.pdf"
    doc.save(src)
    assert deskew_pdf(src, tmp_path / "d.pdf") == [0.0]


def test_assign_lines_and_text():
    blocks = [{"bbox": [0, 0, 300, 40]}, {"bbox": [0, 50, 300, 90]}, {"bbox": [0, 0, 300, 100]}]
    lines = [([10, 5, 100, 15], "Bonjour", 0.9), ([110, 6, 200, 16], "monde", 0.9),
             ([10, 20, 120, 30], "seconde ligne", 0.9), ([10, 60, 80, 72], "bas", 0.9)]
    a = assign_lines(blocks, lines)
    assert sorted(a) == [0, 1]                     # le grand bloc englobant ne vole pas les lignes
    assert lines_text(a[0]) == "Bonjour monde seconde ligne"
    assert line_height(a[1]) == 12
    assert line_height([]) is None
