"""Vérification déterministe d'une simplification (Module 2) : compare les faits de l'original et du
texte simplifié (core/facts.py) et décide d'un statut.

Gravité des écarts :
  erreur : l'information a changé -> REJECTED
           nombre / date / code supprimé, ajouté ou changé ; unité changée ; comparateur inversé
           (« au moins » -> « moins de ») ; toute condition, négation ou restriction a disparu du texte ;
           lien ajouté.
  alerte : écart probable mais une reformulation correcte peut le produire -> NEEDS_REVIEW
           comparateur supprimé ou ajouté, ou resserré (< -> <=) ; un fait sort d'une condition,
           d'une négation ou d'une restriction ; plus aucune obligation (un impératif peut la
           remplacer) ; lien ou sigle absent ; texte raccourci de plus de 60 %.
  info   : sans effet sur le statut (nombre écrit en lettres, texte peu simplifié).
Statut : erreur -> REJECTED ; sinon alerte -> NEEDS_REVIEW ; sinon texte presque identique et pas
plus court en phrases -> UNCHANGED (on garde l'original) ; sinon VALIDATED.

Limite : ces règles ne voient pas un oubli ou un ajout SANS nombre, date, lien, code ni mot logique
(un élément d'une liste supprimé, un conseil ajouté). D'où le juge LLM optionnel (m2/judge.py) :
verify(original, simplifié, judge=judge). Il n'est appelé que si les règles n'ont pas déjà rejeté
le texte et s'il a vraiment changé. Verdict « infidele » ou juge indisponible -> alerte -> NEEDS_REVIEW
(jamais REJECTED : un modèle peut se tromper, un humain tranche).
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from rapidfuzz.distance import Levenshtein

from core.facts import Facts, extract_facts

GROUP = {"<": "max", "<=": "max", ">": "min", ">=": "min"}
WATCHED_ROLES = ("condition", "négation", "restriction")
SHORTER_LIMIT = 0.4       # simplifié < 40 % des mots de l'original -> alerte (risque d'oubli)
SAME_TEXT = 0.9           # similarité >= 0,9 et phrases pas plus courtes -> UNCHANGED
SHORTER_SENTENCES = 0.9   # mots/phrase du simplifié < 0,9 x original = vraiment plus simple


@dataclass
class Issue:
    check: str
    severity: str   # "erreur" | "alerte" | "info"
    detail: str


@dataclass
class Report:
    status: str
    issues: list[Issue] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "erreur"]


def _words(text: str) -> list[str]:
    return re.findall(r"[\wÀ-ÿ'\-]+", text)


def words_per_sentence(f: Facts) -> float:
    n = [len(_words(s)) for s in f.sentences if _words(s)]
    return sum(n) / len(n) if n else 0.0


def _by_key(numbers) -> dict:
    out = defaultdict(list)
    for n in numbers:
        out[n.key].append(n)
    return out


def _fmt(key) -> str:
    v, u = key
    v = int(v) if v == int(v) else str(v).replace(".", ",")
    return f"{v} {u}" if u else f"{v}"


def _check_numbers(o: Facts, s: Facts, add) -> None:
    ko, ks = _by_key(o.numbers), _by_key(s.numbers)
    values_s = {k[0] for k in ks}
    values_o = {k[0] for k in ko}
    for k, occ in ko.items():
        if k not in ks:
            if k[0] in values_s:
                other = sorted({_fmt(x) for x in ks if x[0] == k[0]})
                if k[1] and all(x[1] for x in ks if x[0] == k[0]):
                    add("nombres", "erreur", f"unité changée : {_fmt(k)} -> {', '.join(other)}")
                else:
                    add("nombres", "alerte", f"unité perdue ou ajoutée : {_fmt(k)} -> {', '.join(other)}")
            elif k[0] in s.word_values:
                add("nombres", "info", f"{_fmt(k)} écrit en lettres")
            else:
                add("nombres", "erreur", f"nombre supprimé : {_fmt(k)}")
            continue
        _check_comparators(k, occ, ks[k], add)
        _check_roles(_fmt(k), occ, ks[k], add)
    for k in ks:
        if k not in ko and k[0] not in values_o:
            add("nombres", "erreur", f"nombre ajouté : {_fmt(k)}")


def _check_comparators(k, occ_o, occ_s, add) -> None:
    co = {n.comparator for n in occ_o} - {None}
    cs = {n.comparator for n in occ_s} - {None}
    if co and cs:
        if {GROUP[c] for c in co}.isdisjoint({GROUP[c] for c in cs}):
            add("comparateurs", "erreur", f"{_fmt(k)} : {'/'.join(sorted(co))} devenu {'/'.join(sorted(cs))}")
        elif co.isdisjoint(cs):
            add("comparateurs", "alerte", f"{_fmt(k)} : {'/'.join(sorted(co))} devenu {'/'.join(sorted(cs))}")
    elif co:
        add("comparateurs", "alerte", f"{_fmt(k)} : comparateur {'/'.join(sorted(co))} supprimé")
    elif cs:
        add("comparateurs", "alerte", f"{_fmt(k)} : comparateur {'/'.join(sorted(cs))} ajouté")


def _check_roles(label, occ_o, occ_s, add) -> None:
    ro = frozenset().union(*(n.roles for n in occ_o))
    rs = frozenset().union(*(n.roles for n in occ_s))
    for role in WATCHED_ROLES:
        if role in ro and role not in rs:
            add("rôles", "alerte", f"{label} n'est plus dans une {role}")


def _check_dates(o: Facts, s: Facts, add) -> None:
    do, ds = defaultdict(list), defaultdict(list)
    for d in o.dates:
        do[d.iso].append(d)
    for d in s.dates:
        ds[d.iso].append(d)
    for iso in do.keys() - ds.keys():
        add("dates", "erreur", f"date supprimée ou changée : {iso}")
    for iso in ds.keys() - do.keys():
        add("dates", "erreur", f"date ajoutée : {iso}")
    for iso in do.keys() & ds.keys():
        _check_roles(iso, do[iso], ds[iso], add)


def verify(original: str, simplified: str, judge: Callable | None = None) -> Report:
    o, s = extract_facts(original), extract_facts(simplified)
    issues: list[Issue] = []

    def add(check, severity, detail):
        issues.append(Issue(check, severity, detail))

    _check_numbers(o, s, add)
    _check_dates(o, s, add)
    for u in sorted(o.urls - s.urls):
        add("liens", "alerte", f"lien absent : {u}")
    for u in sorted(s.urls - o.urls):
        add("liens", "erreur", f"lien ajouté : {u}")
    for c in sorted(o.codes ^ s.codes):
        add("codes", "erreur", f"code {'supprimé ou changé' if c in o.codes else 'ajouté'} : {c}")
    for a in sorted(o.acronyms - s.acronyms):
        add("sigles", "alerte", f"sigle absent : {a}")
    for name in ("condition", "négation", "restriction"):
        if o.markers[name] and not s.markers[name]:
            add("logique", "erreur", f"plus aucune {name} dans le texte simplifié")
    if o.markers["obligation"] and not s.markers["obligation"]:
        add("logique", "alerte", "plus aucune obligation (doit, obligatoire…) : vérifier qu'un impératif la remplace")

    wo, ws = len(_words(original)), len(_words(simplified))
    wps_o, wps_s = words_per_sentence(o), words_per_sentence(s)
    similarity = Levenshtein.normalized_similarity(original.lower(), simplified.lower())
    if wo and ws < SHORTER_LIMIT * wo:
        add("longueur", "alerte", f"texte raccourci à {ws}/{wo} mots : risque d'oubli")
    metrics = {"words": [wo, ws], "words_per_sentence": [round(wps_o, 1), round(wps_s, 1)],
               "similarity": round(similarity, 3)}

    unchanged = similarity >= SAME_TEXT and wps_s >= SHORTER_SENTENCES * wps_o
    if judge is not None and not unchanged and not any(i.severity == "erreur" for i in issues):
        j = judge(original, simplified)
        metrics["judge"] = {"model": j.model, "verdict": j.verdict}
        if j.verdict == "infidele":
            for p in j.problems or ["sens modifié (sans détail)"]:
                add("juge", "alerte", f"juge : {p}")
        elif j.verdict != "fidele":
            add("juge", "alerte", f"juge indisponible : {'; '.join(j.problems)[:200]}")

    if any(i.severity == "erreur" for i in issues):
        status = "REJECTED"
    elif any(i.severity == "alerte" for i in issues):
        status = "NEEDS_REVIEW"
    elif unchanged:
        add("simplicité", "info", "texte presque identique à l'original : on garde l'original")
        status = "UNCHANGED"
    else:
        status = "VALIDATED"
    return Report(status, issues, metrics)
