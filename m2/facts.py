"""Faits critiques d'un texte administratif français, pour vérifier une simplification (Module 2).

Un « fait » est une information qui ne doit ni disparaître, ni changer, ni apparaître :
  - nombre : valeur + unité éventuelle (unités de src/numbers_dates.py) + comparateur
             (« au moins 3 » -> >=, « moins de 16 ans » -> <, « 3,5 tonnes maximum » -> <=) ;
  - date   : forme ISO (src/numbers_dates.extract_dates) ;
  - lien   : adresse web ;
  - code   : référence qui mêle chiffres et lettres ou tirets (AA-123-AA, 78-17, L1225-9) ;
  - sigle  : mot de 2 à 6 capitales (VP, LOA, ANTS).
Chaque nombre et chaque date porte aussi son RÔLE :
  - condition   : la phrase contient si, en cas de, lorsque, quand, à condition… (ou est une question) ;
  - négation    : la proposition contient ne… pas / plus / jamais, aucun, sans, non, impossible… ;
  - restriction : la proposition contient uniquement, seulement, seul, sauf, ne… que….
Le texte entier porte les mêmes marqueurs, plus l'obligation (doit, obligatoire, il faut…) : `markers`.
Tout est déterministe (expressions régulières) : explicable, testable, sans modèle.
Une « proposition » est un morceau de phrase entre , ; : ( ) — la portée d'une négation y reste.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from numbers_dates import UNITES, extract_dates  # noqa: E402

URL_RE = re.compile(r"https?://[^\s)\]>»]*[^\s)\]>».,;:!?]")
CODE_RE = re.compile(r"(?<![\w*/\-])[A-Za-z0-9]+(?:[\-*/][A-Za-z0-9]+)+(?![\w*/\-])"
                     r"|(?<![\w\-])(?:[A-Za-z]+\d|\d+[A-Za-z])[A-Za-z0-9]*(?![\w\-])")
ORDINAL_RE = re.compile(r"\d+(er|re|e|ème|eme|nd|nde|è)", re.I)
ENUM_RE = re.compile(r"(?m)^\s*\d{1,2}[.)](?=\s)")
ACRONYM_RE = re.compile(r"\b[A-ZÀ-Ý]{2,6}\b")
_UNIT_RE = "|".join(f"(?:{m})" for m, _ in UNITES)
NUMBER_RE = re.compile(
    rf"(?<![\w.,/\-*])(\d{{1,3}}(?:[   ]\d{{3}})+(?!\d)|\d+)(?:,(\d+))?(?:\s?({_UNIT_RE}))?", re.I)

NUM_WORDS = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9,
             "dix": 10, "onze": 11, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30,
             "quarante": 40, "cinquante": 50, "soixante": 60, "cent": 100, "mille": 1000}
# « un », « une » sont exclus : ce sont presque toujours des articles.

# Comparateurs : (motif juste AVANT le nombre, sens). L'ordre compte (motifs longs d'abord).
BEFORE = [(r"pas plus de|pas plus d'", "<="),
          (r"au moins|d'au moins|au minimum|un minimum de|minimum de|à partir de|dès", ">="),
          (r"plus de|plus d'|au-delà de|supérieure? à", ">"),
          (r"moins de|moins d'|inférieure? à", "<"),
          (r"au plus|au maximum|un maximum de|maximum de|maximale? de|jusqu'à|jusqu'au", "<=")]
AFTER = [(r"(?:au\s+)?maximum|au plus|ou moins", "<="),
         (r"(?:au\s+)?minimum|ou plus|et plus", ">=")]

COND_RE = re.compile(r"\b(?:si|s'ils?|lorsqu|quand|à condition|dans le cas où|à moins qu|pour peu qu"
                     r"|sous réserve)\b|\ben cas d")
NEG_RE = re.compile(r"\b(?:ne\s|n')[^.!?]{0,80}?\b(?:pas|plus|jamais|rien|personne|aucune?|nullement|guère)\b"
                    r"|\b(?:aucune?|sans|jamais|non|interdite?s?|impossibles?|impossibilité)\b")
RESTR_RE = re.compile(r"\b(?:sauf|excepté|hormis|uniquement|seulement|seule?s?)\b|\bà l'exception d"
                      r"|\b(?:ne\s|n')[^.!?]{0,80}?\bqu(?:e\b|')")
OBLIG_RE = re.compile(r"\b(?:doi[st]|doivent|devez|devons|devra|devront|devrez|obligatoire(?:s|ment)?"
                      r"|obligée?s?|impérativement|il faut|tenue?s? de|exigée?s?)\b")
MARKERS = {"condition": COND_RE, "négation": NEG_RE, "restriction": RESTR_RE, "obligation": OBLIG_RE}


@dataclass(frozen=True)
class Number:
    value: float
    unit: str | None
    comparator: str | None
    roles: frozenset
    raw: str

    @property
    def key(self) -> tuple:
        return (round(self.value, 4), self.unit)


@dataclass(frozen=True)
class Date:
    iso: str
    roles: frozenset
    raw: str


@dataclass
class Facts:
    numbers: list[Number] = field(default_factory=list)
    dates: list[Date] = field(default_factory=list)
    urls: set[str] = field(default_factory=set)
    codes: set[str] = field(default_factory=set)
    acronyms: set[str] = field(default_factory=set)
    word_values: set[int] = field(default_factory=set)   # nombres écrits en lettres
    markers: Counter = field(default_factory=Counter)
    sentences: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    """Apostrophes typographiques -> droites (les règles sont écrites avec « ' »)."""
    return text.replace("’", "'").replace("ʼ", "'")


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in re.finditer(r"[.!?]+(?=\s+[A-ZÀ-Ý0-9«(\"]|\s*$)|\n+", text):
        if m.end() > start:
            spans.append((start, m.end()))
        start = m.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def _clause_span(text: str, a: int, b: int) -> tuple[int, int]:
    """Proposition qui contient [a, b) : bornée par , ; : ( ) — la virgule décimale (3,5) ne compte pas."""
    stops = [m.end() for m in re.finditer(r"[;:()]|,\s", text[:a])]
    start = stops[-1] if stops else 0
    m = re.search(r"[;:()]|,\s", text[b:])
    return start, (b + m.start() if m else len(text))


def roles_at(text: str, a: int, b: int, sentences: list[tuple[int, int]]) -> frozenset:
    low = text.lower()
    s0, s1 = next(((x, y) for x, y in sentences if x <= a < y), (0, len(text)))
    c0, c1 = _clause_span(low, a, b)
    c0, c1 = max(c0, s0), min(c1, s1)
    roles = set()
    if COND_RE.search(low[s0:s1]) or low[s0:s1].rstrip().endswith("?"):
        roles.add("condition")
    if NEG_RE.search(low[c0:c1]):
        roles.add("négation")
    if RESTR_RE.search(low[c0:c1]):
        roles.add("restriction")
    return frozenset(roles)


def _comparator(low: str, a: int, b: int) -> str | None:
    before = low[max(0, a - 30):a]
    for motif, sens in BEFORE:
        if re.search(rf"(?:{motif})\s*$", before):
            return sens
    after = low[b:b + 30]
    for motif, sens in AFTER:  # un mot permis entre les deux : « 3,5 tonnes maximum », « 3 enfants ou plus »
        if re.match(rf"\s*(?:[a-zà-ÿ\-]+\s+)?(?:{motif})\b", after):
            return sens
    return None


def _unit_code(raw: str | None) -> str | None:
    if not raw:
        return None
    for motif, code in UNITES:
        if re.fullmatch(motif, raw, re.I):
            return code
    return None


def extract_facts(text: str) -> Facts:
    text = normalize(text)
    low = text.lower()
    sents = sentence_spans(text)
    f = Facts(sentences=[text[a:b].strip() for a, b in sents])
    taken: list[tuple[int, int]] = []

    def free(a, b):
        return all(b <= x or a >= y for x, y in taken)

    for m in URL_RE.finditer(text):
        f.urls.add(m.group(0))
        taken.append(m.span())
    dates, date_spans = extract_dates(text)
    for d, (a, b) in _with_spans(text, dates, date_spans):
        f.dates.append(Date(d["iso"], roles_at(text, a, b, sents), d["raw"]))
    taken += date_spans
    for m in CODE_RE.finditer(text):
        tok = m.group(0)
        if not free(*m.span()) or not any(c.isdigit() for c in tok) or _unit_code(tok) is not None:
            continue
        if not ORDINAL_RE.fullmatch(tok):  # « 1er », « 2e » : ni code ni nombre
            f.codes.add(tok)
        taken.append(m.span())
    taken += [m.span() for m in ENUM_RE.finditer(text)]
    for m in NUMBER_RE.finditer(text):
        a, b = m.span()
        if not free(a, b):
            continue
        entier = re.sub(r"[   ]", "", m.group(1))
        value = float(f"{entier}.{m.group(2)}") if m.group(2) else float(entier)
        f.numbers.append(Number(value, _unit_code(m.group(3)), _comparator(low, a, b),
                                roles_at(text, a, b, sents), m.group(0)))
    f.word_values = {NUM_WORDS[w] for w in re.findall(r"[a-zà-ÿ]+", low) if w in NUM_WORDS}
    if not text.isupper():  # sigles cherchés hors liens et codes (« AA-123-AA » n'est pas le sigle « AA »)
        masked = "".join(" " if not free(i, i + 1) else c for i, c in enumerate(text))
        f.acronyms = set(ACRONYM_RE.findall(masked))
    for name, rx in MARKERS.items():
        n = len(rx.findall(low)) + (name == "condition") * sum(s.rstrip().endswith("?") for s in f.sentences)
        if n:
            f.markers[name] = n
    return f


def _with_spans(text: str, dates: list[dict], spans: list[tuple[int, int]]):
    """Associe chaque date trouvée à sa position (extract_dates renvoie aussi les spans des dates
    invalides) : on retrouve la position par le texte brut, dans l'ordre."""
    out, start = [], 0
    for d in dates:
        a = text.find(d["raw"], start)
        out.append((d, (a, a + len(d["raw"]))))
        start = a + len(d["raw"])
    return out
