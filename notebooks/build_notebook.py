"""Génère notebooks/m1_etat_semaines_1_2.ipynb (format nbformat 4, sans dépendance)."""
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
cells = []


def md(s):
    cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")})


def code(s):
    cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": s.strip("\n")})


md(r"""
# M1 — État du module (PDF → DocJSON)

Ce notebook montre ce que fait M1. Tous les chiffres sont **calculés dans les cellules**, à partir des fichiers du dépôt :

1. Corpus (`data/sources.csv`)
2. Contrat DocJSON et validateur
3. Routage natif / scan
4. Scan simulé
5. Sorties du pipeline complet (config `full`)
6. Blocs superposés aux pages
7. Ordre de lecture
8. Natif vs scan sur le même document
9. Corrections appliquées et temps d'exécution
10. Évaluation sur le document fictif (références exactes)
11. Double lecture des nombres
12. Tests
13. Ce qui reste à faire

> Le corpus réel n'est pas encore annoté. Les métriques de la section 10 portent donc sur un **document fictif** que j'ai généré (`eval/make_synthetic.py`). Les règles ont été écrites en le connaissant : ces scores sont optimistes.
""")

code(r"""
import sys, json, re, copy, difflib, subprocess
from pathlib import Path
from collections import Counter

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import pymupdf

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
from validate import validate_doc, validate_file
from route import route_pdf, THRESHOLDS

pd.set_option("display.max_colwidth", 90)
pd.set_option("display.max_rows", 60)

PDFS = {
    "fr_cerfa_001": ROOT / "data/raw/fr_cerfa_001.pdf",
    "fr_sp_001": ROOT / "data/raw/fr_sp_001.pdf",
    "fr_scan_001": ROOT / "data/scans/fr_scan_001.pdf",
    "fr_synth_001": ROOT / "data/synthetic/fr_synth_001.pdf",
    "fr_synth_scan_001": ROOT / "data/synthetic/fr_synth_scan_001.pdf",
    "fr_synth_scan_002": ROOT / "data/synthetic/fr_synth_scan_002.pdf",
}
PDFS = {k: v for k, v in PDFS.items() if v.exists()}
def load_outputs(config):
    return {p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((ROOT / "outputs" / config).glob("*.json")) if p.stem in PDFS}
DOCJSON = load_outputs("full")          # pipeline complet (Docling + corrections)
DOCJSON_RAW = load_outputs("docling")   # Docling seul, pour comparaison

TYPE_COLORS = {
    "title": "#d62728", "section_header": "#ff7f0e", "paragraph": "#1f77b4",
    "list_item": "#17becf", "table": "#2ca02c", "figure": "#9467bd",
    "form_field": "#e377c2", "header": "#8c564b", "footer": "#7f7f7f",
}
print("Racine :", ROOT)
print("PDF disponibles :", list(PDFS))
print("DocJSON disponibles :", list(DOCJSON))
""")

# ---------------------------------------------------------------- 1. corpus
md(r"""
## 1. Corpus — `data/sources.csv`

Prévu : 40 documents (14 Cerfa, 12 fiches Service-Public, 8 JORF, 6 scans), dont 10 en dev et 30 en test.
« Collecté » = le hash SHA-256 est renseigné, donc le fichier est téléchargé (ou fabriqué, pour un scan).
""")
code(r"""
src = pd.read_csv(ROOT / "data/sources.csv", dtype=str, keep_default_na=False)
src["collecte"] = src["sha256"] != ""
print(f"{len(src)} documents listés, {src['collecte'].sum()} collectés")
display(pd.crosstab(src["categorie"], src["split"], margins=True, margins_name="total"))
""")
code(r"""
fig, axes = plt.subplots(1, 2, figsize=(12, 3.5))
ct = pd.crosstab(src["categorie"], src["collecte"]).reindex(columns=[True, False], fill_value=0)
ct.columns = ["collecté", "à collecter"]
ct.plot.barh(stacked=True, ax=axes[0], color=["#2ca02c", "#d9d9d9"])
axes[0].set_title("Collecte par catégorie"); axes[0].set_xlabel("documents")
src["licence"].value_counts().plot.barh(ax=axes[1], color="#1f77b4")
axes[1].set_title("Statut de licence"); axes[1].set_xlabel("documents")
plt.tight_layout(); plt.show()
""")
code(r"""
display(src.loc[src["collecte"], ["doc_id", "titre", "licence", "split", "derive_de"]])
""")

# ---------------------------------------------------------------- 2. contrat
md(r"""
## 2. Contrat DocJSON et validateur

Le schéma est `schema/docjson.schema.json` (JSON Schema draft 2020-12). `src/validate.py` ajoute les règles qu'un schéma ne sait pas exprimer : `block_id` unique, `order` = 1..N, page cohérente, bbox ordonnée, `alt_text` nul en sortie M1.
""")
code(r"""
schema = json.loads((ROOT / "schema/docjson.schema.json").read_text(encoding="utf-8"))
blk = schema["$defs"]["block"]
def _t(v):
    if "enum" in v: return "enum: " + " | ".join(map(str, v["enum"]))
    if "const" in v: return f"const: {v['const']}"
    if "$ref" in v: return v["$ref"]
    if v.get("type") == "array" and "items" in v: return f"array of {v['items'].get('$ref', v['items'])}"
    return str(v.get("type"))
display(pd.DataFrame([{"champ du bloc": k, "type": _t(v), "obligatoire": k in blk["required"]}
                      for k, v in blk["properties"].items()]))
""")
code(r"""
for ex in sorted((ROOT / "schema/examples").glob("*.json")):
    errs = validate_file(ex)
    print(f"{ex.name:32} -> {'VALIDE' if not errs else errs}")
""")
md("Démonstration : on casse volontairement l'exemple natif pour montrer les erreurs détectées.")
code(r"""
base = json.loads((ROOT / "schema/examples/example_native_cerfa.json").read_text(encoding="utf-8"))
cas = {
    "type inconnu":              lambda d: d["blocks"][0].update(type="caption"),
    "table sans HTML":           lambda d: next(b for b in d["blocks"] if b["type"] == "table").update(table_html=None),
    "date non ISO":              lambda d: d["blocks"][2]["dates"][0].update(iso="01/03/2026"),
    "order non contigu":         lambda d: d["blocks"][1].update(order=7),
    "block_id d'une autre page": lambda d: d["blocks"][0].update(block_id="p2_b01"),
    "bbox inversée":             lambda d: d["blocks"][0].update(bbox=[200, 20, 36, 48]),
}
rows = []
for nom, casser in cas.items():
    d = copy.deepcopy(base); casser(d)
    for e in validate_doc(d)[:2]:
        rows.append({"cas": nom, "règle": e["rule"], "chemin": e["path"], "message": e["message"][:80]})
display(pd.DataFrame(rows))
""")

# ---------------------------------------------------------------- 3. routage
md(r"""
## 3. Routage natif / scan (`src/route.py`)

Mesures prises sur chaque page :
- nombre de caractères extractibles ;
- part de caractères illisibles ;
- part de la page couverte par des images.

La règle de décision est décrite dans l'en-tête de `src/route.py`. Les seuils ne sont pas encore calibrés sur le corpus de dev.
""")
code(r"""
print("Seuils :", THRESHOLDS)
rows, routes = [], {}
for doc_id, p in PDFS.items():
    r = route_pdf(p); routes[doc_id] = r
    for i in r.page_info:
        rows.append({"doc_id": doc_id, "page": i.page, "caractères": i.n_chars,
                     "illisibles": i.bad_char_ratio, "couverture image": i.image_cover,
                     "décision page": i.decision, "route doc": r.route, "ms (doc)": round(r.seconds * 1000, 1)})
df_route = pd.DataFrame(rows)
display(df_route)
""")
code(r"""
lab = df_route["doc_id"] + " p" + df_route["page"].astype(str)
col = df_route["route doc"].map({"native": "#1f77b4", "scan": "#d62728"})
fig, axes = plt.subplots(1, 2, figsize=(12, 3.5))
axes[0].barh(lab, df_route["caractères"], color=col)
axes[0].axvline(THRESHOLDS["min_chars"], ls="--", c="k", lw=1, label=f"min_chars = {THRESHOLDS['min_chars']}")
axes[0].set_title("Caractères extractibles par page"); axes[0].legend()
axes[1].barh(lab, df_route["couverture image"], color=col)
axes[1].axvline(THRESHOLDS["image_cover_scan"], ls="--", c="k", lw=1, label=f"image_cover_scan = {THRESHOLDS['image_cover_scan']}")
axes[1].set_xlim(0, 1.05); axes[1].set_title("Part de la page couverte par des images"); axes[1].legend()
for ax in axes: ax.invert_yaxis()
fig.legend(handles=[mpatches.Patch(color="#1f77b4", label="route native"),
                    mpatches.Patch(color="#d62728", label="route scan")], loc="lower center", ncol=2)
plt.tight_layout(rect=(0, 0.08, 1, 1)); plt.show()
""")

# ---------------------------------------------------------------- 4. scan simulé
md(r"""
## 4. Scan simulé (`src/make_scan.py`)

Page 1 du Cerfa natif à côté de son scan simulé : niveaux de gris, rotation de 1,2°, flou, bruit, compression JPEG. Le PDF scanné ne contient que des images, sans couche texte.
""")
code(r"""
def render(path, page_no=1, dpi=80, clip=None):
    with pymupdf.open(path) as d:
        pix = d[page_no - 1].get_pixmap(dpi=dpi, clip=clip)
        return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)

if {"fr_cerfa_001", "fr_scan_001"} <= PDFS.keys():
    zoom = pymupdf.Rect(30, 120, 330, 300)  # zone en points PDF
    fig, axes = plt.subplots(1, 4, figsize=(16, 6), gridspec_kw={"width_ratios": [1, 1, 1.1, 1.1]})
    for ax, (t, img) in zip(axes, [
        ("Natif p1", render(PDFS["fr_cerfa_001"])), ("Scan simulé p1", render(PDFS["fr_scan_001"])),
        ("Natif (zoom)", render(PDFS["fr_cerfa_001"], dpi=200, clip=zoom)),
        ("Scan simulé (zoom)", render(PDFS["fr_scan_001"], dpi=200, clip=zoom))]):
        ax.imshow(img, cmap="gray"); ax.set_title(t); ax.axis("off")
    plt.tight_layout(); plt.show()
""")

# ---------------------------------------------------------------- 5. sorties docling
md(r"""
## 5. Sorties du pipeline complet (`outputs/full/`)

Ces fichiers sont produits par `python src/pipeline.py <pdf> --config full`. La cellule optionnelle ci-dessous les régénère (≈ 2 min sur CPU).
""")
code(r"""
REGENERER = False  # passer à True pour relancer le pipeline
if REGENERER:
    for config in ["pymupdf", "docling", "full"]:
        cmd = [sys.executable, str(ROOT / "src/pipeline.py"), *map(str, PDFS.values()), "--config", config]
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             env={**__import__("os").environ, "PYTHONUTF8": "1"})
        print(out.stdout[-1500:])
    subprocess.run([sys.executable, str(ROOT / "eval/run_eval.py")], cwd=ROOT)
    DOCJSON, DOCJSON_RAW = load_outputs("full"), load_outputs("docling")
""")
code(r"""
rows = []
for doc_id, d in DOCJSON.items():
    errs = validate_doc(d)
    rows.append({"doc_id": doc_id, "route": d["route"], "pages": d["pages"], "blocs": len(d["blocks"]),
                 "blocs/page": round(len(d["blocks"]) / d["pages"], 1),
                 "valide": not errs, "erreurs": len(errs),
                 "nombres extraits": sum(len(b["numbers"]) for b in d["blocks"]),
                 "dates extraites": sum(len(b["dates"]) for b in d["blocks"])})
display(pd.DataFrame(rows))
""")
code(r"""
types = list(TYPE_COLORS)
cnt = pd.DataFrame({k: Counter(b["type"] for b in d["blocks"]) for k, d in DOCJSON.items()}).T
cnt = cnt.reindex(columns=types, fill_value=0).fillna(0).astype(int)
display(cnt)
ax = cnt.plot.barh(stacked=True, figsize=(12, 3), color=[TYPE_COLORS[t] for t in types])
ax.set_title("Types de blocs par document"); ax.set_xlabel("blocs"); ax.invert_yaxis()
ax.legend(ncol=5, bbox_to_anchor=(0.5, -0.35), loc="upper center"); plt.show()
absents = [t for t in types if cnt[t].sum() == 0]
print("Types du contrat jamais produits sur ces documents :", absents)
""")
code(r"""
def blocs_df(doc_id, n=25):
    d = DOCJSON[doc_id]
    return pd.DataFrame([{"order": b["order"], "block_id": b["block_id"], "type": b["type"],
                          "conf": b["confidence"], "source": b["source"],
                          "texte": b["text"].replace("\n", " ")[:90]} for b in d["blocks"]]).head(n)

for doc_id in DOCJSON:
    print(f"\n=== {doc_id} (25 premiers blocs)")
    display(blocs_df(doc_id))
""")

# ---------------------------------------------------------------- 6. overlay
md(r"""
## 6. Blocs superposés aux pages

Chaque cadre est une `bbox` du DocJSON (points PDF, origine en haut à gauche), colorée selon son `type`. Le numéro affiché est l'`order`. Si les cadres tombent bien sur le contenu, la conversion des coordonnées Docling est correcte.
""")
code(r"""
def show_page(doc_id, page_no=1, ax=None, dpi=72, numeros=True):
    d = DOCJSON[doc_id]; s = dpi / 72
    img = render(PDFS[doc_id], page_no, dpi=dpi)
    ax = ax or plt.gca()
    ax.imshow(img, cmap="gray")
    for b in d["blocks"]:
        if b["page"] != page_no: continue
        x0, y0, x1, y1 = (v * s for v in b["bbox"])
        c = TYPE_COLORS[b["type"]]
        ax.add_patch(mpatches.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=True, alpha=0.15, color=c))
        ax.add_patch(mpatches.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, lw=1.2, ec=c))
        if numeros:
            ax.text(x0, y0, str(b["order"]), fontsize=6, color="white", va="bottom",
                    bbox=dict(boxstyle="square,pad=0.1", fc=c, ec="none"))
    ax.set_title(f"{doc_id} — page {page_no}"); ax.axis("off")
    return ax

LEGENDE = [mpatches.Patch(color=c, label=t) for t, c in TYPE_COLORS.items()]
docs = list(DOCJSON)
for k in range(0, len(docs), 3):  # page 1 de chaque document, 3 par ligne
    row = docs[k:k + 3]
    fig, axes = plt.subplots(1, 3, figsize=(19, 9))
    for ax in np.atleast_1d(axes)[len(row):]:
        ax.axis("off")
    for doc_id, ax in zip(row, np.atleast_1d(axes)):
        show_page(doc_id, 1, ax=ax)
    fig.legend(handles=LEGENDE, loc="lower center", ncol=9)
    plt.tight_layout(rect=(0, 0.04, 1, 1)); plt.show()
""")

# ---------------------------------------------------------------- 7. ordre
md(r"""
## 7. Ordre de lecture

Les flèches relient les centres des blocs dans l'ordre `order`, du bleu (début) au jaune (fin). Un aller-retour entre colonnes signale une erreur probable d'ordre de lecture. Ce n'est qu'une inspection visuelle : la vraie mesure (distance d'édition) demande une référence annotée.
""")
code(r"""
def show_order(doc_id, page_no=1, ax=None, dpi=72):
    d = DOCJSON[doc_id]; s = dpi / 72
    ax = ax or plt.gca()
    ax.imshow(render(PDFS[doc_id], page_no, dpi=dpi), cmap="gray", alpha=0.45)
    bl = [b for b in d["blocks"] if b["page"] == page_no]
    pts = np.array([((b["bbox"][0] + b["bbox"][2]) / 2 * s, (b["bbox"][1] + b["bbox"][3]) / 2 * s) for b in bl])
    cmap = plt.get_cmap("viridis")
    for i in range(len(pts) - 1):
        ax.annotate("", xy=pts[i + 1], xytext=pts[i],
                    arrowprops=dict(arrowstyle="->", color=cmap(i / max(len(pts) - 2, 1)), lw=1.1))
    ax.scatter(pts[:, 0], pts[:, 1], c=np.arange(len(pts)), cmap=cmap, s=12, zorder=3)
    ax.set_title(f"{doc_id} — page {page_no} ({len(bl)} blocs)"); ax.axis("off")

pairs = [k for k in ["fr_cerfa_001", "fr_scan_001", "fr_sp_001"] if k in DOCJSON]
fig, axes = plt.subplots(1, len(pairs), figsize=(6.5 * len(pairs), 9))
for k, ax in zip(pairs, np.atleast_1d(axes)):
    show_order(k, 1, ax=ax)
plt.tight_layout(); plt.show()
""")
code(r"""
# Indicateur simple, calculé : nombre de « remontées » (le bloc suivant commence plus haut que le
# précédent de plus de 20 pt). Ce n'est PAS une métrique d'évaluation : une remontée peut être
# légitime (passage à la colonne de droite).
def remontees(doc_id, seuil=20):
    out = {}
    for p in range(1, DOCJSON[doc_id]["pages"] + 1):
        ys = [b["bbox"][1] for b in DOCJSON[doc_id]["blocks"] if b["page"] == p]
        out[p] = sum(1 for a, b in zip(ys, ys[1:]) if b < a - seuil)
    return out
display(pd.DataFrame({k: remontees(k) for k in DOCJSON}).rename_axis("page"))
""")

# ---------------------------------------------------------------- 8. natif vs scan
md(r"""
## 8. Natif vs scan sur le même document (Cerfa 15776)

Le scan simulé est fabriqué à partir du Cerfa natif. On peut donc comparer les deux extractions. **La pseudo-référence est l'extraction native**, pas une annotation humaine : les chiffres ci-dessous donnent une tendance, ils ne remplacent pas le CER ou le WER officiels.
""")
code(r"""
def norm(t):
    return re.sub(r"\s+", " ", t).strip().lower()

def texte_page(doc_id, p):
    return norm(" ".join(b["text"] for b in DOCJSON[doc_id]["blocks"] if b["page"] == p and b["type"] != "table"))

if {"fr_cerfa_001", "fr_scan_001"} <= DOCJSON.keys():
    rows = []
    for p in range(1, DOCJSON["fr_cerfa_001"]["pages"] + 1):
        ref, hyp = texte_page("fr_cerfa_001", p), texte_page("fr_scan_001", p)
        sm = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
        mots_ref, mots_hyp = Counter(ref.split()), Counter(hyp.split())
        rappel_mots = sum((mots_ref & mots_hyp).values()) / max(sum(mots_ref.values()), 1)
        rows.append({"page": p, "caractères natif": len(ref), "caractères scan": len(hyp),
                     "similarité caractères (difflib)": round(sm.ratio(), 3),
                     "mots natifs retrouvés dans le scan": round(rappel_mots, 3)})
    display(pd.DataFrame(rows))
    comp = cnt.loc[["fr_cerfa_001", "fr_scan_001"]].T
    comp = comp[comp.sum(axis=1) > 0]
    ax = comp.plot.bar(figsize=(9, 3.5), color=["#1f77b4", "#d62728"])
    ax.set_title("Types de blocs : natif vs scan (même document)"); ax.set_ylabel("blocs"); plt.xticks(rotation=0); plt.show()
""")
code(r"""
# Exemples de différences de texte au niveau des mots (page 1), pour juger les erreurs OCR à l'œil
if {"fr_cerfa_001", "fr_scan_001"} <= DOCJSON.keys():
    a, b = texte_page("fr_cerfa_001", 1).split(), texte_page("fr_scan_001", 1).split()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    diffs = [(" ".join(a[i1:i2]), " ".join(b[j1:j2])) for op, i1, i2, j1, j2 in sm.get_opcodes()
             if op == "replace" and (i2 - i1) <= 3 and (j2 - j1) <= 3]
    display(pd.DataFrame(diffs[:20], columns=["natif", "scan (OCR)"]))
""")

# ---------------------------------------------------------------- 9. temps
md(r"""
## 9. Corrections appliquées et temps d'exécution

Chaque exécution ajoute une ligne à `outputs/<config>/runs.jsonl`. Le temps par page **exclut le chargement des modèles** (colonne `model_load_s`).
""")
code(r"""
def runs(config):
    p = ROOT / "outputs" / config / "runs.jsonl"
    if not p.exists():
        return pd.DataFrame()
    df = pd.DataFrame([json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()])
    return df.drop_duplicates("doc_id", keep="last")

R = pd.concat([runs(c) for c in ["pymupdf", "docling", "full"]], ignore_index=True)
R = R[R["doc_id"].isin(PDFS)]
display(R.pivot(index="doc_id", columns="config", values="s_per_page").rename_axis(None, axis=1)
        .style.format("{:.2f}").set_caption("secondes par page (CPU, hors chargement des modèles)"))
full_runs = R[R["config"] == "full"].set_index("doc_id")
display(pd.DataFrame(list(full_runs["corrections"].fillna({}).values), index=full_runs.index).fillna(0).astype(int)
        .style.set_caption("Nombre de corrections par règle (config full)"))
display(full_runs[["deskew_angles", "numbers_double_read", "model_load_s"]] if "deskew_angles" in full_runs else full_runs)
""")
code(r"""
# Effet des corrections sur les types : Docling seul vs pipeline complet
rows = {}
for k in DOCJSON:
    if k in DOCJSON_RAW:
        rows[(k, "docling")] = Counter(b["type"] for b in DOCJSON_RAW[k]["blocks"])
        rows[(k, "full")] = Counter(b["type"] for b in DOCJSON[k]["blocks"])
display(pd.DataFrame(rows).T.reindex(columns=list(TYPE_COLORS)).fillna(0).astype(int))
""")

# ---------------------------------------------------------------- 10. évaluation
md(r"""
## 10. Évaluation sur le document fictif

`eval/make_synthetic.py` génère un document **fictif**, comme dans l'exemple de l'énoncé : titre, paragraphes, tableau des conditions d'attribution, date limite, schéma, liste, en-têtes et pieds de page. Il en produit trois versions : natif, scan facile et scan dégradé, avec une vérité terrain exacte. `eval/run_eval.py` compare les trois configurations :
- `pymupdf` : PyMuPDF seul ;
- `docling` : Docling seul ;
- `full` : Docling + corrections.

Métriques (voir `eval/metrics.py`) :
- CER/WER sur le texte de chaque page lu dans l'ordre ;
- blocs mal typés, parmi ceux appariés par IoU ≥ 0,5 ;
- distance d'ordre de lecture ;
- TEDS (tableaux) ;
- rappel des nombres et des dates.
""")
code(r"""
summ = ROOT / "outputs/eval/summary.csv"
if summ.exists():
    S = pd.read_csv(summ)
    cols = ["config", "route", "docs", "cer_page", "wer_page", "type_error_rate", "order_distance", "teds",
            "block_recall", "numbers_recall", "numbers_precision", "dates_recall", "s_per_page"]
    display(S[cols])
    fig, axes = plt.subplots(1, 4, figsize=(18, 3.6))
    for ax, (m, t) in zip(axes, [("cer_page", "CER page (↓)"), ("type_error_rate", "blocs mal typés (↓)"),
                                 ("teds", "TEDS tableaux (↑)"), ("numbers_recall", "rappel nombres (↑)")]):
        p = S.pivot(index="config", columns="route", values=m).reindex(["pymupdf", "docling", "full"])
        p.plot.bar(ax=ax, color=["#1f77b4", "#d62728"], rot=0, legend=ax is axes[0]); ax.set_title(t)
    plt.tight_layout(); plt.show()
else:
    print("Lancer d'abord : python eval/run_eval.py")
""")
code(r"""
# Détail par document (config full)
mf = ROOT / "outputs/eval/metrics_full.csv"
if mf.exists():
    display(pd.read_csv(mf)[["doc_id", "route", "n_ref", "n_pred", "block_recall", "cer_page", "cer_blocks",
                             "type_error_rate", "order_distance", "teds", "numbers_recall", "dates_recall",
                             "type_confusions"]])
""")
code(r"""
# Référence (pointillés noirs) et prédiction (couleur par type) sur le scan dégradé
sys.path.insert(0, str(ROOT / "eval"))
from run_eval import load_jsonl
from metrics import LABEL_TO_TYPE
sid = "fr_synth_scan_002"
refp = ROOT / f"eval/annotations/structure/{sid}.jsonl"
if sid in DOCJSON and refp.exists():
    ref = load_jsonl(refp)
    fig, axes = plt.subplots(1, 2, figsize=(14, 9))
    for p, ax in zip([1, 2], axes):
        show_page(sid, p, ax=ax, numeros=False)
        for r in ref:
            if r["page"] == p:
                x0, y0, x1, y1 = r["bbox"]
                ax.add_patch(mpatches.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ls="--", lw=1, ec="black"))
    fig.suptitle("Scan dégradé : référence (pointillés) vs prédiction (couleur)"); plt.tight_layout(); plt.show()
""")

# ---------------------------------------------------------------- 11. double lecture
md(r"""
## 11. Double lecture des nombres (scans)

Sur un scan, chaque page est relue par un second passage OCR (RapidOCR à 300 dpi). Un nombre que la seconde lecture ne retrouve pas dans le même bloc est marqué `confidence: "low"`. Le tableau compare chaque nombre extrait à la référence.
""")
code(r"""
from numbers_dates import number_key
if sid in DOCJSON:
    crit = load_jsonl(ROOT / f"eval/annotations/critical/{sid}.jsonl")
    ref_keys = Counter((round(float(c["value"]), 4), c["unit"]) for c in crit if c["kind"] == "number")
    rows = []
    for b in DOCJSON[sid]["blocks"]:
        for n in b["numbers"]:
            k = number_key(n)
            ok = ref_keys[k] > 0
            if ok:
                ref_keys[k] -= 1
            rows.append({"bloc": b["block_id"], "brut": n["raw"], "valeur": n["value"], "unité": n["unit"],
                         "confiance": n["confidence"], "dans la référence": ok, "conf. bloc": b["confidence"]})
    display(pd.DataFrame(rows))
    print("Nombres de la référence non extraits :", [f"{v} {u}" for (v, u), c in ref_keys.items() for _ in range(c)])
""")

# ---------------------------------------------------------------- 12. tests
md("## 12. Tests automatiques (`tests/`)")
code(r"""
res = subprocess.run([sys.executable, "-m", "pytest", "-q", "--color=no", "-p", "no:cacheprovider", str(ROOT / "tests")], cwd=ROOT,
                     capture_output=True, text=True, encoding="utf-8", errors="replace")
print(res.stdout[-1500:] or res.stderr[-1500:])
logv = ROOT / "logs/validation_errors.jsonl"
print("Journal de validation :", f"{sum(1 for _ in logv.open(encoding='utf-8'))} erreur(s) enregistrée(s)"
      if logv.exists() else "vide (aucune erreur enregistrée)")
""")

# ---------------------------------------------------------------- 11. reste
md(r"""
## 13. Ce qui reste à faire

| Étape | État |
|---|---|
| Pipeline (routage, Docling, redressement, corrections, nombres/dates, double lecture, validation) | fait et testé |
| Outils d'évaluation (métriques, comparaisons, pré-annotation, kappa) | faits et testés |
| Contrat DocJSON | à valider avec M2 et M3 (9 points dans le README) |
| Corpus | Cerfa et fiches : `python src/collect.py` ; **JORF à télécharger à la main** (Légifrance renvoie 403) ; 5 scans réels à produire |
| **Annotation** des 10 documents de dev, puis du test | à faire, à la main (`eval/preannotate.py` donne un brouillon) |
| Évaluation sur le vrai corpus | après l'annotation ; le test figé n'est évalué qu'à la fin |
| Tesseract `fra` | adaptateur écrit, **jamais exécuté** (binaire non installé) |
| Ordre de lecture multi-colonnes, libellés de champs Cerfa | limites connues, non corrigées |
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (M1 .venv)", "language": "python", "name": "python3"},
                                   "language_info": {"name": "python"}},
      "nbformat": 4, "nbformat_minor": 5}
for i, c in enumerate(nb["cells"]):
    c["id"] = f"c{i:02d}"
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
print("écrit :", OUT, len(cells), "cellules")
