"""Index de M3 (m3/index.py) — BM25 et découpage en passages, sans modèle de plongements."""
from m3.index import Index, passages, tokenize

DOC = {"doc_id": "d", "blocks": [
    {"block_id": "b1", "order": 1, "page": 1, "type": "title", "text": "Travail de nuit"},
    {"block_id": "b2", "order": 2, "page": 1, "type": "paragraph", "text": "Un travailleur de nuit est un salarié qui accomplit :"},
    {"block_id": "b3", "order": 3, "page": 1, "type": "list_item", "text": "Au moins 2 fois par semaine, au moins 3 heures de travail."},
    {"block_id": "b4", "order": 4, "page": 1, "type": "section_header", "text": "Rémunération"},
    {"block_id": "b5", "order": 5, "page": 2, "type": "paragraph", "text": "Le changement de poste n'entraîne aucune diminution de la rémunération."},
    {"block_id": "b6", "order": 6, "page": 2, "type": "paragraph", "text": "(https://www.service-public.gouv.fr/x) ."},
    {"block_id": "b7", "order": 7, "page": 2, "type": "footer", "text": "Page 2"},
]}


def test_tokenize_folds_accents_plurals_and_stopwords():
    assert tokenize("Les Salariés de nuit (https://exemple.fr/a)") == ["salarie", "nuit"]


def test_passages_carry_section_and_list_intro():
    p = {x.block_id: x for x in passages(DOC)}
    assert set(p) == {"b2", "b3", "b5"}                     # titres, lien seul et pied de page exclus
    assert p["b3"].search_text.splitlines() == ["Travail de nuit", DOC["blocks"][1]["text"], DOC["blocks"][2]["text"]]
    assert p["b5"].section == "Rémunération" and p["b5"].text == DOC["blocks"][4]["text"]


def test_bm25_search_finds_section_words():
    idx = Index.from_docs([DOC], use_embeddings=False)
    hits = idx.search("Ma rémunération va-t-elle baisser ?", mode="bm25")
    assert hits[0].passage.block_id == "b5" and hits[0].ranks == {"bm25": 1}
    assert idx.search("travailleur de nuit combien de fois", mode="bm25")[0].passage.block_id in ("b2", "b3")
    assert idx.search("zzz inconnu", mode="bm25") == []
