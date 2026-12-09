from m1.postprocess import apply, clean_text

H = {1: 842.0, 2: 842.0}


def b(page, typ, text, y0, y1=None, x0=72, x1=500):
    return {"block_id": "", "page": page, "order": 0, "type": typ, "lang": "fr", "dir": "ltr",
            "bbox": [x0, y0, x1, y1 if y1 is not None else y0 + 12], "text": text, "table_html": None,
            "alt_text": None, "numbers": [], "dates": [], "confidence": 0.9, "source": "docling"}


def doc(*blocks, pages=2):
    return {"doc_id": "t", "pages": pages, "route": "native", "blocks": list(blocks)}


def types(d):
    return [x["type"] for x in d["blocks"]]


def test_clean_text_checkbox_and_pua():
    assert clean_text(" OUI") == ("☐ OUI", 0)
    assert clean_text("ab") == ("ab", 1)


def test_empty_blocks_removed_and_renumbered():
    d, log = apply(doc(b(1, "paragraph", "", 100), b(1, "paragraph", "Texte", 200),
                       b(1, "figure", "", 300)), H)
    assert [x["text"] for x in d["blocks"]] == ["Texte", ""]
    assert [x["block_id"] for x in d["blocks"]] == ["p1_b01", "p1_b02"]
    assert [x["order"] for x in d["blocks"]] == [1, 2]
    assert any(l["rule"] == "R2_vide" for l in log)


def test_lists():
    d, _ = apply(doc(b(1, "paragraph", "• Une pièce d'identité.", 300), b(1, "paragraph", "1. Remplir", 320),
                     b(1, "paragraph", "-5 degrés", 340)), H)
    assert types(d) == ["list_item", "list_item", "paragraph"]
    assert d["blocks"][0]["text"] == "Une pièce d'identité."     # puce retirée
    assert d["blocks"][1]["text"] == "1. Remplir"                 # numéro conservé


def test_form_fields():
    d, _ = apply(doc(b(1, "paragraph", "Nom : ______", 300), b(1, "paragraph", " Personne morale", 320),
                     b(1, "paragraph", "☐ OUI", 340), b(1, "paragraph", "Adresse complète :", 360),
                     b(1, "paragraph", "Une phrase normale qui se termine par deux points :", 380, x1=300)), H)
    assert types(d)[:4] == ["form_field"] * 4


def test_colon_rule_needs_a_form():
    d, _ = apply(doc(b(1, "paragraph", "Le montant dépend de vos ressources :", 300)), H)
    assert types(d) == ["paragraph"]


def test_header_footer_repeated_and_page_numbers():
    d, _ = apply(doc(b(1, "paragraph", "Document fictif — test", 28), b(1, "paragraph", "Corps", 300),
                     b(1, "paragraph", "Page 1/2", 805), b(2, "paragraph", "Document fictif — test", 28),
                     b(2, "paragraph", "Page 2/2", 805)), H)
    assert types(d) == ["header", "paragraph", "footer", "header", "footer"]


def test_header_rule_ignores_single_unrepeated_and_headers():
    d, _ = apply(doc(b(1, "paragraph", "Mention unique en haut", 28),
                     b(1, "section_header", "CERTIFICAT", 30), b(2, "section_header", "CERTIFICAT", 30)), H)
    assert "header" not in types(d)          # ni la mention unique, ni les intertitres répétés
    assert types(d)[0] == "paragraph"


def test_unrepeated_footer_is_content():
    # cas réel fr_sp_003 : Docling étiquette footer une phrase coupée en bas de page
    d, log = apply(doc(b(1, "header", "Fiche pratique", 28), b(1, "paragraph", "Corps", 300),
                       b(1, "footer", "L'affectation est possible uniquement si elle a donné son accord.", 776),
                       b(1, "footer", "Page 1/2", 805), b(2, "header", "Fiche pratique", 28),
                       b(2, "header", "Mention vue sur une seule page", 40), b(2, "footer", "Page 2/2", 805)), H)
    assert types(d) == ["header", "paragraph", "paragraph", "footer", "header", "paragraph", "footer"]
    assert [l["rule"] for l in log].count("R5b_contenu") == 2


def test_word_repeated_on_few_pages_is_not_a_footer():
    # cas réel fr_sp_002 : « Attention » (titre d'encadré) en bas de 2 pages sur 18
    blocks = [b(p, "paragraph", "Corps", 300) for p in range(1, 19)]
    blocks += [b(6, "footer", "Attention", 772), b(7, "footer", "Attention", 781)]
    d, _ = apply(doc(*blocks, pages=18), {p: 842.0 for p in range(1, 19)})
    assert [x["type"] for x in d["blocks"] if x["text"] == "Attention"] == ["paragraph", "paragraph"]


def test_repeated_header_on_one_page_twice_is_not_enough_in_copies():
    # pages copies : la répétition ne prouve rien, seul le numéro de page reste un pied de page
    page = lambda p: [b(p, "paragraph", t, y) for t, y in
                      [("Nom", 200), ("Prénom", 220), ("Adresse", 240), ("Commune", 260), ("Signature", 280)]]
    d, _ = apply(doc(*page(1), b(1, "footer", "* Loi n° 78-17 : droit d'accès", 790),
                     b(1, "footer", "1 / 2", 815), *page(2),
                     b(2, "footer", "* Loi n° 78-17 : droit d'accès", 790), b(2, "footer", "2 / 2", 815)), H)
    assert [x["type"] for x in d["blocks"] if "78-17" in x["text"]] == ["paragraph", "paragraph"]
    assert types(d).count("footer") == 2


def test_title_from_line_heights():
    blocks = [b(1, "section_header", "Grand titre", 70), b(1, "section_header", "Intertitre", 200),
              b(1, "paragraph", "Corps 1", 250), b(1, "paragraph", "Corps 2", 270)]
    d, log = apply(doc(*blocks, pages=1), {1: 842.0}, {0: 17.0, 1: 13.0, 2: 10.5, 3: 10.5})
    assert types(d)[:2] == ["title", "section_header"]
    assert log[-1]["rule"] == "R6_titre"


def test_title_not_forced_when_not_bigger():
    blocks = [b(1, "section_header", "Intertitre", 70), b(1, "paragraph", "Corps", 250)]
    d, _ = apply(doc(*blocks, pages=1), {1: 842.0}, {0: 10.6, 1: 10.5})
    assert "title" not in types(d)


def test_control_characters_removed():
    assert clean_text("☐ \x07Avoir remis") == ("☐ Avoir remis", 1)
    assert clean_text("ligne 1\nligne 2") == ("ligne 1\nligne 2", 0)


def test_copied_pages_disable_repetition_rule():
    # Cerfa en 2 exemplaires : la mention du haut se répète, mais ce n'est pas un en-tête
    page = lambda p: [b(p, "paragraph", t, y) for t, y in
                      [("(à remplir par l'ancien propriétaire)", 40), ("Nom", 200), ("Prénom", 220),
                       ("Adresse", 240), ("Commune", 260), ("Page %d/2" % p, 805)]]
    d, log = apply(doc(*page(1), *page(2)), H)
    assert "header" not in types(d)
    assert types(d).count("footer") == 2          # les numéros de page restent détectés
    assert any(l["block_id"] is None and "copies" in l["detail"] for l in log)


def test_title_tie_break_prefers_topmost():
    # scan : la boîte OCR du 2e intertitre englobe un trait de cadre (hauteur gonflée)
    blocks = [b(1, "section_header", "CERTIFICAT DE CESSION", 28), b(1, "section_header", "LE VÉHICULE", 85),
              b(1, "paragraph", "Corps", 200), b(1, "paragraph", "Corps", 220)]
    d, _ = apply(doc(*blocks, pages=1), {1: 842.0}, {0: 11.0, 1: 12.5, 2: 8.5, 3: 9.0})
    assert types(d)[:2] == ["title", "section_header"]


def test_existing_title_kept():
    d, _ = apply(doc(b(1, "title", "Titre", 70), b(1, "section_header", "Autre", 100), pages=1), {1: 842.0}, {})
    assert types(d) == ["title", "section_header"]
