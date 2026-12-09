# Module 2 — Simplification contrôlée : conception

État : conception validée le 2026-12-07. Fait : vérificateur déterministe (`core/facts.py`, `m2/verify.py`) et contrôle du sens par un LLM juge (`m2/judge.py`, `core/llm.py`), § 8. Premier générateur et boucle faits (`m2/simplify.py`, § 10). À faire : essai sur environ 30 paragraphes de dev avec relecture humaine.
Périmètre : **français uniquement** (décision du 2026-12-07). Le contrat DocJSON (`lang = "fr"`, `dir = "ltr"`) ne change donc pas.

## 1. Principe

Reformuler plus simplement **sans changer, supprimer ni ajouter d'information**.
Le LLM propose ; des contrôles **déterministes** puis un contrôle du sens décident. On construit et on évalue le vérificateur **avant** de brancher le générateur.

C'est la seule boucle « agentique » du projet : générer → vérifier → nouvel essai avec la liste des erreurs (2 au plus) → sinon garder l'original avec un avertissement.

## 2. Entrée, sortie

- **Entrée** : `outputs/full/<doc_id>.json` (DocJSON), validé par `core/validate.py` avant tout traitement.
- **Sortie** : `outputs/m2/<doc_id>.json`, **fichier séparé** relié au DocJSON par `block_id`. Le DocJSON n'est jamais modifié.

```json
{ "doc_id": "fr_sp_003", "m2_version": "0.1", "model": "openai/gpt-oss-120b",
  "items": [{
    "block_id": "p1_b07", "page": 1, "section": "<texte du dernier section_header>", "type": "list_item",
    "original": "…", "simplified": "…",
    "facts": [{"kind": "number", "raw": "3 heures", "role": "condition"}],
    "checks": {"facts": "ok", "roles": "ok", "links": "ok", "judge": {"model": "qwen/qwen3.8-27b", "verdict": "fidele"}, "readability": {"words_per_sentence": [24.0, 11.5]}},
    "status": "VALIDATED", "attempts": 1, "warnings": [] }]}
```
Statuts : `VALIDATED`, `NEEDS_REVIEW`, `REJECTED` (après les nouveaux essais, on garde l'original), `UNCHANGED` (bloc déjà simple ou non simplifiable).

## 3. Étapes

| # | Étape | Détail |
|---|---|---|
| 1 | Charger | valider le DocJSON ; calculer la section de chaque bloc (dernier `section_header` ou `title` qui précède, dans l'ordre `order`) |
| 2 | Sélectionner | à simplifier : `paragraph`, `list_item`. Copiés tels quels : `title`, `section_header`, `table`, `figure`, `form_field`, `header`, `footer`. Bloc de scan avec `confidence < 0,8` → `NEEDS_REVIEW` (« lecture OCR incertaine »), pas de simplification. Bloc déjà simple → `UNCHANGED` |
| 3 | Faits critiques | tous les nombres (avec ou sans unité), dates (`core/numbers_dates.py`), adresses web, sigles, références (article, n° Cerfa) ; et le **rôle** de chaque fait : condition (si, en cas de, lorsque, à condition que), négation (ne… pas, aucun, sans), obligation (doit, obligatoire, impérativement), exception (sauf, ne… que, uniquement, seul) |
| 4 | Générer | prompt système (règles) + liste des faits à recopier tels quels ; température basse |
| 5 | Vérifier | voir § 5 |
| 6 | Décider | voir § 5 ; en cas d'échec, nouvel essai avec les erreurs dans le prompt |

## 4. Choix techniques (français uniquement)

Aucun choix ne demande d'entraînement : modèles préentraînés et configuration.

| Composant | À quoi il sert | Alternatives | Choix et raison | Licence (vérifiée le 2026-12-07) |
|---|---|---|---|---|
| LLM | reformuler | gpt-oss-20b, qwen3.8-27b (Groq) ; modèle local (Ollama, processeur seul : lent) | **`openai/gpt-oss-120b` via l'API Groq** : fidèle sur les 4 paragraphes de l'essai (§ 6). Choix définitif après le test sur environ 30 paragraphes | Apache 2.0 ([OpenAI](https://openai.com/index/introducing-gpt-oss/)) |
| Appel de l'API | — | SDK `groq`, LangChain | **bibliothèque standard Python** (`urllib`) : l'API suit le format OpenAI ; aucune dépendance en plus. Une fonction `generate()` rend le modèle interchangeable | — |
| Faits critiques | protéger nombres, dates, liens | spaCy (NER) | **regex + `core/numbers_dates.py`** : déjà testé, déterministe, explicable | — |
| Rôle logique des faits | voir si une condition devient une affirmation ou une obligation | — | **règles** sur la phrase qui contient le fait | — |
| Contrôle du sens | détecter oubli, ajout, sens inversé sans chiffre | similarité Sentence-Transformers (insuffisante : « doit » et « ne doit pas » sont très proches) ; NLI local `mDeBERTa-v3-base-xnli` (essayé, § 8 : lent et 8 fausses alertes) ; juge `gpt-oss-120b` (essayé : 4 fausses alertes, 1 erreur JSON) | **LLM juge `qwen/qwen3.8-27b` via Groq**, modèle **différent** du générateur (limite le biais d'un modèle qui se juge lui-même) ; 0 fausse alerte sur les cas du § 8 ; aucun modèle à télécharger. Groq le classe *Preview* (peut être retiré) → modèle changeable par la variable `M2_JUDGE_MODEL` | Apache 2.0 (fichier [LICENSE](https://huggingface.co/Qwen/Qwen3.8-27B/blob/main/LICENSE) du dépôt officiel) |
| Lisibilité | vérifier que c'est plus simple | formules de lisibilité françaises (Kandel-Moles) | **mesures simples** : mots par phrase, mots longs ; sans dépendance | — |
| spaCy | découper les phrases, lemmes | regex | **pas au départ** ; seulement si un besoin est mesuré | — |

Choix retirés avec le passage au français seul : modèle arabe (`allam-2-7b`), OCR arabe, `dir = "rtl"`.

**Données envoyées à Groq** : le texte des blocs simplifiés. Selon le forum de Groq, ces données ne servent pas à entraîner les modèles ; la durée de conservation n'est pas décrite de la même façon selon les pages → activer *Zero Data Retention* (console Groq, *Data Controls*). La clé reste dans la variable d'environnement `GROQ_API_KEY`, jamais dans le code.

## 5. Vérification et décision

| Contrôle | Règle | Si échec |
|---|---|---|
| Faits | même **valeur** (nombre + unité, date ISO, lien) dans l'original et le simplifié ; une répétition n'est pas un ajout | `REJECTED` |
| Rôles | un fait en condition / négation / exception garde ce rôle (équivalences : uniquement = seulement = ne… que) | `REJECTED` |
| Sens (juge LLM) | appelé seulement si les règles n'ont rien rejeté et si le texte a changé ; répond `fidele` / `infidele` + liste des problèmes | `infidele` ou juge indisponible → `NEEDS_REVIEW` (jamais `REJECTED` : un modèle peut se tromper, un humain tranche) |
| Lisibilité | phrases en moyenne plus courtes | `UNCHANGED` (on garde l'original, ce n'est pas une erreur) |

## 6. Essai réel (2026-12-07, 4 paragraphes de fiches Service-Public, 3 modèles, même prompt)

| Paragraphe | gpt-oss-120b | qwen3.8-27b | gpt-oss-20b |
|---|---|---|---|
| fr_sp_001 p2_b10 « Si le salarié a au moins 3 enfants… » | fidèle | **condition → affirmation** (« Le salarié a au moins 3 enfants à charge. ») | lien supprimé |
| fr_sp_002 p2_b01 « Si la voiture… a plus de 4 ans : … » | fidèle | **condition → obligation** (« Le véhicule doit avoir plus de 4 ans. ») | presque pas simplifié |
| fr_sp_002 p2_b11 « …uniquement à un professionnel » | fidèle | fidèle | recopié |
| fr_sp_003 p3_b13 « …ne s'applique pas aux… » | fidèle | fidèle | fidèle |

Verdicts relus à la main. Quatre paragraphes ne suffisent pas pour conclure.
Leçon : le risque principal est la **condition déformée**, pas le nombre changé. Une recherche de mots-clés ne voit pas l'erreur de la 2ᵉ ligne (un autre « si » existe dans le texte) : d'où les contrôles « rôles » et le juge LLM.
Les deux erreurs de qwen deviennent des cas de test du vérificateur.

## 7. Évaluation

- **Vérificateur** : jeu d'erreurs injectées (nombre changé, date changée, négation supprimée, condition transformée en affirmation ou en obligation, exception oubliée, lien supprimé, information ajoutée) + reformulations correctes → rappel (erreurs attrapées) et taux de fausses alertes.
- **Simplification** : environ 30 paragraphes de dev → taux `VALIDATED` / `NEEDS_REVIEW` / `REJECTED`, conservation des faits, gain de lisibilité, notation humaine (fidélité, simplicité) sur un échantillon.
- Les documents `test` restent exclus jusqu'à l'évaluation finale.

## 8. Résultats du vérificateur (2026-12-07)

`python -m eval.m2.eval_verifier --details` (règles seules, hors ligne) et `python -m eval.m2.eval_verifier --juge --details` (règles + juge, appels Groq) sur `eval/m2/cas_verificateur.jsonl` (37 cas) :
- 16 cas **fidèles** : 7 vraies sorties de modèles (gpt-oss-120b, qwen3.8-27b, gpt-oss-20b) et 9 écrits à la main ;
- 2 **recopies** : vraies sorties de gpt-oss-20b ;
- 19 **erreurs** : 3 vraies erreurs de modèles et 16 erreurs injectées.

| | Règles seules | Règles + juge qwen3.8-27b |
|---|---|---|
| Fidèles acceptés (VALIDATED ou UNCHANGED) | **16/16** (0 fausse alerte) | **16/16** (0 fausse alerte) |
| Erreurs attrapées (REJECTED ou NEEDS_REVIEW) | **15/19** (12 REJECTED, 3 NEEDS_REVIEW) | **19/19** (12 REJECTED, 7 NEEDS_REVIEW) |
| Recopies reconnues (UNCHANGED) | 1/2 | 1/2 |
| Temps pour les 37 cas | < 1 s | environ 13 s (juge appelé sur 22 cas) |

R01 (recopie) est classé VALIDATED, car gpt-oss-20b a seulement coupé une phrase en deux ; cas discutable.

Les 2 vraies erreurs de qwen sont attrapées : « condition → affirmation » est REJECTED, « condition → obligation » est NEEDS_REVIEW (trois faits sortis de la condition).

**Les 4 erreurs ratées sont hors de portée de ce contrôle**, comme prévu : négation supprimée dans une phrase alors que le texte garde d'autres négations (E08) ; « vous devez » devenu « vous pouvez » alors qu'un autre « doit » reste (E15) ; élément de liste supprimé (E16) ; conseil ajouté sans chiffre (E17). **Le juge LLM attrape ces 4 cas** (il explique le problème : « oubli des salariés intermittents », « conseil ajouté »…). À l'inverse, le juge seul rate 5 erreurs (E02, E03, E09, E10, E11) que les règles attrapent : les deux contrôles se complètent.

Alternatives essayées pour le contrôle du sens, mêmes 37 cas :
- **NLI local** (`MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`, MIT, environ 560 Mo, texte entier comme prémisse) : attrape E08, E15, E16, E17, mais **8 fausses alertes** (F03, F05, F06, F08, F10, F11, F13, R02) et environ 9,8 s par cas sur processeur. Version 2 (prémisses = fenêtres de 1 ou 2 phrases, mesurée le 2026-12-07) : supprime la fausse contradiction de R02 (0,98 → 0,23), mais environ 35 s par cas. Pour attraper les 4 erreurs que les règles ratent, il faut alerter sous 0,5 d'implication → **6 fausses alertes sur 18** (F03, F05, F06, F08, F10, F11) ; avec un seuil plus bas (≤ 0,2), 2 fausses alertes mais seulement E08 attrapée. Le conseil ajouté de E17 (« Pensez à garder une copie de ce code ») est même jugé impliqué par l'original (0,77). Seuils choisis sur ces mêmes 37 cas, donc encore optimistes. Abandonné ; le code (`m2/nli.py`) a été retiré le 2026-12-09 et reste dans l'historique git (commit `d6fa0b9`).
- **Juge `openai/gpt-oss-120b`** : 4 fausses alertes par excès de zèle (F03, F05, F10, F16) et une erreur HTTP 400 « Failed to validate JSON » (E11). Gardé comme modèle de secours (`M2_JUDGE_MODEL`), pas par défaut.

Contrôle de robustesse : les 654 paragraphes et éléments de liste des 7 documents de dev, comparés à eux-mêmes → 654 UNCHANGED, aucune alerte, environ 1,6 ms par paragraphe.

⚠️ Les cas ont été écrits par la personne qui a écrit les règles : ces scores sont **optimistes**. Il faudra des cas écrits par quelqu'un d'autre, et surtout les vraies sorties du générateur sur environ 30 paragraphes.

## 9. Fichiers

```
m2/
├── verify.py     règles + appel optionnel du juge
├── judge.py      contrôle du sens par LLM juge
├── prompts/      simplify_fr.txt
└── simplify.py   boucle générer -> vérifier -> décider
                  python -m m2.simplify outputs/full/<doc_id>.json [--limit N]
core/             partagé avec M1 et M3
├── facts.py      faits critiques + rôle logique
├── llm.py        chat() : API Groq (urllib)
├── verdict.py    modèle juge + lecture du verdict JSON
└── validate.py   validation du DocJSON lu en entrée
eval/m2/          eval_verifier.py + cas_verificateur.jsonl (37 cas)
tests/m2/, tests/core/test_facts.py
```

## 10. Premier essai de bout en bout (2026-12-07, `fr_sp_001`, 10 premiers paragraphes)

`python -m m2.simplify outputs/full/fr_sp_001.json --limit 8` → `outputs/m2/fr_sp_001.json` : 5 VALIDATED, 5 UNCHANGED, 0 NEEDS_REVIEW, 0 REJECTED, 27 s.
- Panne trouvée et corrigée : avec `reasoning_effort = "medium"` et 1 500 jetons, gpt-oss-120b a dépensé tous ses jetons à raisonner (`reasoning_tokens = 1498`) et a renvoyé une réponse **vide**. Une réponse vide est maintenant une erreur (nouvel essai) ; le générateur raisonne en `low` avec 4 000 jetons.
- La boucle a servi : p1_b13, 1er essai refusé par le juge (un lien attribué au mauvais congé), 2e essai validé.
- Défauts vus à la relecture, **non détectés** : « quel que soit son ancienneté » (faute d'accord) ; p1_b13 validé alors que les deux liens ne sont plus rattachés à leur congé. Le bloc p1_b13 commence au milieu d'une phrase (M1 l'a coupée entre p1_b12 et p1_b13) : défaut de M1 qui gêne M2.
- Le générateur passe parfois de « le salarié » à « vous » : accepté par le juge, à décider (le lecteur n'est pas toujours le salarié).
Un seul document, relu par moi : pas de conclusion chiffrée.
