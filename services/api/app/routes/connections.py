from __future__ import annotations

import re
import urllib.error
import urllib.request

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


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
    """Return an error message, or None when the repo is reachable."""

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
            return None
    except urllib.error.HTTPError as exc:
        return f"GitHub returned {exc.code}"
    except urllib.error.URLError as exc:
        return f"connection failed: {exc.reason}"
