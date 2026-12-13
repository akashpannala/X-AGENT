from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class AIStudioError(RuntimeError):
    pass


def generate_json(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    prompt: str,
    base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    timeout: float = 60.0,
    max_output_tokens: int = 1024,
) -> dict[str, Any]:
    if not api_key or not model:
        raise AIStudioError("AI Studio API key and model are required")
    model_name = urllib.parse.quote(model, safe="")
    url = f"{base_url.rstrip('/')}/models/{model_name}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "maxOutputTokens": max_output_tokens,
        },
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise AIStudioError(f"AI Studio request failed ({exc.code})") from exc
    except urllib.error.URLError as exc:
        raise AIStudioError(f"AI Studio request failed: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise AIStudioError("AI Studio returned non-JSON response") from exc

    parts = (
        ((payload.get("candidates") or [{}])[0].get("content") or {}).get("parts")
        if isinstance(payload, dict)
        else None
    )
    text = "".join(
        str(part.get("text") or "")
        for part in (parts or [])
        if isinstance(part, dict) and not part.get("thought")
    ).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIStudioError("AI Studio response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise AIStudioError("AI Studio response must be a JSON object")
    return data
