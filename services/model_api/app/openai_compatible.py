from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class OpenAICompatibleError(RuntimeError):
    pass


def _content_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise OpenAICompatibleError("model response must be a JSON object")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise OpenAICompatibleError("model response has no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict)
        )
    else:
        text = ""
    return text.strip()


def _strip_fences(text: str) -> str:
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def generate_json(
    *,
    endpoint: str,
    api_key: str,
    model: str,
    system_instruction: str,
    prompt: str,
    timeout: float = 60.0,
    max_output_tokens: int = 1024,
) -> dict[str, Any]:
    if not endpoint or not model:
        raise OpenAICompatibleError("model endpoint and model name are required")
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
        "max_tokens": max_output_tokens,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise OpenAICompatibleError(f"model request failed ({exc.code})") from exc
    except urllib.error.URLError as exc:
        raise OpenAICompatibleError(f"model request failed: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise OpenAICompatibleError("model endpoint returned non-JSON response") from exc

    text = _strip_fences(_content_text(payload))
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise OpenAICompatibleError("model response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise OpenAICompatibleError("model response must be a JSON object")
    return data
