"""Command line entry point for the shift-left review and snapshot writer."""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .extractor import changed_ranges, extract_functions, select_changed
from .gate import apply_gate
from .github import (
    DEFAULT_CONTEXT,
    GitHubClient,
    extract_findings,
    merge_outcome,
    render_review_comment,
)
from .reviewer import NullReviewer, QwenSoftPromptReviewer, Reviewer
from .snapshot import build_diff, build_snapshot
from .writer import ApiWriter


def _read_diff(args: argparse.Namespace) -> str:
    if args.diff == "-":
        return sys.stdin.read()
    return Path(args.diff).read_text(encoding="utf-8")


def _build_reviewer(args: argparse.Namespace) -> Reviewer:
    if args.reviewer == "null":
        return NullReviewer()
    return QwenSoftPromptReviewer(
        base_dir=args.base_dir,
        adapter_dir=args.adapter_dir,
        max_length=args.max_length,
    )


def run_review(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    diff_text = _read_diff(args)
    ranges = changed_ranges(diff_text)
    reviewer = _build_reviewer(args)

    findings = []
    reviewed = 0
    for relative, spans in sorted(ranges.items()):
        if not relative.endswith(".py"):
            continue
        path = repo / relative
        if not path.exists():
            continue
        units = select_changed(extract_functions(path.read_text(encoding="utf-8"), relative), spans)
        for unit in units:
            reviewed += 1
            finding = reviewer.review(unit)
            if finding is not None:
                findings.append(finding)

    gate = apply_gate(findings, args.threshold)
    result = {
        "reviewed_functions": reviewed,
        "threshold": args.threshold,
        "reviewer": args.reviewer,
        **gate.to_dict(),
    }
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 1 if gate.failed else 0


def run_report(args: argparse.Namespace) -> int:
    """Post/update the single PR comment and set the gate commit status."""

    path = Path(args.findings) if args.findings else None
    ran = bool(path and path.exists())
    gate: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if ran else {}

    client = GitHubClient()
    body = render_review_comment(gate if ran else {})
    comment_url = client.upsert_comment(args.pr, body)

    failed = (not ran) or bool(gate.get("failed", False))
    blocking = len(gate.get("blocking") or [])
    if not ran:
        description = "CyberGuardian review did not run"
    elif failed:
        description = f"CyberGuardian review failed: {blocking} blocking finding(s)"
    else:
        description = "CyberGuardian review passed"
    client.set_status(
        args.sha,
        "failure" if failed else "success",
        description,
        context=args.context,
        target_url=comment_url or None,
    )
    print(json.dumps({"failed": failed, "comment_url": comment_url}))
    return 1 if failed else 0


def _snapshot_at(repo: Path, ref: str) -> dict[str, Any] | None:
    """Materialise a previous commit's tree and build its structural snapshot."""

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


def _journal_payloads(
    current: dict[str, Any],
    *,
    project_id: str,
    commit: str,
    pr: int | None,
    author: str | None,
    check_result: str,
    override: bool,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = [
        {
            "project_id": project_id,
            "kind": "pr_merge",
            "author": author,
            "pr_number": pr,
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
        entries.append(
            {
                "project_id": project_id,
                "kind": "override",
                "author": author,
                "pr_number": pr,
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
    return entries


def _assemble(
    repo: Path,
    *,
    project_id: str,
    commit: str,
    pr: int | None,
    author: str | None,
    check_result: str,
    override: bool,
    gate: dict[str, Any] | None,
    from_sha: str | None,
    previous: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    if not project_id.strip():
        raise ValueError("project_id is required")
    current = build_snapshot(repo)
    if previous is None and from_sha:
        previous = _snapshot_at(repo, from_sha)
    diff = build_diff(previous, current)

    open_findings = list((gate or {}).get("blocking") or [])
    data = {
        **current,
        "open_findings": open_findings,
        "check_result": check_result,
        "override": override,
    }
    snapshot_payload: dict[str, Any] = {
        "project_id": project_id,
        "commit_sha": commit,
        "merged_at": datetime.now(timezone.utc).isoformat(),
        "pr_number": pr,
        "author": author,
        "check_result": check_result,
        "override": override,
        "data": data,
        "summary": None,
        "summary_trust": None,
    }
    if from_sha:
        snapshot_payload["diff"] = {"from_sha": from_sha, "diff": diff}
    return snapshot_payload, _journal_payloads(
        current,
        project_id=project_id,
        commit=commit,
        pr=pr,
        author=author,
        check_result=check_result,
        override=override,
    ), diff


def _post(
    snapshot_payload: dict[str, Any],
    journal_payloads: list[dict[str, Any]],
    *,
    enabled: bool,
) -> bool:
    if not enabled:
        return False
    try:
        writer = ApiWriter()
    except ValueError as exc:
        print(f"Skipping API write: {exc}")
        return False
    writer.post_snapshot(snapshot_payload)
    for entry in journal_payloads:
        writer.post_journal(entry)
    return True


def _load_json(path: str | None) -> dict[str, Any] | None:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _project_id(args: argparse.Namespace) -> str:
    project_id = (
        getattr(args, "project_id", "") or os.environ.get("CYBERGUARDIAN_PROJECT_ID", "")
    ).strip()
    if not project_id:
        raise ValueError(
            "project id is required: pass --project-id or set CYBERGUARDIAN_PROJECT_ID"
        )
    return project_id


def run_snapshot(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    try:
        project_id = _project_id(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    gate = _load_json(args.findings)
    snapshot_payload, journal_payloads, diff = _assemble(
        repo,
        project_id=project_id,
        commit=args.commit,
        pr=args.pr,
        author=args.author,
        check_result=args.check_result,
        override=args.override,
        gate=gate,
        from_sha=args.from_sha,
        previous=_load_json(args.previous),
    )
    result = {
        "snapshot": snapshot_payload,
        "journal": journal_payloads,
        "diff": diff,
    }
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    _post(snapshot_payload, journal_payloads, enabled=args.post)
    print(json.dumps(result, indent=2))
    return 0


def run_record(args: argparse.Namespace) -> int:
    """Merge-time writer: resolve the PR review, then snapshot and journal."""

    repo = Path(args.repo).resolve()
    try:
        project_id = _project_id(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    client = GitHubClient()
    pr = args.pr
    gate: dict[str, Any] | None = _load_json(args.findings)
    if gate is None and pr is None and client.configured:
        pull = client.find_pull_for_commit(args.commit)
        if pull is not None:
            pr = pull.get("number")
    if gate is None and pr is not None and client.configured:
        body = client.find_review_comment(pr)
        gate = extract_findings(body)

    check_result, override = merge_outcome(gate)
    snapshot_payload, journal_payloads, diff = _assemble(
        repo,
        project_id=project_id,
        commit=args.commit,
        pr=pr,
        author=args.author,
        check_result=check_result,
        override=override,
        gate=gate,
        from_sha=args.from_sha,
        previous=_load_json(args.previous),
    )
    result = {
        "snapshot": snapshot_payload,
        "journal": journal_payloads,
        "diff": diff,
    }
    posted = _post(snapshot_payload, journal_payloads, enabled=args.post)
    result["posted"] = posted
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="shiftleft")
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="Review changed functions against the gate")
    review.add_argument("--repo", default=".")
    review.add_argument("--diff", default="-")
    review.add_argument("--threshold", type=float, required=True)
    review.add_argument("--reviewer", choices=["null", "qwen"], default="null")
    review.add_argument("--base-dir", default="models/base/qwen2.5-coder-1.5b-instruct")
    review.add_argument("--adapter-dir", default="models/cyberguardian-s2-export")
    review.add_argument("--max-length", type=int, default=1024)
    review.add_argument("--output", default="")
    review.set_defaults(func=run_review)

    report = sub.add_parser("report", help="Post the PR comment and set gate status")
    report.add_argument("--findings", default="findings.json")
    report.add_argument("--pr", type=int, required=True)
    report.add_argument("--sha", required=True)
    report.add_argument("--context", default=DEFAULT_CONTEXT)
    report.set_defaults(func=run_report)

    snapshot = sub.add_parser("snapshot", help="Build and post a merge snapshot")
    snapshot.add_argument("--repo", default=".")
    snapshot.add_argument("--project-id", default="")
    snapshot.add_argument("--commit", required=True)
    snapshot.add_argument("--pr", type=int, default=None)
    snapshot.add_argument("--author", default=None)
    snapshot.add_argument("--check-result", default="success")
    snapshot.add_argument("--override", action="store_true")
    snapshot.add_argument("--from-sha", default=None)
    snapshot.add_argument("--previous", default=None)
    snapshot.add_argument("--findings", default=None)
    snapshot.add_argument("--output", default="")
    snapshot.add_argument("--post", action="store_true")
    snapshot.set_defaults(func=run_snapshot)

    record = sub.add_parser(
        "record", help="Resolve the PR review on merge, then snapshot and journal"
    )
    record.add_argument("--repo", default=".")
    record.add_argument("--project-id", default="")
    record.add_argument("--commit", required=True)
    record.add_argument("--pr", type=int, default=None)
    record.add_argument("--author", default=None)
    record.add_argument("--from-sha", default=None)
    record.add_argument("--previous", default=None)
    record.add_argument("--findings", default=None)
    record.add_argument("--output", default="")
    record.add_argument("--post", action="store_true")
    record.set_defaults(func=run_record)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
