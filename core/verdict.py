"""Modèle juge et lecture de son verdict JSON (partagés par M2 et M3).

Modèle par défaut : qwen/qwen3.8-27b sur Groq (Apache-2.0). Groq le classe « Preview » :
changer de modèle avec la variable d'environnement M2_JUDGE_MODEL.
"""
from __future__ import annotations

import json
import os
import re

JUDGE_MODEL = os.environ.get("M2_JUDGE_MODEL", "qwen/qwen3.8-27b")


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
