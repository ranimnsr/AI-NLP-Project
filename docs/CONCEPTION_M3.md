# Module 3 — Assistant questions-réponses accessible : conception

État au 2026-12-07 : étapes 1 à 3 faites (recherche § 6, réponse citée § 7, interface Gradio). À faire : évaluation des réponses et de l'accessibilité, test du micro par une personne.
Périmètre : **français uniquement**. M3 lit le DocJSON de M1 et, s'il existe, le fichier de M2 ; il ne modifie ni l'un ni l'autre.

## 1. Principe (RAG : *retrieval-augmented generation*)

L'utilisateur pose une question sur **son** document. M3 :
1. **cherche** les blocs du DocJSON qui contiennent la réponse ;
2. demande au LLM de répondre **uniquement avec ces blocs**, en citant chaque bloc utilisé (page + `block_id`) ;
3. **vérifie** la réponse : chaque citation existe, chaque nombre ou date de la réponse figure dans un bloc cité (réutilise `core/facts.py`) ; sinon nouvel essai, puis « je ne trouve pas cette information dans le document » ;
4. affiche la réponse dans une **interface accessible**, avec la version simplifiée des blocs (M2), et peut la **lire à voix haute** ; la question peut être **dictée**.

Pas de réponse sans citation : si la recherche ne trouve rien de pertinent, l'assistant le dit au lieu d'inventer.

## 2. Étapes

| # | Étape | Fichier | État |
|---|---|---|---|
| 1 | Index + recherche hybride (mots-clés + sens) | `m3/index.py` | fait (§ 6) |
| 2 | Réponse avec citations + vérification + juge | `m3/answer.py` | fait (§ 7) |
| 3 | Interface accessible + voix | `m3/app.py` (Gradio), `m3/voice.py` (Whisper) | fait, non évaluée |
| 4 | Évaluation (recherche, réponses, accessibilité) | `eval/m3/` | commencée (recherche) |

## 3. Passages indexés

- Un passage = un bloc `paragraph`, `list_item` ou `table` du DocJSON (pas les en-têtes, pieds de page, figures sans texte, ni les blocs sans contenu comme « (lien) . »).
- Texte utilisé pour la recherche = **section** (dernier `title` / `section_header`) + phrase d'introduction pour un élément de liste (« Un travailleur de nuit est un salarié qui accomplit : ») + texte du bloc. Raison : « Au moins 2 fois par semaine… » seul ne dit pas de quoi il parle ; « La durée maximale est fixée à 3 jours par an » n'a de sens qu'avec la section « Autre cas ».
- Texte affiché et cité = texte du bloc, avec sa page et son `block_id`.

## 4. Choix techniques (vérifiés le 2026-12-07)

Aucun entraînement : modèles préentraînés et configuration.

| Composant | À quoi il sert | Alternatives | Choix et raison | Licence |
|---|---|---|---|---|
| Recherche par mots-clés | retrouver les mots exacts (« cerfa », « 15 jours », « Simplimmat ») | `rank_bm25`, Elasticsearch | **BM25 écrit en Python** (environ 30 lignes) : aucune dépendance, formule standard | — |
| Recherche par le sens | « patron » ≈ « employeur », « payé » ≈ « rémunéré » | `intfloat/multilingual-e5-small` (MIT, à tester), `BAAI/bge-m3` (plus lourd) | **`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`** : déjà dans le cache, petit (384 dimensions), français dans sa liste de langues ; appelé avec `transformers` (déjà installé) ; limite : 128 jetons par passage | Apache-2.0 (fiche du modèle) |
| Fusion des deux | combiner les deux classements | moyenne de scores (échelles différentes) | **Reciprocal Rank Fusion** (k = 60) : simple, sans réglage | — |
| Base vectorielle | stocker les vecteurs | FAISS, Chroma | **aucune** : un document = quelques centaines de passages, une multiplication de matrices suffit | — |
| LLM de réponse | rédiger la réponse citée | qwen3.8-27b | **`openai/gpt-oss-120b` via Groq**, déjà utilisé par M2 (`core/llm.py`) | Apache 2.0 |
| Interface | page accessible | page HTML faite main (contrôle total de l'accessibilité), Streamlit | **Gradio 6.33.0** (choix de l'utilisatrice, 2026-12-07) : rapide à écrire, micro intégré ; serveur local seulement (`share=False`), statistiques Gradio désactivées (`analytics_enabled=False`) ; accessibilité à vérifier par un audit | Apache-2.0 ([PyPI](https://pypi.org/project/gradio/)) |
| Voix → texte | dicter la question | Whisper local (lent sur processeur) | **`whisper-large-v3-turbo` via Groq** (classé *Production*, paramètre `language="fr"`, 25 Mo max par fichier en offre gratuite) | — |
| Texte → voix | lire la réponse | Piper (code désormais GPL-3.0, licence à vérifier voix par voix) ; Groq (pas de voix française) | **synthèse vocale du navigateur** (`speechSynthesis`, « Widely available » selon MDN) : aucune installation ; la voix dépend du système | — |

Sources : [fiche MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2), [Groq speech-to-text](https://console.groq.com/docs/speech-to-text), [modèles Groq](https://console.groq.com/docs/models), [Gradio sur PyPI](https://pypi.org/project/gradio/), [Piper](https://github.com/OHF-Voice/piper1-gpl), [MDN SpeechSynthesis](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis).

**Données envoyées à Groq** : la question, les passages retrouvés et, si l'utilisateur dicte, **l'enregistrement de sa voix**. À dire dans l'interface ; activer *Zero Data Retention* dans la console Groq.

## 5. Évaluation

| Quoi | Métrique | Données |
|---|---|---|
| Recherche | **Recall@k** (k = 1, 3, 5 : au moins un bon bloc parmi les k premiers), **MRR** (1 / rang du premier bon bloc) | `eval/m3/questions.jsonl` |
| Réponse | citations correctes, nombres présents dans les blocs cités, réponses « hors document » refusées ; notation humaine (juste, complète, claire) | à construire |
| Voix | WER de la transcription sur quelques questions enregistrées | à construire |
| Accessibilité | audit automatique (axe ou Lighthouse) + navigation au clavier et au lecteur d'écran, critères RGAA principaux | à construire |

Les documents `test` restent exclus jusqu'à l'évaluation finale.

## 6. Résultats de l'étape 1 (recherche, 2026-12-07)

`python -m eval.m3.eval_search --details` : 25 questions (formulées comme un usager : « patron », « payé », « carte grise »…) sur les 3 fiches Service-Public de dev ; chaque question cherche dans son document. Environ 1 min (chargement du modèle et calcul des vecteurs compris).

| Recherche | Recall@1 | Recall@3 | Recall@5 | MRR |
|---|---|---|---|---|
| BM25 (mots-clés) | 13/25 (52 %) | 18/25 (72 %) | 19/25 (76 %) | 0,64 |
| Plongements (sens) | 10/25 (40 %) | 19/25 (76 %) | 22/25 (88 %) | 0,59 |
| **Hybride** | **18/25 (72 %)** | **21/25 (84 %)** | 21/25 (84 %) | **0,78** |

- L'hybride est le meilleur pour le 1er résultat (72 % contre 52 % et 40 %) : les deux recherches se corrigent (Q01 « mon fils de 2 ans » : BM25 rang 7, plongements rang 1 ; Q25 « autre établissement » : BM25 rang 1, plongements rang 12).
- Ratées (aucun bon bloc dans les 10 premiers) : **Q12** « déclarer la vente » alors que le texte dit « déclaration de cession » ; **Q15** « carte grise » alors que le texte dit « certificat d'immatriculation ». Mal classées : Q02 « payé » / « rémunéré » (rang 9), Q11 « non-gage » / « certificat de situation administrative » (rang 6). Toutes viennent de l'écart entre le **vocabulaire de l'usager et celui de l'administration**.
- Piste (non appliquée) : un petit lexique de synonymes administratifs pour enrichir la question (*query expansion*). À ne régler **pas** sur ces 25 questions, sinon le score mesuré devient trompeur : il faudra un 2e jeu de questions, idéalement écrit par quelqu'un d'autre.

⚠️ Questions écrites par la personne qui a écrit le code, après lecture des fiches : scores optimistes.

## 7. Étape 2 : réponse citée (essais réels du 2026-12-07, fr_sp_001 et fr_sp_003)

Chaîne : recherche hybride (5 extraits) → gpt-oss-120b répond avec [n] après chaque phrase ou `HORS_DOCUMENT` → contrôles déterministes (une citation par phrase ; nombres, dates et liens présents dans les extraits cités, leur section ou la question) → juge qwen3.8-27b (réponse justifiée et appliquée à la situation de la personne) → 1 nouvel essai au plus, sinon « je n'ai pas pu vérifier » + les extraits.

Défauts trouvés en essayant, et corrigés :
| Défaut observé | Correction |
|---|---|
| « Mon fils de **2 ans** » a reçu la règle des enfants **de moins d'1 an** (5 jours au lieu de 3) ; le nombre 5 était bien dans l'extrait cité, aucun contrôle de nombres ne pouvait le voir | section de chaque extrait dans le prompt + consigne d'appliquer le bon cas + **juge** ; réponse obtenue ensuite : 3 jours, section « Autre cas » |
| « 2 ans » refusé (nombre venu de la question) ; « moins d'1 an » refusé (nombre venu du titre de section) | nombres de la question et de la section acceptés |
| Relance « Et si j'ai 3 enfants ? » cherchée seule | question précédente ajoutée si la relance fait moins de 8 mots |
| Déductions ajoutées (« vous pouvez donc… immédiatement », « vous devez vérifier… ») | consigne dans le prompt + citation obligatoire par phrase + juge |
| « Combien d'heures de nuit… » → `HORS_DOCUMENT` : les éléments de liste arrivaient sans leur phrase d'introduction | introduction de la liste jointe à l'extrait |

Hors document : « Quel est le montant de la prime de naissance ? » → « Je ne trouve pas cette information dans ce document. »
Temps observé : environ 0,5 à 2 s par question (génération + juge), hors chargement de l'index.
Limite vue : une réponse peut être juste mais incomplète (Q22 : l'information au médecin du travail est donnée, pas la suspension du contrat ni la garantie de rémunération). Aucune mesure chiffrée des réponses pour l'instant : environ 10 questions essayées à la main.

## 8. Onglet « Lire le document » (2026-12-08, `m3/reader.py`)

Rôle : donner la **version accessible du document entier**, pas seulement des réponses à des questions (personnes dyslexiques ou peu à l'aise à l'écrit, qui ne savent pas forcément quoi demander).
- Tout le document, dans l'ordre de lecture de M1, en titres (`#`, `##`), listes, tableaux et champs de formulaire ; en-têtes et pieds de page retirés ; image sans description signalée « (image sans description) » (`alt_text` n'est pas encore rempli par M1).
- Version simplifiée = texte de M2 pour les blocs VALIDATED, texte original sinon ; nombre de passages simplifiés affiché ; avertissement : **seul le document original fait foi**.
- Lecture à voix haute par le navigateur (`speechSynthesis`) : une section ou tout le document, pause, reprise, arrêt, vitesse de 0,6 à 1,4 ; texte lu sans adresses web ni barres de tableau, une pause après chaque élément ; découpé phrase par phrase (certains navigateurs coupent les énoncés longs).
- Non vérifié : rendu réel avec NVDA / VoiceOver, voix française disponible selon le système.
