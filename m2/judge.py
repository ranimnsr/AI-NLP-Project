"""Contrôle du sens par un LLM « juge » (Module 2).

Le vérificateur à règles (m2/verify.py) ne voit pas un oubli ou un ajout sans nombre, date, lien,
code ni mot logique (élément de liste supprimé, conseil ajouté, « devez » -> « pouvez »). Un second
modèle, différent du générateur, relit l'original et la simplification et répond fidèle / infidèle.

Modèle par défaut : qwen/qwen3.8-27b sur Groq (Apache-2.0, fichier LICENSE du dépôt officiel
https://huggingface.co/Qwen/Qwen3.8-27B). Groq le classe « Preview » (peut être retiré sans
préavis) : changer de modèle avec la variable d'environnement M2_JUDGE_MODEL.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from m2.llm import LLMError, chat

JUDGE_MODEL = os.environ.get("M2_JUDGE_MODEL", "qwen/qwen3.8-27b")

SYSTEM = """Tu vérifies la FIDÉLITÉ d'une simplification d'un texte administratif français.
Compare ORIGINAL et SIMPLIFIÉ. La simplification est INFIDÈLE si elle :
- ajoute une information, un conseil ou une condition absents de l'original ;
- oublie une information de l'original (élément d'une liste, condition, exception, délai, bénéficiaire…) ;
- change le sens : obligation devenue permission (« vous devez » -> « vous pouvez »), condition devenue affirmation,
  négation supprimée ou ajoutée, restriction supprimée (« uniquement », « seul »), nombre, date ou seuil modifié.
Reformuler, couper les phrases, changer l'ordre ou remplacer un mot par un synonyme exact est FIDÈLE.
Une petite nuance de style n'est pas une erreur.
Réponds uniquement en JSON : {"verdict": "fidele" | "infidele", "problemes": ["..."]}"""


@dataclass
class Judgment:
    verdict: str                      # "fidele" | "infidele" | "indisponible"
    problems: list[str] = field(default_factory=list)
    model: str = ""


def parse(content: str) -> tuple[str, list[str]]:
    """Lit la réponse JSON du juge ; tolère du texte autour de l'objet."""
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise ValueError("pas d'objet JSON dans la réponse")
    obj = json.loads(m.group(0))
    if not isinstance(obj, dict):
        raise ValueError("la réponse n'est pas un objet JSON")
    verdict = str(obj.get("verdict", "")).strip().lower().replace("è", "e")
    if verdict not in ("fidele", "infidele"):
        raise ValueError(f"verdict inconnu : {verdict!r}")
    problems = obj.get("problemes") or []
    return verdict, [str(p) for p in problems] if isinstance(problems, list) else [str(problems)]


def judge(original: str, simplified: str, model: str | None = None) -> Judgment:
    """Ne lève pas d'exception : en cas d'échec, verdict « indisponible » (le statut devient NEEDS_REVIEW)."""
    model = model or JUDGE_MODEL
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"ORIGINAL :\n{original}\n\nSIMPLIFIÉ :\n{simplified}"}]
    last = ""
    # 1er essai en mode JSON ; Groq peut refuser la réponse (HTTP 400 « Failed to validate JSON ») :
    # 2e essai en texte libre, l'objet JSON est alors extrait par parse().
    for json_mode in (True, False):
        try:
            verdict, problems = parse(chat(messages, model, json_mode=json_mode, max_tokens=2000))
            return Judgment(verdict, problems, model)
        except (LLMError, ValueError) as e:
            last = str(e)
    return Judgment("indisponible", [last], model)
