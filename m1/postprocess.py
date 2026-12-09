"""Corrections appliquées après Docling (configuration « full » du pipeline).

Chaque règle corrige un défaut observé sur les documents de dev ; chaque modification est
journalisée (liste `log`) pour pouvoir l'auditer. Règles, dans l'ordre :
  R1 glyphes   : U+F063 (case à cocher des Cerfa, zone privée Unicode) -> « ☐ » (U+2610) ;
                 autres caractères de la zone privée et caractères de contrôle supprimés
                 (illisibles par un lecteur d'écran).
  R2 vides     : bloc texte vide après nettoyage -> supprimé (sauf figure / table).
  R3 listes    : paragraphe commençant par une puce -> list_item (la puce est retirée du texte,
                 M3 la restitue avec <li>) ; « 1. », « a) » -> list_item (texte conservé).
  R4 champs    : paragraphe contenant « ____ » ou commençant par « ☐ » -> form_field ; dans un
                 formulaire (>= 3 form_field), libellé court terminé par « : » -> form_field.
  R5 en-têtes  : paragraphe court dans la bande haute/basse (8 % de la page) qui est un numéro de
                 page, ou dont le texte (chiffres masqués) se répète sur >= 2 pages et sur au moins
                 la moitié des pages (`_running`) -> header / footer
                 (règle de répétition désactivée si les pages sont des copies l'une de l'autre).
  R5b contenu  : inversement, un header / footer (souvent étiqueté par Docling) qui n'est ni un
                 numéro de page ni un texte courant (`_running`) -> paragraph. Observé sur le dev :
                 notes de bas de page, avis CNIL, début d'encadré « À savoir » / « Attention » coupé
                 en bas de page. M2 et M3 ignorent en-têtes et pieds de page : sans cette règle, ce
                 contenu serait perdu. Mieux vaut garder un pied de page en trop que perdre une condition.
  R6 titre     : s'il n'y a aucun title : parmi les section_header du haut de la page 1 (40 %)
                 (à défaut les paragraphes), ceux dont la hauteur de ligne est à 15 % de la plus
                 grande ; le plus haut sur la page devient title s'il dépasse de 15 % la hauteur
                 de ligne médiane des paragraphes de la page.
  R7 numérotation : block_id et order recalculés.
"""
from __future__ import annotations

import re
import statistics
import unicodedata

CHECKBOX_PUA = {"": "☐"}
BULLETS = "•◦▪▫●○■‣⁃–—-·*"
BULLET_RE = re.compile(rf"^\s*[{re.escape(BULLETS)}]\s+")
ENUM_RE = re.compile(r"^\s*(\d{1,2}|[a-z])[.)]\s+\S")
PAGE_NO_RE = re.compile(r"^(page\s*)?\d{1,3}(\s*(/|sur)\s*\d{1,3})?$", re.I)
BAND = 0.08


def clean_text(t: str) -> tuple[str, int]:
    """Remplace les cases à cocher connues, supprime le reste de la zone privée. -> (texte, nb supprimés)."""
    out, removed = [], 0
    for c in t:
        if c in CHECKBOX_PUA:
            out.append(CHECKBOX_PUA[c])
        elif 0xE000 <= ord(c) <= 0xF8FF or (unicodedata.category(c) == "Cc" and c not in "\n\t"):
            removed += 1  # zone privée, ou caractère de contrôle (ex. \x07 trouvé dans un Cerfa)
        else:
            out.append(c)
    s = "".join(out)
    return (re.sub(r"[ \t]{2,}", " ", s).strip() if removed else s), removed


def _norm_rep(t: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", t.lower())).strip()


def _running(pages: set, n_pages: int) -> bool:
    """Texte « courant » (en-tête / pied de page) : présent sur >= 2 pages ET sur au moins la moitié
    des pages. Un mot répété sur 2 pages d'un document de 18 (« Attention » en bas de deux encadrés
    dans fr_sp_002) n'est pas un pied de page."""
    return len(pages) >= 2 and len(pages) >= 0.5 * n_pages


def apply(doc: dict, page_heights: dict[int, float], line_heights: dict[int, float] | None = None
          ) -> tuple[dict, list[dict]]:
    """Applique R1–R7. `line_heights` : {index du bloc dans doc['blocks'] : hauteur de ligne (pt)}."""
    log: list[dict] = []
    blocks = [dict(b) for b in doc["blocks"]]
    lh = {id(blocks[i]): v for i, v in (line_heights or {}).items()}

    def note(rule, b, detail):
        log.append({"rule": rule, "block_id": b["block_id"], "detail": detail})

    # R1
    for b in blocks:
        new, removed = clean_text(b["text"])
        if new != b["text"]:
            note("R1_glyphes", b, f"{removed} caractère(s) privé(s) supprimé(s)")
            b["text"] = new
    # R2
    kept = []
    for b in blocks:
        if not b["text"] and b["type"] not in ("figure", "table"):
            note("R2_vide", b, "bloc vide supprimé")
        else:
            kept.append(b)
    blocks = kept
    # R3
    for b in blocks:
        if b["type"] != "paragraph":
            continue
        if BULLET_RE.match(b["text"]):
            b["text"] = BULLET_RE.sub("", b["text"], count=1)
            b["type"] = "list_item"
            note("R3_liste", b, "puce -> list_item")
        elif ENUM_RE.match(b["text"]):
            b["type"] = "list_item"
            note("R3_liste", b, "énumération -> list_item")
    # R4
    for b in blocks:
        if b["type"] == "paragraph" and ("____" in b["text"] or b["text"].startswith("☐")):
            b["type"] = "form_field"
            note("R4_champ", b, "zone à remplir ou case à cocher")
    if sum(b["type"] == "form_field" for b in blocks) >= 3:
        for b in blocks:
            if b["type"] == "paragraph" and len(b["text"]) <= 80 and b["text"].rstrip().endswith(":"):
                b["type"] = "form_field"
                note("R4_champ", b, "libellé de champ (formulaire)")
    # R5
    def band(b):
        h = page_heights[b["page"]]
        if b["bbox"][3] <= BAND * h:
            return "header"
        if b["bbox"][1] >= (1 - BAND) * h:
            return "footer"
        return None
    cands = [b for b in blocks if b["type"] == "paragraph" and len(b["text"]) <= 100 and band(b)]
    pages_by_text: dict[tuple, set] = {}
    for b in cands:
        pages_by_text.setdefault((band(b), _norm_rep(b["text"])), set()).add(b["page"])
    # Pages « copies » (ex. Cerfa en 2 exemplaires identiques) : tout se répète, la répétition
    # n'indique plus un en-tête. On désactive alors la règle de répétition (pas celle des numéros).
    texts_by_page: dict[int, set] = {}
    for b in blocks:
        texts_by_page.setdefault(b["page"], set()).add(_norm_rep(b["text"]))
    sets = [s for s in texts_by_page.values() if len(s) >= 5]
    copies = len(sets) >= 2 and len(set.intersection(*sets)) >= 0.5 * min(len(s) for s in sets)
    if copies:
        log.append({"rule": "R5_entete_pied", "block_id": None,
                    "detail": "pages copies détectées : règle de répétition désactivée"})
    for b in cands:
        where = band(b)
        repeated = not copies and _running(pages_by_text[(where, _norm_rep(b["text"]))], doc["pages"])
        if PAGE_NO_RE.match(b["text"].strip()) or repeated:
            b["type"] = where
            note("R5_entete_pied", b, f"-> {where}")
    # R5b
    furniture_pages: dict[tuple, set] = {}
    for b in blocks:
        if b["type"] in ("header", "footer"):
            furniture_pages.setdefault((b["type"], _norm_rep(b["text"])), set()).add(b["page"])
    for b in blocks:
        if b["type"] in ("header", "footer"):
            repeated = not copies and _running(furniture_pages[(b["type"], _norm_rep(b["text"]))], doc["pages"])
            if not (PAGE_NO_RE.match(b["text"].strip()) or repeated):
                note("R5b_contenu", b, f"{b['type']} ni numéro de page ni répété -> paragraph")
                b["type"] = "paragraph"
    # R6
    if not any(b["type"] == "title" for b in blocks):
        h1 = page_heights.get(1, 842.0)
        zone = [b for b in blocks if b["page"] == 1 and b["bbox"][1] < 0.4 * h1 and len(b["text"]) <= 200]
        top = [b for b in zone if b["type"] == "section_header"] or [b for b in zone if b["type"] == "paragraph"]
        paras = [lh[id(b)] for b in blocks if b["page"] == 1 and b["type"] == "paragraph" and id(b) in lh]
        if top and lh and paras:
            # hauteurs OCR bruitées (une boîte de ligne peut englober un trait de cadre) : parmi les
            # candidats à 15 % de la plus grande hauteur, on prend le plus haut sur la page
            hmax = max(lh.get(id(b), 0) for b in top)
            near = [b for b in top if lh.get(id(b), 0) >= 0.85 * hmax]
            best = min(near, key=lambda b: b["bbox"][1])
            ref = statistics.median(paras)
            if lh.get(id(best), 0) >= 1.15 * ref:
                best["type"] = "title"
                note("R6_titre", best, f"hauteur de ligne {lh[id(best)]:.1f} pt vs médiane {ref:.1f} pt")
        elif top:  # pas de hauteurs de ligne : premier intertitre du haut de la page 1
            first = next((b for b in top if b["type"] == "section_header"), None)
            if first:
                first["type"] = "title"
                note("R6_titre", first, "premier intertitre de la page 1 (sans hauteur de ligne)")
    # R7
    per_page: dict[int, int] = {}
    for k, b in enumerate(blocks, 1):
        per_page[b["page"]] = per_page.get(b["page"], 0) + 1
        b["order"] = k
        b["block_id"] = f"p{b['page']}_b{per_page[b['page']]:02d}"
    return dict(doc, blocks=blocks), log
