"""GitHub transport for the shift-left connector."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

DEFAULT_CONTEXT = "cyberguardian/gate"
COMMENT_MARKER = "<!-- cyberguardian-review -->"


def render_review_comment(
    gate: dict[str, Any] | None,
    quality: list[dict[str, Any]] | None = None,
) -> str:
    gate = gate or {}
    reviewed = int(gate.get("reviewed_functions", 0) or 0)
    failed = bool(gate.get("failed", False))
    blocking = gate.get("blocking") or []
    advisory = gate.get("advisory") or []
    quality = quality or []
    blocking_due_to_quality = bool(failed or quality)

    lines = [COMMENT_MARKER]
    lines += [
        "## CyberGuardian shift-left review",
        "",
        f"Reviewed functions: **{reviewed}**",
        "Result: **"
        + ("FAIL — blocking findings" if blocking_due_to_quality else "PASS")
        + "**",
    ]
    if gate.get("error"):
        lines += ["", f"Review error: `{gate.get('error')}`"]
    if blocking:
        lines += ["", "### Blocking findings", ""]
        for item in blocking:
            lines.append(
                f"- `{item.get('file', '?')}:{item.get('line', '?')}` "
                f"`{item.get('function', '?')}` — {item.get('explanation', '')}"
            )
    if quality:
        lines += ["", "### Quality issues", ""]
        for item in quality[:20]:
            lines.append(
                f"- `{item.get('file', '?')}:{item.get('line', '?')}` "
                f"`{item.get('code', '')}` {item.get('message', '')}"
            )
    if advisory:
        lines += ["", f"Advisory findings: {len(advisory)} (below threshold)"]
    lines += [
        "",
        "_Findings stay in GitHub; open findings travel inside the merged snapshot._",
    ]
    return "\n".join(lines) + "\n"


class GitHubClient:
    def __init__(
        self,
        token: str | None = None,
        repo: str | None = None,
        api_url: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.token = token or os.environ.get("GITHUB_TOKEN", "")
        self.repo = repo or os.environ.get("GITHUB_REPOSITORY", "")
        self.api_url = (
            api_url
            or os.environ.get("GITHUB_API_URL")
            or "https://api.github.com"
        ).rstrip("/")
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.token and self.repo)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        if not self.configured:
            raise RuntimeError(
                "GITHUB_TOKEN and GITHUB_REPOSITORY are required for GitHub calls"
            )
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"{self.api_url}{path}",
            data=data,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"GitHub {method} {path} failed ({exc.code}): {detail}"
            ) from exc
        return json.loads(body) if body else None

    def list_pr_comments(self, pr_number: int) -> list[dict[str, Any]]:
        return self._request(
            "GET", f"/repos/{self.repo}/issues/{pr_number}/comments?per_page=100"
        )

    def upsert_comment(self, pr_number: int, body: str) -> str:
        for comment in self.list_pr_comments(pr_number):
            if COMMENT_MARKER in (comment.get("body") or ""):
                updated = self._request(
                    "PATCH",
                    f"/repos/{self.repo}/issues/comments/{comment['id']}",
                    {"body": body},
                )
                return str(updated.get("html_url", ""))
        created = self._request(
            "POST",
            f"/repos/{self.repo}/issues/{pr_number}/comments",
            {"body": body},
        )
        return str(created.get("html_url", ""))

    def set_status(
        self,
        sha: str,
        state: str,
        description: str,
        context: str = DEFAULT_CONTEXT,
        target_url: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "state": state,
            "description": description[:140],
            "context": context,
        }
        if target_url:
            payload["target_url"] = target_url
        self._request("POST", f"/repos/{self.repo}/statuses/{sha}", payload)

    def list_pulls(
        self,
        state: str = "all",
        sort: str = "updated",
        direction: str = "desc",
        per_page: int = 100,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            f"/repos/{self.repo}/pulls?state={state}&sort={sort}"
            f"&direction={direction}&per_page={per_page}&page={page}",
        )

    def get_pull(self, pr_number: int) -> dict[str, Any]:
        return self._request("GET", f"/repos/{self.repo}/pulls/{pr_number}")

    def get_pull_files(self, pr_number: int) -> list[dict[str, Any]]:
        files: list[dict[str, Any]] = []
        page = 1
        while True:
            batch = self._request(
                "GET",
                f"/repos/{self.repo}/pulls/{pr_number}/files"
                f"?per_page=100&page={page}",
            )
            files.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return files

    def create_review(self, pr_number: int, body: str, event: str) -> str:
        created = self._request(
            "POST",
            f"/repos/{self.repo}/pulls/{pr_number}/reviews",
            {"body": body, "event": event},
        )
        return str((created or {}).get("html_url", ""))


def pull_files_diff(files: list[dict[str, Any]]) -> str:
    """Rebuild a unified diff from the GitHub pull request files listing."""

    chunks: list[str] = []
    for item in files:
        filename = item.get("filename") or ""
        patch = item.get("patch")
        if not filename.endswith(".py") or not patch:
            continue
        status = item.get("status")
        old = "/dev/null" if status == "added" else f"a/{filename}"
        chunks.append(
            f"diff --git a/{filename} b/{filename}\n"
            f"--- {old}\n"
            f"+++ b/{filename}\n"
            f"{patch}"
        )
    return "\n".join(chunks) + ("\n" if chunks else "")
