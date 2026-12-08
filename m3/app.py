"""Interface accessible de l'assistant (Module 3, étape 3) — Gradio 6.33.0 (Apache-2.0).

Lancement :
    python -m m3.app            puis ouvrir http://127.0.0.1:7860
Serveur local uniquement (pas de lien public Gradio). Variable GROQ_API_KEY nécessaire.

Fonctions : choisir un document traité par M1 ; onglet « Lire le document » : tout le document,
original ou simplifié (M2), section par section, lu à voix haute ; onglet « Poser une question » (écrite ou dictée), lire la réponse
avec ses sources (page, bloc), voir les passages en version simplifiée (M2) quand elle est validée,
écouter la réponse (synthèse vocale du navigateur, rien n'est envoyé pour la lecture).
Les documents du jeu de test (data/sources.csv, split = test) ne sont pas proposés.
"""
from __future__ import annotations

import csv
import html
import json
import re
from functools import lru_cache
from pathlib import Path

import gradio as gr

from m2.llm import LLMError
from m3.answer import CITE_RE, answer
from m3.index import Index
from m3.reader import build_sections, section_markdown, section_speech
from m3.voice import transcribe

ROOT = Path(__file__).resolve().parents[1]
FULL, M2_OUT, SOURCES = ROOT / "outputs" / "full", ROOT / "outputs" / "m2", ROOT / "data" / "sources.csv"

READER_NOTE = ("La version simplifiée aide à comprendre ; **seul le document original fait foi**. Les passages "
               "simplifiés ont été vérifiés automatiquement (module 2) ; les autres sont lus tels quels. La lecture "
               "à voix haute est faite par votre navigateur : rien n'est envoyé sur Internet.")
SIMPLE_VERSION, ORIGINAL_VERSION = "Version simplifiée", "Texte original"

PRIVACY = ("Les réponses viennent **uniquement du document choisi** et citent leurs sources (page et bloc). "
           "Elles ne remplacent pas un conseil juridique. Votre question, les passages trouvés et, si vous "
           "dictez, l'enregistrement de votre voix sont envoyés au service Groq pour être traités.")

CSS = """
.gradio-container { font-size: 1.1rem; line-height: 1.6; }
*:focus-visible { outline: 3px solid #1d4ed8 !important; outline-offset: 2px !important; }
#sources { border-left: 4px solid #1d4ed8; padding-left: 1rem; }
"""
SET_LANG = "() => { document.documentElement.lang = 'fr'; }"
SPEAK = """(text, rate) => {
  const s = window.speechSynthesis;
  if (!s || !text) { return []; }
  s.cancel();
  const v = s.getVoices().find(v => v.lang && v.lang.toLowerCase().startsWith('fr'));
  // phrase par phrase : certains navigateurs coupent les énoncés longs
  const parts = text.match(/[^.!?;:]+[.!?;:]*/g) || [text];
  for (const p of parts) {
    const t = p.trim();
    if (!t) { continue; }
    const u = new SpeechSynthesisUtterance(t);
    u.lang = 'fr-FR';
    if (v) { u.voice = v; }
    u.rate = rate || 1;
    s.speak(u);
  }
  return [];
}"""
PAUSE = "() => { if ('speechSynthesis' in window) { window.speechSynthesis.pause(); } return []; }"
RESUME = "() => { if ('speechSynthesis' in window) { window.speechSynthesis.resume(); } return []; }"
STOP = "() => { if ('speechSynthesis' in window) { window.speechSynthesis.cancel(); } return []; }"


def available_docs() -> list[str]:
    test = set()
    if SOURCES.exists():
        with SOURCES.open(encoding="utf-8") as f:
            test = {r["doc_id"] for r in csv.DictReader(f) if r.get("split") == "test"}
    return sorted(p.stem for p in FULL.glob("*.json") if p.stem not in test)


def load_doc(doc_id: str) -> dict:
    return json.loads((FULL / f"{doc_id}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=8)
def get_index(doc_id: str) -> Index:
    return Index.from_docs([load_doc(doc_id)])


def simplified_blocks(doc_id: str) -> dict[str, str]:
    """block_id -> texte simplifié, seulement pour les blocs VALIDATED par M2."""
    p = M2_OUT / f"{doc_id}.json"
    if not p.exists():
        return {}
    items = json.loads(p.read_text(encoding="utf-8"))["items"]
    return {i["block_id"]: i["simplified"] for i in items if i["status"] == "VALIDATED"}


def doc_title(doc: dict) -> str:
    return next((b["text"] for b in sorted(doc["blocks"], key=lambda b: b["order"]) if b["type"] == "title"), doc["doc_id"])


def sources_md(sources: list[dict], doc_id: str, simple: bool) -> str:
    if not sources:
        return "Aucune source pour cette réponse."
    simp = simplified_blocks(doc_id) if simple else {}
    out = ["### Sources de la réponse"]
    for s in sources:
        txt = simp.get(s["block_id"], s["text"])
        tag = " (version simplifiée)" if s["block_id"] in simp else ""
        out.append(f"**[{s['n']}] Page {s['page']}** — section « {html.escape(s['section'] or '-', quote=False)} », "
                   f"bloc {s['block_id']}{tag}\n\n> {html.escape(txt, quote=False)}")
    return "\n\n".join(out)


def plain(text: str) -> str:
    """Texte à lire à voix haute : sans les numéros de citation."""
    return re.sub(r"\s+", " ", re.sub(r"\s*" + CITE_RE.pattern, "", text)).strip()


def choose_doc(doc_id: str):
    if not doc_id:
        return [], [], "", "", "Choisissez un document."
    get_index(doc_id)
    doc = load_doc(doc_id)
    n_simple = len(simplified_blocks(doc_id))
    info = (f"Document chargé : **{html.escape(doc_title(doc), quote=False)}** ({doc['pages']} pages). "
            + (f"{n_simple} passages ont une version simplifiée validée." if n_simple
               else "Pas encore de version simplifiée (lancer M2 sur ce document)."))
    return [], [], "", "", info


def respond(question: str, doc_id: str, history: list, previous: list, simple: bool):
    question = (question or "").strip()
    if not doc_id:
        return history, previous, question, "", "", "Choisissez d'abord un document."
    if not question:
        return history, previous, "", "", "", "Écrivez ou dictez une question."
    try:
        a = answer(question, get_index(doc_id), previous)
    except LLMError as e:
        return history, previous, question, "", "", f"Service indisponible : {html.escape(str(e))}"
    reply = a.text
    if a.status == "ok":
        pages = sorted({s["page"] for s in a.sources})
        reply += "\n\n*Source : page" + ("s " if len(pages) > 1 else " ") + ", ".join(map(str, pages)) + " du document.*"
    elif a.status == "non_verifiee":
        reply += " Les passages sont affichés dans « Sources »."
    history = history + [{"role": "user", "content": question}, {"role": "assistant", "content": reply}]
    shown = a.sources if a.status != "hors_document" else []
    return history, previous + [question], "", sources_md(shown, doc_id, simple), plain(a.text), ""


def dictate(audio_path: str | None):
    if not audio_path:
        return gr.update(), ""
    try:
        return transcribe(audio_path), "Question transcrite : vérifiez-la puis appuyez sur « Envoyer »."
    except LLMError as e:
        return gr.update(), f"Transcription impossible : {html.escape(str(e))}"


def load_reader(doc_id: str, version: str):
    """Affichage complet, liste des sections, texte de tout le document et de la 1re section."""
    if not doc_id:
        return "", gr.update(choices=[], value=None), "", ""
    secs, n_simple = build_sections(load_doc(doc_id), version == SIMPLE_VERSION)
    view = "\n\n".join(section_markdown(x) for x in secs)
    if version == SIMPLE_VERSION:
        view = (f"*{n_simple} passage(s) en version simplifiée vérifiée ; le reste est le texte original.*\n\n"
                if n_simple else "*Aucun passage simplifié pour ce document : texte original.*\n\n") + view
    titles = [f"{i}. {x.title[:70]}" for i, x in enumerate(secs, 1)]
    full = " ".join(section_speech(x) for x in secs)
    return view, gr.update(choices=titles, value=titles[0] if titles else None), full, \
        section_speech(secs[0]) if secs else ""


def section_text(doc_id: str, version: str, idx: int | None) -> str:
    if not doc_id or idx is None:
        return ""
    secs, _ = build_sections(load_doc(doc_id), version == SIMPLE_VERSION)
    return section_speech(secs[idx]) if 0 <= idx < len(secs) else ""


def build() -> gr.Blocks:
    docs = available_docs()
    with gr.Blocks(title="Assistant documents administratifs", analytics_enabled=False) as demo:  # pas de statistiques envoyées à Gradio
        gr.Markdown("# Assistant pour comprendre un document administratif")
        previous = gr.State([])
        last_answer = gr.Textbox(visible=False)
        full_text = gr.Textbox(visible=False)
        sec_text = gr.Textbox(visible=False)
        with gr.Row():
            doc = gr.Dropdown(docs, value=None, label="1. Choisissez le document",
                              info="Documents déjà analysés par le module 1.")
            rate = gr.Slider(0.6, 1.4, value=1.0, step=0.1, label="Vitesse de la lecture à voix haute")
        info = gr.Markdown("Choisissez un document.", elem_id="info")
        with gr.Tabs():
            with gr.Tab("Lire le document"):
                gr.Markdown(READER_NOTE)
                with gr.Row():
                    version = gr.Radio([SIMPLE_VERSION, ORIGINAL_VERSION], value=SIMPLE_VERSION,
                                       label="Version à afficher et à lire")
                    section = gr.Dropdown([], type="index", label="Section à lire")
                with gr.Row():
                    read_sec = gr.Button("Lire cette section", variant="primary")
                    read_all = gr.Button("Lire tout le document")
                    pause = gr.Button("Pause")
                    resume = gr.Button("Reprendre")
                    stop_r = gr.Button("Arrêter")
                view = gr.Markdown("", elem_id="document")
            with gr.Tab("Poser une question"):
                gr.Markdown(PRIVACY)
                simple = gr.Checkbox(value=True, label="Montrer les passages en version simplifiée (si disponible)")
                chat = gr.Chatbot(label="Conversation", height=380, buttons=["copy"],
                                  placeholder="Les questions et les réponses s'afficheront ici.")
                status = gr.Markdown("", elem_id="status")
                with gr.Row():
                    question = gr.Textbox(label="2. Votre question", lines=2, scale=4,
                                          placeholder="Exemple : combien de jours de congé puis-je prendre ?")
                    send = gr.Button("Envoyer", variant="primary", scale=1)
                with gr.Accordion("Dicter la question au micro", open=False):
                    mic = gr.Audio(sources=["microphone"], type="filepath", format="wav",
                                   label="Enregistrement (envoyé à Groq pour la transcription)")
                with gr.Row():
                    speak = gr.Button("Écouter la réponse")
                    stop = gr.Button("Arrêter la lecture")
                sources = gr.Markdown("", elem_id="sources")

        reader_outs = [view, section, full_text, sec_text]
        doc.change(choose_doc, doc, [chat, previous, sources, last_answer, info]).then(
            load_reader, [doc, version], reader_outs)
        version.change(load_reader, [doc, version], reader_outs)
        section.change(section_text, [doc, version, section], sec_text)
        read_sec.click(None, [sec_text, rate], None, js=SPEAK)
        read_all.click(None, [full_text, rate], None, js=SPEAK)
        pause.click(None, None, None, js=PAUSE)
        resume.click(None, None, None, js=RESUME)
        stop_r.click(None, None, None, js=STOP)

        outs = [chat, previous, question, sources, last_answer, status]
        send.click(respond, [question, doc, chat, previous, simple], outs)
        question.submit(respond, [question, doc, chat, previous, simple], outs)
        mic.stop_recording(dictate, mic, [question, status])
        speak.click(None, [last_answer, rate], None, js=SPEAK)
        stop.click(None, None, None, js=STOP)
    return demo


def main() -> None:
    build().launch(server_name="127.0.0.1", server_port=7860, share=False,
                   theme=gr.themes.Default(text_size="lg"), css=CSS, js=SET_LANG)


if __name__ == "__main__":
    main()
