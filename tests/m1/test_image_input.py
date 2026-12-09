"""Entrée image : conversion en PDF d'une page (m1/image_input.py)."""
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw

from m1.image_input import image_dpi, image_to_pdf, is_image
from m1.route import route_pdf


def _page_image(w=1240, h=1754) -> Image.Image:
    """Page blanche avec des lignes noires (assez d'encre pour ressembler à un scan)."""
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for y in range(150, h - 150, 40):
        d.rectangle([100, y, w - 100, y + 12], fill="black")
    return img


@pytest.mark.parametrize("name,ok", [("a.jpg", True), ("a.JPEG", True), ("a.png", True), ("a.tif", True),
                                     ("a.pdf", False), ("a.txt", False)])
def test_is_image(name, ok):
    assert is_image(Path(name)) is ok


def test_dpi_from_metadata_sets_page_size(tmp_path):
    src, dst = tmp_path / "scan.jpg", tmp_path / "scan.pdf"
    _page_image().save(src, dpi=(150, 150))
    assert image_to_pdf(src, dst) == pytest.approx(150)
    with pymupdf.open(dst) as d:
        assert d.page_count == 1
        assert d[0].rect.width == pytest.approx(1240 * 72 / 150)   # ≈ largeur A4 en points
        assert d[0].rect.height == pytest.approx(1754 * 72 / 150)
        assert d[0].get_text().strip() == ""                      # aucune couche texte


def test_default_dpi_when_missing(tmp_path):
    src = tmp_path / "x.png"
    _page_image().save(src)  # PNG sans dpi
    with Image.open(src) as im:
        assert image_dpi(im) == 300


def test_exif_orientation_applied(tmp_path):
    src, dst = tmp_path / "photo.jpg", tmp_path / "photo.pdf"
    exif = Image.Exif()
    exif[0x0112] = 6  # « tourner de 90° » : largeur et hauteur s'échangent à l'affichage
    _page_image(400, 300).save(src, exif=exif, dpi=(72, 72))
    image_to_pdf(src, dst)
    with pymupdf.open(dst) as d:
        assert (d[0].rect.width, d[0].rect.height) == (300, 400)


def test_image_is_routed_as_scan(tmp_path):
    src, dst = tmp_path / "scan.jpg", tmp_path / "scan.pdf"
    _page_image().save(src, dpi=(150, 150))
    image_to_pdf(src, dst)
    assert route_pdf(dst).route == "scan"
