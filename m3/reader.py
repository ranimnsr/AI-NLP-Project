"""Lecture du document entier, original ou simplifié (onglet « Lire le document » de m3/app.py).

Le document est découpé en sections (un title / section_header ouvre une section), dans l'ordre de
lecture de M1. Pour chaque section on prépare :
  - un affichage Markdown structuré (titres, listes, tableaux) : un lecteur d'écran peut sauter de
    titre en titre ;
  - un texte à lire à voix haute (sans adresses web ni barres de tableau).
Version simplifiée : texte de M2 pour les blocs VALIDATED, texte original pour les autres.
La lecture à voix haute est faite par le navigateur (speechSynthesis) : rien n'est envoyé.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
M2_OUT = ROOT / "outputs" / "m2"
SKIP = ("header", "footer")
URL_RE = re.compile(r"\s*\(?https?://[^\s)]+\)?")


@dataclass
class Section:
    title: str
    markdown: list[str] = field(default_factory=list)
    speech: list[str] = field(default_factory=list)


def simplified_items(doc_id: str) -> dict[str, dict]:
    p = M2_OUT / f"{doc_id}.json"
    return {i["block_id"]: i for i in json.loads(p.read_text(encoding="utf-8"))["items"]} if p.exists() else {}


def _esc(t: str) -> str:
    return html.escape(t, quote=False)


def _link(t: str) -> str:
    """Adresse web cliquable à l'écran."""
    return URL_RE.sub(lambda m: f" [lien]({m.group(0).strip(' ()')})", _esc(t))


def speakable(text: str) -> str:
    """Texte lisible à voix haute : sans adresses web, sans barres ni tirets de tableau."""
    t = URL_RE.sub("", text)
    t = re.sub(r"\|[-:\s|]+\|", "|", t)            # ligne de séparation d'un tableau Markdown
    t = t.replace("|", ", ").replace("☐", "case à cocher :")
    t = re.sub(r"\s+([.,])", r"\1", re.sub(r"(,\s*)+", ", ", t))
    return re.sub(r"\s+", " ", t).strip(" ,")


def build_sections(doc: dict, simplified: bool) -> tuple[list[Section], int]:
    """Sections du document et nombre de blocs affichés en version simplifiée."""
    simp = simplified_items(doc["doc_id"]) if simplified else {}
    sections = [Section("Début du document")]
    n_simple = 0
    for b in sorted(doc["blocks"], key=lambda b: b["order"]):
        t, text = b["type"], b["text"].strip()
        if t in SKIP:
            continue
        if t in ("title", "section_header"):
            level = "#" if t == "title" else "##"
            sections.append(Section(text, [f"{level} {_esc(text)}"], [text + "."]))
            continue
        cur = sections[-1]
        if t == "figure":
            alt = (b.get("alt_text") or "").strip()
            cur.markdown.append(f"*Image : {_esc(alt)}*" if alt else "*(image sans description)*")
            if alt:
                cur.speech.append(f"Image : {alt}.")
            continue
        if not text:
            continue
        item = simp.get(b["block_id"])
        if item and item["status"] == "VALIDATED" and item["simplified"] != b["text"]:
            text, n_simple = item["simplified"].strip(), n_simple + 1
        if t == "table":
            cur.markdown.append(text)                   # tableau Markdown de M1 (en-têtes compris)
            cur.speech.append("Tableau : " + speakable(text))
        elif t == "list_item":
            cur.markdown.append(f"- {_link(text)}")
            cur.speech.append(speakable(text))
        elif t == "form_field":
            cur.markdown.append(f"**Champ à remplir :** {_esc(text)}")
            cur.speech.append("Champ à remplir : " + speakable(text))
        else:
            cur.markdown.append(_link(text))
            cur.speech.append(speakable(text))
    return [s for s in sections if s.speech], n_simple     # une section de logos seuls n'a rien à lire


def section_markdown(s: Section) -> str:
    return "\n\n".join(s.markdown)


def section_speech(s: Section) -> str:
    """Chaque élément finit par une ponctuation : la voix marque une pause entre deux éléments."""
    return " ".join(x if x[-1] in ".!?:;" else x + "." for x in (y.strip() for y in s.speech) if x)
