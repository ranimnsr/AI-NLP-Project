"""Voix -> texte avec Whisper via l'API Groq (Module 3).

Modèle : whisper-large-v3-turbo (classé « Production » par Groq), langue imposée : français.
Limite Groq (offre gratuite) : 25 Mo par fichier. https://console.groq.com/docs/speech-to-text
L'enregistrement de la voix est envoyé à Groq : l'interface doit le dire.
La lecture à voix haute (texte -> voix) se fait dans le navigateur (speechSynthesis), voir m3/app.py.
"""
from __future__ import annotations

import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from core.llm import LLMError

STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
STT_MODEL = os.environ.get("M3_STT_MODEL", "whisper-large-v3-turbo")
MAX_BYTES = 25 * 1024 * 1024


def multipart(fields: dict[str, str], file_field: str, path: Path) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{path.name}"\r\n'
                 f"Content-Type: {ctype}\r\n\r\n".encode() + path.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def transcribe(path: str | Path, language: str = "fr", retries: int = 2) -> str:
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise LLMError("enregistrement trop long (plus de 25 Mo)")
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise LLMError("variable d'environnement GROQ_API_KEY absente")
    body, ctype = multipart({"model": STT_MODEL, "language": language, "response_format": "json",
                             "temperature": "0"}, "file", path)
    req = urllib.request.Request(STT_URL, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": ctype, "User-Agent": "m3-assistant"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["text"].strip()
        except urllib.error.HTTPError as e:
            if (e.code == 429 or e.code >= 500) and attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            raise LLMError(f"HTTP {e.code} : {e.read()[:200].decode('utf-8', 'replace')}") from e
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
            if attempt < retries:
                time.sleep(2)
                continue
            raise LLMError(str(e)[:200]) from e
    raise LLMError("nombre d'essais dépassé")
