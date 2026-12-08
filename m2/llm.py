"""Appel minimal à l'API Groq (compatible OpenAI), avec la bibliothèque standard uniquement.

La clé est lue dans la variable d'environnement GROQ_API_KEY : ne jamais l'écrire dans un fichier
du projet. Documentation de l'API : https://console.groq.com/docs/api-reference#chat-create
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

API_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(RuntimeError):
    """Appel impossible (clé absente, réseau, quota, réponse invalide)."""


def _body(model: str, messages: list[dict], temperature: float, max_tokens: int, json_mode: bool,
          reasoning_effort: str = "medium") -> dict:
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = reasoning_effort   # raisonnement interne : il consomme aussi max_tokens
    elif model.startswith("qwen/"):
        body["reasoning_format"] = "hidden"      # ne pas mélanger le raisonnement à la réponse
    return body


def chat(messages: list[dict], model: str, *, temperature: float = 0.0, max_tokens: int = 800,
         json_mode: bool = False, reasoning_effort: str = "medium", timeout: float = 120, retries: int = 3) -> str:
    """Renvoie le texte de la réponse. Réessaie sur 429 (quota) et 5xx ; lève LLMError sinon,
    y compris pour une réponse vide (le raisonnement interne a pu épuiser max_tokens)."""
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise LLMError("variable d'environnement GROQ_API_KEY absente")
    data = json.dumps(_body(model, messages, temperature, max_tokens, json_mode, reasoning_effort)).encode("utf-8")
    req = urllib.request.Request(API_URL, data=data, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "m2-simplification"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                choice = json.load(r)["choices"][0]
            content = (choice["message"].get("content") or "").strip()
            if not content:
                raise LLMError(f"réponse vide (finish_reason = {choice.get('finish_reason')})")
            return content
        except urllib.error.HTTPError as e:
            if (e.code == 429 or e.code >= 500) and attempt < retries:
                wait = e.headers.get("retry-after")
                time.sleep(float(wait) if wait and wait.replace(".", "", 1).isdigit() else 5 * (attempt + 1))
                continue
            raise LLMError(f"HTTP {e.code} : {e.read()[:200].decode('utf-8', 'replace')}") from e
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise LLMError(str(e)[:200]) from e
    raise LLMError("nombre d'essais dépassé")
