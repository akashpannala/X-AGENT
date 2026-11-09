from __future__ import annotations

from pathlib import Path
from typing import Any

from app.extractor import changed_ranges, extract_functions, select_changed
from app.gate import apply_gate
from app.reviewer import Reviewer


def review_workspace(
    repo: Path, diff_text: str, reviewer: Reviewer, threshold: float
) -> dict[str, Any]:
    ranges = changed_ranges(diff_text)
    findings = []
    reviewed = 0
    for relative, spans in sorted(ranges.items()):
        if not relative.endswith(".py"):
            continue
        path = repo / relative
        if not path.exists():
            continue
        try:
            source = path.read_text(encoding="utf-8")
            units = select_changed(extract_functions(source, relative), spans)
        except (SyntaxError, UnicodeDecodeError):
            continue
        for unit in units:
            reviewed += 1
            finding = reviewer.review(unit)
            if finding is not None:
                findings.append(finding)

    gate = apply_gate(findings, threshold)
    return {
        "reviewed_functions": reviewed,
        "threshold": threshold,
        **gate.to_dict(),
    }
