"""
gateway/llm_client.py
─────────────────────
Minimal Ollama chat client wrapper used by all guardrail layers.
"""

from __future__ import annotations

import json
from urllib import error, request

from config import OLLAMA_BASE_URL


def _post_json(path: str, payload: dict, timeout: int = 60) -> dict:
    base = OLLAMA_BASE_URL.rstrip("/")
    url = f"{base}{path}"
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except error.URLError as exc:
        raise RuntimeError(f"Unable to reach Ollama at {base}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Invalid JSON response from Ollama") from exc


def _get_json(path: str, timeout: int = 20) -> dict:
    base = OLLAMA_BASE_URL.rstrip("/")
    url = f"{base}{path}"
    req = request.Request(url, method="GET")

    try:
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except error.URLError as exc:
        raise RuntimeError(f"Unable to reach Ollama at {base}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Invalid JSON response from Ollama") from exc


def chat_completion(
    *,
    model: str,
    messages: list[dict],
    temperature: float = 0.0,
    max_tokens: int = 512,
    format_json: bool = False,
) -> str:
    payload: dict = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }

    if format_json:
        payload["format"] = "json"

    response = _post_json("/api/chat", payload)
    try:
        return response["message"]["content"].strip()
    except KeyError as exc:
        raise RuntimeError("Unexpected Ollama response payload") from exc


def check_ollama_health() -> tuple[bool, str]:
    try:
        _ = _get_json("/api/tags", timeout=10)
        return True, "Ollama is reachable."
    except Exception as exc:
        return False, str(exc)
