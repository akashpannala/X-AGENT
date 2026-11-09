from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def _ruff_binary() -> str | None:
    found = shutil.which("ruff")
    if found:
        return found
    candidate = Path(sys.executable).parent / "ruff"
    return str(candidate) if candidate.exists() else None


def run_ruff(
    repo: Path, files: list[str], timeout: int = 120
) -> list[dict[str, Any]]:
    """Return quality findings for changed Python files (best effort).

    Ruff is a quality layer, not the security gate: when it is missing or fails
    to run we return no findings rather than block the review.
    """

    ruff = _ruff_binary()
    targets = [
        name
        for name in files
        if name.endswith(".py") and (repo / name).exists()
    ]
    if ruff is None or not targets:
        return []
    try:
        completed = subprocess.run(
            [
                ruff,
                "check",
                "--select",
                "F,B",
                "--output-format",
                "json",
                "--no-cache",
                *targets,
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if not completed.stdout.strip():
        return []
    try:
        data = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return []
    findings: list[dict[str, Any]] = []
    for item in data:
        location = item.get("location") or {}
        findings.append(
            {
                "file": item.get("filename", ""),
                "line": int(location.get("row", 0) or 0),
                "code": item.get("code", ""),
                "message": item.get("message", ""),
            }
        )
    return findings
