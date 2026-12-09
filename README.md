# Assistant accessible pour les documents administratifs français

Projet GenAI & NLP en trois modules : **M1** compréhension du document (PDF → DocJSON), **M2** simplification contrôlée, **M3** assistant RAG accessible (voir `docs/CONCEPTION_M2.md` et `docs/CONCEPTION_M3.md`).

## Arborescence

Chaque module est un paquet Python indépendant. Le code utilisé par au moins deux modules est dans `core/`.
Toutes les commandes se lancent **depuis la racine du projet** avec `python -m` (aucune manipulation de `sys.path`).

```
├── README.md, requirements.txt, pytest.ini
├── core/                    code partagé (au moins 2 modules)
│   ├── paths.py             ROOT : racine du projet
│   ├── llm.py               client Groq (format OpenAI, urllib) : M2, M3
│   ├── verdict.py           modèle juge (M2_JUDGE_MODEL) + lecture de son verdict JSON : M2, M3
│   ├── facts.py             faits critiques (nombres, dates, liens, conditions, négations…) : M2, M3
│   ├── numbers_dates.py     nombres avec unité + dates : M1, M2
│   ├── validate.py          schéma DocJSON + règles sémantiques -> logs/validation_errors.jsonl : M1, M2
│   └── geometry.py          rotation des boîtes englobantes : M1, outils
├── m1/                      Module 1 — PDF/image -> DocJSON
│   ├── pipeline.py          orchestration ; 3 configurations : pymupdf | docling | full
│   ├── route.py             routage natif / scan
│   ├── extract_docling.py   Docling -> blocs DocJSON
│   ├── extract_pymupdf.py   référence « PyMuPDF seul » (heuristiques de police, find_tables)
│   ├── preprocess.py        redressement des scans
│   ├── ocr_second.py        seconde lecture OCR (rapidocr | rapidocr_latin | tesseract)
│   ├── postprocess.py       corrections R1–R7 (journalisées)
│   └── image_input.py       entrée image : JPG/PNG/TIFF -> PDF d'une page (route scan)
├── m2/                      Module 2 — simplification contrôlée
│   ├── simplify.py          boucle générer -> vérifier (3 essais) -> outputs/m2/<doc_id>.json
│   ├── verify.py            contrôles déterministes + appel du juge -> statut
│   ├── judge.py             juge LLM de fidélité
│   └── prompts/simplify_fr.txt
├── m3/                      Module 3 — assistant RAG accessible
│   ├── index.py             passages, BM25, plongements, fusion RRF
│   ├── answer.py            réponse citée + contrôles + juge
│   ├── reader.py            document entier (original / simplifié) pour la lecture
│   ├── voice.py             dictée (Whisper via Groq)
│   └── app.py               interface Gradio locale
├── tools/                   corpus et données de test (hors exécution des modules)
│   ├── collect.py           téléchargement du corpus depuis sources.csv
│   ├── make_scan.py         scan simulé (dégradation synthétique)
│   ├── make_jpg.py          JPG de test à partir d'une page de PDF (propre ou « scanné »)
│   └── make_synthetic.py    document FICTIF + vérité terrain (natif, scan facile, scan dégradé)
├── eval/
│   ├── m1/                  metrics.py, run_eval.py, preannotate.py, kappa.py, ANNOTATION.md, annotations/
│   ├── m2/                  eval_verifier.py + cas_verificateur.jsonl (37 cas)
│   └── m3/                  eval_search.py + questions.jsonl (25 questions)
├── schema/                  docjson.schema.json (draft 2020-12) + 2 exemples illustratifs
├── tests/                   core/, m1/, m2/, m3/ : 156 tests (153 rapides sans réseau ni modèle, + 3 « slow » avec Docling)
├── notebooks/               m1_etat_semaines_1_2.ipynb (visualisation) + build_notebook.py qui le génère
├── docs/                    CONCEPTION_M2.md, CONCEPTION_M3.md, architecture.html, report/ (rapport)
└── data/sources.csv         inventaire des 40 documents ; data/raw, data/scans, data/synthetic non versionnés
```

## Installation et commandes (Windows, Python 3.12)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt   # relancer si WinError 32 (fichier verrouillé)
$env:PYTHONUTF8 = "1"                                            # console cp1252 sinon
$env:GROQ_API_KEY = "..."                                        # M2 et M3 seulement ; jamais dans un fichier du projet
```

```bash
# M1
python -m m1.pipeline data/raw/fr_cerfa_001.pdf            # config "full" -> outputs/full/
python -m m1.pipeline data/raw/*.pdf --config docling      # ou pymupdf
# M2
python -m m2.simplify outputs/full/fr_sp_001.json --limit 8   # -> outputs/m2/fr_sp_001.json
# M3
python -m m3.app                                           # interface sur http://127.0.0.1:7860
# Outils et évaluation
python -m tools.collect                                    # télécharge les Cerfa et fiches manquants
python -m tools.make_synthetic                             # document fictif + références
python -m eval.m1.run_eval                                 # compare pymupdf / docling / full (dev seulement)
python -m eval.m1.preannotate outputs/full/fr_cerfa_002.json   # brouillon d'annotation
python -m eval.m2.eval_verifier [--juge]                   # vérificateur M2 sur les 37 cas
python -m eval.m3.eval_search                              # recherche M3 sur les 25 questions
# Tests
python -m pytest                 # tests rapides ;   python -m pytest -m slow   # tests Docling
```
`run_eval.py` **exclut les documents `test`** de `sources.csv` (corpus figé) ; `--include-test` seulement à la fin.

## M1 — Compréhension du document (PDF → DocJSON)

Module 1 du projet GenAI & NLP. Entrée : un PDF administratif français, natif ou scanné, ou une image (JPG, PNG, TIFF) traitée comme un scan.
Sortie : un fichier **DocJSON** validé par document, avec des blocs ordonnés, typés, localisés, et les nombres et dates extraits. Ce fichier est consommé par M2 (simplification) et M3 (recherche et export HTML accessible).
M1 est un **pipeline déterministe**, pas un agent. La seule boucle agentique du projet est dans M2.

### Architecture de M1

```
PDF ──► 1. routage (PyMuPDF : couche texte ? images pleine page ?)        m1/route.py
           │ native                               │ scan
           ▼                                      ▼
        2a. Docling (mise en page,          2b. redressement (300 dpi, sans contraste)  m1/preprocess.py
            ordre, tableaux)                    Docling + OCR RapidOCR (modèles PaddleOCR PP-OCRv6)
           │                                      │  seconde lecture OCR de la page          m1/ocr_second.py
           └──────────────┬───────────────────────┘
                          ▼
        3. blocs DocJSON (types, bbox origine haut-gauche, en-têtes/pieds inclus)  m1/extract_docling.py
        4. corrections R1–R7 (glyphes, listes, champs, en-têtes, titre…)           m1/postprocess.py
        5. nombres + dates (regex + dateparser) ; scan : double lecture -> low    core/numbers_dates.py
        6. boîtes ramenées dans le repère du scan d'origine ; validation + journal core/validate.py
                          ▼
              outputs/<config>/<doc_id>.json            (orchestration : m1/pipeline.py)
```

## Contrat DocJSON — à valider avec M2 et M3

Le schéma n'a pas changé depuis la v0.1. Mais **le contenu de certains champs a changé et touche M2 et M3** :

| # | Décision | Impact |
|---|---|---|
| 1 | `bbox` en points PDF, origine en haut à gauche, `[x0, y0, x1, y1]`. Pour un scan redressé en interne, les boîtes sont **ramenées dans le repère du scan d'origine** | M3 (surlignage) |
| 2 | `order` global 1..N. **Dans chaque page, les en-têtes viennent d'abord et les pieds de page en dernier** (ils sont désormais extraits). **`header` / `footer` = seulement un numéro de page ou un texte répété sur au moins la moitié des pages** (règle R5b) : M2 et M3 peuvent les ignorer sans perdre de contenu | M2, M3 |
| 3 | `confidence` : natif = score Docling de la page ; **scan = score de la page × accord entre les deux lectures du bloc** | M2 (prudence sur les blocs peu sûrs) |
| 4 | `numbers` : **seulement les nombres suivis d'une unité** (EUR, %, jour, semaine, mois, an, heure, m2, km, kg). Les années seules, les numéros d'article et les codes ne sont pas extraits. Nombres en lettres non gérés | M2, M3 |
| 5 | `numbers[].confidence = "low"` : nombre non confirmé par la seconde lecture (scan uniquement) | M2 : ne jamais reformuler un nombre « low » sans le signaler |
| 6 | `dates[].iso` : `AAAA-MM-JJ`, ou `AAAA-MM` pour « mars 2026 ». Une date sans année est ignorée | M2, M3 |
| 7 | **Texte modifié** : la case à cocher U+F063 devient « ☐ » ; les caractères de la zone privée Unicode et les caractères de contrôle sont supprimés ; **la puce est retirée du texte des `list_item`** (« 1. » est conservé) | M3 (`<li>`) |
| 8 | `table_html` obligatoire si `type=table` ; `alt_text` toujours `null` en sortie M1 ; `additionalProperties: false` | M3 |
| 9 | Étiquettes Docling `caption`, `footnote`, `formula` → `paragraph` (perte d'information) | M3 |
| 10 | **Entrée image (JPG/PNG/TIFF)** : `route = "scan"` ; `bbox` en points d'une page de taille pixels × 72 / dpi (dpi lu dans l'image, 300 par défaut, écrit dans `runs.jsonl` : `image_dpi`). Pour surligner sur l'image : px = pts × dpi / 72 | M3 (surlignage) |

## Décisions prises par la mesure

Toutes ces mesures portent sur le **document fictif** (`tools/make_synthetic.py`) et ses deux scans simulés. Mes règles ont été écrites en connaissant ce document : ces chiffres sont **optimistes**, et ils servent de tests de non-régression, pas d'évaluation. Il n'y a qu'un document par condition.

| Question | Variantes mesurées | Décision |
|---|---|---|
| Contraste dans le redressement ? | scan dégradé : TEDS 0,41 avec contraste, 0,90 sans | **pas de contraste** |
| Résolution du redressement ? | scan dégradé : CER page 0,32 à 200 dpi, 0,24 à 300 dpi | **300 dpi** |
| Redresser ou non ? | scan dégradé : CER 0,26 → 0,24, TEDS 0,64 → 0,73, rappel des blocs 0,42 → 0,84 | **redresser** |
| Second lecteur pour la double lecture ? | scan dégradé, 7 nombres justes : `rapidocr` = 1 fausse alerte ; `rapidocr_latin` = 7 fausses alertes sur 7 | **`rapidocr`** (2e passage à 300 dpi) |
| Docling perdait en-têtes et pieds de page | `iterate_items()` ne lit que `ContentLayer.BODY` par défaut (lu dans le code de docling-core) | inclure `FURNITURE` |
| Du contenu étiqueté pied de page par Docling (audit du 2026-12-07) | 7 documents de dev : 7 blocs de contenu typés `header`/`footer` (avis CNIL, note [2], « À savoir », « Attention » ×2, « Service en ligne », une condition « uniquement si elle a donné son accord ») ; après R5b : 0, et seuls les numéros de page et textes courants restent ; document fictif : métriques inchangées (sur le scan dégradé, un numéro de page illisible « 1≈m=22. » devient `paragraph`) | **R5b** : ni numéro de page ni texte courant → `paragraph` |

Limite connue : **aucun nombre faux ne subsiste sur ces scans**. Que la double lecture attrape une vraie erreur n'est donc pas démontré ; c'est à vérifier sur de vrais scans annotés.

**`confidence` des blocs de scan** : sur les 31 blocs de texte appariés des deux scans fictifs, la corrélation de Spearman entre la confiance et le CER du bloc vaut −0,90. Les 5 blocs sous 0,8 ont un CER moyen de 0,23, contre 0,019 pour les 26 autres. Pour un tableau, le balisage markdown de Docling (`|`, `---`) est retiré avant la comparaison ; sans cela, la confiance des tableaux était toujours basse (0,42 sur le scan facile). Une confiance de 0 signifie que la seconde lecture n'a trouvé aucun texte dans le bloc.
→ Suggestion pour M2 : considérer comme incertain tout bloc de scan dont la confiance est sous 0,8.

## Résultats sur le document fictif (`python -m eval.m1.run_eval`, 2026-12-03, CPU)

| Config | Route | CER page | Blocs mal typés | Ordre (dist.) | TEDS | Nombres (rappel) | Dates (rappel) | s/page |
|---|---|---|---|---|---|---|---|---|
| pymupdf | natif | 0,037 | 38,9 % | 0 | 1,0 | 1,0 | 1,0 | 0,24 |
| docling | natif | 0,002 | 5,3 % | 0 | 1,0 | 1,0 | 1,0 | 1,76 |
| full | natif | 0,002 | 0 % | 0 | 1,0 | 1,0 | 1,0 | 1,64 |
| pymupdf | scan (×2) | 1,0 (pas d'OCR) | — | — | 0 | 0 | 0 | 0 |
| docling | scan (×2) | 0,135 | 0 % | 0 | 0,82 | 0,85 | 0,67 | 4,38 |
| full | scan (×2) | 0,120 | 0 % | 0 | 0,86 | 0,85 | 0,67 | 11,41 |

Les temps excluent le chargement des modèles (`model_load_s` dans `runs.jsonl`). Sur les vrais documents de dev, Docling prend 1,3 à 1,4 s par page en natif.

## Limites connues (observées sur les documents de dev, non mesurées faute d'annotation)

- **Cerfa** : les libellés de champs sans « : » ni « ____ » (« (A) Numéro d'immatriculation ») restent en `paragraph`.
- **Ordre de lecture** : erreurs entre colonnes sur le Cerfa, plus nombreuses sur le scan. Aucune correction n'est faite.
- **Scan du Cerfa** : aucun titre n'est désigné (écart de hauteur de ligne sous le seuil). C'est voulu : un titre manquant vaut mieux qu'un titre faux.
- **Règle R4 (« : »)** : dans un formulaire, une consigne courte terminée par « : » devient `form_field`.
- **Tesseract** : non installé. Son adaptateur est écrit (`ocr_second.py`) mais **n'a jamais été exécuté**.
- **Figures** : seules celles que Docling détecte sont extraites ; `alt_text` reste `null`.

## Outils et licences (lues dans les métadonnées des paquets installés)

- **PyMuPDF 2.2 : AGPL-3.0** ou licence commerciale Artifex.
- Docling 2.154.0 et docling-core 2.108.0 : MIT. RapidOCR 3.10.0 : Apache-2.0, il embarque les modèles **PaddleOCR PP-OCRv6** en ONNX (on utilise donc PaddleOCR sans PaddlePaddle). onnxruntime : MIT.
- jsonschema : MIT. dateparser : BSD-3-Clause. rapidfuzz : MIT. apted : MIT. lxml : BSD-3-Clause. pytesseract : Apache-2.0.
- Modèles Docling téléchargés depuis Hugging Face (`docling-project/docling-layout-heron`, `docling-project/docling-models`) : **licence à vérifier**.
- Arial (police Windows) sert à générer le document fictif. Les PDF générés ne sont pas versionnés.

## Corpus

Voir `data/sources.csv` : licence Ouverte v2.0 pour les fiches Service-Public
([jeu de données data.gouv.fr](https://www.data.gouv.fr/datasets/53699fe5a3a729239d206232)), avec l'attribution « Service-Public.gouv.fr / DILA ». La licence des Cerfa et du JORF est **à vérifier**.
Règles : formulaires vierges uniquement ; PDF non republiés ; un scan suit le découpage dev/test de son document source.
Avant de versionner le notebook, videz ses sorties (il contient des images des pages) :
`python -m nbconvert --clear-output --inplace notebooks/*.ipynb`.
