"""Index et recherche dans un DocJSON (Module 3, étape 1).

Deux recherches complémentaires, fusionnées par Reciprocal Rank Fusion :
  - BM25 (mots-clés)  : retrouve les mots exacts (« cerfa », « Simplimmat », « 15 jours ») ;
  - plongements       : retrouve le sens (« patron » ≈ « employeur », « payé » ≈ « rémunéré »).
Modèle de plongements : sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (Apache-2.0,
français dans la liste des langues de sa fiche), version figée REVISION, appelé avec transformers.
Aucune base vectorielle : un document = quelques centaines de passages.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

PASSAGE_TYPES = ("paragraph", "list_item", "table")
HEADING_TYPES = ("title", "section_header")
EMB_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMB_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
EMB_FILES = ["config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
             "special_tokens_map.json"]
EMB_MAX_TOKENS = 128          # limite du modèle : la fin d'un long passage n'est vue que par BM25
RRF_K = 60
URL_RE = re.compile(r"\(?https?://\S+\)?")

STOPWORDS = set("""
a à au aux avec ce ces cet cette d dans de des du elle en et eux il ils je j l la le les leur leurs lui m ma mais
me même mes moi mon n ne nos notre nous on ou où par pas pour qu que qui s sa se ses son sur t ta te tes toi ton tu
un une vos votre vous y est sont été être ai as avons avez ont avoir fait faire peut peuvent doit doivent si plus
quel quelle quels quelles comment combien est-ce ça cela
""".split())


@dataclass
class Passage:
    doc_id: str
    block_id: str
    page: int
    type: str
    section: str
    text: str             # texte du bloc (affiché, cité)
    search_text: str      # section + introduction de liste + texte (indexé)
    intro: str = ""       # phrase d'introduction d'un élément de liste (« … qui accomplit : »)


@dataclass
class Hit:
    passage: Passage
    score: float
    ranks: dict           # rang dans chaque recherche, pour expliquer le résultat


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def tokenize(text: str) -> list[str]:
    """Minuscules, sans accents, sans mots vides ; pluriel simple retiré (enfants -> enfant)."""
    out = []
    for w in re.findall(r"\w+", _fold(URL_RE.sub(" ", text))):
        if w in STOPWORDS or (len(w) == 1 and not w.isdigit()):
            continue
        if len(w) > 3 and w[-1] in "sx" and not w.isdigit():
            w = w[:-1]
        out.append(w)
    return out


def passages(doc: dict) -> list[Passage]:
    out, section, intro = [], "", ""
    for b in sorted(doc["blocks"], key=lambda b: b["order"]):
        t = b["type"]
        if t in HEADING_TYPES:
            section, intro = b["text"], ""
            continue
        if t not in PASSAGE_TYPES:
            continue
        if t == "paragraph":
            intro = b["text"] if b["text"].rstrip().endswith(":") else ""
        if len(tokenize(b["text"])) < 2:          # « (lien) . », « Service Public »…
            continue
        ctx = intro if t == "list_item" else ""
        search = "\n".join(x for x in (section, ctx, b["text"]) if x)
        out.append(Passage(doc["doc_id"], b["block_id"], b["page"], t, section, b["text"], search, ctx))
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = [Counter(d) for d in docs], k1, b
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / len(docs) if docs else 0
        df = Counter(w for d in self.docs for w in d)
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for d, n in zip(self.docs, self.len):
            s = 0.0
            for w in query:
                f = d.get(w, 0)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * n / self.avg))
            out.append(s)
        return out


@lru_cache(maxsize=1)
def _encoder():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModel, AutoTokenizer
    path = snapshot_download(EMB_MODEL, revision=EMB_REVISION, allow_patterns=EMB_FILES)
    torch.set_grad_enabled(False)
    return AutoTokenizer.from_pretrained(path), AutoModel.from_pretrained(path).eval()


def embed(texts: list[str], batch_size: int = 32):
    """Vecteurs normalisés (moyenne des jetons, comme la configuration 1_Pooling du modèle)."""
    import torch
    tok, model = _encoder()
    out = []
    for i in range(0, len(texts), batch_size):
        enc = tok(texts[i:i + batch_size], truncation=True, max_length=EMB_MAX_TOKENS, padding=True,
                  return_tensors="pt")
        h = model(**enc).last_hidden_state
        m = enc["attention_mask"].unsqueeze(-1).float()
        v = (h * m).sum(1) / m.sum(1).clamp(min=1e-9)
        out.append(torch.nn.functional.normalize(v, dim=-1))
    return torch.cat(out) if out else torch.empty(0, 384)


class Index:
    def __init__(self, items: list[Passage], use_embeddings: bool = True):
        self.items = items
        self.bm25 = BM25([tokenize(p.search_text) for p in items])
        self.vectors = embed([p.search_text for p in items]) if use_embeddings and items else None

    @classmethod
    def from_docs(cls, docs: list[dict], use_embeddings: bool = True) -> "Index":
        return cls([p for d in docs for p in passages(d)], use_embeddings)

    def _ranking(self, scores: list[float]) -> list[int]:
        return sorted(range(len(scores)), key=lambda i: -scores[i])

    def search(self, query: str, k: int = 5, mode: str = "hybrid") -> list[Hit]:
        """mode : "bm25", "dense" ou "hybrid" (fusion des rangs ; BM25 seul si l'index n'a pas de vecteurs)."""
        if not self.items:
            return []
        if mode == "dense" and self.vectors is None:
            raise ValueError("index construit sans plongements")
        rankings = {}
        if mode in ("bm25", "hybrid"):
            s = self.bm25.scores(tokenize(query))
            rankings["bm25"] = [i for i in self._ranking(s) if s[i] > 0]
        if mode == "dense" or (mode == "hybrid" and self.vectors is not None):
            s = (self.vectors @ embed([query])[0]).tolist()
            rankings["dense"] = self._ranking(s)
        fused: dict[int, float] = {}
        ranks: dict[int, dict] = {}
        for name, order in rankings.items():
            for r, i in enumerate(order):
                fused[i] = fused.get(i, 0.0) + 1 / (RRF_K + r + 1)
                ranks.setdefault(i, {})[name] = r + 1
        best = sorted(fused, key=lambda i: -fused[i])[:k]
        return [Hit(self.items[i], round(fused[i], 5), ranks[i]) for i in best]
