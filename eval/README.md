# eval/ — évaluation de M1

```powershell
.\.venv\Scripts\python.exe eval\run_eval.py            # documents dev annotés -> outputs\eval\
```
`run_eval.py` compare les configurations `pymupdf` (référence sans IA), `docling` et `full`,
par route (natif / scan). Les documents `test` de `data/sources.csv` sont exclus sauf `--include-test`.

## Métriques (eval/m1/metrics.py)

Chaque métrique répond à une question sur la sortie DocJSON. Les 7 premières sont les principales.

| # | Question | Métrique | Colonne | Meilleur |
|---|---|---|---|---|
| 1 | Le texte est-il bien lu ? | **CER** (taux d'erreur caractère, distance de Levenshtein / longueur de référence, texte NFKC) ; WER (mots) | `cer_page`, `wer_page` | 0 |
| 2 | Les blocs sont-ils trouvés ? | **Rappel / précision des blocs** : un bloc prédit est apparié à un bloc de référence de la même page si IoU ≥ 0,5 (appariement glouton) | `block_recall`, `block_precision` | 1 |
| 3 | Les blocs ont-ils le bon type ? | **Taux de blocs mal typés** parmi les blocs appariés, et matrice de confusion | `type_error_rate`, `type_confusions` | 0 |
| 4 | Les tableaux sont-ils justes ? | **TEDS** (similarité d'arbres HTML, contenu + structure) ; TEDS-struct (structure seule) | `teds`, `teds_struct` | 1 |
| 5 | Les nombres et dates sont-ils extraits ? | **Rappel / précision / F1** des nombres (valeur + unité) et des dates (ISO) | `numbers_*`, `dates_*` | 1 |
| 6 | Un nombre faux passe-t-il inaperçu ? | nombres faux ; nombres faux marqués `low` par la double lecture | `numbers_wrong`, `numbers_low_and_wrong` | 0 faux non signalé |
| 7 | Est-ce utilisable ? | sorties valides selon le schéma (`valid` dans `runs.jsonl`) ; **secondes par page**, chargement des modèles exclu | `s_per_page` | 100 % ; le plus bas |
| 8 | L'ordre de lecture est-il bon ? | distance d'édition normalisée entre les ordres des blocs appariés | `order_distance` | 0 |
| 9 | Le texte de chaque bloc est-il juste ? | CER calculé bloc par bloc (blocs appariés) | `cer_blocks` | 0 |
| 10 | Les annotations sont-elles fiables ? | **kappa de Cohen** sur les types, entre deux annotateurs (`eval/m1/kappa.py`, 20 % des documents) | — | ≥ 0,8 |

Sans boîtes de référence (un scan évalué avec l'annotation de son document source, colonne `derive_de`),
seules les métriques 1, 5, 6 et 7 sont calculées.

Non calculé automatiquement : la corrélation entre `confidence` et CER des blocs (mesurée une fois à la main
sur les scans fictifs, voir README racine).

## Fichiers

| Fichier | Rôle |
|---|---|
| `ANNOTATION.md` | format et consignes d'annotation |
| `annotations/structure/<doc_id>.jsonl` | blocs de référence (`*.draft.jsonl` = brouillon à corriger, ignoré par l'évaluation) |
| `annotations/critical/<doc_id>.jsonl` | nombres et dates de référence |
| `make_synthetic.py` | document fictif + scans simulés avec vérité terrain exacte |
| `preannotate.py` | DocJSON -> brouillon d'annotation |
| `metrics.py`, `run_eval.py` | métriques et évaluation |
| `kappa.py`, `annotation_log.csv` | accord inter-annotateurs, temps d'annotation |
