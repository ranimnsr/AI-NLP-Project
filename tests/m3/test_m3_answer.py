"""Réponse citée de M3 (m3/answer.py) et aides de l'interface — LLM et juge simulés, aucun appel réseau."""
import json

import m3.answer as A
from m3.index import Index

DOC = {"doc_id": "d", "blocks": [
    {"block_id": "b1", "order": 1, "page": 1, "type": "section_header", "text": "L'enfant a moins d'1 an"},
    {"block_id": "b2", "order": 2, "page": 1, "type": "paragraph", "text": "La durée maximale du congé pour enfant malade est fixée à 5 jours par an."},
    {"block_id": "b3", "order": 3, "page": 2, "type": "section_header", "text": "Autre cas"},
    {"block_id": "b4", "order": 4, "page": 2, "type": "paragraph", "text": "La durée maximale du congé pour enfant malade est fixée à 3 jours par an."},
]}
Q = "Mon fils de 2 ans est malade : combien de jours de congé pour enfant malade ?"


def n_of(block_id):
    """Numéro [n] donné à un bloc dans les extraits (dépend du classement BM25)."""
    hits = Index.from_docs([DOC], use_embeddings=False).search(Q, k=A.K)
    return next(i for i, h in enumerate(hits, 1) if h.passage.block_id == block_id)


def run(monkeypatch, replies, verdicts=('{"verdict": "fidele", "problemes": []}',)):
    gen, jud = list(replies), list(verdicts)

    def chat(messages, model, **kw):
        if messages[0]["content"] == A.JUDGE_SYSTEM:
            return jud.pop(0) if len(jud) > 1 else jud[0]
        r = gen.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(A, "chat", chat)
    return A.answer(Q, Index.from_docs([DOC], use_embeddings=False))


def test_cited_answer_is_accepted(monkeypatch):
    a = run(monkeypatch, [f"Vous pouvez prendre 3 jours par an [{n_of('b4')}]."])
    assert a.status == "ok" and a.attempts == 1
    assert [s["block_id"] for s in a.sources] == ["b4"]          # seul l'extrait cité est gardé


def test_invented_number_is_retried_then_fallback(monkeypatch):
    a = run(monkeypatch, ["Vous avez 10 jours [1].", "Vous avez 10 jours [1]."])
    assert a.status == "non_verifiee" and "nombre absent" in a.issues[0] and len(a.sources) == 2


def test_number_from_question_and_section_is_allowed():
    extracts = ["Autre cas\n\nLa durée est de 3 jours par an.", "L'enfant a moins d'1 an\n\n5 jours par an."]
    assert A.check("Pour un enfant de 2 ans : 3 jours [1]. Moins d'1 an : 5 jours [2].", extracts, Q) == []


def test_sentence_without_citation_is_a_problem():
    assert A.check("3 jours par an [1]. Vous pouvez donc les prendre tout de suite.", ["3 jours par an"])[0].startswith("phrase sans citation")


def test_judge_rejection_triggers_new_attempt(monkeypatch):
    a = run(monkeypatch, [f"Vous avez 5 jours par an [{n_of('b2')}].", f"Vous avez 3 jours par an [{n_of('b4')}]."],
            ['{"verdict": "infidele", "problemes": ["règle des moins d\'1 an appliquée à un enfant de 2 ans"]}',
             '{"verdict": "fidele", "problemes": []}'])
    assert a.status == "ok" and a.attempts == 2 and a.sources[0]["block_id"] == "b4"


def test_out_of_document(monkeypatch):
    a = run(monkeypatch, ["HORS_DOCUMENT"])
    assert a.status == "hors_document" and a.text == A.NOT_FOUND


def test_short_follow_up_reuses_previous_question():
    assert A.search_query("Et si j'ai 3 enfants ?", ["Combien de jours de congé ?"]) == \
        "Combien de jours de congé ? Et si j'ai 3 enfants ?"
    assert A.search_query("Combien de jours de congé pour un enfant malade de 2 ans ?", ["x"]).startswith("Combien")


def test_app_hides_test_documents_and_cleans_speech(tmp_path, monkeypatch):
    import m3.app as app
    full = tmp_path / "full"; full.mkdir()
    for d in ("dev_doc", "test_doc"):
        (full / f"{d}.json").write_text(json.dumps({"doc_id": d}), encoding="utf-8")
    src = tmp_path / "sources.csv"
    src.write_text("doc_id,split\ndev_doc,dev\ntest_doc,test\n", encoding="utf-8")
    monkeypatch.setattr(app, "FULL", full)
    monkeypatch.setattr(app, "SOURCES", src)
    assert app.available_docs() == ["dev_doc"]
    assert app.plain("Vous avez 3 jours [1]. Non [1, 2] !") == "Vous avez 3 jours. Non !"
