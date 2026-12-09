"""Build the project report PDF from report.html with headless Microsoft Edge.

Two passes: the first PDF is used to find the page of each heading, the page numbers
are written into the table of contents, then the final PDF is printed.

Usage:  python docs/report/build_pdf.py
"""
import re
import subprocess
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
SRC = HERE / "report.html"
TMP = HERE / "_report_build.html"
OUT = HERE / "An_Accessible_Assistant_Report.pdf"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
MAX_PAGES = 9


def print_pdf(html: Path, pdf: Path) -> None:
    subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.as_uri()],
                   check=True, capture_output=True)


def heading_pages(pdf: Path, html: str) -> dict[str, int]:
    """Page (1-based) of each <h2>/<h3 id=...>, searched in order after the TOC page."""
    heads = re.findall(r'<h[23] id="(\w+)">(.*?)</h[23]>', html)
    doc = pymupdf.open(pdf)
    texts = [" ".join(p.get_text().split()) for p in doc]
    pages, start = {}, 2  # index 2 = page 3, after cover and TOC
    for hid, title in heads:
        title = re.sub(r"<.*?>", "", title).replace("&amp;", "&")
        for i in range(start, len(texts)):
            if title in texts[i]:
                pages[hid] = i + 1
                start = i
                break
        else:
            raise SystemExit(f"heading not found in PDF: {title!r}")
    return pages


def main() -> int:
    html = SRC.read_text(encoding="utf-8")
    TMP.write_text(html, encoding="utf-8")
    print_pdf(TMP, OUT)
    pages = heading_pages(OUT, html)
    filled = re.sub(r'<span class="pg" data-h="(\w+)"></span>',
                    lambda m: f'<span class="pg" data-h="{m.group(1)}">{pages[m.group(1)]}</span>', html)
    TMP.write_text(filled, encoding="utf-8")
    print_pdf(TMP, OUT)
    TMP.unlink()
    n = pymupdf.open(OUT).page_count
    print(f"{OUT.name}: {n} pages; headings on pages {pages}")
    if n > MAX_PAGES:
        print(f"WARNING: more than {MAX_PAGES} pages", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
