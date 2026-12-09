"""Build the Word version of the report from report.html (same content as the PDF).

Usage:  python docs/report/build_docx.py
Then docs/report/word_finalize.ps1 lets Word fill in the table of contents and export a PDF check.
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
SRC = HERE / "report.html"
OUT = HERE / "An_Accessible_Assistant_Report.docx"
FIG = HERE / "architecture.png"

BODY_PT = float(sys.argv[1]) if len(sys.argv) > 1 else 10.5
FONT = "Cambria"
MONO = "Consolas"
NAVY = RGBColor(0x1D, 0x35, 0x57)
VOID = {"img", "br", "meta", "link", "hr"}


# ---------------------------------------------------------------- tiny DOM
class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    @property
    def cls(self):
        return self.attrs.get("class", "").split()

    def kids(self, tag=None):
        return [c for c in self.children if isinstance(c, Node) and (tag is None or c.tag == tag)]

    def text(self):
        out = []
        for c in self.children:
            out.append(c if isinstance(c, str) else c.text())
        return re.sub(r"\s+", " ", "".join(out)).strip()


class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)

    def handle_comment(self, data):
        pass


def find(node, tag=None, cls=None):
    for c in node.children:
        if isinstance(c, Node):
            if (tag is None or c.tag == tag) and (cls is None or cls in c.cls):
                return c
            r = find(c, tag, cls)
            if r:
                return r
    return None


# ---------------------------------------------------------------- helpers
def set_cell_shading(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def set_cell_borders(cell, **edges):
    """edges: top/bottom=(size_eighths, color)."""
    tcPr = cell._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders")
    for edge, (sz, color) in edges.items():
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(sz))
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), color)
        b.append(e)
    tcPr.append(b)


def para_border(p, side, sz=6, color="9AA9BD", space=2):
    pPr = p._p.get_or_add_pPr()
    pb = pPr.find(qn("w:pBdr"))
    if pb is None:
        pb = OxmlElement("w:pBdr")
        pPr.append(pb)
    e = OxmlElement(f"w:{side}")
    e.set(qn("w:val"), "single")
    e.set(qn("w:sz"), str(sz))
    e.set(qn("w:space"), str(space))
    e.set(qn("w:color"), color)
    pb.append(e)


def add_field(paragraph, instr, placeholder=""):
    r = paragraph.add_run()
    f1 = OxmlElement("w:fldChar"); f1.set(qn("w:fldCharType"), "begin")
    it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = instr
    f2 = OxmlElement("w:fldChar"); f2.set(qn("w:fldCharType"), "separate")
    t = OxmlElement("w:t"); t.text = placeholder
    f3 = OxmlElement("w:fldChar"); f3.set(qn("w:fldCharType"), "end")
    for el in (f1, it, f2, t, f3):
        r._r.append(el)


def keep_with_next(p, on=True):
    p.paragraph_format.keep_with_next = on


def add_inline(p, node, bold=False, italic=False, mono=False, size=None):
    """Append the inline content of node to paragraph p, keeping b/em/code styles."""
    for c in node.children:
        if isinstance(c, str):
            txt = re.sub(r"\s+", " ", c)
            if not txt:
                continue
            r = p.add_run(txt)
            r.bold = bold or None
            r.italic = italic or None
            if mono:
                r.font.name = MONO
                r.font.size = Pt((size or BODY_PT) - 1)
            elif size:
                r.font.size = Pt(size)
        elif c.tag == "br":
            p.add_run().add_break()
        else:
            add_inline(p, c,
                       bold=bold or c.tag in ("b", "strong"),
                       italic=italic or c.tag in ("em", "i"),
                       mono=mono or c.tag == "code" or "mono" in c.cls,
                       size=size)
    # trim leading/trailing spaces of the paragraph
    if p.runs:
        p.runs[0].text = p.runs[0].text.lstrip()
        p.runs[-1].text = p.runs[-1].text.rstrip()


# ---------------------------------------------------------------- document
def build():
    parser = Parser()
    parser.feed(SRC.read_text(encoding="utf-8"))
    body = find(parser.root, "body")

    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(1.8), Cm(1.7)
    sec.different_first_page_header_footer = True

    st = doc.styles
    normal = st["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(BODY_PT)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    pf = normal.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(4), 1.12
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.widow_control = True
    for name, size, before, after in (("Heading 1", BODY_PT + 3, 10, 4), ("Heading 2", BODY_PT + 0.8, 7, 2)):
        h = st[name]
        h.font.name, h.font.size, h.font.bold = FONT, Pt(size), True
        h.font.color.rgb = NAVY
        h.font.italic = False
        h.element.rPr.rFonts.set(qn("w:asciiTheme"), "") if False else None
        rf = h.element.rPr.rFonts
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rf.attrib.pop(qn(a), None)
        rf.set(qn("w:ascii"), FONT); rf.set(qn("w:hAnsi"), FONT)
        h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(before), Pt(after)
        h.paragraph_format.keep_with_next = True
        h.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    from docx.enum.style import WD_STYLE_TYPE
    fh = st.add_style("Front Heading", WD_STYLE_TYPE.PARAGRAPH)
    fh.base_style = st["Normal"]
    fh.font.size, fh.font.bold, fh.font.color.rgb = Pt(BODY_PT + 3), True, NAVY
    fh.paragraph_format.space_before, fh.paragraph_format.space_after = Pt(10), Pt(4)
    fh.paragraph_format.keep_with_next = True
    fh.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    lb = st["List Bullet"]
    lb.font.name, lb.font.size = FONT, Pt(BODY_PT)
    lb.paragraph_format.space_after = Pt(2)

    # footer: centred page number (not on the cover)
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_field(fp, "PAGE", "2")
    for r in fp.runs:
        r.font.size = Pt(9)

    # ------------------------------------------------ cover
    cover = find(body, "section", "cover")
    def cpara(text, size, bold=False, italic=False, color=None, before=0, after=0, spacing=None):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
        r = p.add_run(text)
        r.font.size, r.bold, r.italic = Pt(size), bold, italic
        if color:
            r.font.color.rgb = color
        if spacing:
            rPr = r._r.get_or_add_rPr(); sp = OxmlElement("w:spacing"); sp.set(qn("w:val"), str(spacing)); rPr.append(sp)
        return p

    cpara(find(cover, cls="kind").text().upper(), 13, color=NAVY, before=90, after=6, spacing=60)
    rule = cpara("", 4, after=10); para_border(rule, "bottom", 10, "1D3557")
    title_lines = [s for s in find(cover, cls="title").children if isinstance(s, str)]
    for i, line in enumerate(title_lines):
        cpara(line.strip(), 24, bold=True, color=NAVY, after=0 if i < len(title_lines) - 1 else 10)
    cpara(find(cover, cls="scope").text(), 11.5, italic=True, after=6)
    rule = cpara("", 4, after=0); para_border(rule, "bottom", 10, "1D3557")

    people = find(cover, cls="people").kids("div")
    t = doc.add_table(rows=1, cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, d in zip(t.rows[0].cells, people):
        cell.width = Cm(8.5)
        h4 = d.kids("h4")[0].text()
        names = [s.strip() for s in d.children if isinstance(s, str) and s.strip()]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(150)
        r = p.add_run(h4.upper()); r.bold = True; r.font.size = Pt(10.5); r.font.color.rgb = NAVY
        for nm in names:
            q = cell.add_paragraph(nm); q.alignment = WD_ALIGN_PARAGRAPH.CENTER
            q.runs[0].font.size = Pt(11.5)
    d = cpara(find(cover, cls="date").text(), 11.5, before=190)
    d.add_run().add_break(WD_BREAK.PAGE)

    # ------------------------------------------------ walk the rest of the body
    fig_no = [0]

    def handle(n):
        if not isinstance(n, Node):
            return
        c = n.cls
        if n.tag == "section" and "cover" in c:
            return
        if n.tag == "section":
            for k in n.children:
                handle(k)
            doc.paragraphs[-1].add_run().add_break(WD_BREAK.PAGE)
            return
        if n.tag == "h2":
            front = n.text() in ("Abstract", "Table of Contents")
            h = doc.add_paragraph(style="Front Heading") if front else doc.add_heading(level=1)
            add_inline(h, n)
            para_border(h, "bottom", 6, "9AA9BD", 1)
            if n.attrs.get("style", "").startswith("margin-top:0"):
                h.paragraph_format.space_before = Pt(0)
            return
        if n.tag == "h3":
            h = doc.add_heading(level=2)
            add_inline(h, n)
            return
        if n.tag == "div" and "abstract" in c:
            for p_node in n.kids("p"):
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.35)
                para_border(p, "left", 18, "1D3557", 8)
                add_inline(p, p_node)
            return
        if n.tag == "div" and "toc" in c:
            p = doc.add_paragraph()
            add_field(p, 'TOC \\o "1-2" \\h \\z \\u', "Right-click and choose Update Field to build the table of contents.")
            return
        if n.tag == "div" and "keep" in c:
            table_node, cap_node = n.kids("table")[0], n.kids("p")[0]
            add_table(table_node)
            add_caption(cap_node)
            return
        if n.tag == "div" and "refs" in c:
            for p_node in n.kids("p"):
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_after = Pt(2)
                if "note" not in p_node.cls:
                    p.paragraph_format.left_indent = Cm(0.65)
                    p.paragraph_format.first_line_indent = Cm(-0.65)
                add_inline(p, p_node, size=BODY_PT - 1.5)
            return
        if n.tag == "figure":
            img = n.kids("img")[0]
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            keep_with_next(p)
            run = p.add_run()
            run.add_picture(str(FIG), width=Cm(15.5))
            docpr = run._r.find(".//" + qn("wp:docPr"))
            docpr.set("descr", img.attrs.get("alt", ""))
            docpr.set("title", "Figure 1. System architecture")
            return
        if n.tag == "p" and "caption" in c:
            add_caption(n)
            return
        if n.tag == "ul":
            for li in n.kids("li"):
                p = doc.add_paragraph(style="List Bullet")
                add_inline(p, li)
            return
        if n.tag == "p":
            p = doc.add_paragraph()
            if "kw" in c:
                add_inline(p, n, size=BODY_PT - 1)
            else:
                add_inline(p, n)
            return
        for k in n.children:
            handle(k)

    def add_caption(node):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(2), Pt(7)
        add_inline(p, node, size=BODY_PT - 1.5)
        for r in p.runs:
            if r.bold:
                r.font.color.rgb = NAVY

    def add_table(tn):
        head = tn.kids("thead")[0].kids("tr")[0].kids("th")
        rows = tn.kids("tbody")[0].kids("tr")
        ncol = len(head)
        t = doc.add_table(rows=1 + len(rows), cols=ncol)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        texts = [[c.text() for c in head]] + [[c.text() for c in r.kids("td")] for r in rows]
        weights = []
        for j in range(ncol):
            longest = max(len(row[j]) for row in texts if j < len(row))
            weights.append(min(max(longest, 7), 48))
        total_cm = 17.0
        widths = [Cm(total_cm * w / sum(weights)) for w in weights]
        for j, col in enumerate(t.columns):
            col.width = widths[j]
            for cell in col.cells:
                cell.width = widths[j]
        size = BODY_PT - 1.6
        all_rows = [(head, True, False)] + [(r.kids("td"), False, "best" in r.cls) for r in rows]
        for i, (cells, is_head, best) in enumerate(all_rows):
            for j, cn in enumerate(cells):
                cell = t.cell(i, j)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if "n" in cn.cls else WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                keep_with_next(p)
                add_inline(p, cn, bold=is_head or best, size=size)
                if is_head:
                    set_cell_shading(cell, "EEF2F7")
                    set_cell_borders(cell, top=(10, "111111"), bottom=(6, "111111"))
                elif i == len(all_rows) - 1:
                    set_cell_borders(cell, bottom=(10, "111111"))
                else:
                    set_cell_borders(cell, bottom=(2, "C8C8C8"))
        # cell margins
        tblPr = t._tbl.tblPr
        mar = OxmlElement("w:tblCellMar")
        for side, v in (("top", 30), ("bottom", 30), ("left", 70), ("right", 70)):
            e = OxmlElement(f"w:{side}"); e.set(qn("w:w"), str(v)); e.set(qn("w:type"), "dxa"); mar.append(e)
        tblPr.append(mar)
        lay = OxmlElement("w:tblLayout"); lay.set(qn("w:type"), "fixed"); tblPr.append(lay)
        w = OxmlElement("w:tblW"); w.set(qn("w:w"), str(int(17.0 / 2.54 * 1440))); w.set(qn("w:type"), "dxa")
        old = tblPr.find(qn("w:tblW"))
        if old is not None:
            tblPr.remove(old)
        tblPr.append(w)

    started = False
    for n in body.children:
        if isinstance(n, Node):
            handle(n)

    doc.core_properties.title = "An Accessible Assistant for French Administrative Documents"
    doc.core_properties.subject = "Project report"
    doc.core_properties.author = "Boudour Mdallel, Maram Boughammoura, Ranim Nasr"
    doc.core_properties.language = "en-GB"
    doc.save(OUT)
    print(f"wrote {OUT.name} (body {BODY_PT} pt)")


if __name__ == "__main__":
    build()
