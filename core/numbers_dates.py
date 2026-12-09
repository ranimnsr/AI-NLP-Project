"""Extraction des nombres (avec unité) et des dates dans un texte français.

Politique (à connaître pour M2/M3) :
  - nombres : seulement les nombres SUIVIS D'UNE UNITÉ reconnue (EUR, %, jour, semaine, mois, an,
    heure, m2, km, kg). Les nombres nus (années seules, numéros d'article, codes postaux, n° Cerfa)
    sont ignorés : trop ambigus. Les nombres écrits en lettres (« trois mois ») ne sont pas extraits.
  - dates : jour + mois en lettres + année (« 1er mars 2026 »), JJ/MM/AAAA (ou . -), AAAA-MM-JJ,
    et mois + année (« mars 2026 » -> « 2026-03 »). Une date sans année est ignorée.
    Les dates complètes sont trouvées par regex puis converties par dateparser ; la conversion est
    recoupée avec les groupes de la regex (sécurité contre les interprétations inattendues).
  - les chiffres faisant partie d'une date ne sont jamais extraits comme nombres.
"""
from __future__ import annotations

import re
from datetime import date

import dateparser

MOIS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}
_MOIS_RE = "|".join(sorted(MOIS, key=len, reverse=True))
_HS = r"[   ]"  # séparateur de milliers : espace, insécable, fine insécable (jamais un saut de ligne)
_SP = r"\s"               # entre les parties d'une date ou entre un nombre et son unité (saut de ligne permis)

DATE_TEXTE = re.compile(rf"(?<![\w])(1\s?er|[0-3]?\d){_SP}+({_MOIS_RE}){_SP}+(\d{{4}})(?!\d)", re.I)
DATE_NUM = re.compile(r"(?<![\d/.\-])([0-3]?\d)([/.\-])([01]?\d)\2(\d{4})(?![\d/\-]|\.\d)")
DATE_ISO = re.compile(r"(?<![\d\-])(\d{4})-(\d{2})-(\d{2})(?![\d\-])")
MOIS_ANNEE = re.compile(rf"(?<![\w])({_MOIS_RE}){_SP}+(\d{{4}})(?!\d)", re.I)

DP_SETTINGS = {"DATE_ORDER": "DMY", "REQUIRE_PARTS": ["day", "month", "year"]}

UNITES = [  # (motif, code) — l'ordre compte : motifs longs d'abord
    (r"€|euros?\b|EUR\b", "EUR"),
    (r"%|pour[ \-]?cent\b", "%"),
    (r"jours?\b", "jour"),
    (r"semaines?\b", "semaine"),
    (r"mois\b", "mois"),
    (r"années?\b|ans\b|an\b", "an"),
    (r"heures?\b", "heure"),
    (r"m2\b|m²", "m2"),
    (r"km\b", "km"),
    (r"kg\b", "kg"),
]
_UNIT_RE = "|".join(f"(?:{m})" for m, _ in UNITES)
NOMBRE = re.compile(
    rf"(?<![\w.,/\-*])"                       # pas collé à un mot, un code ou un autre nombre
    rf"(\d{{1,3}}(?:{_HS}\d{{3}})+(?!\d)|\d{{1,3}}(?:\.\d{{3}})+(?!\d)|\d+)"   # partie entière
    rf"(?:,(\d+))?"                            # décimales à la française
    rf"{_SP}?({_UNIT_RE})",
    re.I,
)


def _unit_code(raw_unit: str) -> str:
    for motif, code in UNITES:
        if re.fullmatch(motif, raw_unit, re.I):
            return code
    raise ValueError(raw_unit)


def _to_value(entier: str, dec: str | None) -> float | int:
    e = re.sub(r"[   .]", "", entier)
    return float(f"{e}.{dec}") if dec else int(e)


def _valid(y: int, m: int, d: int) -> bool:
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def extract_dates(text: str) -> tuple[list[dict], list[tuple[int, int]]]:
    """Retourne (dates, spans occupés). Les dates sont dans l'ordre d'apparition."""
    found: list[tuple[int, int, dict]] = []
    taken: list[tuple[int, int]] = []

    def free(a, b):
        return all(b <= x or a >= y for x, y in taken)

    for m in DATE_TEXTE.finditer(text):
        jour = 1 if m.group(1).lower().replace(" ", "") == "1er" else int(m.group(1))
        mois, annee = MOIS[m.group(2).lower()], int(m.group(3))
        taken.append(m.span())  # même invalide (« 32 mars 2026 ») : ne pas retomber en « mars 2026 »
        if not _valid(annee, mois, jour):
            continue
        parsed = dateparser.parse(m.group(0), languages=["fr"], settings=DP_SETTINGS)
        if parsed and (parsed.year, parsed.month, parsed.day) == (annee, mois, jour):
            found.append((m.start(), m.end(), {"raw": m.group(0), "iso": parsed.date().isoformat()}))
    for m in DATE_NUM.finditer(text):
        if not free(*m.span()):
            continue
        taken.append(m.span())  # une date numérique invalide n'est pas non plus un nombre
        j, mo, a = int(m.group(1)), int(m.group(3)), int(m.group(4))
        if not _valid(a, mo, j):
            continue
        parsed = dateparser.parse(m.group(0), languages=["fr"], settings=DP_SETTINGS)
        if parsed and (parsed.year, parsed.month, parsed.day) == (a, mo, j):
            found.append((m.start(), m.end(), {"raw": m.group(0), "iso": parsed.date().isoformat()}))
    for m in DATE_ISO.finditer(text):
        a, mo, j = map(int, m.groups())
        if free(*m.span()) and _valid(a, mo, j):
            found.append((m.start(), m.end(), {"raw": m.group(0), "iso": f"{a:04d}-{mo:02d}-{j:02d}"}))
            taken.append(m.span())
    for m in MOIS_ANNEE.finditer(text):
        if free(*m.span()):
            iso = f"{int(m.group(2)):04d}-{MOIS[m.group(1).lower()]:02d}"
            found.append((m.start(), m.end(), {"raw": m.group(0), "iso": iso}))
            taken.append(m.span())
    found.sort(key=lambda t: t[0])
    return [d for _, _, d in found], taken


def extract_numbers(text: str, exclude: list[tuple[int, int]] | None = None,
                    confidence: str = "high") -> list[dict]:
    exclude = exclude or []
    out = []
    for m in NOMBRE.finditer(text):
        a, b = m.span(1)
        if any(not (b <= x or a >= y) for x, y in exclude):
            continue
        raw = m.group(0)
        out.append({"raw": raw, "value": _to_value(m.group(1), m.group(2)),
                    "unit": _unit_code(m.group(3)), "confidence": confidence})
    return out


def extract(text: str) -> tuple[list[dict], list[dict]]:
    """(numbers, dates) d'un texte, au format du contrat DocJSON."""
    dates, spans = extract_dates(text)
    return extract_numbers(text, exclude=spans), dates


def number_key(n: dict) -> tuple:
    return (round(float(n["value"]), 4), n["unit"])
