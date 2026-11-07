"""Command line entry point for the shift-left review and snapshot writer."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .extractor import changed_ranges, extract_functions, select_changed
from .gate import apply_gate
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


def run_snapshot(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    current = build_snapshot(repo)
    previous = None
    if args.previous:
        previous = json.loads(Path(args.previous).read_text(encoding="utf-8"))
    diff = build_diff(previous, current)

    open_findings = []
    if args.findings:
        findings_payload = json.loads(Path(args.findings).read_text(encoding="utf-8"))
        open_findings = findings_payload.get("blocking", [])

    data = {
        **current,
        "open_findings": open_findings,
        "check_result": args.check_result,
        "override": args.override,
    }
    snapshot_payload = {
        "commit_sha": args.commit,
        "merged_at": datetime.now(timezone.utc).isoformat(),
        "pr_number": args.pr,
        "author": args.author,
        "check_result": args.check_result,
        "override": args.override,
        "data": data,
        "summary": None,
        "summary_trust": None,
    }
    if args.from_sha:
        snapshot_payload["diff"] = {"from_sha": args.from_sha, "diff": diff}

    journal_payload = {
        "kind": "pr_merge",
        "author": args.author,
        "pr_number": args.pr,
        "files": current["files"],
        "route_keys": [route["key"] for route in current["routes"]],
        "body": (
            f"Merged commit {args.commit} after check '{args.check_result}'"
            + (" with override" if args.override else "")
            + "."
        ),
        "source": "github",
        "trust_level": "T1",
    }

    result = {"snapshot": snapshot_payload, "journal": journal_payload, "diff": diff}
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")

    if args.post:
        writer = ApiWriter()
        writer.post_snapshot(snapshot_payload)
        writer.post_journal(journal_payload)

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

    snapshot = sub.add_parser("snapshot", help="Build and post a merge snapshot")
    snapshot.add_argument("--repo", default=".")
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

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
