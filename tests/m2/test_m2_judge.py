"""Juge LLM (m2/judge.py) et son branchement dans verify() — sans appel réseau (juge simulé)."""
import pytest

import m2.judge as judge_mod
from m2.judge import Judgment, parse
from core.llm import LLMError
from m2.verify import verify

ORIG = "Vous devez envoyer le formulaire avant le 15 mars 2025. Joignez une copie de votre pièce d'identité."
SIMPLE = "Vous devez envoyer le formulaire avant le 15 mars 2025. Mettez avec une copie de votre carte d'identité."


def fake(verdict, problems=()):
    calls = []

    def j(o, s):
        calls.append((o, s))
        return Judgment(verdict, list(problems), "faux-modele")
    j.calls = calls
    return j


@pytest.mark.parametrize("content, expected", [
    ('{"verdict": "fidele", "problemes": []}', ("fidele", [])),
    ('Voici : {"verdict": "infidèle", "problemes": ["liste incomplète"]} fin', ("infidele", ["liste incomplète"])),
    ('{"verdict": "INFIDELE", "problemes": "conseil ajouté"}', ("infidele", ["conseil ajouté"])),
])
def test_parse(content, expected):
    assert parse(content) == expected


@pytest.mark.parametrize("content", ["pas de json", '{"verdict": "peut-être"}', "[1, 2]"])
def test_parse_rejects(content):
    with pytest.raises(ValueError):
        parse(content)


def test_judge_falls_back_to_free_text_then_unavailable(monkeypatch):
    modes = []

    def chat(messages, model, json_mode=False, **kw):
        modes.append(json_mode)
        if json_mode:
            raise LLMError("HTTP 400 : Failed to validate JSON")
        return '{"verdict": "fidele", "problemes": []}'
    monkeypatch.setattr(judge_mod, "chat", chat)
    assert judge_mod.judge(ORIG, SIMPLE).verdict == "fidele"
    assert modes == [True, False]

    def down(*a, **kw):
        raise LLMError("variable d'environnement GROQ_API_KEY absente")
    monkeypatch.setattr(judge_mod, "chat", down)
    j = judge_mod.judge(ORIG, SIMPLE)
    assert j.verdict == "indisponible" and "GROQ_API_KEY" in j.problems[0]


def test_faithful_judge_keeps_validated():
    j = fake("fidele")
    r = verify(ORIG, SIMPLE, judge=j)
    assert r.status == "VALIDATED" and len(j.calls) == 1
    assert r.metrics["judge"] == {"model": "faux-modele", "verdict": "fidele"}


@pytest.mark.parametrize("verdict", ["infidele", "indisponible"])
def test_unfaithful_or_unavailable_judge_needs_review(verdict):
    r = verify(ORIG, SIMPLE, judge=fake(verdict, ["la copie n'est plus demandée"]))
    assert r.status == "NEEDS_REVIEW"
    assert any(i.check == "juge" and i.severity == "alerte" for i in r.issues)


def test_judge_not_called_when_rules_reject_or_text_unchanged():
    j = fake("fidele")
    assert verify(ORIG, SIMPLE.replace("15 mars", "16 mars"), judge=j).status == "REJECTED"
    assert verify(ORIG, ORIG, judge=j).status == "UNCHANGED"
    assert j.calls == []
