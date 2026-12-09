"""Réponse à une question avec citations vérifiées (Module 3, étape 2).

1. Recherche hybride des k blocs les plus proches de la question (m3/index.py).
2. Le LLM répond UNIQUEMENT avec ces extraits numérotés et cite [n] après chaque phrase,
   ou répond HORS_DOCUMENT.
3. Vérification déterministe : une citation valide par phrase, et chaque nombre, date ou lien de la
   réponse présent dans les extraits cités ou dans la question (core/facts.py).
4. Juge LLM (modèle différent, comme dans M2) : la réponse est-elle justifiée par les extraits cités et
   appliquée à la situation décrite dans la question ? Raison, mesurée sur fr_sp_001 : « mon fils de
   2 ans » a reçu la règle des enfants de moins d'un an (5 jours au lieu de 3) ; le nombre 5 était
   bien dans l'extrait cité, seul un contrôle du sens pouvait voir l'erreur.
Sinon 1 nouvel essai avec les problèmes, puis réponse de repli : « je n'ai pas pu vérifier » + extraits.
Statuts : "ok", "hors_document", "non_verifiee".
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from core.facts import extract_facts
from core.llm import LLMError, chat
from core.verdict import JUDGE_MODEL, parse
from m3.index import Index

MODEL = os.environ.get("M3_MODEL", "openai/gpt-oss-120b")
K = 5
NOT_FOUND = "Je ne trouve pas cette information dans ce document."
CITE_RE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")

SYSTEM = """Tu aides une personne à comprendre UN document administratif français.
Réponds à sa question UNIQUEMENT avec les extraits numérotés fournis.
Règles :
- Après chaque phrase, indique entre crochets le numéro de l'extrait utilisé, par exemple [2] ou [1, 3].
- Recopie exactement les nombres, durées, montants, dates et adresses web.
- Garde les conditions et les exceptions (si, sauf, uniquement, au moins, moins de).
- La section de chaque extrait indique à quel cas il s'applique (« L'enfant a moins d'1 an », « Autre cas »).
  Utilise seulement les extraits dont le cas correspond à la situation décrite dans la question ;
  si la situation n'est pas précisée, donne chaque cas avec sa condition.
- Langage clair : phrases courtes, mots courants, vouvoiement, 5 phrases au maximum.
- N'ajoute aucun conseil, aucune déduction (« donc », « immédiatement », « vous devez vérifier ») ni aucune
  information absente des extraits. Ne réponds qu'à la question posée.
- Si les extraits ne permettent pas de répondre, réponds exactement : HORS_DOCUMENT"""


@dataclass
class Answer:
    text: str
    status: str                                   # "ok" | "hors_document" | "non_verifiee"
    sources: list[dict] = field(default_factory=list)   # extraits cités (ou trouvés, si repli)
    issues: list[str] = field(default_factory=list)
    attempts: int = 0
    query: str = ""


def search_query(question: str, previous: list[str]) -> str:
    """Question de relance courte (« et pour 3 enfants ? ») : on ajoute la question précédente."""
    if previous and len(question.split()) < 8:
        return f"{previous[-1]} {question}"
    return question


def cited(text: str) -> list[int]:
    return sorted({int(n) for m in CITE_RE.finditer(text) for n in re.split(r"[,;]", m.group(1))})


JUDGE_SYSTEM = """Tu vérifies la réponse d'un assistant à une question sur un document administratif français.
La réponse est CORRECTE seulement si :
- chaque affirmation est justifiée par les extraits cités (rien d'ajouté, aucune déduction ni conseil inventé) ;
- les règles sont appliquées à la situation décrite dans la question (âge, nombre d'enfants, lieu…) :
  la section d'un extrait indique à quel cas il s'applique ;
- aucune condition, exception ou négation n'est perdue ou inversée.
Réponds uniquement en JSON : {"verdict": "fidele" | "infidele", "problemes": ["..."]}"""


def sentences_without_citation(text: str) -> list[str]:
    chunks = [c for c in re.split(r"(?<=[.!?])\s+", text.strip()) if c]
    out = []
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1] if i + 1 < len(chunks) else ""
        if len(c.split()) > 3 and not CITE_RE.search(c) and not nxt.startswith("["):
            out.append(c)
    return out


def judge_answer(question: str, text: str, sources: list[dict]) -> list[str]:
    """Problèmes vus par le juge ; juge indisponible = problème (on ne valide pas sans contrôle)."""
    extr = "\n".join(extract_line(s) for s in sources)
    msgs = [{"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": f"QUESTION :\n{question}\n\nEXTRAITS :\n{extr}\n\nRÉPONSE :\n{text}"}]
    last = ""
    for json_mode in (True, False):
        try:
            verdict, problems = parse(chat(msgs, JUDGE_MODEL, json_mode=json_mode, max_tokens=2000))
            return [] if verdict == "fidele" else [f"juge : {p}" for p in problems or ["réponse non justifiée"]]
        except (LLMError, ValueError) as e:
            last = str(e)
    return [f"juge indisponible : {last[:150]}"]


def _values(text: str) -> tuple[set, set, set]:
    f = extract_facts(CITE_RE.sub(" ", text))
    return {n.value for n in f.numbers}, {d.iso for d in f.dates}, set(f.urls)


def check(text: str, extracts: list[str], question: str = "") -> list[str]:
    """Problèmes d'une réponse (liste vide = réponse acceptée). Un nombre repris de la question
    (« mon fils de 2 ans ») n'est pas une invention."""
    nums = cited(text)
    if not nums:
        return ["aucune citation [n] dans la réponse"]
    missing = sentences_without_citation(text)
    if missing:
        return [f"phrase sans citation : « {m[:80]} »" for m in missing]
    bad = [n for n in nums if not 1 <= n <= len(extracts)]
    if bad:
        return [f"citation inexistante : [{n}]" for n in bad]
    src_n, src_d, src_u = _values(question)
    for n in nums:
        a, b, c = _values(extracts[n - 1])
        src_n |= a; src_d |= b; src_u |= c
    ans_n, ans_d, ans_u = _values(text)
    return ([f"nombre absent des extraits cités : {v:g}" for v in sorted(ans_n - src_n)] +
            [f"date absente des extraits cités : {d}" for d in sorted(ans_d - src_d)] +
            [f"lien absent des extraits cités : {u}" for u in sorted(ans_u - src_u)])


def _source(i: int, h) -> dict:
    p = h.passage
    return {"n": i, "block_id": p.block_id, "page": p.page, "section": p.section, "text": p.text, "intro": p.intro}


def extract_line(s: dict) -> str:
    """Extrait tel que le voient le LLM et le juge : un élément de liste garde sa phrase d'introduction
    (sinon « Ou 270 heures de nuit… » ne dit pas de quoi il parle : réponse HORS_DOCUMENT mesurée)."""
    intro = f"{s['intro']} … " if s.get("intro") else ""
    return f"[{s['n']}] (page {s['page']}, section « {s['section'] or '-'} ») {intro}{s['text']}"


def answer(question: str, index: Index, previous: list[str] | None = None, k: int = K) -> Answer:
    query = search_query(question, previous or [])
    hits = index.search(query, k=k)
    if not hits:
        return Answer(NOT_FOUND, "hors_document", query=query)
    sources = [_source(i, h) for i, h in enumerate(hits, 1)]
    extracts = [f"{s['section']}\n{s['intro']}\n{s['text']}" for s in sources]   # la section porte aussi des faits (« moins d'1 an »)
    listing = "\n".join(extract_line(s) for s in sources)
    user = f"Question : {question}\n\nExtraits du document :\n{listing}"
    issues, text = [], ""
    for attempt in (1, 2):
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
        if issues:
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "Ta réponse a des problèmes :\n- " + "\n- ".join(issues) +
                      "\nCorrige-la en respectant les règles."}]
        try:
            text = chat(msgs, MODEL, temperature=0.1, max_tokens=3000, reasoning_effort="low")
        except LLMError as e:
            issues = [f"générateur : {e}"]
            continue
        if text.strip().upper().startswith("HORS_DOCUMENT"):
            return Answer(NOT_FOUND, "hors_document", sources, [], attempt, query)
        text = re.sub(r"\s*HORS_DOCUMENT\s*$", "", text).strip()   # mot réservé collé à une réponse
        issues = check(text, extracts, question)
        if not issues:
            used = [s for s in sources if s["n"] in set(cited(text))]
            issues = judge_answer(question, text, used)
            if not issues:
                return Answer(text, "ok", used, [], attempt, query)
    fallback = "Je n'ai pas pu vérifier une réponse. Voici les passages du document les plus proches de votre question."
    return Answer(fallback, "non_verifiee", sources, issues, 2, query)
