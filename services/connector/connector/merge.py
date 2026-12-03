from __future__ import annotations

import io
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.snapshot import build_diff, build_snapshot


def snapshot_at(repo: Path, ref: str) -> dict[str, Any] | None:
    try:
        archive = subprocess.run(
            ["git", "-C", str(repo), "archive", "--format=tar", ref],
            check=True,
            capture_output=True,
        ).stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(tmp)
        return build_snapshot(Path(tmp))


def build_merge_payloads(
    repo_path: Path,
    *,
    project_id: str,
    repo: str,
    commit: str,
    pr_number: int | None,
    author: str | None,
    base_sha: str | None,
    gate: dict[str, Any] | None,
    previous: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    current = build_snapshot(repo_path)
    diff = build_diff(previous, current)
    if gate is None:
        check_result, override = "unknown", False
    else:
        failed = bool(gate.get("failed", False))
        check_result, override = ("failure" if failed else "success"), failed
    open_findings = list((gate or {}).get("blocking") or [])

    data = {
        **current,
        "open_findings": open_findings,
        "check_result": check_result,
        "override": override,
    }
    snapshot: dict[str, Any] = {
        "project_id": project_id,
        "commit_sha": commit,
        "repo": repo,
        "merged_at": datetime.now(timezone.utc).isoformat(),
        "pr_number": pr_number,
        "author": author,
        "check_result": check_result,
        "override": override,
        "data": data,
        "summary": None,
        "summary_trust": None,
    }
    if base_sha:
        snapshot["diff"] = {"from_sha": base_sha, "diff": diff}

    journal: list[dict[str, Any]] = [
        {
            "project_id": project_id,
            "journal_id": f"{commit}:pr_merge",
            "kind": "pr_merge",
            "repo": repo,
            "author": author,
            "pr_number": pr_number,
            "files": current["files"],
            "route_keys": [route["key"] for route in current["routes"]],
            "body": (
                f"Merged commit {commit} after check '{check_result}'"
                + (" with override" if override else "")
                + "."
            ),
            "source": "github",
            "trust_level": "T1",
        }
    ]
    if override:
        journal.append(
            {
                "project_id": project_id,
                "journal_id": f"{commit}:override",
                "kind": "override",
                "repo": repo,
                "author": author,
                "pr_number": pr_number,
                "files": [],
                "route_keys": [],
                "body": (
                    f"Required check '{check_result}' overridden to merge "
                    f"commit {commit}."
                ),
                "source": "github",
                "trust_level": "T1",
            }
        )
    return snapshot, journal
