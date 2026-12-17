from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import Settings

GITHUB_API = "https://api.github.com"
STATE_SALT = "cyberguardian-github-app-state"
STATE_MAX_AGE_SECONDS = 600

_token_lock = threading.Lock()
_token_cache: dict[int, tuple[str, datetime]] = {}


class GitHubAppError(RuntimeError):
    pass


def _state_secret(settings: Settings) -> str:
    secret = settings.session_secret or settings.service_token
    if not secret:
        raise GitHubAppError("session secret is not configured")
    return secret


def issue_github_state(
    settings: Settings, project_id: str, user_id: str, repo: str
) -> str:
    serializer = URLSafeTimedSerializer(_state_secret(settings), salt=STATE_SALT)
    return serializer.dumps(
        {"project_id": project_id, "user_id": user_id, "repo": repo}
    )


def decode_github_state(settings: Settings, state: str) -> dict[str, str]:
    serializer = URLSafeTimedSerializer(_state_secret(settings), salt=STATE_SALT)
    try:
        data = serializer.loads(state, max_age=STATE_MAX_AGE_SECONDS)
    except (SignatureExpired, BadSignature) as exc:
        raise ValueError("invalid or expired GitHub App state") from exc
    if not isinstance(data, dict):
        raise ValueError("invalid GitHub App state")
    project_id = str(data.get("project_id") or "")
    user_id = str(data.get("user_id") or "")
    repo = str(data.get("repo") or "")
    if not project_id or not user_id or not repo:
        raise ValueError("invalid GitHub App state")
    return {"project_id": project_id, "user_id": user_id, "repo": repo}


def app_jwt(settings: Settings, now: datetime | None = None) -> str:
    if not settings.github_app_id:
        raise GitHubAppError("GitHub App ID is not configured")
    if not settings.github_app_private_key_path:
        raise GitHubAppError("GitHub App private key path is not configured")
    try:
        private_key = Path(settings.github_app_private_key_path).read_text(
            encoding="utf-8"
        )
    except OSError as exc:
        raise GitHubAppError("GitHub App private key could not be read") from exc

    current = now or datetime.now(timezone.utc)
    payload = {
        "iat": int((current - timedelta(seconds=60)).timestamp()),
        "exp": int((current + timedelta(seconds=540)).timestamp()),
        "iss": str(settings.github_app_id),
    }
    try:
        return jwt.encode(payload, private_key, algorithm="RS256")
    except Exception as exc:  # noqa: BLE001 - normalize key errors
        raise GitHubAppError("GitHub App private key is invalid") from exc


def _github_request(
    method: str,
    path: str,
    token: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    data = None
    if method.upper() != "GET":
        data = json.dumps(payload or {}).encode("utf-8")
    request = urllib.request.Request(
        f"{GITHUB_API}{path}",
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise GitHubAppError(f"GitHub API returned {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise GitHubAppError(f"GitHub API connection failed: {exc.reason}") from exc
    if not body:
        return {}
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise GitHubAppError("GitHub API returned invalid JSON") from exc
    if not isinstance(parsed, dict):
        raise GitHubAppError("GitHub API returned an unexpected response")
    return parsed


def clear_token_cache() -> None:
    with _token_lock:
        _token_cache.clear()


def mint_installation_token(
    settings: Settings, installation_id: int, now: datetime | None = None
) -> tuple[str, str]:
    current = now or datetime.now(timezone.utc)
    with _token_lock:
        cached = _token_cache.get(int(installation_id))
        if cached is not None:
            token, expires_at = cached
            if expires_at > current + timedelta(seconds=60):
                return token, expires_at.isoformat()

    response = _github_request(
        "POST",
        f"/app/installations/{int(installation_id)}/access_tokens",
        app_jwt(settings, current),
    )
    token = str(response.get("token") or "")
    raw_expiry = str(response.get("expires_at") or "")
    if not token or not raw_expiry:
        raise GitHubAppError("GitHub did not return an installation token")
    try:
        expires_at = datetime.fromisoformat(raw_expiry.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GitHubAppError("GitHub returned an invalid token expiry") from exc

    with _token_lock:
        _token_cache[int(installation_id)] = (token, expires_at)
    return token, expires_at.isoformat()


def get_repository(repo: str, token: str, timeout: float = 15.0) -> dict[str, Any]:
    return _github_request("GET", f"/repos/{repo}", token, timeout=timeout)
