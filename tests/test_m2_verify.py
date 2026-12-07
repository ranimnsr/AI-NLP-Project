"""M2 : vérificateur déterministe (m2/verify.py), sur cas unitaires et sur eval/m2/cas_verificateur.jsonl."""
import json
from pathlib import Path

import pytest

from m2.verify import verify

CASES = Path(__file__).resolve().parents[1] / "eval" / "m2" / "cas_verificateur.jsonl"
CONGE = ("Si le salarié a au moins 3 enfants à charge de moins de 16 ans, la durée maximale du congé "
         "est fixée à 5 jours par an.")


def details(r):
    return " | ".join(i.detail for i in r.issues)


@pytest.mark.parametrize("simplified,status,expected", [
    ("Si le salarié a au moins 3 enfants de moins de 16 ans, il a droit à 5 jours de congé par an au plus.",
     "VALIDATED", ""),
    ("Si le salarié a au moins 3 enfants de moins de 16 ans, il a droit à 6 jours par an.", "REJECTED", "6 jour"),
    ("Si le salarié a 3 enfants de moins de 16 ans, il a droit à 5 jours par an.", "NEEDS_REVIEW", ">= supprimé"),
    ("Si le salarié a au moins 3 enfants de plus de 16 ans, il a droit à 5 jours par an.", "REJECTED", "< devenu >"),
    ("Le salarié a au moins 3 enfants de moins de 16 ans. Il a droit à 5 jours par an.", "REJECTED",
     "plus aucune condition"),
    ("Si le salarié a au moins 3 enfants de moins de 16 ans, il a droit à 5 mois par an.", "REJECTED",
     "unité changée"),
])
def test_status_on_conge(simplified, status, expected):
    r = verify(CONGE, simplified)
    assert r.status == status, details(r)
    assert expected in details(r)


def test_number_in_words_is_accepted():
    r = verify("Le délai est de 2 mois.", "Vous avez deux mois.")
    assert r.status in ("VALIDATED", "UNCHANGED"), details(r)


def test_repeated_number_is_not_an_addition():
    r = verify("Le délai de 2 mois ne doit pas être dépassé.",
               "Vous avez 2 mois. Vous ne devez pas dépasser ce délai de 2 mois.")
    assert not r.errors(), details(r)


def test_restriction_equivalents():
    r = verify("Vous pouvez uniquement le vendre à un professionnel.",
               "Vous ne pouvez le vendre qu'à un professionnel.")
    assert not r.errors(), details(r)


def test_link_added_is_an_error_and_missing_is_an_alert():
    assert verify("Voir la fiche.", "Voir https://exemple.fr/x.").status == "REJECTED"
    assert verify("Voir https://exemple.fr/x pour la liste des pièces.", "Voir la fiche pour la liste.").status \
        == "NEEDS_REVIEW"


def test_copy_is_unchanged():
    t = "Vous devez fournir un certificat de moins de 15 jours à l'acheteur."
    assert verify(t, t).status == "UNCHANGED"


def test_much_shorter_text_is_an_alert():
    r = verify("Le congé est ouvert à tout salarié, quelle que soit son ancienneté dans l'entreprise, "
               "y compris pendant la période d'essai et pour un contrat à durée déterminée.", "Le congé existe.")
    assert r.status == "NEEDS_REVIEW" and "raccourci" in details(r)


# Limites connues : erreurs sans nombre, date, lien, code ni mot logique -> contrôle du sens (NLI).
KNOWN_LIMITS = {"E08", "E15", "E16", "E17"}


def test_cases_file_regression():
    cases = [json.loads(l) for l in CASES.read_text(encoding="utf-8").splitlines() if l.strip()]
    for c in cases:
        status = verify(c["original"], c["simplifie"]).status
        if c["attendu"] == "fidèle":
            assert status in ("VALIDATED", "UNCHANGED"), f"fausse alerte {c['id']}"
        elif c["attendu"] == "erreur" and c["id"] not in KNOWN_LIMITS:
            assert status in ("REJECTED", "NEEDS_REVIEW"), f"erreur ratée {c['id']}"
