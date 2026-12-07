"""Contrôle du sens d'une simplification par inférence textuelle (NLI), en local (Module 2).

Un modèle NLI lit une prémisse et une hypothèse et donne trois probabilités :
  entailment (l'hypothèse découle de la prémisse), neutral, contradiction.
On l'applique phrase par phrase, dans les deux sens :
  - ajouts      : chaque phrase du SIMPLIFIÉ doit découler de l'ORIGINAL
                  (sinon information ajoutée ; contradiction = sens inversé) ;
  - oublis      : chaque phrase de l'ORIGINAL doit découler du SIMPLIFIÉ
                  (sinon information perdue).
Prémisses = fenêtres de 1 et 2 phrases consécutives de l'autre texte (+ le texte entier) ; on garde
la fenêtre qui implique le mieux (méthode de type SummaC). Raison, mesurée sur eval/m2 : avec le
texte entier comme seule prémisse, le modèle voyait une « contradiction » (0,98) dans une phrase
recopiée mot pour mot, perturbé par une phrase voisine (« ne peut pas être proposé à un
particulier » / « vous pouvez uniquement vendre à un professionnel »).
Une phrase qui commence par un pronom ou un renvoi (Il, Elle, Ce, Dans ce cas…) est précédée de la
phrase d'avant, sinon le modèle ne sait pas de quoi elle parle.
Ce contrôle complète m2/verify.py, qui ne voit pas les erreurs sans nombre, date, lien ni mot
logique (élément de liste supprimé, « vous devez » -> « vous pouvez », conseil ajouté…).

Modèle : MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 (licence MIT, lue dans le fichier
LICENSE du dépôt le 2026-12-07), version figée REVISION ; environ 560 Mo téléchargés au premier appel
dans le cache Hugging Face. Exécution sur processeur. Aucun entraînement.
"""
from __future__ import annotations

import re
from functools import lru_cache

from m2.facts import normalize, sentence_spans

MODEL_ID = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"
REVISION = "b5113eb38ab63efdd7f280f8c144ea8b13f978ce"
FILES = ["config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
         "special_tokens_map.json", "added_tokens.json"]
MAX_TOKENS = 512


@lru_cache(maxsize=1)
def _load():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    path = snapshot_download(MODEL_ID, revision=REVISION, allow_patterns=FILES)
    tok = AutoTokenizer.from_pretrained(path)
    model = AutoModelForSequenceClassification.from_pretrained(path).eval()
    labels = {i: l.lower() for i, l in model.config.id2label.items()}
    assert set(labels.values()) == {"entailment", "neutral", "contradiction"}, labels
    torch.set_grad_enabled(False)
    return tok, model, labels


def scores(pairs: list[tuple[str, str]], batch_size: int = 8) -> list[dict[str, float]]:
    """[(prémisse, hypothèse)] -> [{"entailment": p, "neutral": p, "contradiction": p}]."""
    import torch
    tok, model, labels = _load()
    out = []
    for i in range(0, len(pairs), batch_size):
        chunk = pairs[i:i + batch_size]
        enc = tok([p for p, _ in chunk], [h for _, h in chunk], truncation="only_first",
                  max_length=MAX_TOKENS, padding=True, return_tensors="pt")
        probs = torch.softmax(model(**enc).logits, dim=-1)
        out += [{labels[j]: round(float(row[j]), 4) for j in range(row.shape[0])} for row in probs]
    return out


def sentences(text: str) -> list[str]:
    text = normalize(text)
    return [s for s in (text[a:b].strip() for a, b in sentence_spans(text)) if any(c.isalpha() for c in s)]


ANAPHORA_RE = re.compile(r"^(?:il|elle|ils|elles|ce|cet|cette|ces|celui|celle|ceux|celles|cela|ça|y|en"
                         r"|dans ce cas|dans ces cas|sinon|alors|de plus|aussi|également)\b", re.I)


def windows(sents: list[str]) -> list[str]:
    """Prémisses : chaque phrase, chaque paire de phrases consécutives, et le texte entier."""
    out = sents + [f"{a} {b}" for a, b in zip(sents, sents[1:])]
    if len(sents) > 2:
        out.append(" ".join(sents))
    return out


def hypotheses(sents: list[str]) -> list[str]:
    """Phrase à vérifier, précédée de la phrase d'avant si elle commence par un renvoi."""
    return [f"{sents[i - 1]} {s}" if i and ANAPHORA_RE.match(s) else s for i, s in enumerate(sents)]


def _best(premises: list[str], hyps: list[str]) -> list[dict[str, float]]:
    """Pour chaque hypothèse : scores de la prémisse qui l'implique le mieux."""
    pairs = [(p, h) for h in hyps for p in premises]
    res = scores(pairs)
    n = len(premises)
    return [max(res[i * n:(i + 1) * n], key=lambda r: r["entailment"]) for i in range(len(hyps))]


def check_meaning(original: str, simplified: str) -> dict:
    """Scores phrase par phrase. Renvoie :
    {"additions": [(phrase du simplifié, scores)], "omissions": [(phrase de l'original, scores)],
     "min_entail_added", "min_entail_kept", "max_contradiction"} ; max_contradiction est mesurée
    sur la meilleure prémisse de chaque phrase (une phrase impliquée par une fenêtre n'est pas
    contredite)."""
    so, ss = sentences(original), sentences(simplified)
    add = list(zip(ss, _best(windows(so), hypotheses(ss)))) if ss and so else []
    omi = list(zip(so, _best(windows(ss), hypotheses(so)))) if ss and so else []
    return {"additions": add, "omissions": omi,
            "min_entail_added": min((r["entailment"] for _, r in add), default=1.0),
            "min_entail_kept": min((r["entailment"] for _, r in omi), default=1.0),
            "max_contradiction": max((r["contradiction"] for _, r in add + omi), default=0.0)}
