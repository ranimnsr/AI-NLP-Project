# Format d'annotation — M1

Deux fichiers JSONL par document, liés par `doc_id` (et `block_id` pour la structure).
Coordonnées : points PDF, origine en haut à gauche, `[x0, y0, x1, y1]` (comme DocJSON).

## Couche structure — `eval/m1/annotations/structure/<doc_id>.jsonl`

Une ligne = un bloc, dans l'ordre de lecture.

```json
{"doc_id": "fr_cerfa_002", "block_id": "p1_b01", "page": 1, "order": 1,
 "label": "Section-header", "bbox": [72, 60, 523, 92], "text": "…", "table_html": null}
```

| Champ | Règle |
|---|---|
| `label` | Taxonomie DocLayNet (11 étiquettes) + `Form-field` (extension pour les formulaires) |
| `order` | 1..N sur tout le document ; en-têtes de page en premier, pieds de page en dernier, page par page |
| `text` | Texte exact tel qu'imprimé (sans corriger les fautes). Vide pour `Picture`. Pour `List-item` : **sans la puce** (•, –, ▪), mais avec le numéro s'il y en a un (« 1. », « a) ») — même convention que le pipeline, la puce étant restituée par `<li>` dans M3 |
| `table_html` | Obligatoire pour `Table` : `<table>` avec `<tr>`, `<th>`/`<td>`, `colspan`/`rowspan` si fusion |

Correspondance avec les types DocJSON :

| DocLayNet | DocJSON | | DocLayNet | DocJSON |
|---|---|---|---|---|
| Title | title | | Picture | figure |
| Section-header | section_header | | Page-header | header |
| Text | paragraph | | Page-footer | footer |
| List-item | list_item | | Caption | paragraph |
| Table | table | | Footnote | paragraph |
| Form-field | form_field | | Formula | paragraph |

Consignes de découpage :
- un paragraphe = un bloc, même sur plusieurs lignes ; un élément de liste = un bloc ;
- un champ de formulaire = son libellé + la zone à remplir (un bloc) ; une case à cocher + son libellé = un bloc ;
- le texte à l'intérieur d'un schéma fait partie du bloc `Picture` (pas de bloc séparé).

## Couche éléments critiques (nombres et dates) — `eval/m1/annotations/critical/<doc_id>.jsonl`

Annotée à l'échelle du document (pas du bloc), selon la même politique que l'extracteur
(nombres avec unité seulement, dates avec année) :

```json
{"doc_id": "fr_cerfa_002", "kind": "number", "raw": "150 euros", "value": 150, "unit": "EUR"}
{"doc_id": "fr_cerfa_002", "kind": "date", "raw": "1er mars 2026", "iso": "2026-03-01"}
```

## Scans

Un scan a ses propres fichiers (ses boîtes diffèrent de l'original). S'il n'en a pas, l'évaluation
réutilise les annotations du document source (colonne `derive_de` de `sources.csv`) pour le texte,
les nombres et les dates, mais **pas** pour les boîtes (métriques de boîtes non calculées).

## Protocole

1. Pré-annotation : `python -m eval.m1.preannotate outputs/full/<doc_id>.json` produit un brouillon à corriger
   (risque d'ancrage : relire chaque bloc, ne pas valider en bloc).
2. Annoter d'abord les 10 documents de dev en notant le temps passé (colonne `minutes` de `eval/m1/annotation_log.csv`).
3. Double annotation de 20 % des documents (`eval/m1/annotations/structure_b/`) → kappa de Cohen sur les étiquettes
   des blocs appariés : `python -m eval.m1.kappa`.
