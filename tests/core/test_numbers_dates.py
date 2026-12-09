import pytest

from core.numbers_dates import extract, extract_dates, extract_numbers


def nums(text):
    return [(n["value"], n["unit"]) for n in extract(text)[0]]


def isos(text):
    return [d["iso"] for d in extract(text)[1]]


@pytest.mark.parametrize("text, expected", [
    ("Le montant est de 150 euros.", [(150, "EUR")]),
    ("Plafond : 1 200 € par mois", [(1200, "EUR")]),
    ("Plafond : 1 200 €", [(1200, "EUR")]),
    ("soit 1 234,50 €", [(1234.5, "EUR")]),
    ("un montant de 12.000 EUR", [(12000, "EUR")]),
    ("Taux de 75 % ou 12,5%", [(75, "%"), (12.5, "%")]),
    ("moins de 16 ans et 3 mois", [(16, "an"), (3, "mois")]),
    ("dans un délai de 2 jours ou 1 semaine", [(2, "jour"), (1, "semaine")]),
    ("un logement de 45 m² ou 45 m2", [(45, "m2"), (45, "m2")]),
    ("cinq pour cent : 5 pour cent", [(5, "%")]),
    ("montant de 300\neuros", [(300, "EUR")]),                 # unité à la ligne suivante
    ("450 €\n21 000 €", [(450, "EUR"), (21000, "EUR")]),      # cellules : pas de fusion « 450 21 000 »
    ("Couple 3\n200 €", [(200, "EUR")]),                       # pas de milliers à travers un saut de ligne
])
def test_numbers(text, expected):
    assert nums(text) == expected


@pytest.mark.parametrize("text", [
    "Articles R322-4 et R322-9 du code de la route",   # références
    "Cerfa N° 15776*02",                               # numéro de formulaire
    "L'avis d'imposition 2026.",                       # année seule
    "Code postal 75001 Paris",                         # code postal
    "Page 1/2",                                        # pagination
    "trois mois",                                      # en lettres : non géré (documenté)
])
def test_no_bare_numbers(text):
    assert nums(text) == []


@pytest.mark.parametrize("text, expected", [
    ("avant le 1er mars 2026", ["2026-03-01"]),
    ("avant le 1 er mars 2026", ["2026-03-01"]),
    ("le 15 mars 2027 et le 30 avril 2027", ["2027-03-15", "2027-04-30"]),
    ("Date limite : 15/03/2027.", ["2027-03-15"]),
    ("le 5.4.2026", ["2026-04-05"]),
    ("au 2027-04-30", ["2027-04-30"]),
    ("Mis à jour en mars 2026", ["2026-03"]),
    ("le 12 Août 2025", ["2025-08-12"]),
    ("le 12 aout 2025", ["2025-08-12"]),
    ("au plus tard le 15\nmars 2027.", ["2027-03-15"]),   # date coupée par un retour à la ligne
])
def test_dates(text, expected):
    assert isos(text) == expected


@pytest.mark.parametrize("text", ["le 31/02/2026", "le 15 mars", "le 32 mars 2026", "version 2.0.2026"])
def test_invalid_or_partial_dates_ignored(text):
    assert isos(text) == []


def test_date_digits_are_not_numbers():
    # « 15 mars 2027 » ne doit pas produire de nombre, mais « 2 mois » oui
    n, d = extract("Réponse sous 2 mois, au plus tard le 15 mars 2027.")
    assert [(x["value"], x["unit"]) for x in n] == [(2, "mois")]
    assert [x["iso"] for x in d] == ["2027-03-15"]


def test_month_year_not_duplicated_inside_full_date():
    assert isos("le 1er mars 2026") == ["2026-03-01"]


def test_raw_and_contract_fields():
    n, d = extract("Aide de 150 euros jusqu'au 1er mars 2026")
    assert n == [{"raw": "150 euros", "value": 150, "unit": "EUR", "confidence": "high"}]
    assert d == [{"raw": "1er mars 2026", "iso": "2026-03-01"}]


def test_confidence_parameter_and_exclusion():
    text = "150 euros"
    assert extract_numbers(text, confidence="low")[0]["confidence"] == "low"
    assert extract_numbers(text, exclude=[(0, 3)]) == []
    assert extract_dates("rien")[0] == []
