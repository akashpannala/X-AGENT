from __future__ import annotations

import hashlib
import re
import time
import threading
import urllib.error
import urllib.request

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

_github_cache: dict[str, tuple[float, str | None]] = {}
_github_cache_lock = threading.Lock()
_GITHUB_CACHE_TTL = 300  # 5 minutes
_GITHUB_CACHE_MAX = 1000


def _cache_key(repo: str, token: str) -> str:
    return f"{repo}:{hashlib.sha256(token.encode('utf-8')).hexdigest()[:16]}"


def normalize_repo(value: str) -> str:
    """Accept an owner/repo string or a github.com URL."""

    value = value.strip()
    if value.startswith("http://") or value.startswith("https://"):
        value = value.split("github.com/", 1)[-1]
    value = value.strip("/")
    if value.endswith(".git"):
        value = value[:-4]
    if not _REPO_RE.match(value):
        raise ValueError("repo must look like owner/name or a GitHub URL")
    return value


def verify_github(repo: str, token: str, timeout: float = 15.0) -> str | None:
    """Return an error message, or None when the repo is reachable.

    Results are cached for 5 minutes to avoid repeated GitHub API calls
    for the same repository and token.
    """

    now = time.time()
    key = _cache_key(repo, token)
    with _github_cache_lock:
        cached = _github_cache.get(key)
        if cached is not None and now - cached[0] < _GITHUB_CACHE_TTL:
            return cached[1]

    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout):
            error = None
    except urllib.error.HTTPError as exc:
        error = f"GitHub returned {exc.code}"
    except urllib.error.URLError as exc:
        error = f"connection failed: {exc.reason}"

    with _github_cache_lock:
        if len(_github_cache) >= _GITHUB_CACHE_MAX:
            _github_cache.pop(next(iter(_github_cache)))
        _github_cache[key] = (now, error)
    return error
