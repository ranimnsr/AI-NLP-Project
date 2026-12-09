"""Lecture du document entier (m3/reader.py) — sans modèle ni réseau."""
import json

import m3.reader as R

DOC = {"doc_id": "d", "blocks": [
    {"block_id": "b0", "order": 0, "page": 1, "type": "header", "text": "Service Public"},
    {"block_id": "b1", "order": 1, "page": 1, "type": "title", "text": "Congé enfant malade"},
    {"block_id": "b2", "order": 2, "page": 1, "type": "paragraph",
     "text": "Le salarié a droit à un congé (https://www.service-public.gouv.fr/F1) ."},
    {"block_id": "b3", "order": 3, "page": 1, "type": "figure", "text": "", "alt_text": None},
    {"block_id": "b4", "order": 4, "page": 2, "type": "section_header", "text": "Durée"},
    {"block_id": "b5", "order": 5, "page": 2, "type": "list_item", "text": "3 jours par an"},
    {"block_id": "b6", "order": 6, "page": 2, "type": "table", "text": "| Cas | Jours |\n|---|---|\n| Autre cas | 3 |"},
    {"block_id": "b7", "order": 7, "page": 2, "type": "form_field", "text": "☐ OUI"},
]}


def test_sections_structure_and_speech():
    secs, n = R.build_sections(DOC, simplified=False)
    assert [s.title for s in secs] == ["Congé enfant malade", "Durée"] and n == 0
    md = R.section_markdown(secs[0])
    assert md.startswith("# Congé enfant malade") and "[lien](https://www.service-public.gouv.fr/F1)" in md
    assert "(image sans description)" in md and "Service Public" not in md      # en-tête de page ignoré
    assert R.section_speech(secs[0]) == "Congé enfant malade. Le salarié a droit à un congé."
    speech = R.section_speech(secs[1])
    assert "3 jours par an. Tableau : Cas, Jours, Autre cas, 3." in speech and "|" not in speech
    assert speech.endswith("Champ à remplir : case à cocher : OUI.")
    assert R.section_markdown(secs[1]).startswith("## Durée")


def test_simplified_version_uses_only_validated_blocks(tmp_path, monkeypatch):
    items = [{"block_id": "b2", "status": "VALIDATED", "simplified": "Vous avez droit à un congé."},
             {"block_id": "b5", "status": "NEEDS_REVIEW", "simplified": "trois jours"}]
    (tmp_path / "d.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    monkeypatch.setattr(R, "M2_OUT", tmp_path)
    secs, n = R.build_sections(DOC, simplified=True)
    assert n == 1
    assert "Vous avez droit à un congé." in R.section_markdown(secs[0])
    assert "3 jours par an" in R.section_markdown(secs[1])                       # NEEDS_REVIEW : original
