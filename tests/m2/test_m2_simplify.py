"""Boucle de M2 (m2/simplify.py) — générateur et juge simulés, aucun appel réseau."""
import m2.simplify as S
from m2.judge import Judgment
from core.llm import LLMError

TEXT = ("Si le salarié a au moins 3 enfants à charge de moins de 16 ans, la durée du congé est portée à 5 jours "
        "par an. Cette durée s'applique uniquement si le salarié en fait la demande.")
GOOD = ("Si le salarié a au moins 3 enfants à charge de moins de 16 ans, le congé dure 5 jours par an. "
        "Cette durée s'applique uniquement si le salarié la demande.")
BAD = "Le salarié a 3 enfants. Le congé dure 5 jours par an. Il la demande."    # condition perdue


def setup(monkeypatch, answers, verdict="fidele"):
    calls = []

    def chat(messages, model, **kw):
        calls.append(messages[-1]["content"])
        a = answers[len(calls) - 1]
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(S, "chat", chat)
    monkeypatch.setattr(S, "judge", lambda o, s: Judgment(verdict, [], "faux"))
    return calls


def test_validated_first_try(monkeypatch):
    calls = setup(monkeypatch, [GOOD])
    r = S.simplify_block(TEXT, "Durée du congé")
    assert (r["status"], r["attempts"], r["simplified"]) == ("VALIDATED", 1, GOOD)
    assert "au moins 3" in calls[0] and "Durée du congé" in calls[0]   # faits et section dans le prompt


def test_retry_with_problems_then_validated(monkeypatch):
    calls = setup(monkeypatch, [BAD, GOOD])
    r = S.simplify_block(TEXT)
    assert (r["status"], r["attempts"]) == ("VALIDATED", 2)
    assert "refusée" in calls[1] and "condition" in calls[1]           # le 2e prompt cite les problèmes


def test_rejected_keeps_original(monkeypatch):
    setup(monkeypatch, [BAD, BAD, BAD])
    r = S.simplify_block(TEXT)
    assert (r["status"], r["attempts"], r["simplified"]) == ("REJECTED", 3, TEXT)
    assert "texte original gardé" in r["warnings"][0]


def test_empty_answer_is_retried(monkeypatch):
    setup(monkeypatch, [LLMError("réponse vide (finish_reason = length)"), GOOD])
    r = S.simplify_block(TEXT)
    assert (r["status"], r["attempts"]) == ("VALIDATED", 2)


def test_judge_alert_keeps_text_for_review(monkeypatch):
    setup(monkeypatch, [GOOD, GOOD, GOOD], verdict="infidele")
    r = S.simplify_block(TEXT)
    assert (r["status"], r["attempts"], r["simplified"]) == ("NEEDS_REVIEW", 3, GOOD)


def test_process_selects_blocks_and_sections(monkeypatch):
    setup(monkeypatch, [GOOD])
    doc = {"doc_id": "d", "route": "native", "blocks": [
        {"block_id": "b1", "order": 1, "page": 1, "type": "section_header", "text": "Durée", "source": "docling"},
        {"block_id": "b2", "order": 2, "page": 1, "type": "paragraph", "text": TEXT, "source": "docling"},
        {"block_id": "b3", "order": 3, "page": 1, "type": "paragraph", "text": "Texte court.", "source": "docling"},
        {"block_id": "b4", "order": 4, "page": 1, "type": "table", "text": TEXT, "source": "docling"}]}
    res = S.process(doc)
    assert [(i["block_id"], i["status"], i["section"]) for i in res["items"]] == [
        ("b2", "VALIDATED", "Durée"), ("b3", "UNCHANGED", "Durée")]
    scan = {**doc, "route": "scan", "blocks": [{**doc["blocks"][1], "confidence": 0.5}]}
    assert S.process(scan)["items"][0]["status"] == "NEEDS_REVIEW"
