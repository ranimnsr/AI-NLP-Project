"""M2 : extraction des faits critiques et de leur rôle (core/facts.py)."""
from core.facts import extract_facts

VOITURE = ("Si la voiture particulière (VP), la camionnette, le camping-car de 3,5 tonnes maximum a plus de "
           "4 ans : le contrôle doit dater de moins de 6 mois (quand une contre-visite a été prescrite, le "
           "délai de 2 mois accordé pour l'effectuer ne doit pas être dépassé).")


def nums(text):
    return {(n.value, n.unit, n.comparator) for n in extract_facts(text).numbers}


def test_numbers_units_and_comparators():
    assert nums(VOITURE) == {(3.5, None, "<="), (4.0, "an", ">"), (6.0, "mois", "<"), (2.0, "mois", None)}
    assert nums("au moins 3 enfants de moins de 16 ans") == {(3.0, None, ">="), (16.0, "an", "<")}
    assert nums("un plafond de 5 000 € par an") == {(5000.0, "EUR", None)}


def test_roles_condition_sentence_negation_clause():
    roles = {n.raw: n.roles for n in extract_facts(VOITURE).numbers}
    assert all("condition" in r for r in roles.values())        # tout est sous « si » / « quand »
    assert "négation" in roles["2 mois"]                         # « ne doit pas être dépassé »
    assert "négation" not in roles["6 mois"]                     # autre proposition
    assert "condition" in extract_facts("Vous avez plus de 3 enfants ?").numbers[0].roles


def test_urls_codes_dates_are_not_numbers():
    f = extract_facts("Voir (https://www.service-public.gouv.fr/particuliers/vosdroits/F16947). "
                      "Format AA-123-AA, loi n° 78-17 du 6 janvier 1978.")
    assert f.urls == {"https://www.service-public.gouv.fr/particuliers/vosdroits/F16947"}
    assert f.codes == {"AA-123-AA", "78-17"}
    assert [d.iso for d in f.dates] == ["1978-01-06"]
    assert f.numbers == [] and f.acronyms == set()              # « AA » d'un code n'est pas un sigle


def test_enumerations_ordinals_and_words():
    f = extract_facts("1. Remplir le formulaire le 1er jour.\n2. Attendre deux mois.")
    assert f.numbers == []
    assert f.word_values == {2}


def test_text_markers():
    m = extract_facts("Vous ne pouvez vendre qu'à un professionnel. Il doit avoir un numéro de Siret.").markers
    assert m["restriction"] == 1 and m["obligation"] == 1 and m["négation"] == 0
    m = extract_facts("Un véhicule non roulant ne peut pas être vendu, sauf à un garage.").markers
    assert m["négation"] >= 1 and m["restriction"] == 1


def test_typographic_apostrophe():
    assert extract_facts("Il n’a pas plus de 4 ans.").numbers[0].roles == frozenset({"négation"})
