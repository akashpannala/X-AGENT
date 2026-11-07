"""Finding schema and the frozen-threshold gate."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    function: str
    cwe: str | None
    confidence: float
    explanation: str
    fix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "function": self.function,
            "cwe": self.cwe,
            "confidence": self.confidence,
            "explanation": self.explanation,
            "fix": self.fix,
        }


@dataclass(frozen=True)
class GateResult:
    threshold: float
    blocking: list[Finding]
    advisory: list[Finding]

    @property
    def failed(self) -> bool:
        return bool(self.blocking)

    def to_dict(self) -> dict[str, Any]:
        return {
            "threshold": self.threshold,
            "failed": self.failed,
            "blocking": [finding.to_dict() for finding in self.blocking],
            "advisory": [finding.to_dict() for finding in self.advisory],
        }


def apply_gate(findings: list[Finding], threshold: float) -> GateResult:
    """Split findings into blocking and advisory at the frozen threshold."""

    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"threshold must be in [0, 1], got {threshold}")

    blocking = [finding for finding in findings if finding.confidence >= threshold]
    advisory = [finding for finding in findings if finding.confidence < threshold]
    return GateResult(threshold=threshold, blocking=blocking, advisory=advisory)
