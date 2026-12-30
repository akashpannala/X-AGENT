from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.github import GitHubClient, pull_files_diff, render_review_comment
from app.reviewer import Reviewer

from . import repo as workspace
from .api import ApiClient
from .merge import build_merge_bundle, snapshot_at
from .quality import run_ruff
from .review import review_workspace
from .settings import Settings


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _iter_pulls(client: GitHubClient, state: str):
    per_page = 100
    for page in range(1, 101):
        batch = client.list_pulls(
            state=state,
            sort="updated",
            direction="desc",
            per_page=per_page,
            page=page,
        )
        if not batch:
            break
        yield from batch
        if len(batch) < per_page:
            break


class Poller:
    """One pass over every enabled repository connection."""

    def __init__(
        self,
        api: ApiClient,
        settings: Settings,
        reviewer: Reviewer,
        *,
        now: Callable[[], datetime] | None = None,
        github_factory: Callable[[str, str], GitHubClient] | None = None,
    ) -> None:
        self.api = api
        self.settings = settings
        self.reviewer = reviewer
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._github = github_factory or (
            lambda token, repo: GitHubClient(token=token, repo=repo)
        )

    def run_once(
        self, *, force: bool = False, connection_id: str | None = None
    ) -> list[str]:
        errors: list[str] = []
        connections = (
            self.api.due_connections()
            if not force
            else self.api.connections()
        )
        for connection in connections:
            if connection_id is not None and connection.get("id") != connection_id:
                continue
            if not connection.get("enabled", True):
                continue
            project_id = str(connection.get("project_id") or "")
            if not project_id:
                errors.append(f"{connection.get('repo')}: missing project_id")
                continue
            if not force and not self._due(connection):
                continue
            error: str | None = None
            try:
                self._poll(connection)
            except Exception as exc:  # noqa: BLE001 - recorded on the connection
                error = str(exc)
            self.api.mark_polled(project_id, connection["id"], error)
            if error:
                errors.append(f"{connection.get('repo')}: {error}")
        return errors

    def _due(self, connection: dict[str, Any]) -> bool:
        last = connection.get("last_polled_at")
        if not last:
            return True
        try:
            last_at = _parse(str(last))
        except ValueError:
            return True
        raw_interval = connection.get("poll_interval_seconds")
        interval = int(
            raw_interval if raw_interval is not None else self.settings.poll_seconds
        )
        return (self._now() - last_at).total_seconds() >= interval

    def _poll(self, connection: dict[str, Any]) -> None:
        project_id = str(connection["project_id"])
        token = self.api.installation_token(project_id, connection["id"])
        repo = connection["repo"]
        client = self._github(token, repo)
        path = workspace.ensure_repo(
            self.settings.work_dir,
            repo,
            token,
            self.settings.git_timeout,
            project_id=project_id,
        )
        print(f"connector: polling {repo}", flush=True)
        for pull in _iter_pulls(client, "open"):
            self._review_pull(project_id, connection, client, path, token, pull)

        created = _parse(str(connection["created_at"])) if connection.get("created_at") else None
        for pull in _iter_pulls(client, "closed"):
            self._record_merge(
                project_id, connection, client, path, token, pull, created
            )

    def _review_pull(
        self,
        project_id: str,
        connection: dict[str, Any],
        client: GitHubClient,
        path: Path,
        token: str,
        pull: dict[str, Any],
    ) -> None:
        number = int(pull["number"])
        head_sha = (pull.get("head") or {}).get("sha")
        if not head_sha:
            return
        existing = self.api.get_review(project_id, connection["id"], number)
        if existing and existing.get("head_sha") == head_sha:
            return

        print(
            f"connector: reviewing {connection['repo']}#{number} @ {head_sha[:10]}",
            flush=True,
        )
        changes = []
        gate = {
            "reviewed_functions": 0,
            "threshold": self.settings.threshold,
            "failed": True,
            "blocking": [],
            "quality": [],
            "error": "reviewer not configured",
        }
        if self.reviewer is not None:
            try:
                changes = client.get_pull_files(number)
                diff_text = pull_files_diff(changes)
                workspace.checkout(path, head_sha, token, self.settings.git_timeout)
                gate = review_workspace(
                    path, diff_text, self.reviewer, self.settings.threshold
                )
            except Exception as exc:
                print(
                    f"connector: review failed for {connection['repo']}#{number}: {exc}",
                    flush=True,
                )
                gate = {
                    "reviewed_functions": 0,
                    "threshold": self.settings.threshold,
                    "failed": True,
                    "blocking": [],
                    "quality": [],
                    "error": str(exc),
                }
        else:
            print(
                f"connector: reviewer not configured; blocking review for {connection['repo']}#{number}",
                flush=True,
            )
        try:
            quality = (
                run_ruff(
                    path,
                    [str(item.get("filename", "")) for item in changes],
                    self.settings.ruff_timeout,
                )
                if self.settings.quality
                else []
            )
        except Exception as exc:
            print(f"connector: quality check failed: {exc}", flush=True)
            quality = []

        try:
            failed = bool(gate.get("failed", False))
            body = render_review_comment(gate, quality)
            comment_url = client.upsert_comment(number, body)
            blocking = len(gate.get("blocking") or [])
            if gate.get("error"):
                description = "CyberGuardian review failed to run"
            elif failed:
                description = f"CyberGuardian blocked: {blocking} blocking finding(s)"
            elif quality:
                description = f"CyberGuardian: {len(quality)} quality issue(s)"
            else:
                description = "CyberGuardian review passed"
            client.set_status(
                head_sha,
                "failure" if failed else "success",
                description,
                context=self.settings.status_context,
                target_url=comment_url or None,
            )
            if failed or quality:
                client.create_review(
                    number,
                    "CyberGuardian requested changes. See the review comment for details.",
                    "REQUEST_CHANGES",
                )
        except Exception as exc:
            print(f"connector: status/comment failed: {exc}", flush=True)
            comment_url = None

        severity = "high" if gate.get("failed") else "medium" if quality else "none"
        state = "failure" if gate.get("failed") else "quality" if quality else "success"
        print(
            f"connector: reviewed {connection['repo']}#{number}: "
            f"{state} ({int(gate.get('reviewed_functions', 0) or 0)} functions)",
            flush=True,
        )
        try:
            self.api.post_review(
                {
                    "project_id": project_id,
                    "connection_id": connection["id"],
                    "repo": connection["repo"],
                    "pr_number": number,
                    "head_sha": head_sha,
                    "state": state,
                    "severity": severity,
                    "reviewed_functions": int(gate.get("reviewed_functions", 0) or 0),
                    "findings": {**gate, "quality": quality},
                    "comment_url": comment_url or None,
                }
            )
        except Exception as exc:
            print(f"connector: post review failed: {exc}", flush=True)

    def _record_merge(
        self,
        project_id: str,
        connection: dict[str, Any],
        client: GitHubClient,
        path: Path,
        token: str,
        pull: dict[str, Any],
        created: datetime | None,
    ) -> None:
        merged_at = pull.get("merged_at")
        if not merged_at:
            return
        try:
            if created is not None and _parse(str(merged_at)) < created:
                return
        except ValueError:
            return

        detail = client.get_pull(int(pull["number"]))
        commit = detail.get("merge_commit_sha") or (detail.get("head") or {}).get("sha")
        if not commit or self.api.snapshot_exists(project_id, str(commit)):
            return

        workspace.checkout(path, str(commit), token, self.settings.git_timeout)
        latest = self.api.latest_snapshot(project_id)
        previous = (latest or {}).get("data")
        base_sha = (detail.get("base") or {}).get("sha")
        if previous is None and base_sha:
            previous = snapshot_at(path, str(base_sha))

        review = self.api.get_review(project_id, connection["id"], int(pull["number"]))
        gate = (review or {}).get("findings")
        author = (detail.get("user") or {}).get("login")
        snapshot, journal, _diff = build_merge_bundle(
            path,
            project_id=project_id,
            repo=connection["repo"],
            commit=str(commit),
            pr_number=int(pull["number"]),
            author=author,
            base_sha=base_sha,
            gate=gate,
            previous=previous,
        )
        self.api.post_snapshot(snapshot)
        for entry in journal:
            self.api.post_journal(entry)
        print(
            f"connector: recorded merge {str(commit)[:10]} "
            f"for {connection['repo']}#{int(pull['number'])}",
            flush=True,
        )
